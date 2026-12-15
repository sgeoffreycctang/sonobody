import type { StructureVisibilityClass } from '../core/contracts';
import type { ClassifiedSliceStructure } from './overlayRenderer';

export interface LabelInputItem {
  id: string;
  text: string;
  ax: number; // plane u (m)
  ay: number; // plane v (m)
  color: string;
  priority: number;
  visibilityClass: StructureVisibilityClass;
}

export interface LabelBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PlacedLabel {
  id: string;
  text: string;
  color: string;
  visibilityClass: StructureVisibilityClass;
  anchorCss: { x: number; y: number };
  box: LabelBox;
  leaderEnd: { x: number; y: number };
  priority: number;
}

export interface LabelPlacementState {
  ax: number;
  ay: number;
  dirIdx: number;
  dist: number;
}

export interface LabelRenderOptions {
  cleanImage: boolean;
  examMode: boolean;
  examRevealed?: boolean;
  revealOnDemand: boolean;
  revealedIds?: Iterable<string>;
  hoveredId?: string | null;
  showElevational?: boolean;
  showObscured?: boolean;
  showNearbyContext?: boolean;
  maxLabels?: number;
  fontSizePx?: number;
  charWidthPx?: number;
  measureTextWidth?: (text: string) => number;
}

export interface LabelPlacementResult {
  placed: PlacedLabel[];
  suppressedBy: 'none' | 'clean_image' | 'exam_mode';
  labelsVisible: boolean;
  captionVisible: boolean;
}

const DEFAULT_DIRS: readonly [number, number][] = [
  [1, -1], [-1, -1], [1, 1], [-1, 1],
  [1, 0], [-1, 0], [0, -1], [0, 1],
];

const DEFAULT_DISTS = [22, 36, 54, 76, 100];

const CLASS_PRIORITY_BONUS: Record<StructureVisibilityClass, number> = {
  central_plane_visible: 2.0,
  elevational_partial: 0.6,
  acoustically_obscured: -0.5,
  nearby_context: -1.5,
};

function boxesOverlap(a: LabelBox, b: LabelBox, padX = 3, padY = 2): boolean {
  return !(
    a.x + a.w + padX < b.x
    || b.x + b.w + padX < a.x
    || a.y + a.h + padY < b.y
    || b.y + b.h + padY < a.y
  );
}

export function placeDeclutteredLabels(
  items: ReadonlyArray<LabelInputItem>,
  layout: {
    widthPx: number;
    heightPx: number;
    planeToCss: (u: number, v: number) => { x: number; y: number };
    marginTopPx?: number;
    marginBottomPx?: number;
    marginLeftPx?: number;
    marginRightPx?: number;
  },
  options: LabelRenderOptions,
  prevState?: Map<string, LabelPlacementState>,
): LabelPlacementResult {
  if (options.cleanImage) {
    return { placed: [], suppressedBy: 'clean_image', labelsVisible: false, captionVisible: false };
  }
  if (options.examMode && !options.examRevealed) {
    return { placed: [], suppressedBy: 'exam_mode', labelsVisible: false, captionVisible: false };
  }

  const revealedSet = options.revealedIds ? new Set(options.revealedIds) : null;
  const filtered = items.filter((it) => {
    if (it.visibilityClass === 'elevational_partial' && options.showElevational === false) return false;
    if (it.visibilityClass === 'acoustically_obscured' && options.showObscured === false) return false;
    if (it.visibilityClass === 'nearby_context' && !options.showNearbyContext) return false;
    if (options.revealOnDemand) {
      const isRev = revealedSet?.has(it.id) ?? false;
      const isHover = options.hoveredId === it.id;
      if (!isRev && !isHover) return false;
    }
    return true;
  });

  const maxLabels = options.maxLabels ?? 12;
  const sorted = [...filtered]
    .sort((a, b) => (b.priority + CLASS_PRIORITY_BONUS[b.visibilityClass]) - (a.priority + CLASS_PRIORITY_BONUS[a.visibilityClass]))
    .slice(0, maxLabels);

  const W = layout.widthPx;
  const H = layout.heightPx;
  const mLeft = layout.marginLeftPx ?? 4;
  const mRight = layout.marginRightPx ?? 30;
  const mTop = layout.marginTopPx ?? 58;
  const mBot = layout.marginBottomPx ?? 48;

  const anchors = sorted.map((it) => layout.planeToCss(it.ax, it.ay));
  const placedBoxes: LabelBox[] = [];
  const placed: PlacedLabel[] = [];
  const charW = options.charWidthPx ?? 6.8;
  const boxH = Math.max(16, Math.round((options.fontSizePx ?? 12) * 1.5));

  const collides = (b: LabelBox): boolean => {
    if (b.x < mLeft || b.y < mTop || b.x + b.w > W - mRight || b.y + b.h > H - mBot) return true;
    for (const other of placedBoxes) {
      if (boxesOverlap(b, other, 3, 2)) return true;
    }
    for (const a of anchors) {
      if (a.x > b.x - 3 && a.x < b.x + b.w + 3 && a.y > b.y - 3 && a.y < b.y + b.h + 3) return true;
    }
    return false;
  };

  for (let i = 0; i < sorted.length; i++) {
    const it = sorted[i];
    const anchor = anchors[i];
    const displayText = it.visibilityClass === 'elevational_partial'
      ? `${it.text} ~`
      : (it.visibilityClass === 'acoustically_obscured' ? `${it.text} (shadow)` : it.text);
    const tw = (options.measureTextWidth ? options.measureTextWidth(displayText) : displayText.length * charW) + 10;

    const makeBox = (dirIdx: number, dist: number): LabelBox => {
      const [dx, dy] = DEFAULT_DIRS[dirIdx];
      const cx = anchor.x + dx * dist;
      const cy = anchor.y + dy * dist * 0.7;
      return {
        x: dx > 0 ? cx : (dx < 0 ? cx - tw : cx - tw * 0.5),
        y: cy - boxH * 0.5,
        w: tw,
        h: boxH,
      };
    };

    let chosen: LabelBox | null = null;
    const st = prevState?.get(it.id);
    if (st && st.dirIdx >= 0 && st.dirIdx < DEFAULT_DIRS.length) {
      const bPrev = makeBox(st.dirIdx, st.dist);
      if (!collides(bPrev)) chosen = bPrev;
    }

    if (!chosen) {
      for (const dist of DEFAULT_DISTS) {
        for (let di = 0; di < DEFAULT_DIRS.length; di++) {
          const cand = makeBox(di, dist);
          if (!collides(cand)) {
            chosen = cand;
            if (prevState) {
              prevState.set(it.id, { ax: it.ax, ay: it.ay, dirIdx: di, dist });
            }
            break;
          }
        }
        if (chosen) break;
      }
    }

    if (!chosen) continue;
    placedBoxes.push(chosen);
    const ex = Math.max(chosen.x, Math.min(anchor.x, chosen.x + chosen.w));
    const ey = Math.max(chosen.y, Math.min(anchor.y, chosen.y + chosen.h));
    placed.push({
      id: it.id,
      text: displayText,
      color: it.color,
      visibilityClass: it.visibilityClass,
      anchorCss: anchor,
      box: chosen,
      leaderEnd: { x: ex, y: ey },
      priority: it.priority,
    });
  }

  return {
    placed,
    suppressedBy: 'none',
    labelsVisible: true,
    captionVisible: true,
  };
}

