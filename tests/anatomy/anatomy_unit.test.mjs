import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from 'three';

import { AnatomicalGraph, NON_BP_CERVICAL_IDS } from '../../src/anatomy/anatomicalGraph.ts';
import {
  estimateBoundaryThicknessM,
  estimateSlidingAllowanceM,
  getFasciaField,
  getRegionFasciaFields,
  listFasciaFields,
  primaryCollagenDirectionLocal,
} from '../../src/anatomy/anatomicalFields.ts';
import {
  applyVariantToPoint,
  computeVariantDisplacementM,
  describeVariantGraphImpact,
  getAnatomicalVariant,
  listAnatomicalVariants,
} from '../../src/anatomy/anatomicalVariants.ts';
import {
  ALL_REGION_IDS,
  AnatomyRegistry,
  REGION_POD_SPECS,
} from '../../src/anatomy/anatomyRegistry.ts';
import {
  computeDepthSpanMm,
  computeMeshMinSurfaceDistanceM,
  pointToMeshSurfaceDistanceM,
  sampleMeshSliceHit,
} from '../../src/anatomy/spatialQueries.ts';
import { indexMeshesFromScene, loadJsonAsset } from '../../src/anatomy/anatomyLoader.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '../..');
const GRAPH_PATH = path.join(ROOT, 'public', 'models', 'anatomical_graph_v4.json');

test('anatomicalFields covers all 6 regions with realistic thicknesses & sliding envelopes', () => {
  const all = listFasciaFields();
  assert.ok(all.length >= 20);
  for (const r of ALL_REGION_IDS) {
    const fields = getRegionFasciaFields(r);
    assert.ok(fields.length >= 2, `Expected >=2 fascia fields for ${r}`);
    for (const f of fields) {
      assert.ok(f.thicknessMm >= 0.3 && f.thicknessMm <= 4.0);
      assert.ok(f.slidingAllowanceMm >= 0.2 && f.slidingAllowanceMm <= 6.0);
      assert.ok(f.attachmentZones.length >= 2);
      assert.ok(f.collagenAnglesDeg.length >= 1);
    }
  }
  const cp = getFasciaField('neck_bp', 'clavipect_fascia');
  assert.ok(cp);
  assert.equal(estimateBoundaryThicknessM('neck_bp', 'clavipect_fascia'), cp.thicknessMm * 0.001);
  assert.equal(estimateSlidingAllowanceM('neck_bp', 'clavipect_fascia'), cp.slidingAllowanceMm * 0.001);
  const dir = primaryCollagenDirectionLocal('thorax_abd', 'ant_rectus_sheath', [0, 1, 0]);
  assert.ok(Math.abs(Math.hypot(...dir) - 1) < 1e-6);
});

test('anatomicalVariants supports canonical + C5 piercing + high median/ulnar + high sciatic', () => {
  const vars = listAnatomicalVariants();
  assert.equal(vars.length, 4);
  assert.deepEqual(computeVariantDisplacementM('canonical', 'neck_bp', 'bp_c5', [0.03, 0.055, 0.01]), [0, 0, 0]);

  const dispC5 = computeVariantDisplacementM('c5_anterior_scalene_piercing', 'neck_bp', 'bp_c5', [0.03, 0.055, 0.01]);
  assert.ok(dispC5[2] > 0.004, 'C5 piercing variant should displace anteriorly (+Z_three)');

  const shifted = applyVariantToPoint('high_sciatic_bifurcation', 'lower_limb', 'common_fibular_n', [0.0, 0.24, 0.0]);
  assert.ok(shifted[0] < -0.003);
  assert.equal(getAnatomicalVariant('c5_anterior_scalene_piercing').region, 'neck_bp');
});

test('anatomyRegistry registers all 7 regional pod specs cleanly', () => {
  assert.equal(ALL_REGION_IDS.length, 7);
  const reg = new AnatomyRegistry();
  for (const r of ALL_REGION_IDS) {
    const spec = reg.getPodSpec(r);
    assert.equal(spec.id, r);
    assert.ok(spec.glbPath.endsWith('.glb'));
    assert.ok(spec.manifestPath.endsWith('_manifest.json'));
    reg.register({
      id: 'skin',
      region: r,
      provenanceClass: 'z_anatomy_direct',
      validationStatus: 'z_anatomy_measured',
    });
  }
  assert.equal(reg.count(), 7);
  assert.equal(REGION_POD_SPECS.hip.stem, 'hip_v2');
  assert.equal(REGION_POD_SPECS.upper_limb.stem, 'upper_limb_v1');
});

