import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { registerHooks } from 'node:module';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'meshoptimizer';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..', '..');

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

const { getCompoundingSchedule } = await import('../../src/ultrasound/beamforming.ts');
const { extractStructureContours, renderOverlayContours } = await import('../../src/rendering/overlayRenderer.ts');
const {
  AnalyticTubeFieldPacker,
  evalEllipticalTubeSdf,
  loadNeurovascularCurves,
} = await import('../../src/anatomy/localAcousticField.ts');
const { computeVariantDisplacementM } = await import('../../src/anatomy/anatomicalVariants.ts');
const { evaluateBoneShieldWeight, createDeformationState } = await import('../../src/biomechanics/deformationField.ts');
const { createMeshSkinSampler, raycastSkinMesh } = await import('../../src/biomechanics/contactSolver.ts');
const { MultimodalPoseEstimator } = await import('../../src/tracking/sensorFusion.ts');
const {
  deserializeCameraIntrinsics,
  transformIntrinsicsForCropResize,
} = await import('../../src/tracking/cameraCalibration.ts');
const { SessionRecorder } = await import('../../src/tracking/sessionRecorder.ts');
const { PhoneOnboardingMachine } = await import('../../src/companion/onboarding.ts');
const { detectMarkers } = await import('../../src/aruco.ts');

test.after(() => {
  tsHook.deregister();
});

test('v6.3 (a) static GLSL NaN/getParameter/SW/manifest safety invariants', () => {
  const usSim = fs.readFileSync(path.join(ROOT, 'src/usSim.ts'), 'utf8');
  const display = fs.readFileSync(path.join(ROOT, 'src/display.ts'), 'utf8');
  const labelmap = fs.readFileSync(path.join(ROOT, 'src/labelmap.ts'), 'utf8');
  const anatomy = fs.readFileSync(path.join(ROOT, 'src/anatomy.ts'), 'utf8');
  const sw = fs.readFileSync(path.join(ROOT, 'public/sw.js'), 'utf8');

  // Zero GLSL pow(..., 2.0) calls (exclude JS Math.pow lines)
  const usPow2 = usSim
    .split('\n')
    .filter((ln) => /pow\([^;]+,\s*2\.0\)/.test(ln) && !ln.includes('Math.pow') && !ln.includes('Math.max'));
  const dispPow2 = display
    .split('\n')
    .filter((ln) => /pow\([^;]+,\s*2\.0\)/.test(ln) && !ln.includes('Math.pow') && !ln.includes('Math.max'));
  assert.equal(usPow2.length, 0, `src/usSim.ts still has GLSL pow(...,2.0): ${usPow2}`);
  assert.equal(dispPow2.length, 0, `src/display.ts still has GLSL pow(...,2.0): ${dispPow2}`);

  // Zero synchronous gl.getParameter stalls in usSim.ts
  assert.equal((usSim.match(/\.getParameter\(/g) ?? []).length, 0);

  // KHR_mesh_quantization scale-stripping in LabelMap & anatomy shaders (no + 1e-6 normal bias)
  assert.ok(labelmap.includes('u0 = c0 / max(length(c0), 1e-12)'));
  assert.ok(labelmap.includes('vFib = u0 * uv.x + u1 * uv.y + u2 * uv1.x'));
  assert.ok(!labelmap.includes('vNormalW = normalize(mat3(modelMatrix) * normal + vec3(1e-6))'));
  assert.ok(anatomy.includes('vFibW = dot(fW, fW) > 1e-8'));

  // Service worker preserves CACHE_PREFIX and guards cache.put with status === 200
  assert.ok(sw.includes("const CACHE_PREFIX = 'sonobody-cache-v5-';"));
  const putMatches = sw.match(/\.put\(/g) ?? [];
  assert.ok(putMatches.length >= 3);
  assert.ok(sw.includes('status === 200'));
});

test('v6.3 (b) KHR_mesh_quantization fibre/normal scale-stripping verified on real head_face_v1.glb', async () => {
  await MeshoptDecoder.ready;
  const raw = fs.readFileSync(path.join(ROOT, 'public/models/head_face_v1.glb'));
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf = await new Promise((res, rej) => {
    loader.parse(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength), '', res, rej);
  });
  gltf.scene.updateMatrixWorld(true);

  let checkedFibre = 0;
  let checkedScale = 0;
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const m = o.matrixWorld.elements;
    const c0 = new THREE.Vector3(m[0], m[1], m[2]);
    const c1 = new THREE.Vector3(m[4], m[5], m[6]);
    const c2 = new THREE.Vector3(m[8], m[9], m[10]);
    const l0 = c0.length();
    assert.ok(l0 > 0 && l0 < 1e-4, `expected quantized head_face scale < 1e-4, got ${l0}`);
    checkedScale++;

    const uv = o.geometry.attributes.uv;
    const uv1 = o.geometry.attributes.uv1;
    if (uv && uv1 && checkedFibre < 25) {
      const fx = uv.getX(0), fy = uv.getY(0), fz = uv1.getX(0);
      const rawLen = Math.hypot(fx, fy, fz);
      if (rawLen > 0.5) {
        const oldLen = new THREE.Vector3()
          .addScaledVector(c0, fx)
          .addScaledVector(c1, fy)
          .addScaledVector(c2, fz)
          .length();
        assert.ok(oldLen < 1e-5, `expected old biased fibre length < 1e-5, got ${oldLen}`);
        const u0 = c0.clone().divideScalar(l0);
        const u1 = c1.clone().divideScalar(c1.length());
        const u2 = c2.clone().divideScalar(c2.length());
        const newLen = new THREE.Vector3()
          .addScaledVector(u0, fx)
          .addScaledVector(u1, fy)
          .addScaledVector(u2, fz)
          .length();
        assert.ok(Math.abs(newLen - 1.0) < 0.05, `expected preserved fibre length ~1.0, got ${newLen}`);
        checkedFibre++;
      }
    }
  });
  assert.ok(checkedScale > 500);
  assert.ok(checkedFibre >= 10, `expected >= 10 fibre-mapped meshes checked, got ${checkedFibre}`);
});

