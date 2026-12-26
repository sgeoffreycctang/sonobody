import {
  SCHEMA_VERSION,
  type BodyLaterality,
  type BodyRegionId,
  type ContactMetrics,
  type ProbePoseSnapshot,
  type QualityTier,
  type SimulationFrame,
  type TrackingState,
  type TransducerProfile,
  type VisualStyle,
} from './contracts';
import type { PhysiologicalPhase } from './simulationClock';

export interface StateCommitInput {
  timestampMs: number;
  regionId: BodyRegionId;
  side: BodyLaterality;
  presetId: string;
  anatomyRevision: number;
  tissueTableRevision: number;
  tissueTableHash: string;
  calibrationRevision: number;
  deformationRevision: number;
  pose: ProbePoseSnapshot;
  contact: ContactMetrics;
  trackingState: TrackingState;
  transducerProfile: TransducerProfile;
  physiologicalPhase: PhysiologicalPhase;
  visualStyle: VisualStyle;
  qualityTier: QualityTier;
  randomSeed: number;
}

function deepFreezeTuple<T extends readonly unknown[]>(arr: T): T {
  return Object.freeze([...arr]) as unknown as T;
}

/**
 * Single authoritative SimulationFrame publisher.
 * Produces deeply frozen immutable snapshots so 3D view, B-mode RF pipeline,
 * anatomical overlay/contour renderer, labels, contact widget, and session
 * recorder consume one consistent revision and stale async results can be dropped.
 */
export class SimulationStateStore {
  private nextFrameId = 1;
  private activeLoadGen = 0;
  private anatomyRev = 1;
  private tissueRev = 1;
  private calRev = 1;
  private deformRev = 1;
  private currentSnapshot: SimulationFrame | null = null;
  private listeners = new Set<(snap: SimulationFrame) => void>();

  beginAsyncLoad(): number {
    this.activeLoadGen += 1;
    return this.activeLoadGen;
  }

  isLoadCurrent(genId: number): boolean {
    return genId === this.activeLoadGen;
  }

  getActiveLoadGeneration(): number {
    return this.activeLoadGen;
  }

  bumpAnatomyRevision(): number {
    this.anatomyRev += 1;
    this.tissueRev += 1;
    return this.anatomyRev;
  }

  bumpCalibrationRevision(): number {
    this.calRev += 1;
    return this.calRev;
  }

  bumpDeformationRevision(): number {
    this.deformRev += 1;
    return this.deformRev;
  }

  getRevisions() {
    return {
      anatomyRevision: this.anatomyRev,
      tissueTableRevision: this.tissueRev,
      calibrationRevision: this.calRev,
      deformationRevision: this.deformRev,
    };
  }

  publish(input: StateCommitInput): SimulationFrame {
    let snap: SimulationFrame;
    if (this.listeners.size === 0) {
      snap = {
        schemaVersion: SCHEMA_VERSION,
        frameId: this.nextFrameId++,
        timestampMs: input.timestampMs,
        anatomyRevision: input.anatomyRevision,
        regionId: input.regionId,
        side: input.side,
        presetId: input.presetId,
        tissueTableRevision: input.tissueTableRevision,
        tissueTableHash: input.tissueTableHash,
        calibrationRevision: input.calibrationRevision,
        pose: {
          ...input.pose,
          positionM: [...input.pose.positionM] as [number, number, number],
          orientation: [...input.pose.orientation] as [number, number, number, number],
          contactPointM: [...input.pose.contactPointM] as [number, number, number],
          beamDirection: [...input.pose.beamDirection] as [number, number, number],
          lateralDirection: [...input.pose.lateralDirection] as [number, number, number],
          elevationDirection: [...input.pose.elevationDirection] as [number, number, number],
        },
        contact: { ...input.contact },
        trackingState: input.trackingState,
        deformationRevision: input.deformationRevision,
        transducerProfile: {
          ...input.transducerProfile,
          steeringAnglesDeg: [...input.transducerProfile.steeringAnglesDeg],
        },
        physiologicalPhase: { ...input.physiologicalPhase },
        visualStyle: input.visualStyle,
        qualityTier: input.qualityTier,
        randomSeed: input.randomSeed,
      };
      this.currentSnapshot = snap;
      return snap;
    }
    snap = Object.freeze({
      schemaVersion: SCHEMA_VERSION,
      frameId: this.nextFrameId++,
      timestampMs: input.timestampMs,
      anatomyRevision: input.anatomyRevision,
      regionId: input.regionId,
      side: input.side,
      presetId: input.presetId,
      tissueTableRevision: input.tissueTableRevision,
      tissueTableHash: input.tissueTableHash,
      calibrationRevision: input.calibrationRevision,
      pose: Object.freeze({
        ...input.pose,
        positionM: deepFreezeTuple(input.pose.positionM),
        orientation: deepFreezeTuple(input.pose.orientation),
        contactPointM: deepFreezeTuple(input.pose.contactPointM),
        beamDirection: deepFreezeTuple(input.pose.beamDirection),
        lateralDirection: deepFreezeTuple(input.pose.lateralDirection),
        elevationDirection: deepFreezeTuple(input.pose.elevationDirection),
      }),
      contact: Object.freeze({ ...input.contact }),
      trackingState: input.trackingState,
      deformationRevision: input.deformationRevision,
      transducerProfile: Object.freeze({
        ...input.transducerProfile,
        steeringAnglesDeg: deepFreezeTuple(input.transducerProfile.steeringAnglesDeg),
      }),
      physiologicalPhase: Object.freeze({ ...input.physiologicalPhase }),
      visualStyle: input.visualStyle,
      qualityTier: input.qualityTier,
      randomSeed: input.randomSeed,
    });
    this.currentSnapshot = snap;
    for (const fn of this.listeners) fn(snap);
    return snap;
  }

  latest(): SimulationFrame | null {
    return this.currentSnapshot;
  }

  subscribe(fn: (snap: SimulationFrame) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }
}
