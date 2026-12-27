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

interface PooledHighlightMaterials {
  highlight: THREE.MeshPhysicalMaterial;
  xray: THREE.MeshPhysicalMaterial;
  onDispose: () => void;
}

const _tintColorScratch = new THREE.Color();

function syncHighlightMaterialClone(
  clone: THREE.MeshPhysicalMaterial,
  baseMat: THREE.MeshPhysicalMaterial,
  category: string,
  cutOn: boolean,
  isXray: boolean,
  isInitial: boolean,
): void {
  // MeshPhysicalMaterial.clone() does not copy onBeforeCompile, customProgramCacheKey, or userData refs.
  clone.onBeforeCompile = baseMat.onBeforeCompile;
  clone.customProgramCacheKey = baseMat.customProgramCacheKey;
  clone.clippingPlanes = baseMat.clippingPlanes;
  const baseUserData = (baseMat as unknown as { userData?: Record<string, unknown> }).userData;
  const { emissive, tint } = getHighlightAccentColors(category);
  (clone as unknown as { userData: Record<string, unknown> }).userData = {
    ...(baseUserData ?? {}),
    isHighlightClone: true,
    baseMaterial: baseMat,
    highlightTintHex: tint,
    highlightCategory: category,
  };

  if (clone.color && baseMat.color) {
    clone.color.copy(baseMat.color).lerp(_tintColorScratch.set(tint), 0.38);
  }
  if (clone.emissive) {
    clone.emissive.set(emissive);
  }
  if ('roughness' in clone && 'roughness' in baseMat) {
    clone.roughness = baseMat.roughness;
  }
  if ('clearcoat' in clone && 'clearcoat' in baseMat) {
    clone.clearcoat = baseMat.clearcoat;
  }
  if ('sheen' in clone && 'sheen' in baseMat) {
    clone.sheen = baseMat.sheen;
    if (clone.sheenColor && baseMat.sheenColor) {
      clone.sheenColor.copy(baseMat.sheenColor);
    }
  }

  let nextSide: THREE.Side;
  let nextTransparent: boolean;
  let nextDepthTest: boolean;
  let nextDepthWrite: boolean;
  if (isXray) {
    clone.emissiveIntensity = 0.9;
    clone.opacity = 0.34;
    nextTransparent = true;
    nextDepthTest = false;
    nextDepthWrite = false;
    nextSide = THREE.FrontSide;
  } else {
    clone.emissiveIntensity = WARM_ACCENT_CATEGORIES.has(category) ? 0.72 : 0.74;
    const baseOpacity = typeof baseMat.opacity === 'number' ? baseMat.opacity : 1;
    if (baseOpacity < 0.9) {
      clone.opacity = Math.max(baseOpacity, 0.88);
      nextTransparent = clone.opacity < 1;
    } else {
      clone.opacity = baseOpacity;
      nextTransparent = baseMat.transparent;
    }
    nextDepthTest = baseMat.depthTest;
    nextDepthWrite = baseMat.depthWrite;
    const isOpaque = Boolean(baseUserData?.isOpaque ?? baseOpacity >= 1);
    nextSide = (cutOn || !isOpaque) ? THREE.DoubleSide : THREE.FrontSide;
  }

  const changedProgramState =
    isInitial ||
    clone.side !== nextSide ||
    clone.transparent !== nextTransparent ||
    clone.depthTest !== nextDepthTest ||
    clone.depthWrite !== nextDepthWrite;
  clone.side = nextSide;
  clone.transparent = nextTransparent;
  clone.depthTest = nextDepthTest;
  clone.depthWrite = nextDepthWrite;
  if (changedProgramState) {
    clone.needsUpdate = true;
  }
}

/**
 * Manages pooled per-base-material highlight/xray clones in the 3D scene so shared
 * pod materials (anatomy.ts:mats) and the WebGL2 B-mode LabelMap are never mutated,
 * and shader programs are reused across selection switches without churn.
 */
export class StructureHighlightController {
  private readonly saved = new Map<THREE.Mesh, SavedMeshHighlight>();
  private readonly materialPool = new Map<THREE.MeshPhysicalMaterial, PooledHighlightMaterials>();

