import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import * as THREE from 'three';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../..');

// Resolve extensionless TypeScript relative imports (from tsconfig moduleResolution: "bundler")
// so Node 22 --experimental-strip-types can also exercise wrapper orchestrators like anatomicalRenderer.ts.
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      (specifier.startsWith('./') || specifier.startsWith('../'))
      && !path.extname(specifier)
      && context.parentURL?.startsWith('file://')
    ) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL));
      const tsCandidate = path.resolve(parentDir, `${specifier}.ts`);
      if (fs.existsSync(tsCandidate)) {
        return { url: pathToFileURL(tsCandidate).href, shortCircuit: true };
      }
    }
    return nextResolve(specifier, context);
  },
});

const {
  mechanicalPropertiesFor,
  mechanicalPropertiesForCategory,
  isRigidBoneCategory,
  buildMechanicalTable,
  MECHANICAL_TABLE_STRIDE,
} = await import('../../src/biomechanics/materialProperties.ts');

const {
  computePhysiologicalMotion,
  evaluateRespirationWaveform,
  evaluateArterialPulseWaveform,
  evaluateVenousCollapseFromIndentation,
} = await import('../../src/biomechanics/physiologicalMotion.ts');

const {
  FiniteFootprintContactSolver,
  solveFootprintContact,
  createPlaneSkinSampler,
  createCurvedSkinSampler,
} = await import('../../src/biomechanics/contactSolver.ts');

const {
  DeformationField,
  createDeformationState,
  forwardDeform,
  inverseDeform,
  computeDeformationJacobian,
  evaluateBoneShieldWeight,
  getDeformationUniforms,
  buildBiomechanicsFeaturesFromStructures,
} = await import('../../src/biomechanics/deformationField.ts');

const {
  frisvadDuffBasis,
  VISUAL_STYLE_CONFIGS,
  resolveStyleLook,
  applyVisualStyle,
} = await import('../../src/anatomy.ts');

const { LabelMap } = await import('../../src/labelmap.ts');

const {
  AnatomicalRenderer,
  computeContactRingAppearance,
} = await import('../../src/rendering/anatomicalRenderer.ts').then(async (ar) => {
  const am = await import('../../src/rendering/anatomicalMaterials.ts');
  return { ...ar, ...am };
});

const {
  UltrasoundRenderer,
  DEBUG_MODE_MAP,
} = await import('../../src/rendering/ultrasoundRenderer.ts');

const {
  classifySliceStructures,
  extractStructureContours,
  renderOverlayContours,
  hitTestSliceStructure,
} = await import('../../src/rendering/overlayRenderer.ts');

const {
  placeDeclutteredLabels,
  ExamModeController,
  scoreExamAttempt,
} = await import('../../src/rendering/labelRenderer.ts');

const {
  evaluatePresetSweep,
  getBrachialPlexusTrajectory,
  evaluateMultiPresetTrajectory,
  GuidedSweepSession,
} = await import('../../src/education/guidedSweeps.ts');

/* -------------------------------------------------------------------------- */
/* 1. Material Properties                                                     */
/* -------------------------------------------------------------------------- */
test('materialProperties: per-category, per-structure overrides, and rigid bone mask', () => {
  const clavicle = mechanicalPropertiesFor('bone', 'clavicle');
  assert.equal(clavicle.isRigidBone, true);
  assert.equal(clavicle.rigidMask, 1);
  assert.equal(clavicle.compressibility, 0);
  assert.equal(clavicle.fasciaSlidingCoeff, 0);
  assert.equal(isRigidBoneCategory('bone', 'rib1'), true);

  const ijv = mechanicalPropertiesFor('vein', 'ijv');
  assert.equal(ijv.isRigidBone, false);
  assert.equal(ijv.rigidMask, 0);
  assert.ok(ijv.venousCompliance >= 0.95, `expected high IJV compliance, got ${ijv.venousCompliance}`);
  assert.ok(ijv.compressibility >= 0.90);

  const cca = mechanicalPropertiesFor('artery', 'cca');
  assert.ok(cca.arterialPulsatility >= 0.90);
  assert.ok(cca.venousCompliance < 0.15);

  const fascia = mechanicalPropertiesForCategory('fascia');
  assert.ok(fascia.fasciaSlidingCoeff >= 0.80);

  const table = buildMechanicalTable([
    { id: 'clavicle', category: 'bone' },
    { id: 'ijv', category: 'vein' },
    { id: 'cca', category: 'artery' },
  ]);
  assert.equal(table.length, 4 * MECHANICAL_TABLE_STRIDE);
  assert.equal(table[1 * MECHANICAL_TABLE_STRIDE + 5], 1); // clavicle rigidMask
  assert.equal(table[2 * MECHANICAL_TABLE_STRIDE + 5], 0); // ijv rigidMask
});

/* -------------------------------------------------------------------------- */
/* 2. Physiological Motion                                                    */
/* -------------------------------------------------------------------------- */
test('physiologicalMotion: deterministic breath/cardiac/venous computation and user toggles', () => {
  assert.ok(Math.abs(evaluateRespirationWaveform(0)) < 1e-9);
  assert.ok(Math.abs(evaluateRespirationWaveform(0.45) - 1.0) < 1e-6);
  assert.ok(evaluateArterialPulseWaveform(0.16) > 0.95);
  assert.equal(evaluateVenousCollapseFromIndentation(0), 0);
  assert.ok(evaluateVenousCollapseFromIndentation(0.010) > 0.65);

  const phase = {
    respirationCycle: 0.45,
    respirationHz: 0.22,
    cardiacCycle: 0.16,
    cardiacHz: 1.15,
    elapsedSimSec: 4.2,
    paused: false,
    timeScale: 1.0,
  };
  const activeA = computePhysiologicalMotion(phase, {}, 0.008, 'neck_bp');
  const activeB = computePhysiologicalMotion(phase, {}, 0.008, 'neck_bp');
  assert.deepEqual(activeA, activeB);
  assert.ok(activeA.pleuralSlideMm > 1.5);
  assert.ok(activeA.arterialPulse01 > 0.95);
  assert.ok(activeA.venousCollapse01 > 0.5);

  const disabled = computePhysiologicalMotion(
    phase,
    { respirationEnabled: false, cardiacPulseEnabled: false, veinCompressionEnabled: false },
    0.008,
    'neck_bp',
  );
  assert.equal(disabled.pleuralSlideMm, 0);
  assert.equal(disabled.chestWallLiftMm, 0);
  assert.equal(disabled.arterialPulse01, 0);
  assert.equal(disabled.venousCollapse01, 0);
  assert.deepEqual(disabled.uniforms, { uRespPhase: 0, uArteryPulse: 0, uVeinCompress: 0 });
});

