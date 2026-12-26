import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { registerHooks } from 'node:module';
import * as THREE from 'three';

import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'meshoptimizer';
import { computeVariantDisplacementM } from '../../src/anatomy/anatomicalVariants.ts';
import { PhoneOnboardingMachine } from '../../src/companion/onboarding.ts';
import { MultimodalPoseEstimator } from '../../src/tracking/sensorFusion.ts';
import { SkinTriangleGrid, createMeshSkinSampler } from '../../src/biomechanics/contactSolver.ts';
import {
  TISSUE_TABLE_FLOATS,
  buildImmutableTissueTable,
  buildTissueTable,
  hashTissueTable,
} from '../../src/anatomy/tissueProperties.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..', '..');

// Synchronous resolve hook so Node strip-types loads extensionless TS imports and Vite ?worker imports.
const tsHook = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.includes('?worker')) {
      return { shortCircuit: true, url: 'data:text/javascript,export default class MockWorker {}' };
    }
    if ((specifier.startsWith('./') || specifier.startsWith('../')) && !path.extname(specifier) && context.parentURL?.startsWith('file:')) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL));
      const tsCandidate = path.resolve(parentDir, `${specifier}.ts`);
      if (fs.existsSync(tsCandidate)) {
        return nextResolve(pathToFileURL(tsCandidate).href, context);
      }
    }
    return nextResolve(specifier, context);
  },
});

const { projectTwoPointLapLandmarks } = await import('../../src/bodyScan.ts');
const { LabelMap } = await import('../../src/labelmap.ts');

test.after(() => {
  tsHook.deregister();
});

test('(a) projectTwoPointLapLandmarks mirrors active-side landmarks on patient left while keeping fixed bilateral landmarks unmirrored', () => {
  const base = {
    p1: { x: 640, y: 360 },
    mx1: 0,
    my1: 0.404,
    uMedPx: { x: 1, y: 0 },
    uCranPx: { x: 0, y: -1 },
    pxPerMeter: 500,
  };
  const right = projectTwoPointLapLandmarks({ ...base, side: 'right' });
  const left = projectTwoPointLapLandmarks({ ...base, side: 'left' });

  // Fixed-laterality anatomical landmarks stay on the exact same patient side.
  assert.deepEqual(left.hipCenterPx, right.hipCenterPx);
  assert.deepEqual(left.leftHipPx, right.leftHipPx);
  assert.deepEqual(left.rEarPxEst, right.rEarPxEst);
  assert.deepEqual(left.lEarPxEst, right.lEarPxEst);
  assert.deepEqual(left.sternalNotchPx, right.sternalNotchPx);
  assert.deepEqual(left.calibratedHeadPx, right.calibratedHeadPx);
  assert.deepEqual(left.calibratedHeadCenterPx, right.calibratedHeadCenterPx);

  // Sanity: anatomical right (negative X) is to the left of anatomical left (positive X) in anterior view.
  assert.ok(right.hipCenterPx.x < base.p1.x, 'anatomical right hip must have negative world X');
  assert.ok(right.leftHipPx.x > base.p1.x, 'anatomical left hip must have positive world X');
  assert.ok(right.rEarPxEst.x < base.p1.x, 'anatomical right ear must have negative world X');
  assert.ok(right.lEarPxEst.x > base.p1.x, 'anatomical left ear must have positive world X');

  // Active-side landmarks sit on patient right (-X) when side='right' and patient left (+X) when side='left'.
  for (const key of ['acromionPx', 'c6NeckPx', 'axillaPx', 'calibratedKneePx']) {
    assert.ok(right[key].x < base.p1.x, `right ${key} should be on patient right (< midline)`);
    assert.ok(left[key].x > base.p1.x, `left ${key} should be on patient left (> midline)`);
    assert.ok(Math.abs((left[key].x - base.p1.x) + (right[key].x - base.p1.x)) < 1e-9, `${key} X must mirror cleanly`);
    assert.ok(Math.abs(left[key].y - right[key].y) < 1e-9, `${key} Y must be unchanged`);
  }
});

