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
