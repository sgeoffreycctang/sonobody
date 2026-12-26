import * as THREE from 'three';
import type { StructureMeta } from '../tissues';
import type { Structure } from '../anatomy';

export interface RenderedLabelBox {
  id: string;
  text: string;
  name: string;
  category: string;
  color: string;
  x: number;
  y: number;
  w: number;
  h: number;
  ax: number;
  ay: number;
  anchorCssX: number;
  anchorCssY: number;
  landmarkWorld?: [number, number, number];
}

export interface HighlightPodInput {
  structures: Structure[];
  mirroredX?: boolean;
}

export interface HighlightApplyResult {
  matchedCount: number;
  temporarilyRevealed: boolean;
  matchedMeshes: THREE.Mesh[];
}

interface SavedMeshHighlight {
  mesh: THREE.Mesh;
  baseMaterial: THREE.Material | THREE.Material[];
  wasVisible: boolean;
  baseRenderOrder: number;
  highlightMaterial: THREE.MeshPhysicalMaterial;
  xrayMesh: THREE.Mesh | null;
  xrayMaterial: THREE.MeshPhysicalMaterial | null;
}

const WARM_ACCENT_CATEGORIES = new Set([
  'fascia',
  'pleura',
  'lung',
  'airway',
  'vein',
  'fluid_viscus',
  'bursa',
  'cartilage',
  'eye',
  'meninges',
]);

/**
 * Hit-test CSS pointer coordinates against rendered #hud label pills.
 * Prefers exact hits in reverse draw order (topmost wins), then padded touch hits by nearest center.
 */
export function hitTestRenderedLabelBox(
  boxes: readonly RenderedLabelBox[],
  px: number,
  py: number,
  padPx = 4,
): RenderedLabelBox | null {
  for (let i = boxes.length - 1; i >= 0; i--) {
    const b = boxes[i];
    if (px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h) {
      return b;
    }
  }
  if (padPx <= 0) return null;
  let best: RenderedLabelBox | null = null;
  let bestDistSq = Infinity;
  for (let i = boxes.length - 1; i >= 0; i--) {
    const b = boxes[i];
    if (
      px >= b.x - padPx &&
      px <= b.x + b.w + padPx &&
      py >= b.y - padPx &&
      py <= b.y + b.h + padPx
    ) {
      const cx = b.x + b.w * 0.5;
      const cy = b.y + b.h * 0.5;
      const dSq = (px - cx) * (px - cx) + (py - cy) * (py - cy);
      if (dSq < bestDistSq) {
        bestDistSq = dSq;
        best = b;
      }
    }
  }
  return best;
}

/**
 * Resolve all structure IDs belonging to the selected anatomical target, including
 * nested lumen ↔ parentOrganId pairs, virtual psoas_tendon fallback, and mirrored-pod
 * lateral fallback without cross-contaminating asymmetric _l / _r structures.
 */
export function resolveHighlightedStructureIds(
  selectedId: string,
  structures: ReadonlyArray<Pick<StructureMeta, 'id' | 'parentOrganId'>>,
  mirroredX = false,
): Set<string> {
  const matched = new Set<string>();
  if (!selectedId) return matched;
  matched.add(selectedId);

  const byId = new Map<string, Pick<StructureMeta, 'id' | 'parentOrganId'>>();
  for (const s of structures) {
    byId.set(s.id, s);
  }

  // Only fold _l / _r to unsuffixed base ID when the selected ID is absent from a mirrored pod.
  if (mirroredX && !byId.has(selectedId)) {
    const baseMatch = selectedId.match(/^(.+)_(l|r)$/);
    if (baseMatch && byId.has(baseMatch[1])) {
      matched.add(baseMatch[1]);
    }
  }

  // Virtual psoas_tendon sub-region fallback when no dedicated mesh exists.
  if (selectedId === 'psoas_tendon' && !byId.has('psoas_tendon') && byId.has('psoas')) {
    matched.add('psoas');
  } else if (selectedId === 'psoas_tendon_l' && !byId.has('psoas_tendon_l')) {
    if (byId.has('psoas_l')) matched.add('psoas_l');
    else if (mirroredX && byId.has('psoas')) matched.add('psoas');
  }

  // Gather parent organs for any matched lumen/child structure.
  const parentIds = new Set<string>();
  for (const id of Array.from(matched)) {
    const meta = byId.get(id);
    if (meta?.parentOrganId) {
      parentIds.add(meta.parentOrganId);
      matched.add(meta.parentOrganId);
    }
    if (id.endsWith('_lumen')) {
      const bare = id.slice(0, -6);
      if (byId.has(bare)) {
        parentIds.add(bare);
        matched.add(bare);
      }
    } else {
      parentIds.add(id);
    }
  }

  // Attach any child lumens whose parentOrganId matches or whose ID is `<parent>_lumen`.
  for (const s of structures) {
    if (s.parentOrganId && parentIds.has(s.parentOrganId)) {
      matched.add(s.id);
    } else if (s.id.endsWith('_lumen')) {
      const bare = s.id.slice(0, -6);
      if (parentIds.has(bare)) matched.add(s.id);
    }
  }

  return matched;
}