test('v6.3 (c) frozen beamforming schedules & overlayRenderer TypedArray/hoisted Set', () => {
  const s1 = getCompoundingSchedule('linear', 'high');
  const s2 = getCompoundingSchedule('linear', 'high');
  assert.equal(s1, s2, 'schedule must reuse pre-frozen array reference');
  assert.ok(Object.isFrozen(s1));

  const grid = new Uint16Array([
    1, 1, 0,
    1, 2, 0,
    0, 0, 0,
  ]);
  const contours = extractStructureContours(grid, 3, 3, [{ id: 'a' }, { id: 'b' }]);
  assert.equal(contours.get('a')?.interiorPixels.length, 6);
  assert.equal(contours.get('b')?.interiorPixels.length, 2);

  const ops = [];
  const mockCtx = {
    save() {},
    restore() {},
    fillRect(x, y, w, h) { ops.push([x, y, w, h]); },
    fillStyle: '',
    globalAlpha: 1,
  };
  const res = renderOverlayContours(
    mockCtx,
    [
      { index: 1, id: 'a', name: 'A', category: 'nerve', visibilityClass: 'central_plane_visible', centralPixelCount: 3, elevOnlyPixelCount: 0, meanShadowAmp: 1, shadowedFraction: 0, anchorUv: [0, 0], elevDistanceM: 0 },
      { index: 2, id: 'b', name: 'B', category: 'artery', visibilityClass: 'central_plane_visible', centralPixelCount: 1, elevOnlyPixelCount: 0, meanShadowAmp: 1, shadowedFraction: 0, anchorUv: [0, 0], elevDistanceM: 0 },
    ],
    contours,
    (i, j) => ({ x: i, y: j }),
    { w: 2, h: 2 },
    { contourOpacity: 0.6, contourMode: 'both', cleanImage: false, examMode: false, revealOnDemand: true, revealedIds: ['a'] },
  );
  assert.deepEqual(res.renderedIds, ['a']);
  assert.ok(ops.length > 0);
});