/* -------------------------------------------------------------------------- */
/* 3. Contact Solver                                                          */
/* -------------------------------------------------------------------------- */
test('contactSolver: FSM states, heel-toe asymmetry, curved footprint, and geometric indentation only', () => {
  const linearProfile = {
    id: 'linear',
    label: 'Linear L12-5',
    centreFrequencyMHz: 10,
    fractionalBandwidth: 0.65,
    elementPitchM: 0.00025,
    elementCount: 192,
    apertureWidthM: 0.048,
    radiusOfCurvatureM: 0,
    sectorHalfAngleRad: 0,
    transmitFocusM: 0.022,
    receiveFNumber: 2.0,
    elevationFocusM: 0.020,
    elevationApertureM: 0.010,
    pulseCycles: 2,
    steeringAnglesDeg: [-10, 0, 10],
    apodisation: 'hann',
    dynamicRangeDb: 60,
    defaultDepthM: 0.045,
  };
  const flatSkin = createPlaneSkinSampler([0, 0, 0], [0, 0, 1]);
  const solver = new FiniteFootprintContactSolver();

  // 1) FREE_SPACE (floating 10 mm above skin)
  const free = solver.step({
    faceOriginM: [0, 0, 0.010],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: linearProfile,
    skinSampler: flatSkin,
  });
  assert.equal(free.state, 'FREE_SPACE');
  assert.equal(free.contactAreaFrac, 0);
  assert.equal(free.couplingQuality, 0);
  assert.equal(free.indentationM, 0);
  assert.equal('forceN' in free, false, 'must never claim Newtons from pose');
  assert.equal('newtons' in free, false, 'must never claim Newtons from pose');

  // 2) INITIAL_CONTACT (light touch at z=0 with 0.1 mm indentation)
  const init = solver.step({
    faceOriginM: [0, 0, -0.0001],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: linearProfile,
    skinSampler: flatSkin,
  });
  assert.equal(init.state, 'INITIAL_CONTACT');
  assert.ok(init.contactAreaFrac > 0.5);
  assert.ok(init.indentationM < 0.0003);

  // 3) FULL_CONTACT (pressed 6 mm flat into skin, with slight tangential shift)
  const full = solver.step({
    faceOriginM: [0.004, 0, -0.006],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: linearProfile,
    skinSampler: flatSkin,
  });
  assert.equal(full.state, 'FULL_CONTACT');
  assert.equal(full.contactAreaFrac, 1);
  assert.ok(Math.abs(full.indentationM - 0.006) < 1e-6);
  assert.ok(Math.abs(full.heelToeAngleDeg) < 1e-4);
  assert.ok(Math.abs(full.leftContactFrac - full.rightContactFrac) < 1e-6);
  assert.ok(Math.abs(full.tangentialSlideM - 0.004) < 1e-4);
  assert.ok(full.couplingQuality > 0.95);

  // 4) PARTIAL_CONTACT (heel-toe rock by +25 deg lifting left edge off skin)
  const rad25 = (25 * Math.PI) / 180;
  const rockLat = [Math.cos(rad25), 0, -Math.sin(rad25)];
  const rockBeam = [-Math.sin(rad25), 0, -Math.cos(rad25)];
  const partial = solver.step({
    faceOriginM: [0.004, 0, -0.003],
    latDir: rockLat,
    beamDir: rockBeam,
    transducer: linearProfile,
    skinSampler: flatSkin,
  });
  assert.equal(partial.state, 'PARTIAL_CONTACT');
  assert.ok(partial.contactAreaFrac > 0.2 && partial.contactAreaFrac < 0.85);
  assert.ok(Math.abs(partial.heelToeAngleDeg - 25) < 0.1);
  assert.ok(partial.rightContactFrac > partial.leftContactFrac + 0.3);

  // 5) LIFT_OFF (pull off skin after contact)
  const liftoff = solver.step({
    faceOriginM: [0.004, 0, 0.012],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: linearProfile,
    skinSampler: flatSkin,
  });
  assert.equal(liftoff.state, 'LIFT_OFF');
  assert.equal(liftoff.contactAreaFrac, 0);

  // Next frame still in air -> FREE_SPACE
  const backFree = solver.step({
    faceOriginM: [0.004, 0, 0.015],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: linearProfile,
    skinSampler: flatSkin,
  });
  assert.equal(backFree.state, 'FREE_SPACE');

  // Curved neck skin sampler produces partial contact on a flat linear probe pressed 2 mm
  const curvedNeck = createCurvedSkinSampler([0, 0, -0.055], 0.055, [0, 1, 0]);
  const curvedRes = solveFootprintContact({
    faceOriginM: [0, 0, -0.002],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: linearProfile,
    skinSampler: curvedNeck,
  });
  assert.equal(curvedRes.state, 'PARTIAL_CONTACT');
  assert.ok(curvedRes.contactAreaFrac > 0.25 && curvedRes.contactAreaFrac < 0.85);
});