test('spatialQueries computes exact surface distances and plane slice hits', () => {
  const boxA = new THREE.BoxGeometry(0.01, 0.01, 0.01);
  const boxB = new THREE.BoxGeometry(0.01, 0.01, 0.01);
  boxB.translate(0.012, 0, 0); // 2 mm gap between [0.005] and [0.007]

  const meshA = {
    id: 'a',
    positions: boxA.attributes.position.array,
    indices: boxA.index.array,
  };
  const meshB = {
    id: 'b',
    positions: boxB.attributes.position.array,
    indices: boxB.index.array,
  };

  assert.ok(Math.abs(pointToMeshSurfaceDistanceM([0.007, 0, 0], meshA) - 0.002) < 1e-6);
  assert.ok(Math.abs(computeMeshMinSurfaceDistanceM(meshA, meshB) - 0.002) < 1e-5);

  const hit = sampleMeshSliceHit(meshB, {
    anchor: [0.012, 0, 0.02],
    lat: [1, 0, 0],
    beam: [0, 0, -1],
    widthM: 0.048,
    depthM: 0.050,
  });
  assert.ok(hit !== null);
  assert.ok(hit.minDepthMm >= 14.5 && hit.maxDepthMm <= 25.5);
  assert.ok(computeDepthSpanMm([hit]) > 8.0);
});

test('anatomyLoader indexes Three.js meshes cleanly with mock fetch', async () => {
  const grp = new THREE.Group();
  const m1 = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01));
  m1.name = 'bp_lat_cord';
  const parent = new THREE.Group();
  parent.name = 'axillary_a';
  const m2 = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01));
  parent.add(m2);
  grp.add(m1, parent);

  const map = indexMeshesFromScene(grp, {
    origin_blender: [0, 0, 0],
    landmarks: {},
    structures: [
      { id: 'bp_lat_cord', name: 'Lateral cord', category: 'nerve', tris: 12, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] },
      { id: 'axillary_a', name: 'Axillary artery', category: 'artery', tris: 12, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] },
    ],
  });
  assert.equal(map.size, 2);
  assert.equal(map.get('bp_lat_cord'), m1);
  assert.equal(map.get('axillary_a'), m2);

  const payload = await loadJsonAsset('/mock.json', async () => ({
    ok: true,
    status: 200,
    json: async () => ({ ok: 1 }),
  }));
  assert.deepEqual(payload, { ok: 1 });
});

test('anatomicalGraph validates real anatomical_graph_v4.json when present', () => {
  if (!fs.existsSync(GRAPH_PATH)) return;
  const raw = JSON.parse(fs.readFileSync(GRAPH_PATH, 'utf8'));
  const g = new AnatomicalGraph(raw);
  const res = g.validateIntegrity(1.0);
  assert.equal(res.ok, true, `Graph integrity errors: ${res.errors.join('; ')}`);
  assert.equal(g.getDisconnectedEdges(1.0).length, 0);

  // BP vs non-BP separation checks
  assert.equal(g.isBrachialPlexus('bp_lat_cord'), true);
  assert.equal(g.isBrachialPlexus('mcn'), true);
  for (const nonBp of NON_BP_CERVICAL_IDS) {
    assert.equal(g.isBrachialPlexus(nonBp), false, `${nonBp} must stay distinct from BP`);
    assert.equal(g.isNonBpCervical(nonBp), true);
  }

  assert.deepEqual(g.tracePath('neck_bp', 'bp_c5', 'mcn'), [
    'bp_c5',
    'bp_sup_trunk',
    'bp_ant_div_sup',
    'bp_lat_cord',
    'mcn',
  ]);
  assert.ok(g.getFovExits('neck_bp').length >= 8);
  const impact = describeVariantGraphImpact(raw, 'c5_anterior_scalene_piercing');
  assert.ok(impact.affectedNodeCount >= 2);
});