test('(b) computeVariantDisplacementM mirrors dx properly for _l left-side structures across variants', () => {
  const cases = [
    { variant: 'c5_anterior_scalene_piercing', region: 'neck_bp', base: 'bp_c5', pt: [0.02, 0.055, 0] },
    { variant: 'high_median_ulnar_bifurcation', region: 'neck_bp', base: 'median_n', pt: [0.03, -0.045, 0] },
    { variant: 'high_median_ulnar_bifurcation', region: 'neck_bp', base: 'ulnar_n', pt: [0.03, -0.045, 0] },
    { variant: 'high_sciatic_bifurcation', region: 'lower_limb', base: 'tibial_n', pt: [0.01, 0.28, 0] },
    { variant: 'high_sciatic_bifurcation', region: 'lower_limb', base: 'common_fibular_n', pt: [0.01, 0.28, 0] },
  ];

  for (const c of cases) {
    const dR = computeVariantDisplacementM(c.variant, c.region, c.base, c.pt);
    const dL = computeVariantDisplacementM(c.variant, c.region, `${c.base}_l`, c.pt);
    assert.ok(Math.abs(dR[0]) > 1e-6, `${c.variant}/${c.base} must produce nonzero dx`);
    assert.ok(Math.abs(dL[0] + dR[0]) < 1e-12, `${c.variant}/${c.base}_l dx must negate right-side dx`);
    assert.ok(Math.abs(dL[1] - dR[1]) < 1e-12, `${c.variant}/${c.base}_l dy must match right-side dy`);
    assert.ok(Math.abs(dL[2] - dR[2]) < 1e-12, `${c.variant}/${c.base}_l dz must match right-side dz`);
  }
});

test('(c) LabelMap uses cam.far === 1.2 and filterActive hides everything when setVisibility(() => false)', () => {
  const geom = new THREE.BoxGeometry(0.05, 0.05, 0.05);
  const mesh = new THREE.Mesh(geom, new THREE.MeshBasicMaterial());
  mesh.name = 'test_struct';
  mesh.userData = { sid: 'test_struct', category: 'muscle' };

  const lm = new LabelMap([{ mesh, index: 1 }], 64);
  assert.equal(lm.cam.far, 1.2);
  assert.equal(lm.isMeshEnabled(mesh), true);

  lm.setVisibility(() => false);
  assert.equal(lm.filterActive, true);
  assert.equal(lm.isMeshEnabled(mesh), false);

  lm.setVisibility(() => true);
  assert.equal(lm.isMeshEnabled(mesh), true);

  const src = fs.readFileSync(path.join(ROOT, 'src/labelmap.ts'), 'utf8');
  assert.match(src, /new THREE\.OrthographicCamera\(-1,\s*1,\s*1,\s*-1,\s*0,\s*1\.20\)/);
  assert.match(src, /this\.cam\.far\s*=\s*1\.20;/);
  assert.match(src, /gl_FragCoord\.z\s*\*\s*1\.20/);
  assert.match(src, /const useAll = !this\.filterActive;/);
  geom.dispose();
  mesh.material.dispose();
});

test('(d) PhoneOnboardingMachine resets calibration on visibility hidden and clears stale fallback reasons on XR start', () => {
  const m = new PhoneOnboardingMachine({
    step: 'S7_READY',
    secureContext: true,
    hasRoom: true,
    linked: true,
    hostAcked: true,
    imuLive: true,
    imuHz: 60,
    tared: true,
    xrSupported: true,
    xrActive: true,
    calStep: 2,
    calValid: true,
    degraded: ['manual_showcase', 'no_webxr_browser', 'thermal_throttle'],
  });

  const stepHidden = m.onVisibilityHidden();
  assert.equal(stepHidden, 'S5_XR');
  assert.equal(m.state.xrActive, false);
  assert.equal(m.state.calValid, false);
  assert.equal(m.state.calStep, 0);

  const stepXr = m.onXrStarted({ depthSource: 'unavailable' });
  assert.equal(stepXr, 'S6_CAL');
  assert.equal(m.state.xrActive, true);
  assert.equal(m.state.showcaseMode, false);
  assert.equal(m.state.degraded.includes('manual_showcase'), false);
  assert.equal(m.state.degraded.includes('no_webxr_browser'), false);
  assert.equal(m.state.degraded.includes('thermal_throttle'), true);
});

test('(e) MultimodalPoseEstimator.setRegionAndSide emits reset:region on region change and reset:side on side-only change', () => {
  const est = new MultimodalPoseEstimator();
  est.setRegionAndSide('neck_bp', 'right');
  const baseResets = est.getResetCount();

  est.setRegionAndSide('neck_bp', 'right');
  assert.equal(est.getResetCount(), baseResets, 'no-op setRegionAndSide should not reset');

  est.beginCalibration(10);
  est.setRegionAndSide('neck_bp', 'left');
  assert.equal(est.getResetCount(), baseResets + 1);
  assert.equal(est.getStateHistory().at(-1)?.reason, 'reset:side');

  est.beginCalibration(20);
  est.setRegionAndSide('hip', 'left');
  assert.equal(est.getResetCount(), baseResets + 2);
  assert.equal(est.getStateHistory().at(-1)?.reason, 'reset:region');

  est.beginCalibration(30);
  est.setRegionAndSide('thorax_abd', 'right');
  assert.equal(est.getResetCount(), baseResets + 3);
  assert.equal(est.getStateHistory().at(-1)?.reason, 'reset:region');
});