/* -------------------------------------------------------------------------- */
/* 4. Deformation Field                                                       */
/* -------------------------------------------------------------------------- */
test('deformationField: unload identity, bone mask, vein collapse, Jacobian > 0.25, finite-diff match & round-trip < 0.02 mm', () => {
  const df = new DeformationField();
  const rev0 = df.getRevision();
  const unloaded = df.getState();
  assert.equal(unloaded.indentationM, 0);

  const testPts = [
    [0, 0, 0],
    [0.012, -0.008, -0.015],
    [-0.018, 0.009, -0.028],
  ];
  for (const p of testPts) {
    const fwd = forwardDeform(p, unloaded);
    const inv = inverseDeform(fwd, unloaded);
    const jac = computeDeformationJacobian(p, unloaded);
    assert.deepEqual(fwd, p, 'unloaded forwardDeform must return unchanged point');
    assert.deepEqual(inv.pointM, p, 'unloaded inverseDeform must return unchanged point');
    assert.equal(inv.residualM, 0);
    assert.equal(jac.detJ, 1);
  }

  // Meaningful update bumps deformationRevision; identical update leaves it constant
  const loaded = df.update({
    contactOriginM: [0, 0, 0],
    beamDir: [0, 0, -1],
    latDir: [1, 0, 0],
    elevDir: [0, 1, 0],
    indentationM: 0.018,
    deformRadiusM: 0.042,
    tangentialSlideVecM: [0.004, 0.001, 0],
    veinCollapse01: 0.88,
    arterialPulse01: 0.95,
    respirationExcursion01: 0.80,
    pleuralSlideM: 0.0025,
    chestWallLiftM: 0.0009,
    rigidBones: [
      { id: 'clavicle', centerM: [0, 0, -0.032], halfExtentsM: [0.024, 0.010, 0.006] },
    ],
    vessels: [
      { id: 'ijv', kind: 'vein', centerM: [0.006, 0, -0.015], axisDir: [0, 1, 0], radiusM: 0.0055, compliance: 0.98 },
      { id: 'cca', kind: 'artery', centerM: [-0.006, 0, -0.015], axisDir: [0, 1, 0], radiusM: 0.004, compliance: 0.95 },
    ],
  });
  const rev1 = df.getRevision();
  assert.ok(rev1 > rev0);
  df.update({
    contactOriginM: [0, 0, 0],
    beamDir: [0, 0, -1],
    latDir: [1, 0, 0],
    elevDir: [0, 1, 0],
    indentationM: 0.018,
    deformRadiusM: 0.042,
    tangentialSlideVecM: [0.004, 0.001, 0],
    veinCollapse01: 0.88,
    arterialPulse01: 0.95,
    respirationExcursion01: 0.80,
    pleuralSlideM: 0.0025,
    chestWallLiftM: 0.0009,
    rigidBones: loaded.rigidBones,
    vessels: loaded.vessels,
  });
  assert.equal(df.getRevision(), rev1, 'identical update must not spuriously bump revision');

  // Verify USSim uniform export keys
  const u = getDeformationUniforms(loaded);
  for (const key of [
    'uDeformOn', 'uDeformOrigin', 'uDeformDir', 'uDeformIndent',
    'uDeformRadius', 'uVeinCompress', 'uArteryPulse', 'uRespPhase',
  ]) {
    assert.ok(key in u, `missing uniform ${key}`);
  }
  assert.equal(u.uDeformOn, 1);

  // Verify rigid bone zero-displacement constraint (interior & boundary of clavicle)
  const bonePts = [
    [0, 0, -0.032],
    [0.015, 0.005, -0.028],
    [-0.020, -0.006, -0.036],
  ];
  for (const bp of bonePts) {
    const shield = evaluateBoneShieldWeight(bp, loaded);
    assert.equal(shield.weight, 0);
    const moved = forwardDeform(bp, loaded);
    assert.deepEqual(moved, bp, 'rigid bone points must have zero displacement');
  }

  // Verify analytical Jacobian matches central finite differences
  const probePt = [0.004, 0.002, -0.013];
  const { matrix: jAna } = computeDeformationJacobian(probePt, loaded);
  const eps = 1e-6;
  for (let col = 0; col < 3; col++) {
    const pPlus = [...probePt]; pPlus[col] += eps;
    const pMinus = [...probePt]; pMinus[col] -= eps;
    const fPlus = forwardDeform(pPlus, loaded);
    const fMinus = forwardDeform(pMinus, loaded);
    for (let row = 0; row < 3; row++) {
      const fd = (fPlus[row] - fMinus[row]) / (2 * eps);
      assert.ok(Math.abs(jAna[row * 3 + col] - fd) < 1e-4, `Jacobian mismatch [${row},${col}]: ana=${jAna[row * 3 + col]} vs fd=${fd}`);
    }
  }

  // Verify dense 3D grid: det(J) > 0.25 everywhere & round-trip inverse error < 0.02 mm
  let minDet = Infinity;
  let maxRoundTripMm = 0;
  for (let x = -0.03; x <= 0.03; x += 0.0075) {
    for (let y = -0.02; y <= 0.02; y += 0.01) {
      for (let z = -0.045; z <= 0.005; z += 0.005) {
        const p = [x, y, z];
        const { detJ } = computeDeformationJacobian(p, loaded);
        if (detJ < minDet) minDet = detJ;
        assert.ok(detJ > 0.25, `Jacobian foldover risk at ${p}: detJ=${detJ}`);

        const deformed = forwardDeform(p, loaded);
        const inv = inverseDeform(deformed, loaded);
        assert.equal(inv.converged, true, `inverseDeform did not converge at ${p}`);
        const errMm = Math.hypot(
          inv.pointM[0] - p[0],
          inv.pointM[1] - p[1],
          inv.pointM[2] - p[2],
        ) * 1000;
        if (errMm > maxRoundTripMm) maxRoundTripMm = errMm;
        assert.ok(errMm < 0.02, `round-trip error ${errMm} mm exceeds 0.02 mm at ${p}`);
      }
    }
  }
  assert.ok(minDet > 0.25);
  assert.ok(maxRoundTripMm < 0.02);

  // Verify vein lumen elliptical collapse (AP shrinks, lateral widens relative to center)
  const veinOnly = createDeformationState({
    contactOriginM: [0.006, 0, 0],
    beamDir: [0, 0, -1],
    latDir: [1, 0, 0],
    indentationM: 0.012,
    deformRadiusM: 0.045,
    veinCollapse01: 0.90,
    vessels: [
      { id: 'ijv', kind: 'vein', centerM: [0.006, 0, -0.015], axisDir: [0, 1, 0], radiusM: 0.005, compliance: 1.0 },
    ],
  });
  const topWall = forwardDeform([0.006, 0, -0.010], veinOnly);
  const botWall = forwardDeform([0.006, 0, -0.020], veinOnly);
  const leftWall = forwardDeform([0.001, 0, -0.015], veinOnly);
  const rightWall = forwardDeform([0.011, 0, -0.015], veinOnly);
  const apDiameter = Math.abs(topWall[2] - botWall[2]);
  const latDiameter = Math.abs(rightWall[0] - leftWall[0]);
  assert.ok(apDiameter < 0.0075, `expected collapsed AP diameter < 7.5 mm, got ${(apDiameter * 1000).toFixed(2)} mm`);
  assert.ok(latDiameter > 0.0110, `expected expanded lateral diameter > 11 mm, got ${(latDiameter * 1000).toFixed(2)} mm`);

  // Structure auto-extraction helper
  const extracted = buildBiomechanicsFeaturesFromStructures([
    { id: 'clavicle', category: 'bone', center: [0, 0, 0], min: [-0.05, -0.01, -0.02], max: [0.05, 0.01, 0.02] },
    { id: 'ijv', category: 'vein', center: [0.02, 0.05, 0.01], min: [0.015, 0, 0.005], max: [0.025, 0.10, 0.015] },
  ]);
  assert.equal(extracted.rigidBones.length, 1);
  assert.equal(extracted.vessels.length, 1);
  assert.equal(extracted.vessels[0].kind, 'vein');
});