export function drawDeclutteredLabels(
  ctx: CanvasRenderingContext2D,
  result: LabelPlacementResult,
) {
  if (!result.labelsVisible || !result.placed.length) return;
  ctx.save();
  ctx.font = '600 12px Inter, system-ui, sans-serif';
  ctx.textBaseline = 'middle';

  for (const l of result.placed) {
    const isPartial = l.visibilityClass === 'elevational_partial';
    const isObscured = l.visibilityClass === 'acoustically_obscured';
    const isNearby = l.visibilityClass === 'nearby_context';
    ctx.globalAlpha = isObscured ? 0.55 : (isNearby ? 0.65 : (isPartial ? 0.85 : 1.0));

    ctx.strokeStyle = 'rgba(255,255,255,0.75)';
    ctx.lineWidth = 1;
    if (isPartial || isObscured || isNearby) {
      ctx.setLineDash([3, 3]);
    } else {
      ctx.setLineDash([]);
    }
    ctx.beginPath();
    ctx.moveTo(l.anchorCss.x, l.anchorCss.y);
    ctx.lineTo(l.leaderEnd.x, l.leaderEnd.y);
    ctx.stroke();

    ctx.setLineDash([]);
    ctx.fillStyle = l.color;
    ctx.beginPath();
    ctx.arc(l.anchorCss.x, l.anchorCss.y, 2.4, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = 'rgba(10,13,17,0.76)';
    ctx.beginPath();
    if (typeof ctx.roundRect === 'function') {
      ctx.roundRect(l.box.x, l.box.y, l.box.w, l.box.h, 4);
    } else {
      ctx.rect(l.box.x, l.box.y, l.box.w, l.box.h);
    }
    ctx.fill();

    ctx.fillStyle = l.color;
    ctx.fillText(l.text, l.box.x + 5, l.box.y + l.box.h * 0.5 + 0.5);
  }
  ctx.restore();
}

export interface ExamTargetFeedback {
  structureId: string;
  status: 'correct' | 'missed_required' | 'obscured_in_view' | 'false_positive' | 'conditional_bonus';
  message: string;
}

export interface ExamEvaluationReport {
  scorePct: number;
  requiredCount: number;
  hitsRequiredCount: number;
  conditionalHitsCount: number;
  missedRequiredIds: string[];
  correctIds: string[];
  falsePositiveIds: string[];
  obscuredRequiredIds: string[];
  feedback: ExamTargetFeedback[];
  revealed: boolean;
}

/**
 * Pure Exam Mode evaluator: compares learner-selected structure IDs against
 * preset requiredTargets / conditionalTargets and live visibility classifications.
 */
export function scoreExamAttempt(params: {
  requiredTargets: ReadonlyArray<string>;
  conditionalTargets?: ReadonlyArray<string>;
  selectedIds: Iterable<string>;
  classified?: ReadonlyArray<ClassifiedSliceStructure>;
}): ExamEvaluationReport {
  const reqSet = new Set(params.requiredTargets);
  const condSet = new Set(params.conditionalTargets ?? []);
  const selected = [...new Set(params.selectedIds)];
  const visMap = new Map<string, StructureVisibilityClass>();
  for (const c of params.classified ?? []) {
    visMap.set(c.id, c.visibilityClass);
  }

  const correctIds: string[] = [];
  const falsePositiveIds: string[] = [];
  const obscuredRequiredIds: string[] = [];
  const feedback: ExamTargetFeedback[] = [];
  let conditionalHits = 0;

  for (const sid of selected) {
    if (reqSet.has(sid)) {
      correctIds.push(sid);
      feedback.push({
        structureId: sid,
        status: 'correct',
        message: `${sid}: Correctly identified required target.`,
      });
    } else if (condSet.has(sid)) {
      conditionalHits++;
      feedback.push({
        structureId: sid,
        status: 'conditional_bonus',
        message: `${sid}: Valid contextual anatomical structure.`,
      });
    } else {
      falsePositiveIds.push(sid);
      feedback.push({
        structureId: sid,
        status: 'false_positive',
        message: `${sid}: Not an expected target for this preset.`,
      });
    }
  }

  const selSet = new Set(selected);
  const missedRequiredIds: string[] = [];
  for (const reqId of reqSet) {
    if (!selSet.has(reqId)) {
      missedRequiredIds.push(reqId);
      const cls = visMap.get(reqId);
      if (cls === 'acoustically_obscured') {
        obscuredRequiredIds.push(reqId);
        feedback.push({
          structureId: reqId,
          status: 'obscured_in_view',
          message: `${reqId}: Missed (currently acoustically obscured in this probe window; adjust tilt/window).`,
        });
      } else {
        feedback.push({
          structureId: reqId,
          status: 'missed_required',
          message: `${reqId}: Missed required anatomical target.`,
        });
      }
    }
  }

  const requiredCount = reqSet.size;
  const baseFrac = requiredCount > 0 ? correctIds.length / requiredCount : (falsePositiveIds.length === 0 ? 1 : 0);
  const falsePenalty = falsePositiveIds.length * 10;
  const rawScore = Math.round(baseFrac * 100 - falsePenalty);
  const scorePct = Math.min(100, Math.max(0, rawScore));

  return {
    scorePct,
    requiredCount,
    hitsRequiredCount: correctIds.length,
    conditionalHitsCount: conditionalHits,
    missedRequiredIds,
    correctIds,
    falsePositiveIds,
    obscuredRequiredIds,
    feedback,
    revealed: true,
  };
}

/** Stateful Exam Mode controller managing selection before reveal and post-submit scoring. */
export class ExamModeController {
  private active = false;
  private revealed = false;
  private requiredTargets: string[] = [];
  private conditionalTargets: string[] = [];
  private selectedIds = new Set<string>();
  private lastReport: ExamEvaluationReport | null = null;

  constructor() {}

  startExam(requiredTargets: ReadonlyArray<string>, conditionalTargets: ReadonlyArray<string> = []) {
    this.active = true;
    this.revealed = false;
    this.requiredTargets = [...requiredTargets];
    this.conditionalTargets = [...conditionalTargets];
    this.selectedIds.clear();
    this.lastReport = null;
  }

  stopExam() {
    this.active = false;
    this.revealed = false;
    this.selectedIds.clear();
    this.lastReport = null;
  }

  isActive(): boolean {
    return this.active;
  }

  isRevealed(): boolean {
    return !this.active || this.revealed;
  }

  areLabelsAndCaptionsHidden(): boolean {
    return this.active && !this.revealed;
  }

  toggleSelection(structureId: string): boolean {
    if (!this.active || this.revealed) return false;
    if (this.selectedIds.has(structureId)) {
      this.selectedIds.delete(structureId);
      return false;
    }
    this.selectedIds.add(structureId);
    return true;
  }

  selectStructure(structureId: string) {
    if (!this.active || this.revealed) return;
    this.selectedIds.add(structureId);
  }

  getSelectedIds(): string[] {
    return [...this.selectedIds];
  }

  submitAndReveal(classified?: ReadonlyArray<ClassifiedSliceStructure>): ExamEvaluationReport {
    this.revealed = true;
    this.lastReport = scoreExamAttempt({
      requiredTargets: this.requiredTargets,
      conditionalTargets: this.conditionalTargets,
      selectedIds: this.selectedIds,
      classified,
    });
    return this.lastReport;
  }

  getLastReport(): ExamEvaluationReport | null {
    return this.lastReport;
  }
}