test('v6.3 (d) AnalyticTubeFieldPacker per-point variants, unconditional artery pulse & standalone curve decode', async () => {
  // Unconditional artery pulse even when deformOn === false
  const arteryBase = evalEllipticalTubeSdf([0.001, 0, 0], [0, -0.01, 0], 0.002, [0, 0.01, 0], 0.002, [1, 0, 0], 1.0, 1.0, {
    vesselKindCode: 1,
    deformOn: false,
    arteryPulse: 0,
  });
  const arteryPulsed = evalEllipticalTubeSdf([0.001, 0, 0], [0, -0.01, 0], 0.002, [0, 0.01, 0], 0.002, [1, 0, 0], 1.0, 1.0, {
    vesselKindCode: 1,
    deformOn: false,
    arteryPulse: 0.2,
  });
  assert.notEqual(arteryBase.distM, arteryPulsed.distM, 'arterial pulse must apply even when deformOn=false');

  // Per-point variant displacement reaches median_n (far from center) when high_median_ulnar_bifurcation is active
  const packer = new AnalyticTubeFieldPacker();
  const curves = {
    version: '5.0.0',
    structures: [
      {
        id: 'median_n',
        region: 'neck_bp',
        category: 'nerve',
        vesselKind: 'nerve',
        pointsM: [
          [0, -0.045, 0],
          [0, -0.055, 0],
          [0, -0.125, 0],
        ],
        radiiMm: [1.5, 1.5, 1.5],
        minM: [-0.01, -0.13, -0.01],
        maxM: [0.01, -0.04, 0.01],
      },
    ],
  };
  const frame = {
    origin: new THREE.Vector3(0, -0.045, 0),
    lat: new THREE.Vector3(1, 0, 0),
    depth: new THREE.Vector3(0, 0, 1),
    elev: new THREE.Vector3(0, 1, 0),
    uMin: -0.05,
    uMax: 0.05,
    vMin: -0.05,
    vMax: 0.05,
  };
  const idMap = new Map([['median_n', 1]]);
  const basePack = packer.pack(curves.structures, frame, idMap, { side: 'right', includeAllCurves: true });
  const baseX = packer.segData[0];
  const varPack = packer.pack(curves.structures, frame, idMap, {
    side: 'right',
    includeAllCurves: true,
    variantOffsetFn: (sid, reg, ptLocal) => computeVariantDisplacementM('high_median_ulnar_bifurcation', reg, sid, ptLocal),
  });
  const varX = packer.segData[0];
  assert.ok(basePack.segCount > 0 && varPack.segCount > 0);
  assert.ok(Math.abs(varX - baseX) > 0.0005, `expected per-point variant shift on median_n, base=${baseX} var=${varX}`);

  // Standalone gzip+base64 curve decode fallback
  const prevBundle = globalThis.__SB_BUNDLE;
  try {
    const sample = JSON.stringify({ curves: curves.structures });
    const cs = new CompressionStream('gzip');
    const writer = cs.writable.getWriter();
    writer.write(new TextEncoder().encode(sample));
    writer.close();
    const gzBytes = new Uint8Array(await new Response(cs.readable).arrayBuffer());
    const gzB64 = Buffer.from(gzBytes).toString('base64');
    globalThis.__SB_BUNDLE = { neurovascularCurvesGzB64: gzB64 };
    const loaded = await loadNeurovascularCurves('');
    assert.equal(loaded.sourceUrl, 'bundle://neurovascular_curves_v5.json');
    assert.ok(loaded.allCurves.length >= 1, `expected >= 1 curve decoded, got ${loaded.allCurves.length}`);
  } finally {
    if (prevBundle === undefined) delete globalThis.__SB_BUNDLE;
    else globalThis.__SB_BUNDLE = prevBundle;
  }
});

