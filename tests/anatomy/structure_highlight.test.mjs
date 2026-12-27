import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';

import {
  StructureHighlightController,
  getHighlightAccentColors,
  hitTestRenderedLabelBox,
  resolveHighlightedStructureIds,
} from '../../src/rendering/structureHighlight.ts';

function makeBox(overrides = {}) {
  return {
    id: 'bp_c5',
    text: 'C5',
    name: 'C5 root (R)',
    category: 'nerve',
    color: '#ffd84a',
    x: 100,
    y: 120,
    w: 36,
    h: 18,
    ax: 0,
    ay: 0.02,
    anchorCssX: 118,
    anchorCssY: 129,
    ...overrides,
  };
}

test('hitTestRenderedLabelBox: exact hit, topmost overlap, touch padding, and miss', () => {
  const bottom = makeBox({ id: 'middle_scalene', text: 'MS', x: 100, y: 120, w: 40, h: 18 });
  const top = makeBox({ id: 'bp_c5', text: 'C5', x: 120, y: 120, w: 36, h: 18 });
  const far = makeBox({ id: 'ijv', text: 'IJV', x: 200, y: 120, w: 30, h: 18 });
  const boxes = [bottom, top, far];

  // Exact hit in overlap region picks topmost (last drawn) box
  assert.equal(hitTestRenderedLabelBox(boxes, 130, 129, 0)?.id, 'bp_c5');
  // Exact hit on non-overlapping portion picks bottom box
  assert.equal(hitTestRenderedLabelBox(boxes, 105, 129, 0)?.id, 'middle_scalene');
  // Padded touch hit picks nearest center
  assert.equal(hitTestRenderedLabelBox(boxes, 160, 129, 6)?.id, 'bp_c5');
  assert.equal(hitTestRenderedLabelBox(boxes, 196, 129, 6)?.id, 'ijv');
  // Miss outside padding
  assert.equal(hitTestRenderedLabelBox(boxes, 180, 129, 4), null);
  assert.equal(hitTestRenderedLabelBox(boxes, 160, 129, 0), null);
});

test('resolveHighlightedStructureIds: nested lumen, psoas_tendon fallback, and asymmetric isolation', () => {
  const asymStructs = [
    { id: 'urinary_bladder', parentOrganId: undefined },
    { id: 'urinary_bladder_lumen', parentOrganId: 'urinary_bladder' },
    { id: 'ijv', parentOrganId: undefined },
    { id: 'ijv_l', parentOrganId: undefined },
    { id: 'psoas', parentOrganId: undefined },
  ];

  const bladderSet = resolveHighlightedStructureIds('urinary_bladder', asymStructs, false);
  assert.ok(bladderSet.has('urinary_bladder'));
  assert.ok(bladderSet.has('urinary_bladder_lumen'));
  assert.equal(bladderSet.size, 2);

  const lumenSet = resolveHighlightedStructureIds('urinary_bladder_lumen', asymStructs, false);
  assert.ok(lumenSet.has('urinary_bladder'));
  assert.ok(lumenSet.has('urinary_bladder_lumen'));

  // Asymmetric pod: selecting right ijv must NEVER leak onto ijv_l
  const ijvSet = resolveHighlightedStructureIds('ijv', asymStructs, false);
  assert.deepEqual(Array.from(ijvSet), ['ijv']);

  // Virtual psoas_tendon falls back to psoas when no dedicated mesh exists
  const tendonSet = resolveHighlightedStructureIds('psoas_tendon', asymStructs, false);
  assert.ok(tendonSet.has('psoas_tendon'));
  assert.ok(tendonSet.has('psoas'));

  // Mirrored pod: selecting missing _l ID falls back to unsuffixed mesh
  const mirroredStructs = [
    { id: 'bp_c5', parentOrganId: undefined },
    { id: 'middle_scalene', parentOrganId: undefined },
  ];
  const mirrorSet = resolveHighlightedStructureIds('bp_c5_l', mirroredStructs, true);
  assert.ok(mirrorSet.has('bp_c5'));
  // Non-mirrored pod does NOT fold missing _l ID to unsuffixed
  const nonMirrorSet = resolveHighlightedStructureIds('bp_c5_l', mirroredStructs, false);
  assert.equal(nonMirrorSet.has('bp_c5'), false);
});