test('(f) SkinTriangleGrid matches THREE.Raycaster hit point (<1e-6 m) and normal (<1e-5)', () => {
  const geom = new THREE.SphereGeometry(0.14, 32, 24);
  const mesh = new THREE.Mesh(geom, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
  mesh.position.set(0.03, -0.02, 0.01);
  mesh.rotation.set(0.2, -0.35, 0.1);
  mesh.scale.set(1.15, 0.92, 1.05);
  mesh.updateMatrixWorld(true);

  const grid = SkinTriangleGrid.forGeometry(geom);
  const inv = new THREE.Matrix4().copy(mesh.matrixWorld).invert();
  const normMat = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
  const raycaster = new THREE.Raycaster();
  const hitBuf = { t: 0, nx: 0, ny: 0, nz: 0, hasSmoothNormal: false };

  let matchedCount = 0;
  for (let i = 0; i < 24; i++) {
    const theta = (i / 24) * Math.PI * 2;
    const elev = Math.sin(i * 0.7) * 0.5;
    const originW = new THREE.Vector3(Math.cos(theta) * 0.4, elev * 0.25, Math.sin(theta) * 0.4);
    const dirW = new THREE.Vector3(0.03, -0.02, 0.01).sub(originW).normalize();

    raycaster.set(originW, dirW);
    raycaster.near = 0;
    raycaster.far = 1.0;
    const hits = raycaster.intersectObject(mesh, false);
    assert.ok(hits.length > 0, `ray ${i} should hit sphere`);
    const refHit = hits[0];
    const refPoint = refHit.point;
    const refNormal = refHit.face.normal.clone().applyMatrix3(normMat).normalize();

    // Compute exact smooth barycentric normal from THREE.Raycaster face/barycoord for comparison
    const pAttr = geom.attributes.position;
    const nAttr = geom.attributes.normal;
    const f = refHit.face;
    const vA = new THREE.Vector3().fromBufferAttribute(pAttr, f.a);
    const vB = new THREE.Vector3().fromBufferAttribute(pAttr, f.b);
    const vC = new THREE.Vector3().fromBufferAttribute(pAttr, f.c);
    const ptL = refPoint.clone().applyMatrix4(inv);
    const bary = new THREE.Vector3();
    THREE.Triangle.getBarycoord(ptL, vA, vB, vC, bary);
    const refSmoothN = new THREE.Vector3()
      .fromBufferAttribute(nAttr, f.a).multiplyScalar(bary.x)
      .addScaledVector(new THREE.Vector3().fromBufferAttribute(nAttr, f.b), bary.y)
      .addScaledVector(new THREE.Vector3().fromBufferAttribute(nAttr, f.c), bary.z)
      .applyMatrix3(normMat)
      .normalize();

    const originL = originW.clone().applyMatrix4(inv);
    const ie = inv.elements;
    const dlx = ie[0] * dirW.x + ie[4] * dirW.y + ie[8] * dirW.z;
    const dly = ie[1] * dirW.x + ie[5] * dirW.y + ie[9] * dirW.z;
    const dlz = ie[2] * dirW.x + ie[6] * dirW.y + ie[10] * dirW.z;

    const ok = grid.raycastClosestTo(
      originL.x, originL.y, originL.z,
      dlx, dly, dlz,
      0, 1.0, 0.0,
      THREE.DoubleSide,
      hitBuf,
    );
    assert.equal(ok, true, `SkinTriangleGrid ray ${i} must hit`);
    const gridPoint = originW.clone().addScaledVector(dirW, hitBuf.t);
    const gridNormal = new THREE.Vector3(hitBuf.nx, hitBuf.ny, hitBuf.nz).applyMatrix3(normMat).normalize();

    assert.ok(gridPoint.distanceTo(refPoint) < 1e-6, `ray ${i} point mismatch: ${gridPoint.distanceTo(refPoint)}`);
    const expectedN = hitBuf.hasSmoothNormal ? refSmoothN : refNormal;
    assert.ok(gridNormal.distanceTo(expectedN) < 1e-5, `ray ${i} normal mismatch: ${gridNormal.distanceTo(expectedN)}`);
    matchedCount++;
  }
  assert.equal(matchedCount, 24);
  geom.dispose();
  mesh.material.dispose();
});

test('(g) Repository artefact hygiene, compact single-line JSON, SW prefix, and R01 frozen hashes', () => {
  const removedPaths = [
    'public/mediapipe/pose_landmarker_lite.task',
    'public/sonopelvis_phone_probe.html',
    'public/sonopelvis_phone_https_drop.zip',
    'public/sonobody_phone_https_drop.zip',
    'public/models/presets_manifest.json',
    'pipeline/bilateral_coverage_matrix.json',
    'pipeline/source_audit_full.csv',
    'pipeline/source_to_production_audit.csv',
    'pipeline/source_to_production_audit.json',
    'tests/fixtures/baseline_v3_1_0.json',
  ];
  for (const rel of removedPaths) {
    assert.equal(fs.existsSync(path.join(ROOT, rel)), false, `Removed artefact still exists: ${rel}`);
  }

  const pkgText = fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8');
  assert.equal(pkgText.includes('"n8ao"'), false, 'package.json must not reference n8ao');

  const modelDir = path.join(ROOT, 'public/models');
  const jsonFiles = fs.readdirSync(modelDir).filter((f) => f.endsWith('.json'));
  assert.ok(jsonFiles.length >= 10, `Expected >=10 JSON files in public/models, got ${jsonFiles.length}`);
  for (const f of jsonFiles) {
    const content = fs.readFileSync(path.join(modelDir, f), 'utf8');
    assert.equal(content.includes('\n'), false, `public/models/${f} must be compact single-line JSON`);
  }

  const swSrc = fs.readFileSync(path.join(ROOT, 'public/sw.js'), 'utf8');
  assert.ok(swSrc.includes("const CACHE_PREFIX = 'sonobody-cache-v5-';"), 'SW CACHE_PREFIX must remain v5-');

  // Verify R01 tissue table immutability & exact float count (0 / 81920 changed)
  const neckManifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'public/models/neck_bp_v1_manifest.json'), 'utf8'));
  const immut = buildImmutableTissueTable(neckManifest.structures);
  const working = buildTissueTable(neckManifest.structures);
  assert.equal(TISSUE_TABLE_FLOATS, 81920);
  assert.equal(immut.verifyIntegrity(), true);
  assert.equal(hashTissueTable(working), immut.hash);
  let changedFloats = 0;
  for (let i = 0; i < TISSUE_TABLE_FLOATS; i++) {
    if (working[i] !== immut.data[i]) changedFloats++;
  }
  assert.equal(changedFloats, 0);
});