test('v6.3 (e) DeformationField zero-clone readonly refs & O(N) bone shield early-skip', () => {
  const rigidBones = [
    { id: 'far_bone', centerM: [5, 5, 5], halfExtentsM: [0.02, 0.02, 0.02], normalM: [0, 0, 1] },
    { id: 'near_bone', centerM: [0, 0, 0.015], halfExtentsM: [0.02, 0.02, 0.005], normalM: [0, 0, -1] },
  ];
  const state = createDeformationState({
    contactOriginM: [0, 0, 0],
    latDir: [1, 0, 0],
    beamDir: [0, 0, 1],
    elevDir: [0, 1, 0],
    indentationM: 0.004,
    rigidBones,
    vessels: [],
  });
  assert.equal(state.rigidBones, rigidBones, 'rigidBones must be stored by reference (no .map clone)');
  const farRes = evaluateBoneShieldWeight([0, 0, -0.5], state, 0.008);
  assert.equal(farRes.weight, 1.0);
  const nearRes = evaluateBoneShieldWeight([0, 0, 0.012], state, 0.008);
  assert.ok(nearRes.weight < 1.0 && nearRes.weight >= 0.0);
});

test('v6.3 (f) raycastSkinMesh parity with THREE.Raycaster on real quantized neck_bp_v1.glb skin', async () => {
  await MeshoptDecoder.ready;
  const raw = fs.readFileSync(path.join(ROOT, 'public/models/neck_bp_v1.glb'));
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf = await new Promise((res, rej) => {
    loader.parse(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength), '', res, rej);
  });
  gltf.scene.updateMatrixWorld(true);

  let skinMesh = null;
  gltf.scene.traverse((o) => {
    if (o.isMesh && (o.name === 'skin' || o.userData?.id === 'skin' || /skin/i.test(o.name))) {
      if (!skinMesh) skinMesh = o;
    }
  });
  assert.ok(skinMesh, 'expected skin mesh in neck_bp_v1.glb');
  createMeshSkinSampler(skinMesh);
  assert.ok(skinMesh.userData.__skinTriGrid, 'createMeshSkinSampler must cache __skinTriGrid on skin.userData');

  const box = new THREE.Box3().setFromObject(skinMesh);
  const center = box.getCenter(new THREE.Vector3());
  const origins = [
    new THREE.Vector3(center.x, center.y, box.max.z + 0.15),
    new THREE.Vector3(center.x + 0.04, center.y - 0.02, box.max.z + 0.15),
    new THREE.Vector3(center.x - 0.05, center.y + 0.03, box.max.z + 0.15),
  ];
  const dir = new THREE.Vector3(0, 0, -1);
  const rc = new THREE.Raycaster();
  let hitCount = 0;
  for (const o of origins) {
    rc.set(o, dir);
    const refHits = rc.intersectObject(skinMesh, false);
    const fastHit = raycastSkinMesh(skinMesh, o, dir, 1.0);
    if (refHits.length) {
      assert.ok(fastHit, 'raycastSkinMesh missed hit found by THREE.Raycaster');
      assert.ok(fastHit.point.distanceTo(refHits[0].point) < 1e-4, `point drift: ${fastHit.point.distanceTo(refHits[0].point)}`);
      hitCount++;
    } else {
      assert.equal(fastHit, null);
    }
  }
  assert.ok(hitCount >= 1);
});