  private acquirePooledMaterials(
    baseMat: THREE.MeshPhysicalMaterial,
    category: string,
    cutOn: boolean,
  ): PooledHighlightMaterials {
    let pooled = this.materialPool.get(baseMat);
    if (!pooled) {
      const highlight = baseMat.clone();
      const xray = baseMat.clone();
      syncHighlightMaterialClone(highlight, baseMat, category, cutOn, false, true);
      syncHighlightMaterialClone(xray, baseMat, category, cutOn, true, true);
      const onDispose = () => {
        const entry = this.materialPool.get(baseMat);
        if (!entry) return;
        this.materialPool.delete(baseMat);
        baseMat.removeEventListener('dispose', entry.onDispose);
        entry.highlight.dispose();
        entry.xray.dispose();
      };
      baseMat.addEventListener('dispose', onDispose);
      pooled = { highlight, xray, onDispose };
      this.materialPool.set(baseMat, pooled);
      return pooled;
    }
    syncHighlightMaterialClone(pooled.highlight, baseMat, category, cutOn, false, false);
    syncHighlightMaterialClone(pooled.xray, baseMat, category, cutOn, true, false);
    return pooled;
  }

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

        const pooled = this.acquirePooledMaterials(baseMat, s.meta.category, cutOn);
        const highlightMaterial = pooled.highlight;
        let xrayMesh: THREE.Mesh | null = null;
        let xrayMaterial: THREE.MeshPhysicalMaterial | null = null;
        if (mesh.parent) {
          xrayMaterial = pooled.xray;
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

  private restoreEntry(entry: SavedMeshHighlight): void {
    entry.mesh.material = entry.baseMaterial;
    entry.mesh.visible = entry.wasVisible;
    entry.mesh.renderOrder = entry.baseRenderOrder;
    if (entry.xrayMesh) {
      entry.xrayMesh.parent?.remove(entry.xrayMesh);
    }
  }

  clearAll(): void {
    for (const entry of this.saved.values()) {
      this.restoreEntry(entry);
    }
    this.saved.clear();
  }

  clearForMeshes(meshes: Iterable<THREE.Mesh>): void {
    for (const mesh of meshes) {
      const entry = this.saved.get(mesh);
      if (!entry) continue;
      this.restoreEntry(entry);
      this.saved.delete(mesh);
    }
  }

  syncCutSide(cutOn: boolean): void {
    const syncedBase = new Set<THREE.Material>();
    for (const entry of this.saved.values()) {
      const baseList = Array.isArray(entry.baseMaterial) ? entry.baseMaterial : [entry.baseMaterial];
      for (const bm of baseList) {
        if (!bm || syncedBase.has(bm)) continue;
        syncedBase.add(bm);
        const bmUd = (bm as unknown as { userData?: Record<string, unknown> }).userData;
        const bmOpacity = typeof (bm as THREE.MeshPhysicalMaterial).opacity === 'number'
          ? (bm as THREE.MeshPhysicalMaterial).opacity
          : 1;
        const bmOpaque = Boolean(bmUd?.isOpaque ?? bmOpacity >= 1);
        const bmSide = (cutOn || !bmOpaque) ? THREE.DoubleSide : THREE.FrontSide;
        if (bm.side !== bmSide) {
          bm.side = bmSide;
          bm.needsUpdate = true;
        }
      }
      const ud = (entry.highlightMaterial as unknown as { userData?: Record<string, unknown> }).userData;
      const isOpaque = Boolean(ud?.isOpaque ?? entry.highlightMaterial.opacity >= 1);
      const nextSide = (cutOn || !isOpaque) ? THREE.DoubleSide : THREE.FrontSide;
      if (entry.highlightMaterial.side !== nextSide) {
        entry.highlightMaterial.side = nextSide;
        entry.highlightMaterial.needsUpdate = true;
      }
    }
  }

  dispose(): void {
    this.clearAll();
    for (const [baseMat, pooled] of this.materialPool) {
      baseMat.removeEventListener('dispose', pooled.onDispose);
      pooled.highlight.dispose();
      pooled.xray.dispose();
    }
    this.materialPool.clear();
  }

  getActiveCount(): number {
    return this.saved.size;
  }
}