/* -------------------------------------------------------------------------- */
/* 5. Continuous Fibre Frame, Visual Styles & 3D vs LabelMap Independence     */
/* -------------------------------------------------------------------------- */
test('anatomy & rendering: Frisvad/Duff continuity across |f.y|=0.85, 3 visual styles, and 3D/LabelMap independence', () => {
  // Check continuity across |f.y| = 0.85 where the old basis jumped by 90 deg
  const samples = [0.83, 0.849, 0.85, 0.851, 0.87].map((fy) => {
    const fx = Math.sqrt(Math.max(0, 1 - fy * fy)) * 0.7;
    const fz = Math.sqrt(Math.max(0, 1 - fy * fy - fx * fx));
    return frisvadDuffBasis([fx, fy, fz]);
  });
  for (let i = 0; i < samples.length; i++) {
    const [b1, b2, n] = samples[i];
    const dot12 = b1[0] * b2[0] + b1[1] * b2[1] + b1[2] * b2[2];
    const dot1n = b1[0] * n[0] + b1[1] * n[1] + b1[2] * n[2];
    const dot2n = b2[0] * n[0] + b2[1] * n[1] + b2[2] * n[2];
    assert.ok(Math.abs(dot12) < 1e-6);
    assert.ok(Math.abs(dot1n) < 1e-6);
    assert.ok(Math.abs(dot2n) < 1e-6);
    if (i > 0) {
      const prevB1 = samples[i - 1][0];
      const delta = Math.hypot(b1[0] - prevB1[0], b1[1] - prevB1[1], b1[2] - prevB1[2]);
      assert.ok(delta < 0.04, `basis discontinuity across |f.y|=0.85: delta=${delta}`);
    }
  }

  // Visual styles differ distinctly in roughness, saturation, clearcoat/sheen, and translucency
  const atlasMuscle = resolveStyleLook('muscle', 'atlas');
  const dissectMuscle = resolveStyleLook('muscle', 'dissection');
  const clinicalMuscle = resolveStyleLook('muscle', 'clinical');
  assert.ok(dissectMuscle.rough > atlasMuscle.rough, 'dissection muscle should be rougher/non-plastic than atlas');
  assert.ok(dissectMuscle.saturation < atlasMuscle.saturation);
  assert.ok(clinicalMuscle.saturation < dissectMuscle.saturation, 'clinical context should have lowest saturation');
  assert.ok(VISUAL_STYLE_CONFIGS.dissection.clearcoatScale < 0.25);
  assert.ok(resolveStyleLook('fascia', 'clinical').opacity < resolveStyleLook('fascia', 'atlas').opacity);

  // 3D display hiding via applyVisualStyle / AnatomicalRenderer NEVER hides LabelMap visibility
  const geom = new THREE.BoxGeometry(0.02, 0.02, 0.02);
  const mkMesh = (id, cat) => {
    const mat = new THREE.MeshPhysicalMaterial({ color: '#a3322b', roughness: 0.44 });
    mat.userData = { isOpaque: cat !== 'fascia', category: cat, uniforms: { uCap: { value: new THREE.Color() }, uStyle: { value: 0 }, uSat: { value: 1 }, uFibContrast: { value: 1 } } };
    const mesh = new THREE.Mesh(geom, mat);
    mesh.userData = { sid: id, category: cat };
    return mesh;
  };
  const mMuscle = mkMesh('scalenus_ant', 'muscle');
  const mNerve = mkMesh('bp_c5', 'nerve');
  const structures = [
    { meta: { id: 'scalenus_ant', name: 'Ant. scalene', category: 'muscle', tris: 12, center: [0, 0, 0], min: [-0.01, -0.01, -0.01], max: [0.01, 0.01, 0.01] }, mesh: mMuscle, index: 1 },
    { meta: { id: 'bp_c5', name: 'C5 root', category: 'nerve', tris: 12, center: [0, 0, 0], min: [-0.01, -0.01, -0.01], max: [0.01, 0.01, 0.01] }, mesh: mNerve, index: 2 },
  ];
  const lm = new LabelMap(structures.map((s) => ({ mesh: s.mesh, index: s.index })), 64, false);
  lm.setVisibility((m) => m.userData.sid !== 'skin');
  assert.equal(lm.isMeshEnabled(mMuscle), true);
  assert.equal(lm.isMeshEnabled(mNerve), true);

  const renderer3D = new AnatomicalRenderer('atlas');
  renderer3D.bindStructures(structures);
  renderer3D.setStyle('dissection');
  renderer3D.setLayers([{ cats: ['muscle'], on: false }, { cats: ['nerve'], on: true }]);
  assert.equal(mMuscle.visible, false, '3D muscle should be hidden');
  assert.equal(mNerve.visible, true);
  assert.equal(lm.isMeshEnabled(mMuscle), true, 'LabelMap must remain completely independent of 3D mesh hiding');

  const ringFull = computeContactRingAppearance({
    state: 'FULL_CONTACT', contactAreaFrac: 1, couplingQuality: 0.95,
    indentationM: 0.005, heelToeAngleDeg: 0, tangentialSlideM: 0, leftContactFrac: 1, rightContactFrac: 1,
  });
  const ringFree = computeContactRingAppearance({
    state: 'FREE_SPACE', contactAreaFrac: 0, couplingQuality: 0,
    indentationM: 0, heelToeAngleDeg: 0, tangentialSlideM: 0, leftContactFrac: 0, rightContactFrac: 0,
  });
  assert.ok(ringFull.opacity > ringFree.opacity);

  // UltrasoundRenderer named debug modes + uniform updates
  const fakeSim = {
    probe: { kind: 'linear', freq: 10, radius: 0, thetaMax: 0, width: 0.048, depth: 0.045, focus: 0.022 },
    tgc: 0.69,
    ifGain: 1.0,
    compoundMode: 'medium',
    common: {
      uDeformOn: { value: 0 },
      uDeformOrigin: { value: new THREE.Vector3() },
      uDeformDir: { value: new THREE.Vector3(0, 0, -1) },
      uDeformIndent: { value: 0 },
      uDeformRadius: { value: 0.04 },
      uVeinCompress: { value: 0 },
      uArteryPulse: { value: 0 },
      uRespPhase: { value: 0 },
    },
    pSri: { mat: { uniforms: { uSriStrength: { value: 1 } } } },
    pTrans: { mat: { uniforms: { uTGC: { value: 0.69 } } } },
    run: () => {},
  };
  const fakeDisplay = { mode: 0, debugMode: 0, gain: -6, dr: 60, mat: { uniforms: { uSeed: { value: 1 } } }, layout: () => {}, renderCached: () => {} };
  const usRend = new UltrasoundRenderer(fakeSim, fakeDisplay);
  usRend.setDebugMode('lamella');
  assert.equal(fakeDisplay.debugMode, DEBUG_MODE_MAP.lamella);
  assert.equal(usRend.getDebugMode(), 'lamella');
  const deformForTest = createDeformationState({
    contactOriginM: [0, 0, 0],
    beamDir: [0, 0, -1],
    indentationM: 0.010,
    deformRadiusM: 0.04,
  });
  usRend.updateUniforms({ tgc: 0.85, sri: 0.5, seed: 42, deformation: getDeformationUniforms(deformForTest) });
  assert.equal(fakeSim.tgc, 0.85);
  assert.equal(fakeSim.pSri.mat.uniforms.uSriStrength.value, 0.5);
  assert.equal(fakeDisplay.mat.uniforms.uSeed.value, 42);
  assert.equal(fakeSim.common.uDeformOn.value, 1);
});