export function getHighlightAccentColors(category: string): { emissive: string; tint: string } {
  if (WARM_ACCENT_CATEGORIES.has(category)) {
    return { emissive: '#ff9f24', tint: '#ffd27a' };
  }
  if (category === 'nerve' || category === 'articular_nerve') {
    return { emissive: '#ffb82e', tint: '#ffe38a' };
  }
  return { emissive: '#2ee6ff', tint: '#8cf4ff' };
}

function createHighlightMaterialClone(
  baseMat: THREE.MeshPhysicalMaterial,
  category: string,
  cutOn: boolean,
): THREE.MeshPhysicalMaterial {
  const clone = baseMat.clone();
  // MeshPhysicalMaterial.clone() does not copy onBeforeCompile, customProgramCacheKey, or userData refs.
  clone.onBeforeCompile = baseMat.onBeforeCompile;
  clone.customProgramCacheKey = baseMat.customProgramCacheKey;
  clone.clippingPlanes = baseMat.clippingPlanes;
  const baseUserData = (baseMat as unknown as { userData?: Record<string, unknown> }).userData;
  (clone as unknown as { userData: Record<string, unknown> }).userData = {
    ...(baseUserData ?? {}),
    isHighlightClone: true,
  };

  const { emissive, tint } = getHighlightAccentColors(category);
  if (clone.color) {
    clone.color.lerp(new THREE.Color(tint), 0.38);
  }
  if (clone.emissive) {
    clone.emissive.set(emissive);
  }
  clone.emissiveIntensity = WARM_ACCENT_CATEGORIES.has(category) ? 0.72 : 0.74;

  const baseOpacity = typeof baseMat.opacity === 'number' ? baseMat.opacity : 1;
  if (baseOpacity < 0.9) {
    clone.opacity = Math.max(baseOpacity, 0.88);
    clone.transparent = clone.opacity < 1;
  } else {
    clone.opacity = baseOpacity;
    clone.transparent = baseMat.transparent;
  }

  const isOpaque = Boolean(baseUserData?.isOpaque ?? baseOpacity >= 1);
  clone.side = (cutOn || !isOpaque) ? THREE.DoubleSide : THREE.FrontSide;
  clone.needsUpdate = true;
  return clone;
}

/**
 * Manages temporary per-mesh cloned highlight materials in the 3D scene so shared
 * pod materials (anatomy.ts:mats) and the WebGL2 B-mode LabelMap are never mutated.
 */
export class StructureHighlightController {
  private readonly saved = new Map<THREE.Mesh, SavedMeshHighlight>();