test('StructureHighlightController: isolates shared material, preserves shader hooks/uniforms, reveals hidden mesh, restores & disposes', () => {
  const sharedUniforms = { uDeformIndent: { value: 0.002 } };
  const onBeforeCompile = () => {};
  const customProgramCacheKey = () => 'sp5-muscle-1-0';
  const clipPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);

  const sharedMat = new THREE.MeshPhysicalMaterial({
    color: '#c85a53',
    roughness: 0.7,
    opacity: 1,
    transparent: false,
  });
  const baseColorHex = sharedMat.color.getHexString();
  sharedMat.onBeforeCompile = onBeforeCompile;
  sharedMat.customProgramCacheKey = customProgramCacheKey;
  sharedMat.clippingPlanes = [clipPlane];
  sharedMat.userData = { isOpaque: true, uniforms: sharedUniforms, category: 'muscle' };

  const fasciaMat = new THREE.MeshPhysicalMaterial({
    color: '#9fd7ee',
    opacity: 0.35,
    transparent: true,
  });
  fasciaMat.userData = { isOpaque: false, category: 'fascia' };

  const parentGroup = new THREE.Group();
  const mSelected = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01), sharedMat);
  mSelected.position.set(0.01, 0.02, 0.03);
  mSelected.scale.set(0.0001, 0.0002, 0.0003);
  const mSibling = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01), sharedMat);
  const mHiddenFascia = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01), fasciaMat);
  mHiddenFascia.visible = false;
  mHiddenFascia.renderOrder = 4;
  parentGroup.add(mSelected, mSibling, mHiddenFascia);

  const structures = [
    { meta: { id: 'anterior_scalene', category: 'muscle', name: 'Anterior scalene' }, mesh: mSelected, index: 1 },
    { meta: { id: 'middle_scalene', category: 'muscle', name: 'Middle scalene' }, mesh: mSibling, index: 2 },
    { meta: { id: 'prevertebral_fascia', category: 'fascia', name: 'Prevertebral fascia' }, mesh: mHiddenFascia, index: 3 },
  ];

  const ctrl = new StructureHighlightController();
  const res1 = ctrl.applyToPods('anterior_scalene', [{ structures, mirroredX: false }], false);

  assert.equal(res1.matchedCount, 1);
  assert.equal(res1.temporarilyRevealed, false);
  assert.equal(mSibling.material, sharedMat, 'sibling mesh must keep original shared material');
  assert.equal(sharedMat.color.getHexString(), baseColorHex, 'shared base material color must not be mutated');
  assert.equal(sharedMat.emissiveIntensity, 1, 'shared base material emissiveIntensity must not be mutated');
  assert.notEqual(mSelected.material, sharedMat, 'selected mesh must use cloned highlight material');

  const xray1 = parentGroup.children.find((c) => c.userData?.isHighlightXray);
  assert.ok(xray1, 'X-ray overlay mesh must attach to mesh.parent (never as child of quantized mesh)');
  assert.equal(mSelected.children.length, 0);
  assert.equal(xray1.geometry, mSelected.geometry);
  assert.deepEqual(xray1.position.toArray(), mSelected.position.toArray());
  assert.deepEqual(xray1.scale.toArray(), mSelected.scale.toArray());
  assert.equal(xray1.material.depthTest, false);
  assert.equal(xray1.material.depthWrite, false);
  assert.equal(xray1.material.transparent, true);
  assert.equal(xray1.material.opacity, 0.34);
  assert.equal(xray1.material.emissiveIntensity, 0.9);
  assert.equal(xray1.renderOrder, 9);
  // No-op raycast must never add intersections
  const fakeHits = [];
  xray1.raycast(new THREE.Raycaster(), fakeHits);
  assert.equal(fakeHits.length, 0);

  const hiMat = mSelected.material;
  assert.equal(hiMat.onBeforeCompile, onBeforeCompile);
  assert.equal(hiMat.customProgramCacheKey, customProgramCacheKey);
  assert.equal(hiMat.clippingPlanes?.[0], clipPlane);
  assert.equal(hiMat.userData.uniforms, sharedUniforms);
  assert.equal(hiMat.userData.isHighlightClone, true);
  assert.equal(hiMat.emissive.getHexString(), new THREE.Color(getHighlightAccentColors('muscle').emissive).getHexString());
  assert.equal(mSelected.renderOrder, 7);

  let disposedCount = 0;
  let xrayDisposedCount = 0;
  hiMat.addEventListener('dispose', () => { disposedCount++; });
  xray1.material.addEventListener('dispose', () => { xrayDisposedCount++; });

  // Cut-plane sync toggles side on BOTH active opaque highlight clone and baseMaterial
  ctrl.syncCutSide(true);
  assert.equal(hiMat.side, THREE.DoubleSide);
  assert.equal(sharedMat.side, THREE.DoubleSide);
  ctrl.syncCutSide(false);
  assert.equal(hiMat.side, THREE.FrontSide);
  assert.equal(sharedMat.side, THREE.FrontSide);

  // Switching selection restores mesh/material/visibility and removes xray overlay while keeping clones pooled
  const res2 = ctrl.applyToPods('prevertebral_fascia', [{ structures, mirroredX: false }], false);
  assert.equal(disposedCount, 0, 'pooled highlight clone must stay alive across switches');
  assert.equal(xrayDisposedCount, 0, 'pooled xray clone must stay alive across switches');
  assert.equal(parentGroup.children.includes(xray1), false, 'previous xray mesh must be removed from parent');
  assert.equal(mSelected.material, sharedMat);
  assert.equal(mSelected.renderOrder, 0);
  assert.equal(res2.matchedCount, 1);
  assert.equal(res2.temporarilyRevealed, true);
  assert.equal(mHiddenFascia.visible, true);
  assert.ok(mHiddenFascia.material.opacity >= 0.88);
  assert.equal(mHiddenFascia.material.side, THREE.DoubleSide);

  const xray2 = parentGroup.children.find((c) => c.userData?.isHighlightXray);
  assert.ok(xray2, 'hidden fascia must also receive X-ray overlay');

  let fasciaDisposed = 0;
  let fasciaXrayDisposed = 0;
  mHiddenFascia.material.addEventListener('dispose', () => { fasciaDisposed++; });
  xray2.material.addEventListener('dispose', () => { fasciaXrayDisposed++; });
  // clearForMeshes restores visibility/material/renderOrder cleanly prior to pod eviction
  ctrl.clearForMeshes([mHiddenFascia]);
  assert.equal(fasciaDisposed, 0, 'fascia clone remains pooled until baseMat.dispose() or ctrl.dispose()');
  assert.equal(fasciaXrayDisposed, 0);
  assert.equal(parentGroup.children.includes(xray2), false);
  assert.equal(mHiddenFascia.material, fasciaMat);
  assert.equal(mHiddenFascia.visible, false);
  assert.equal(mHiddenFascia.renderOrder, 4);
  assert.equal(ctrl.getActiveCount(), 0);

  // Re-selecting anterior_scalene reuses exact pooled highlight/xray material instances
  ctrl.applyToPods('anterior_scalene', [{ structures, mirroredX: false }], false);
  assert.equal(mSelected.material, hiMat, 'pooled highlightMaterial must be reused');
  const xray1Again = parentGroup.children.find((c) => c.userData?.isHighlightXray);
  assert.equal(xray1Again?.material, xray1.material, 'pooled xrayMaterial must be reused');
  ctrl.clearAll();

  // Disposing baseMat (pod eviction) disposes and evicts its pooled clones immediately
  sharedMat.dispose();
  assert.equal(disposedCount, 1, 'sharedMat.dispose() must dispose pooled highlight clone');
  assert.equal(xrayDisposedCount, 1, 'sharedMat.dispose() must dispose pooled xray clone');

  // ctrl.dispose() disposes any remaining pooled clones
  ctrl.dispose();
  assert.equal(fasciaDisposed, 1, 'ctrl.dispose() must dispose remaining pooled highlight clone');
  assert.equal(fasciaXrayDisposed, 1, 'ctrl.dispose() must dispose remaining pooled xray clone');

  // Clean up test geometries/materials
  mSelected.geometry.dispose();
  mSibling.geometry.dispose();
  mHiddenFascia.geometry.dispose();
  fasciaMat.dispose();
});