/* -------------------------------------------------------------------------- */
/* 6. Registered Overlays, Visibility Classification, Decluttering & ExamMode */
/* -------------------------------------------------------------------------- */
test('overlayRenderer & labelRenderer: 4-class visibility, contour modes, decluttered placement & Exam Mode', () => {
  const W = 24, H = 24;
  const structs = [
    { id: 'bp_c5', name: 'C5 root', category: 'nerve', center: [-0.008, 0.015, 0], min: [-0.012, 0.011, -0.003], max: [-0.004, 0.019, 0.003] },
    { id: 'phrenic_n', name: 'Phrenic n.', category: 'nerve', center: [0.008, 0.012, 0.002], min: [0.006, 0.010, 0.0005], max: [0.010, 0.014, 0.0035] },
    { id: 'clavicle', name: 'Clavicle', category: 'bone', center: [0.012, 0.020, 0], min: [0.005, 0.016, -0.004], max: [0.020, 0.024, 0.004] },
    { id: 'subclavian_a', name: 'Subclavian a.', category: 'artery', center: [0.012, 0.036, 0], min: [0.007, 0.031, -0.004], max: [0.017, 0.041, 0.004] },
    { id: 'cca', name: 'Common carotid a.', category: 'artery', center: [-0.018, 0.022, 0.008], min: [-0.021, 0.019, 0.005], max: [-0.015, 0.025, 0.011] },
  ];
  const centralIds = new Uint16Array(W * H);
  const elevPlusIds = new Uint16Array(W * H);
  const shadowAmp = new Float32Array(W * H).fill(0.85);

  // 1) bp_c5 (index 1) solidly in central plane at top-left
  for (let j = 4; j <= 8; j++) for (let i = 3; i <= 7; i++) centralIds[j * W + i] = 1;
  // 2) phrenic_n (index 2) NOT in centralIds, only in finite elevation slice elevPlusIds
  for (let j = 4; j <= 7; j++) for (let i = 15; i <= 18; i++) elevPlusIds[j * W + i] = 2;
  // 3) clavicle (index 3) at rows 9..11, cols 14..21 casts acoustic shadow below
  for (let j = 9; j <= 11; j++) for (let i = 14; i <= 21; i++) centralIds[j * W + i] = 3;
  // 4) subclavian_a (index 4) directly beneath clavicle at rows 15..19, cols 15..20 with shadowAmp=0.02
  for (let j = 15; j <= 19; j++) {
    for (let i = 15; i <= 20; i++) {
      centralIds[j * W + i] = 4;
      shadowAmp[j * W + i] = 0.02;
    }
  }
  // 5) cca (index 5) is outside slice & elevation buffers, 5 mm off-plane -> nearby_context

  const classified = classifySliceStructures({
    width: W,
    height: H,
    structures: structs,
    centralIds,
    elevPlusIds,
    shadowAmp,
    planeFrame: {
      origin: [0, 0, 0],
      lat: [1, 0, 0],
      depth: [0, 1, 0],
      elev: [0, 0, 1],
      uMin: -0.024,
      uMax: 0.024,
      vMin: 0,
      vMax: 0.048,
    },
    nearbyElevWindowM: 0.015,
  });

  const byId = new Map(classified.map((c) => [c.id, c]));
  assert.equal(byId.get('bp_c5')?.visibilityClass, 'central_plane_visible');
  assert.equal(byId.get('phrenic_n')?.visibilityClass, 'elevational_partial');
  assert.equal(byId.get('clavicle')?.visibilityClass, 'central_plane_visible');
  assert.equal(byId.get('subclavian_a')?.visibilityClass, 'acoustically_obscured');
  assert.equal(byId.get('cca')?.visibilityClass, 'nearby_context');

  // Hit testing in plane coordinates
  const hitC5 = hitTestSliceStructure(-0.014, 0.013, centralIds, W, H, { uMin: -0.024, uMax: 0.024, vMin: 0, vMax: 0.048 }, structs);
  assert.equal(hitC5?.id, 'bp_c5');

  // Contour extraction & mock Canvas2D rendering (cleanImage, revealOnDemand, examMode, opacity, fill/outline)
  const contours = extractStructureContours(centralIds, W, H, structs);
  assert.ok((contours.get('bp_c5')?.boundaryPixels.length ?? 0) > 0);
  const mkMockCtx = () => {
    const calls = [];
    return {
      calls,
      save() {},
      restore() {},
      globalAlpha: 1,
      fillStyle: '#000',
      fillRect(x, y, w, h) { calls.push({ x, y, w, h, alpha: this.globalAlpha, fillStyle: this.fillStyle }); },
    };
  };
  const cellToCss = (i, j) => ({ x: 100 + i * 10, y: 100 + j * 10 });

  const ctxClean = mkMockCtx();
  const cleanRes = renderOverlayContours(ctxClean, classified, contours, cellToCss, { w: 10, h: 10 }, {
    contourOpacity: 0.8, contourMode: 'both', cleanImage: true, examMode: false, revealOnDemand: false,
  });
  assert.equal(cleanRes.suppressedBy, 'clean_image');
  assert.equal(ctxClean.calls.length, 0);

  const ctxExam = mkMockCtx();
  const examRes = renderOverlayContours(ctxExam, classified, contours, cellToCss, { w: 10, h: 10 }, {
    contourOpacity: 0.8, contourMode: 'outline', cleanImage: false, examMode: true, examRevealed: false, revealOnDemand: false,
  });
  assert.equal(examRes.suppressedBy, 'exam_mode');
  assert.equal(ctxExam.calls.length, 0);

  const ctxRev = mkMockCtx();
  const revRes = renderOverlayContours(ctxRev, classified, contours, cellToCss, { w: 10, h: 10 }, {
    contourOpacity: 0.5, contourMode: 'fill', cleanImage: false, examMode: false, revealOnDemand: true, revealedIds: ['bp_c5'],
  });
  assert.deepEqual(revRes.renderedIds, ['bp_c5']);
  assert.ok(ctxRev.calls.length > 0);
  assert.ok(Math.abs(ctxRev.calls[0].alpha - 0.5 * 0.34) < 1e-6);

  // Decluttered label placement: zero overlapping label bounding boxes even with clustered anchors
  const labelItems = [
    { id: 'bp_c5', text: 'C5 root', ax: 0.0, ay: 0.020, color: '#ffd84a', priority: 10, visibilityClass: 'central_plane_visible' },
    { id: 'bp_c6', text: 'C6 root', ax: 0.001, ay: 0.021, color: '#ffd84a', priority: 9, visibilityClass: 'central_plane_visible' },
    { id: 'bp_c7', text: 'C7 root', ax: 0.002, ay: 0.022, color: '#ffd84a', priority: 8, visibilityClass: 'central_plane_visible' },
    { id: 'scalenus_ant', text: 'Ant. scalene', ax: -0.002, ay: 0.019, color: '#ffb1a1', priority: 7, visibilityClass: 'central_plane_visible' },
    { id: 'phrenic_n', text: 'Phrenic n.', ax: 0.003, ay: 0.018, color: '#ffd84a', priority: 7, visibilityClass: 'elevational_partial' },
  ];
  const layout = {
    widthPx: 640,
    heightPx: 480,
    planeToCss: (u, v) => ({ x: 320 + u * 8000, y: 80 + v * 8000 }),
  };

  const placedRes = placeDeclutteredLabels(labelItems, layout, {
    cleanImage: false, examMode: false, revealOnDemand: false,
  });
  assert.equal(placedRes.labelsVisible, true);
  assert.equal(placedRes.placed.length, 5);
  for (let a = 0; a < placedRes.placed.length; a++) {
    for (let b = a + 1; b < placedRes.placed.length; b++) {
      const ba = placedRes.placed[a].box;
      const bb = placedRes.placed[b].box;
      const ov = !(ba.x + ba.w < bb.x || bb.x + bb.w < ba.x || ba.y + ba.h < bb.y || bb.y + bb.h < ba.y);
      assert.equal(ov, false, `labels ${placedRes.placed[a].id} and ${placedRes.placed[b].id} overlapped!`);
    }
  }

  // Exam mode suppresses labels & captions until submitted/revealed, then scores accurately
  const examCtrl = new ExamModeController();
  examCtrl.startExam(['bp_c5', 'subclavian_a'], ['phrenic_n']);
  assert.equal(examCtrl.areLabelsAndCaptionsHidden(), true);
  const suppressedLabels = placeDeclutteredLabels(labelItems, layout, {
    cleanImage: false, examMode: examCtrl.isActive(), examRevealed: examCtrl.isRevealed(), revealOnDemand: false,
  });
  assert.equal(suppressedLabels.labelsVisible, false);
  assert.equal(suppressedLabels.captionVisible, false);
  assert.equal(suppressedLabels.placed.length, 0);

  examCtrl.selectStructure('bp_c5');
  examCtrl.selectStructure('phrenic_n'); // conditional bonus
  const report = examCtrl.submitAndReveal(classified);
  assert.equal(examCtrl.areLabelsAndCaptionsHidden(), false);
  assert.equal(report.hitsRequiredCount, 1);
  assert.deepEqual(report.missedRequiredIds, ['subclavian_a']);
  assert.deepEqual(report.obscuredRequiredIds, ['subclavian_a']);
  assert.equal(report.scorePct, 50);

  const revealedAfterSubmit = placeDeclutteredLabels(labelItems, layout, {
    cleanImage: false, examMode: examCtrl.isActive(), examRevealed: examCtrl.isRevealed(), revealOnDemand: false,
  });
  assert.equal(revealedAfterSubmit.labelsVisible, true);
  assert.equal(revealedAfterSubmit.captionVisible, true);

  const perfect = scoreExamAttempt({
    requiredTargets: ['bp_c5', 'bp_c6'],
    selectedIds: ['bp_c5', 'bp_c6'],
  });
  assert.equal(perfect.scorePct, 100);
});