test('(h) serve_https.py supports bidirectional /api/host_cmd -> /api/imu drain and uppercase room normalization', () => {
  const py = `
import json, threading, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import serve_https

assert serve_https.sanitize_room("ab12") == "AB12"
assert serve_https.sanitize_room("room-9x!") == "ROOM-9X"

relay = serve_https.RoomRelay()
handler = serve_https.make_handler(relay, Path(sys.argv[1]) / "public", "sonobody_phone_probe.html", [], 0, require_token=False)
srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
port = srv.server_address[1]
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
try:
    def post(url, obj):
        req = urllib.request.Request(
            url,
            data=json.dumps(obj).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    r1 = post(f"http://127.0.0.1:{port}/api/host_cmd?room=ab12", {"type": "hello_ack", "room": "ab12", "hostVersion": "6.2.0"})
    assert r1["ok"] is True and r1["room"] == "AB12", r1

    r2 = post(f"http://127.0.0.1:{port}/api/imu?room=AB12", {"type": "imu", "room": "ab12", "seq": 1})
    assert r2["ok"] is True and r2["room"] == "AB12" and r2["hostPresent"] is True, r2
    assert len(r2["cmds"]) == 1 and r2["cmds"][0]["type"] == "hello_ack", r2

    r3 = post(f"http://127.0.0.1:{port}/api/imu?room=ab12", {"type": "imu", "room": "AB12", "seq": 2})
    assert r3["ok"] is True and r3["cmds"] == [], r3
    print("HTTP_BIDIR_OK")
finally:
    srv.shutdown()
    srv.server_close()
`;
  const out = execFileSync('python3', ['-c', py, ROOT], { encoding: 'utf8', timeout: 15000 });
  assert.ok(out.includes('HTTP_BIDIR_OK'), out);
});