test('v6.3 (g) SensorFusion reacquireStartMs, NaN guard, out-of-order IMU & cameraCalibration 90/270 signs', () => {
  const est = new MultimodalPoseEstimator({
    mahalanobisGateSq: 16,
    consecutiveOutliersToReacquire: 2,
    reacquireDurationMs: 400,
  });
  const baseQ = [0, 0, 0, 1];
  const mk = (overrides) => ({
    sessionId: 'sess-v63',
    sequence: 1,
    source: 'phone_webxr',
    captureTimestampMs: 100,
    receiveTimestampMs: 100,
    axesObserved: { position: true, orientation: true },
    positionM: [0, 0, 0],
    orientation: baseQ,
    confidence: 1,
    ...overrides,
  });
  const initRes = est.ingest(mk({ sequence: 1, captureTimestampMs: 100, receiveTimestampMs: 100 }));
  assert.equal(initRes.accepted, true);
  // NaN input rejected cleanly
  const nanRes = est.ingest(mk({ sequence: 2, captureTimestampMs: 116, receiveTimestampMs: 116, positionM: [Number.NaN, 0, 0] }));
  assert.equal(nanRes.accepted, false);
  assert.equal(nanRes.rejectReason, 'non_finite_input');

  // Persistent relocation enters REACQUIRING without snapping instantly to alpha=1
  const out1 = est.ingest(mk({ sequence: 3, captureTimestampMs: 116, receiveTimestampMs: 116, positionM: [0.3, 0, 0] }));
  const out2 = est.ingest(mk({ sequence: 4, captureTimestampMs: 132, receiveTimestampMs: 132, positionM: [0.3, 0, 0] }));
  assert.equal(out1.rejectReason, 'mahalanobis_outlier_gated');
  assert.equal(out2.state, 'REACQUIRING', 'must enter bumpless REACQUIRING instead of snapping to TRACKED');
  const midSnap = est.getPoseSnapshot(132);
  assert.ok(midSnap.positionM[0] > 0 && midSnap.positionM[0] < 0.29, `expected smooth mid-blend, got ${midSnap.positionM[0]}`);

  // Out-of-order phone_imu rejected
  est.ingest(mk({ source: 'phone_imu', sequence: 10, captureTimestampMs: 200, receiveTimestampMs: 200, axesObserved: { position: false, orientation: true } }));
  const ooo = est.ingest(mk({ source: 'phone_imu', sequence: 11, captureTimestampMs: 180, receiveTimestampMs: 205, axesObserved: { position: false, orientation: true }, orientation: [0, 0.1, 0, Math.sqrt(0.99)] }));
  assert.equal(ooo.accepted, false);
  assert.equal(ooo.rejectReason, 'out_of_order_imu');

  // Camera calibration 90/270 tangential sign & validation
  const baseCal = {
    widthPx: 640,
    heightPx: 480,
    fx: 500,
    fy: 500,
    cx: 320,
    cy: 240,
    k1: 0,
    k2: 0,
    p1: 0.01,
    p2: -0.02,
    k3: 0,
  };
  const r90 = transformIntrinsicsForCropResize(baseCal, { rotationDeg: 90 });
  assert.equal(r90.p1, -0.02);
  assert.equal(r90.p2, -0.01);
  const r270 = transformIntrinsicsForCropResize(baseCal, { rotationDeg: 270 });
  assert.equal(r270.p1, 0.02);
  assert.equal(r270.p2, 0.01);
  assert.equal(deserializeCameraIntrinsics(JSON.stringify({ ...baseCal, fx: -10 })), null);
  assert.equal(deserializeCameraIntrinsics(JSON.stringify({ ...baseCal, p1: null })), null);

  // SessionRecorder shallow cloning keeps recorded tuples independent
  const rec = new SessionRecorder();
  rec.start('test_v63');
  const m = {
    schemaVersion: '1.0.0',
    source: 'phone_webxr',
    sessionId: 'test_v63',
    sequence: 1,
    captureTimestampMs: 1,
    receiveTimestampMs: 2,
    frameId: 'world',
    positionM: [1, 2, 3],
    orientation: [0, 0, 0, 1],
    axesObserved: { position: true, orientation: true, depth: false },
    quality: 1,
    status: 'ok',
    calibrationRevision: 1,
    provenance: 'measured',
  };
  rec.recordMeasurement(m);
  m.positionM[0] = 99;
  const dumped = rec.getRecording();
  assert.equal(dumped.events[0].measurement.positionM[0], 1);

  // Onboarding Touch-Gimbal mode does not bounce back to S3_MOTION on stillness
  const ob = new PhoneOnboardingMachine();
  ob.onHostHelloAck({ room: 'ABCD', hostVersion: '6.2.0', protocolVersion: 2 });
  ob.onImuSample({ hz: 60, nowMs: 10 });
  ob.confirmShowcaseMode('motion_blocked_touch_gimbal');
  ob.onTareCaptured();
  ob.tickWatchdogs(60_000);
  assert.equal(ob.isDeckUnlocked(), true);

  // ArUco smoke check on blank frame returns [] cleanly
  const blank = new Uint8ClampedArray(64 * 64 * 4);
  assert.deepEqual(detectMarkers(blank, 64, 64), []);
});