/* -------------------------------------------------------------------------- */
/* 7. Guided Sweeps & Continuous Multi-Preset Brachial Plexus Trajectory      */
/* -------------------------------------------------------------------------- */
test('guidedSweeps: fractional interpolation, shortest-arc yaw, continuous ISB->STB->SCB->CCB->AXB, clavicle shadow & exact scrubbing', () => {
  // 1) Fractional interpolation (no Math.round quantization) + shortest-arc yaw wrap
  const steps = [
    { t: 0.0, slide: 0, shift: -26, rotate: 170, tilt: 0, rock: 0, note: 'step 0' },
    { t: 1.0, slide: 11, shift: 0, rotate: -170, tilt: 7.5, rock: -5.5, note: 'step 1' },
  ];
  const s25 = evaluatePresetSweep(steps, 0.25, 'right', { interpolation: 'linear' });
  assert.ok(Math.abs(s25.slideMm - 2.75) < 1e-9, `must preserve fractional slide 2.75, got ${s25.slideMm}`);
  assert.ok(Math.abs(s25.tiltDeg - 1.875) < 1e-9);
  assert.ok(Math.abs(s25.rockDeg - (-1.375)) < 1e-9);
  assert.ok(Math.abs(s25.rotateDeg - 175) < 1e-9, `shortest-arc yaw at t=0.25 should be 175, got ${s25.rotateDeg}`);

  const s50 = evaluatePresetSweep(steps, 0.5, 'right', { interpolation: 'hermite' });
  assert.ok(Math.abs(Math.abs(s50.rotateDeg) - 180) < 1e-6, 'shortest-arc midpoint crosses +/-180, not 0');

  // 2) Continuous Brachial Plexus trajectory ISB -> STB -> SCB -> CCB -> AXB
  const traj = getBrachialPlexusTrajectory();
  assert.deepEqual(traj.presetSequence, ['isb', 'stb', 'scb', 'ccb', 'axb']);
  assert.equal(traj.waypoints.length, 5);

  // Verify exact waypoint endpoints & clear windows at each preset
  for (const wp of traj.waypoints) {
    const sample = evaluateMultiPresetTrajectory(traj, wp.t, 'right');
    assert.equal(sample.activePresetId, wp.presetId);
    for (let k = 0; k < 3; k++) {
      assert.ok(Math.abs(sample.anchorLocalM[k] - wp.anchorLocalM[k]) < 1e-9);
      assert.ok(Math.abs(sample.beam[k] - wp.beam[k]) < 1e-6);
      assert.ok(Math.abs(sample.lat[k] - wp.lat[k]) < 1e-6);
    }
    assert.equal(sample.acousticWindow.status, 'clear', `preset ${wp.presetId} should have clear acoustic window`);
  }

  // Verify smooth spatial continuity across the whole trajectory (no jumps > 3 mm per dt=0.005)
  let prevSample = evaluateMultiPresetTrajectory(traj, 0, 'right');
  let sawClavicleObstruction = false;
  for (let i = 1; i <= 200; i++) {
    const t = i / 200;
    const cur = evaluateMultiPresetTrajectory(traj, t, 'right');
    const stepDist = Math.hypot(
      cur.anchorLocalM[0] - prevSample.anchorLocalM[0],
      cur.anchorLocalM[1] - prevSample.anchorLocalM[1],
      cur.anchorLocalM[2] - prevSample.anchorLocalM[2],
    );
    assert.ok(stepDist < 0.0035, `spatial jump ${stepDist} m too large at t=${t}`);
    const dotBeam = cur.beam[0] * prevSample.beam[0] + cur.beam[1] * prevSample.beam[1] + cur.beam[2] * prevSample.beam[2];
    assert.ok(dotBeam > 0.995, `beam angle jump too sharp at t=${t}: dot=${dotBeam}`);

    if (cur.fromPresetId === 'scb' && cur.toPresetId === 'ccb' && cur.acousticWindow.status === 'clavicle_obstructed') {
      sawClavicleObstruction = true;
      assert.equal(cur.acousticWindow.obstructedBy, 'clavicle');
      assert.ok(cur.acousticWindow.annotation.toLowerCase().includes('clavicle'));
    }
    prevSample = cur;
  }
  assert.equal(sawClavicleObstruction, true, 'expected clavicle acoustic obstruction during SCB -> CCB crossing');

  // Verify bidirectional scrubbing returns bitwise-identical pose when returning to any timestamp
  const session = new GuidedSweepSession(traj, 'right');
  const tCheck = 0.3731;
  const firstVisit = session.scrubTo(tCheck);
  session.play(1);
  for (let s = 0; s < 5; s++) session.step(0.5);
  session.reverse();
  for (let s = 0; s < 3; s++) session.step(0.2);
  session.jumpToPreset('axb');
  session.jumpToPreset('isb');
  const returnVisit = session.scrubTo(tCheck);
  assert.deepEqual(returnVisit, firstVisit, 'returning to timestamp t must produce bitwise-identical pose');

  // Left-side laterality mirroring keeps orthonormal right-handed frame
  const leftSample = evaluateMultiPresetTrajectory(traj, 0.62, 'left');
  const rightSample = evaluateMultiPresetTrajectory(traj, 0.62, 'right');
  assert.ok(Math.abs(leftSample.anchorLocalM[0] + rightSample.anchorLocalM[0]) < 1e-12);
  assert.equal(leftSample.acousticWindow.status, rightSample.acousticWindow.status);
});