test('ARCH-3D Phase 1: resolveActivePodWindow, laterality-preserving masterId dedupe, GLTF metadata & HostPlatformBridge', async () => {
  const { registerHooks } = await import('node:module');
  const { pathToFileURL } = await import('node:url');
  const hook = registerHooks({
    resolve(specifier, context, nextResolve) {
      if ((specifier.startsWith('./') || specifier.startsWith('../')) && !path.extname(specifier)) {
        const parentPath = fileURLToPath(context.parentURL);
        const tsCandidate = path.resolve(path.dirname(parentPath), `${specifier}.ts`);
        if (fs.existsSync(tsCandidate)) {
          return nextResolve(pathToFileURL(tsCandidate).href, context);
        }
      }
      return nextResolve(specifier, context);
    },
  });

  try {
    const {
      POD_SEAM_ADJACENCY,
      canonicalMasterKey,
      clearMergedPodTableCache,
      computeScanPlaneAABBWorldM,
      mergeActivePodTables,
      resolveActivePodWindow,
    } = await import('../../src/anatomy/wholeBodyStream.ts');
    const { buildImmutableTissueTable } = await import('../../src/anatomy/tissueProperties.ts');
    const { createHostPlatformBridge } = await import('../../src/core/hostBridge.ts');

    // 7 seam pairs
    assert.equal(POD_SEAM_ADJACENCY.length, 7);

    // ISB plane -> strictly ['neck_bp']
    const isbAABB = computeScanPlaneAABBWorldM({
      origin: { x: -0.0515, y: 0.4641, z: 0.0178 },
      lat: { x: -0.761663, y: 0.120262, z: -0.636715 },
      depth: { x: 0.620062, y: -0.150015, z: -0.770077 },
      uMin: -0.025, uMax: 0.025, vMin: -0.001, vMax: 0.043,
    });
    assert.deepEqual(resolveActivePodWindow('neck_bp', isbAABB), ['neck_bp']);

    // AXB plane -> ['neck_bp', 'upper_limb']
    const axbAABB = computeScanPlaneAABBWorldM({
      origin: { x: -0.1812, y: 0.2950, z: 0.0170 },
      lat: { x: 0.979796, y: 0, z: 0.199999 },
      depth: { x: 0.199999, y: 0, z: -0.979796 },
      uMin: -0.025, uMax: 0.025, vMin: -0.001, vMax: 0.061,
    });
    assert.deepEqual(resolveActivePodWindow('neck_bp', axbAABB), ['neck_bp', 'upper_limb']);

    // Lower TAP near y = 0.005 -> ['thorax_abd', 'hip']
    const lowerTapAABB = { min: [-0.14, 0.010, 0.010], max: [-0.05, 0.020, 0.080] };
    assert.deepEqual(resolveActivePodWindow('thorax_abd', lowerTapAABB), ['thorax_abd', 'hip']);

    // Laterality-preserving canonicalMasterKey + legacy aliases
    assert.notEqual(canonicalMasterKey({ id: 'cca' }), canonicalMasterKey({ id: 'cca_l' }));
    assert.equal(canonicalMasterKey({ id: 'cca_l', masterId: 'cca' }), 'cca_l');
    assert.equal(canonicalMasterKey({ id: 'fn' }), 'femoral_n');
    assert.equal(canonicalMasterKey({ id: 'fn_l' }), 'femoral_n_l');
    assert.equal(canonicalMasterKey({ id: 'fa' }), 'femoral_a');
    assert.equal(canonicalMasterKey({ id: 'fv_l' }), 'femoral_v_l');
    assert.equal(canonicalMasterKey({ id: 'saphenous' }), 'saphenous_n');
    assert.equal(canonicalMasterKey({ id: 'saphenous_l' }), 'saphenous_n_l');

    // mergeActivePodTables: single-pod fast-path + multi-pod dedupe + higher fidelity win + sheet/tube routing
    clearMergedPodTableCache();
    const sA1 = { id: 'cca', name: 'R CCA', category: 'artery', tris: 12, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] };
    const sA2 = { id: 'cca_l', name: 'L CCA', category: 'artery', tris: 12, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] };
    const sAxSolid = { id: 'axillary_a', name: 'Axillary A', category: 'artery', tris: 12, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0], primitiveType: 'volumetric_solid' };
    const sAxTube = { id: 'axillary_a', name: 'Axillary A', category: 'artery', tris: 12, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0], primitiveType: 'analytic_tube' };
    const sSheet = { id: 'fascia_test', name: 'Fascia Sheet', category: 'fascia', tris: 4, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0], primitiveType: 'acoustic_sheet', sheetThicknessMm: 0.22, sheetAnisotropy: 0.85 };
    const mkMesh = (name) => { const m = new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.01, 0.01)); m.name = name; return m; };
    const tblA = buildImmutableTissueTable([sA1, sA2, sAxSolid]);
    const podA = {
      region: 'neck_bp',
      structs: [sA1, sA2, sAxSolid],
      structures: [{ meta: sA1, mesh: mkMesh('cca'), index: 1 }, { meta: sA2, mesh: mkMesh('cca_l'), index: 2 }, { meta: sAxSolid, mesh: mkMesh('ax_s'), index: 3 }],
      tissueTable: tblA,
      tissueTex: tblA.data,
    };
    const fast = mergeActivePodTables([podA]);
    assert.equal(fast.tissueTable, podA.tissueTable);
    assert.equal(fast.tissueTex, podA.tissueTex);
    assert.equal(fast.structs, podA.structs);

    const tblB = buildImmutableTissueTable([sAxTube, sSheet]);
    const podB = {
      region: 'upper_limb',
      structs: [sAxTube, sSheet],
      structures: [{ meta: sAxTube, mesh: mkMesh('ax_t'), index: 1 }, { meta: sSheet, mesh: mkMesh('sheet'), index: 2 }],
      tissueTable: tblB,
      tissueTex: tblB.data,
    };
    const merged = mergeActivePodTables([podA, podB], { hasAnalyticCurveForId: (id) => id === 'axillary_a' });
    assert.equal(merged.structs.length, 4, 'cca, cca_l, deduped axillary_a, fascia_test');
    assert.equal(merged.structs.find((s) => s.id === 'axillary_a').primitiveType, 'analytic_tube');
    assert.equal(merged.sheetEntries.length, 1);
    assert.equal(merged.solidEntries.some((e) => e.mesh.name === 'ax_t'), false, 'active analytic_tube omitted from closed-solid LabelMap');
    assert.equal(merged.tissueTable.verifyIntegrity(), true);
    const merged2 = mergeActivePodTables([podA, podB], { hasAnalyticCurveForId: (id) => id === 'axillary_a' });
    assert.equal(merged2.tissueTable, merged.tissueTable, 'merged table cached by tuple key');

    // indexMeshesFromScene GLTF metadata propagation
    const gScene = new THREE.Group();
    const gMesh = mkMesh('fascia_x');
    gMesh.userData.primitiveType = 'acoustic_sheet';
    gMesh.userData.sheetThicknessMm = 0.18;
    gMesh.userData.masterId = 'fascia_master';
    gScene.add(gMesh);
    const indexed = indexMeshesFromScene(gScene, {
      origin_blender: [0, 0, 0],
      landmarks: {},
      structures: [{ id: 'fascia_x', name: 'Fascia X', category: 'fascia', tris: 4, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0], sheetThicknessMm: 0.30 }],
    });
    assert.equal(indexed.get('fascia_x').userData.primitiveType, 'acoustic_sheet');
    assert.equal(indexed.get('fascia_x').userData.sheetThicknessMm, 0.30, 'manifest wins over GLTF userData');
    assert.equal(indexed.get('fascia_x').userData.masterId, 'fascia_master');

    // HostPlatformBridge capability honesty & user-gesture gating
    let nativeStartCount = 0;
    const fakeCap = {
      timestampMs: 1, secureContext: true,
      webgl2: { available: true, provenance: 'measured', detail: 'MockGL2' },
      gpuTimerQuery: { available: false, provenance: 'unavailable', detail: 'none' },
      webgpu: { available: false, provenance: 'unavailable', detail: 'none' },
      webcamVideo: { available: false, provenance: 'unavailable', detail: 'none' },
      bodyLandmarker: { available: false, provenance: 'inferred', detail: 'none' },
      phoneOrientation: { available: false, provenance: 'unavailable', detail: 'none' },
      webxrPose: { available: true, provenance: 'measured', detail: 'immersive-ar' },
      webxrImageTracking: { available: false, provenance: 'unavailable', detail: 'none' },
      depthSensing: { available: false, provenance: 'unavailable', detail: 'none' },
      broadcastChannel: { available: true, provenance: 'measured', detail: 'bc' },
      serviceWorker: { available: false, provenance: 'unavailable', detail: 'none' },
    };
    const bridge = createHostPlatformBridge(null, {
      nativeHook: null,
      assetBaseUrl: 'sonobody://bundle',
      probeCapabilitiesFn: async () => fakeCap,
    });
    assert.equal(bridge.assets.resolveUrl('models/neck_bp_v1.glb'), 'sonobody://bundle/models/neck_bp_v1.glb');
    assert.equal(bridge.assets.resolveUrl('sonobody://override/x.glb'), 'sonobody://override/x.glb');
    const caps0 = await bridge.getCapabilities();
    assert.equal(caps0.poseLabel, 'WebXR VIO 6-DoF');
    assert.equal(caps0.poseLabel.includes('ToF'), false);
    assert.equal(caps0.depthSensing.available, false);
    assert.equal(caps0.depthSensing.source, 'unavailable');
    assert.equal(caps0.depthSensing.provenance, 'unavailable');
    assert.equal(bridge.depth.notifyVerifiedDepthFrame({ source: 'arkit_lidar', width: 0, height: 192, timestampMs: 100 }), false);
    assert.equal(bridge.depth.notifyVerifiedDepthFrame({ source: 'unavailable', width: 256, height: 192, timestampMs: 100 }), false);
    assert.equal(bridge.depth.getState().available, false);
    assert.equal(bridge.depth.notifyVerifiedDepthFrame({ source: 'arkit_lidar', width: 256, height: 192, timestampMs: 100 }), true);
    assert.equal(bridge.depth.getState().available, true);
    assert.equal(bridge.depth.getState().provenance, 'measured');
    bridge.depth.clearDepthState();
    assert.equal(bridge.depth.getState().available, false);
    assert.equal(bridge.pose.isActive(), false);

    const nativeBridge = createHostPlatformBridge(null, {
      nativeHook: {
        platform: 'ipad_wkwebview',
        poseSource: 'arkit_vio_6dof',
        startPose: async () => { nativeStartCount++; return true; },
      },
      probeCapabilitiesFn: async () => fakeCap,
    });
    assert.equal(nativeStartCount, 0, 'must never auto-start pose without user gesture');
    assert.equal(nativeBridge.pose.label, 'ARKit VIO 6-DoF');
    assert.equal(await nativeBridge.pose.startFromUserGesture(), true);
    assert.equal(nativeStartCount, 1);
    nativeBridge.dispose();
    bridge.dispose();

    // ACOUSTIC_SHEET crossing invariants (matching SCATTER_FS v5.5.2)
    const { evalSheetCrossing } = await import('../../src/labelmap.ts');
    // Out-of-plane tilted cylinder with same ID on both passes must NOT cross
    const outOfPlane = evalSheetCrossing(
      [42, 0.003, 0.22, 0.85], [0, 1, 0, 1],
      [42, 0.003, 0.22, 0.85], [0, 1, 0, 1],
      [1, 0, 0], [0, 1, 0], [0, 0, 1],
    );
    assert.equal(outOfPlane.crossed, false, 'out-of-plane tilted cylinder (zA=zB=3mm) must not cross');

    // Straddling sheet within sum<=0.95mm and min<=0.55mm crosses cleanly
    const straddle = evalSheetCrossing(
      [42, 0.00048, -0.20, 0.85], [0, 0.6, 0.8, 1],
      [42, 0.00042, -0.20, 0.85], [0, 0.6, 0.8, 1],
      [1, 0, 0], [0, 1, 0], [0, 0, 1],
    );
    assert.equal(straddle.crossed, true);
    assert.equal(straddle.thicknessMm, 0.20);
    assert.equal(straddle.isInternalAponeurosis, true);
    assert.ok((straddle.elevEnv ?? 0) > 0 && (straddle.elevEnv ?? 0) <= 1);
  } finally {
    if (typeof hook?.deregister === 'function') hook.deregister();
  }
});