  applyToPods(
    selectedId: string | null,
    podsToScan: Iterable<HighlightPodInput>,
    cutOn: boolean,
  ): HighlightApplyResult {
    this.clearAll();
    if (!selectedId) {
      return { matchedCount: 0, temporarilyRevealed: false, matchedMeshes: [] };
    }

    const matchedMeshes: THREE.Mesh[] = [];
    let temporarilyRevealed = false;

    for (const pod of podsToScan) {
      const metas = pod.structures.map((s) => s.meta);
      const ids = resolveHighlightedStructureIds(selectedId, metas, Boolean(pod.mirroredX));
      for (const s of pod.structures) {
        if (!ids.has(s.meta.id)) continue;
        const mesh = s.mesh;
        if (!mesh || this.saved.has(mesh)) continue;
        const rawMat = mesh.material;
        const baseMat = (Array.isArray(rawMat) ? rawMat[0] : rawMat) as THREE.MeshPhysicalMaterial | undefined;
        if (!baseMat || typeof baseMat.clone !== 'function') continue;

        const highlightMaterial = createHighlightMaterialClone(baseMat, s.meta.category, cutOn);
        let xrayMesh: THREE.Mesh | null = null;
        let xrayMaterial: THREE.MeshPhysicalMaterial | null = null;
        if (mesh.parent) {
          xrayMaterial = createHighlightMaterialClone(baseMat, s.meta.category, cutOn);
          xrayMaterial.depthTest = false;
          xrayMaterial.depthWrite = false;
          xrayMaterial.transparent = true;
          xrayMaterial.opacity = 0.34;
          xrayMaterial.side = THREE.FrontSide;
          xrayMaterial.emissiveIntensity = 0.9;
          xrayMaterial.needsUpdate = true;
          xrayMesh = new THREE.Mesh(mesh.geometry, xrayMaterial);
          xrayMesh.position.copy(mesh.position);
          xrayMesh.quaternion.copy(mesh.quaternion);
          xrayMesh.scale.copy(mesh.scale);
          xrayMesh.matrix.copy(mesh.matrix);
          xrayMesh.matrixAutoUpdate = mesh.matrixAutoUpdate;
          xrayMesh.matrixWorldNeedsUpdate = true;
          xrayMesh.castShadow = false;
          xrayMesh.receiveShadow = false;
          xrayMesh.renderOrder = 9;
          xrayMesh.raycast = () => {};
          xrayMesh.userData = { isHighlightXray: true };
          mesh.parent.add(xrayMesh);
        }

        const wasVisible = mesh.visible;
        const baseRenderOrder = mesh.renderOrder;
        this.saved.set(mesh, {
          mesh,
          baseMaterial: rawMat,
          wasVisible,
          baseRenderOrder,
          highlightMaterial,
          xrayMesh,
          xrayMaterial,
        });

        mesh.material = highlightMaterial;
        mesh.renderOrder = Math.max(baseRenderOrder, 7);
        if (!wasVisible) {
          mesh.visible = true;
          temporarilyRevealed = true;
        }
        matchedMeshes.push(mesh);
      }
    }

    return {
      matchedCount: matchedMeshes.length,
      temporarilyRevealed,
      matchedMeshes,
    };
  }

  private disposeEntry(entry: SavedMeshHighlight): void {
    entry.mesh.material = entry.baseMaterial;
    entry.mesh.visible = entry.wasVisible;
    entry.mesh.renderOrder = entry.baseRenderOrder;
    entry.highlightMaterial.dispose();
    if (entry.xrayMesh) {
      entry.xrayMesh.parent?.remove(entry.xrayMesh);
    }
    if (entry.xrayMaterial) {
      entry.xrayMaterial.dispose();
    }
  }

  clearAll(): void {
    for (const entry of this.saved.values()) {
      this.disposeEntry(entry);
    }
    this.saved.clear();
  }

  clearForMeshes(meshes: Iterable<THREE.Mesh>): void {
    for (const mesh of meshes) {
      const entry = this.saved.get(mesh);
      if (!entry) continue;
      this.disposeEntry(entry);
      this.saved.delete(mesh);
    }
  }

  syncCutSide(cutOn: boolean): void {
    for (const entry of this.saved.values()) {
      const ud = (entry.highlightMaterial as unknown as { userData?: Record<string, unknown> }).userData;
      const isOpaque = Boolean(ud?.isOpaque ?? entry.highlightMaterial.opacity >= 1);
      const nextSide = (cutOn || !isOpaque) ? THREE.DoubleSide : THREE.FrontSide;
      if (entry.highlightMaterial.side !== nextSide) {
        entry.highlightMaterial.side = nextSide;
        entry.highlightMaterial.needsUpdate = true;
      }
    }
  }

  getActiveCount(): number {
    return this.saved.size;
  }
}