/* -------------------------------------------------------------------------- */
/* 8. Convex Footprint, smoothElevDiff & All 34 Preset Sweeps Verification    */
/* -------------------------------------------------------------------------- */
test('integration edge cases: convex probe curvature contact, smoothElevDiff classification & all 34 preset sweeps', () => {
  // Convex probe pressed 2 mm onto flat skin loses peripheral edge contact due to probe curvature
  const convexProfile = {
    kind: 'convex',
    freq: 4.0,
    radius: 0.05,
    thetaMax: 0.5,
    width: 0.05,
    depth: 0.065,
    focus: 0.042,
  };
  const flatSkin = createPlaneSkinSampler([0, 0, 0], [0, 0, 1]);
  const convexPartial = solveFootprintContact({
    faceOriginM: [0, 0, -0.002],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: convexProfile,
    skinSampler: flatSkin,
  });
  assert.equal(convexPartial.state, 'PARTIAL_CONTACT');
  assert.ok(convexPartial.contactAreaFrac > 0.35 && convexPartial.contactAreaFrac < 0.85);
  assert.ok(Math.abs(convexPartial.leftContactFrac - convexPartial.rightContactFrac) < 1e-6);

  // Convex probe pressed 7 mm achieves full contact
  const convexFull = solveFootprintContact({
    faceOriginM: [0, 0, -0.007],
    latDir: [1, 0, 0],
    beamDir: [0, 0, -1],
    transducer: convexProfile,
    skinSampler: flatSkin,
  });
  assert.equal(convexFull.state, 'FULL_CONTACT');
  assert.ok(convexFull.contactAreaFrac >= 0.85);

  // smoothElevDiff fallback path classifies grazing structure as elevational_partial
  const W = 12, H = 12;
  const cIds = new Uint16Array(W * H);
  const sDiff = new Float32Array(W * H);
  for (let j = 4; j <= 5; j++) {
    for (let i = 4; i <= 5; i++) {
      cIds[j * W + i] = 1;
      sDiff[j * W + i] = 0.45; // high elevation difference in tSmooth1.w
    }
  }
  const cls = classifySliceStructures({
    width: W,
    height: H,
    structures: [{ id: 'suprascap_n', name: 'Suprascapular n.', category: 'nerve', center: [0, 0, 0], min: [-0.002, -0.002, -0.002], max: [0.002, 0.002, 0.002] }],
    centralIds: cIds,
    smoothElevDiff: sDiff,
  });
  assert.equal(cls[0]?.visibilityClass, 'elevational_partial');

  // Outline vs fill mode + adjustable contour opacity
  const contours = extractStructureContours(cIds, W, H, [{ id: 'suprascap_n' }]);
  const outlineCalls = [];
  const mockCtx = {
    save() {}, restore() {}, globalAlpha: 1, fillStyle: '#000',
    fillRect(x, y, w, h) { outlineCalls.push({ alpha: this.globalAlpha, x, y, w, h }); },
  };
  renderOverlayContours(mockCtx, cls, contours, (i, j) => ({ x: i * 10, y: j * 10 }), { w: 10, h: 10 }, {
    contourOpacity: 0.4, contourMode: 'outline', cleanImage: false, examMode: false, revealOnDemand: false,
  });
  assert.ok(outlineCalls.length > 0);
  assert.ok(Math.abs(outlineCalls[0].alpha - 0.4 * 0.72) < 1e-6);

  // Validate all 38 presets in presets_manifest.json evaluate cleanly with exact reverse-scrubbing identity
  const manifest = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'src/education/presets_manifest.json'), 'utf8'));
  assert.equal(manifest.presets.length, 38);
  for (const p of manifest.presets) {
    const a = evaluatePresetSweep(p.sweep, 0.37, 'right');
    const b = evaluatePresetSweep(p.sweep, 0.81, 'right');
    const aBack = evaluatePresetSweep(p.sweep, 0.37, 'right');
    for (const val of [a.slideMm, a.shiftMm, a.rotateDeg, a.tiltDeg, a.rockDeg, b.slideMm, b.rotateDeg]) {
      assert.ok(Number.isFinite(val), `non-finite sweep output in preset ${p.id}`);
    }
    assert.deepEqual(aBack, a, `non-reversible sweep in preset ${p.id}`);
  }
});