test('(i) createMeshSkinSampler on quantized public/models/neck_bp_v1.glb skin matches THREE.Raycaster', async () => {
  await MeshoptDecoder.ready;
  const glbBuf = fs.readFileSync(path.join(ROOT, 'public/models/neck_bp_v1.glb'));
  const arrayBuf = glbBuf.buffer.slice(glbBuf.byteOffset, glbBuf.byteOffset + glbBuf.byteLength);

  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf = await new Promise((resolve, reject) => {
    loader.parse(arrayBuf, '', resolve, reject);
  });

  let skinMesh = null;
  gltf.scene.traverse((obj) => {
    if (!skinMesh && obj.isMesh && (obj.userData?.id === 'skin' || obj.name === 'skin')) {
      skinMesh = obj;
    }
  });
  assert.ok(skinMesh, 'neck_bp_v1.glb must contain skin mesh');
  const posAttr = skinMesh.geometry.attributes.position;
  const normAttr = skinMesh.geometry.attributes.normal;
  assert.ok(posAttr.isInterleavedBufferAttribute, 'neck_bp_v1 skin position should be InterleavedBufferAttribute');
  assert.equal(posAttr.data.stride, 4, 'neck_bp_v1 skin position should have stride 4');
  assert.equal(posAttr.array instanceof Uint16Array, true, 'neck_bp_v1 skin position should be Uint16Array');
  assert.ok(normAttr.isInterleavedBufferAttribute, 'neck_bp_v1 skin normal should be InterleavedBufferAttribute');
  assert.equal(normAttr.normalized, true, 'neck_bp_v1 skin normal should be normalized');

  skinMesh.material = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });
  skinMesh.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(skinMesh);
  const center = box.getCenter(new THREE.Vector3());
  const inv = new THREE.Matrix4().copy(skinMesh.matrixWorld).invert();
  const normMat = new THREE.Matrix3().getNormalMatrix(skinMesh.matrixWorld);
  const raycaster = new THREE.Raycaster();
  const sampler = createMeshSkinSampler(skinMesh);

  let tested = 0;
  for (let i = 0; i < 24 && tested < 16; i++) {
    const theta = (i / 24) * Math.PI * 2;
    const yOff = (Math.sin(i * 1.1) * 0.12);
    const originW = new THREE.Vector3(
      center.x + Math.cos(theta) * 0.45,
      center.y + yOff,
      center.z + Math.sin(theta) * 0.45,
    );
    const dirW = new THREE.Vector3(center.x, center.y + yOff * 0.5, center.z).sub(originW).normalize();

    raycaster.set(originW, dirW);
    raycaster.near = 0;
    raycaster.far = 1.0;
    const hits = raycaster.intersectObject(skinMesh, false);
    if (hits.length === 0) continue;

    const refHit = hits[0];
    const refPoint = refHit.point;
    const f = refHit.face;
    const vA = new THREE.Vector3().fromBufferAttribute(posAttr, f.a);
    const vB = new THREE.Vector3().fromBufferAttribute(posAttr, f.b);
    const vC = new THREE.Vector3().fromBufferAttribute(posAttr, f.c);
    const ptL = refPoint.clone().applyMatrix4(inv);
    const bary = new THREE.Vector3();
    THREE.Triangle.getBarycoord(ptL, vA, vB, vC, bary);
    const refSmoothN = new THREE.Vector3()
      .fromBufferAttribute(normAttr, f.a).multiplyScalar(bary.x)
      .addScaledVector(new THREE.Vector3().fromBufferAttribute(normAttr, f.b), bary.y)
      .addScaledVector(new THREE.Vector3().fromBufferAttribute(normAttr, f.c), bary.z)
      .applyMatrix3(normMat)
      .normalize();
    if (refSmoothN.dot(dirW) > 0) refSmoothN.negate();

    const sample = sampler([refPoint.x, refPoint.y, refPoint.z], [dirW.x, dirW.y, dirW.z]);
    assert.ok(sample && sample.hit, `sampler ray ${i} must hit quantized skin mesh`);
    const samplePt = new THREE.Vector3(...sample.pointM);
    const sampleN = new THREE.Vector3(...sample.outwardNormal);
    assert.ok(samplePt.distanceTo(refPoint) < 1e-6, `ray ${i} point mismatch: ${samplePt.distanceTo(refPoint)}`);
    assert.ok(sampleN.distanceTo(refSmoothN) < 1e-5, `ray ${i} normal mismatch: ${sampleN.distanceTo(refSmoothN)}`);
    assert.ok(Math.abs(sample.signedDistanceM) < 1e-6, `ray ${i} signedDistanceM mismatch: ${sample.signedDistanceM}`);
    tested++;
  }
  assert.ok(tested >= 12, `Expected >=12 hit rays on neck_bp_v1 skin, got ${tested}`);
  skinMesh.geometry.dispose();
  skinMesh.material.dispose();
});

