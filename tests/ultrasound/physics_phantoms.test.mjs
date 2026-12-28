import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { registerHooks } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {
  MODEL,
  TISSUE_TABLE_W,
  TISSUE_TABLE_ROWS,
  TISSUE_TABLE_FLOATS,
  tissueFor,
  resolvePrimitiveType,
  resolveVesselKind,
  encodeHalfFloatId,
  decodeHalfFloatId,
  buildTissueTable,
  buildImmutableTissueTable,
  hashTissueTable,
  cloneTissueTable,
} from '../../src/anatomy/tissueProperties.ts';

import {
  TRANSDUCER_PROFILES,
  axialSigmaM,
  axialFwhmM,
  focalLateralSigmaM,
  latSigmaM,
  latFwhmM,
  rayleighRangeM,
  elevationSigmaM,
  scatterCellMm,
} from '../../src/ultrasound/transducers.ts';

import {
  THEORETICAL_RAYLEIGH_SNR,
  THEORETICAL_RAYLEIGH_SKEWNESS,
  cnoise3,
  evaluateHomogeneousSpeckleField,
  computeSpeckleStats,
  estimateSpeckleAutocorrelationSize,
} from '../../src/ultrasound/scatterers.ts';

import {
  fresnelIntensityReflection,
  fresnelIntensityTransmission,
  evaluateInterfaceBoundary,
  thinFasciaLayerResponse,
} from '../../src/ultrasound/interfaces.ts';

import {
  evaluateThreeBandTgcDb,
  posteriorEnhancementDb,
  simulateAxialBeamPropagation,
} from '../../src/ultrasound/propagation.ts';

import {
  getCompoundingSchedule,
  powerMeanCompound,
  effectiveCompoundingCount,
} from '../../src/ultrasound/beamforming.ts';

import {
  computePleuralALineDepths,
  pleuralALineAmplitude,
  pleuralSlidingOffsetMm,
  lateralEdgeShadowLossDb,
  veinCompressionRatio,
  arterialPulseStrain,
  acousticCouplingWeight,
} from '../../src/ultrasound/artefacts.ts';

import {
  clinicalGrayscaleLut,
  envelopeToDisplayGray,
  inverseGrayToDb,
  sriStructureTensorStep,
} from '../../src/ultrasound/postProcessing.ts';

import {
  planeToBeam,
  beamToPlane,
  computeViewportLayout,
  pxToPlaneCss,
  planeToCss,
  bilinearSampleBeam,
} from '../../src/ultrasound/scanConversion.ts';

import {
  DEFAULT_APPEARANCE_ADAPTER_METADATA,
  NO_OP_APPEARANCE_ADAPTER,
} from '../../src/ultrasound/mlAdapter.ts';

import {
  evaluateHomogeneousSpecklePhantom,
  evaluatePointTargetPsfPhantom,
  evaluateAngledInterfacePhantom,
  evaluateFluidCystPhantom,
  evaluateAttenuationTgcPhantom,
  evaluateBoneAndPleuraPhantom,
} from '../../src/ultrasound/phantoms.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../..');

const PHYSICS_OPS = {
  axialSigmaM,
  latSigmaM,
  scatterCellMm,
  evaluateHomogeneousSpeckleField,
  computeSpeckleStats,
  estimateSpeckleAutocorrelationSize,
  evaluateInterfaceBoundary,
  simulateAxialBeamPropagation,
  posteriorEnhancementDb,
  computePleuralALineDepths,
  pleuralALineAmplitude,
  envelopeToDisplayGray,
};

function loadManifest(relPath) {
  return JSON.parse(fs.readFileSync(path.join(REPO_ROOT, relPath), 'utf8'));
}

test('R01: Immutable hashed tissue tables & USSim private working buffer across ISB -> FEM -> ISB', async () => {
  const neckManifest = loadManifest('public/models/neck_bp_v1_manifest.json');
  const hipManifest = loadManifest('public/models/hip_v2_manifest.json');
  const bpC5Idx = neckManifest.structures.findIndex((s) => s.id === 'bp_c5');
  assert.ok(bpC5Idx >= 0, 'neck_bp manifest must contain bp_c5');
  const bpC5Id = bpC5Idx + 1;
  assert.ok(bpC5Id >= 170 && bpC5Id < TISSUE_TABLE_W, `Unexpected bpC5Id=${bpC5Id}`);

  const neckImmut = buildImmutableTissueTable(neckManifest.structures);
  const hipImmut = buildImmutableTissueTable(hipManifest.structures);
  assert.ok(neckImmut.hash.startsWith('fnv1a64:'));
  assert.notEqual(neckImmut.hash, hipImmut.hash);
  assert.equal(neckImmut.verifyIntegrity(), true);

  const neckCopyA = buildTissueTable(neckManifest.structures);
  const neckCopyB = buildTissueTable(neckManifest.structures);
  assert.notEqual(neckCopyA, neckCopyB);
  assert.equal(hashTissueTable(neckCopyA), neckImmut.hash);

  const hipBuf = buildTissueTable(hipManifest.structures);
  const neckFreshSnapshot = cloneTissueTable(neckCopyA);

  // Register synchronous TS extension resolver hook so Node strip-types can also load USSim & USDisplay directly
  const hookHandle = registerHooks({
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

  const { USSim } = await import('../../src/usSim.ts');
  const { USDisplay, DEBUG_MODES } = await import('../../src/display.ts');
  const mockLabel = { rtA: { textures: [null, null] }, rtB: { textures: [null, null] } };
  const sim = new USSim(neckCopyA, mockLabel, mockLabel);

  // Verify USSim does NOT alias caller's buffer
  assert.notEqual(sim.tissueTex.image.data, neckCopyA);
  assert.equal(sim.getTissueTableHash(), neckImmut.hash);

  // Switch ISB (180 structs) -> FEM (154 structs) -> ISB
  sim.updatePod(hipBuf, mockLabel, mockLabel);
  assert.equal(sim.getTissueTableHash(), hipImmut.hash);

  // Caller's cached neckCopyA must be 100% untouched (0 changed floats, bp_c5 row 0 intact)
  let changedFloats = 0;
  for (let i = 0; i < TISSUE_TABLE_FLOATS; i++) {
    if (neckCopyA[i] !== neckFreshSnapshot[i]) changedFloats++;
  }
  const c5Off = bpC5Id * 4;
  const c5Row0 = Array.from(neckCopyA.slice(c5Off, c5Off + 4));
  assert.equal(changedFloats, 0, `Expected 0 corrupted floats in caller buffer, got ${changedFloats}`);
  assert.deepEqual(c5Row0.map((x) => Number(x.toFixed(4))), [0.017, 13, 0.85, 14]);

  // Tail slots beyond hip structure count (155..4095) in USSim's working buffer must be zeroed
  const workingAfterHip = sim.getTissueWorkingBufferCopy();
  for (let row = 0; row < TISSUE_TABLE_ROWS; row++) {
    for (let id = hipManifest.structures.length + 1; id < TISSUE_TABLE_W; id++) {
      const o = (row * TISSUE_TABLE_W + id) * 4;
      assert.equal(workingAfterHip[o], 0);
      assert.equal(workingAfterHip[o + 1], 0);
      assert.equal(workingAfterHip[o + 2], 0);
      assert.equal(workingAfterHip[o + 3], 0);
    }
  }

  // Switch back to ISB and verify exact bit-for-bit restoration
  sim.updatePod(neckCopyA, mockLabel, mockLabel);
  assert.equal(sim.getTissueTableHash(), neckImmut.hash);

  // Verify shader setter hooks & USDisplay debug modes 0..9 + dispose()
  sim.setThreeBandTgc(-2, 0, 5);
  sim.setSriStrength(0.8);
  sim.setRandomSeed(42);
  sim.setCoupling(0.4, 1.0, 0.9);
  sim.setDeformation({ enabled: true, origin: [0, 0, 0], dir: [0, 0, -1], indentM: 0.004, radiusM: 0.02, veinCompress: 0.6 });
  sim.setPhysiologicalPhase({ respirationCycle: 0.25, cardiacCycle: 0.16 });
  assert.equal(sim.tgcNear, -2);
  assert.equal(sim.tgcFar, 5);
  assert.equal(sim.sriStrength, 0.8);
  assert.equal(sim.randomSeed, 42);
  assert.equal(sim.common.uCouplingLeft.value, 0.4);
  assert.equal(sim.common.uDeformIndent.value, 0.004);
  assert.equal(sim.common.uVeinCompress.value, 0.6);
  assert.ok(sim.common.uArteryPulse.value > 0.04);

  const disp = new USDisplay(sim);
  disp.setElecNoise(false);
  disp.setSeed(77);
  disp.setContourOverlayAlpha(0.35);
  disp.setDebugMode('normals');
  assert.equal(disp.debugMode, DEBUG_MODES.normals);
  assert.equal(disp.debugMode, 7);
  disp.setDebugMode('scatter');
  assert.equal(disp.debugMode, 8);
  disp.setDebugMode('envelope');
  assert.equal(disp.debugMode, 9);
  disp.dispose();
  sim.dispose();
  if (typeof hookHandle?.deregister === 'function') hookHandle.deregister();

  console.log(`[R01] changed_floats=${changedFloats}/${TISSUE_TABLE_FLOATS}, bp_c5_row0=${JSON.stringify(c5Row0)}, neckHash=${neckImmut.hash}, hipHash=${hipImmut.hash}`);
});

test('Nerve hierarchy differentiation: roots vs transitional trunks vs peripheral nerves vs small sensory', () => {
  const neck = loadManifest('public/models/neck_bp_v1_manifest.json');
  const hip = loadManifest('public/models/hip_v2_manifest.json');
  const byId = (m, id) => tissueFor(m.structures.find((s) => s.id === id));

  const rootC5 = byId(neck, 'bp_c5');
  const trunkSup = byId(neck, 'bp_sup_trunk');
  const cordLat = byId(neck, 'bp_lat_cord');
  const medianN = byId(neck, 'median_n');
  const fnArt = byId(hip, 'fn_art_1');

  assert.equal(rootC5.model, MODEL.ROOT);
  assert.equal(trunkSup.model, MODEL.NERVE);
  assert.equal(cordLat.model, MODEL.NERVE);
  assert.ok(rootC5.echo < trunkSup.echo, 'roots should be much more hypoechoic than trunks');
  assert.ok(trunkSup.echo < cordLat.echo, 'transitional trunks should be darker than peripheral cords');
  assert.ok(trunkSup.cell > cordLat.cell, 'transitional trunks have coarser oligofascicular cells than cords');
  assert.ok(fnArt.bgain < medianN.bgain && fnArt.echo < medianN.echo, 'small articular sensory branches are subtler than major peripheral nerves');
});

test('Homogeneous Speckle Phantom: Rayleigh SNR ~ 1.913, skewness, speckle size & 0.2mm continuity', () => {
  const linRes = evaluateHomogeneousSpecklePhantom(TRANSDUCER_PROFILES.linear, PHYSICS_OPS);
  const convRes = evaluateHomogeneousSpecklePhantom(TRANSDUCER_PROFILES.convex, PHYSICS_OPS);

  console.log(
    `[Speckle linear] SNR=${linRes.stats.snr.toFixed(4)} (theory=${THEORETICAL_RAYLEIGH_SNR.toFixed(4)}), ` +
    `skew=${linRes.stats.skewness.toFixed(3)} (theory=${THEORETICAL_RAYLEIGH_SKEWNESS.toFixed(3)}), ` +
    `cell=${linRes.autocorr.lateralFwhmMm.toFixed(3)}x${linRes.autocorr.axialFwhmMm.toFixed(3)}mm (AR=${linRes.autocorr.aspectRatio.toFixed(2)})`,
  );
  console.log(
    `[Speckle convex] SNR=${convRes.stats.snr.toFixed(4)}, ` +
    `cell=${convRes.autocorr.lateralFwhmMm.toFixed(3)}x${convRes.autocorr.axialFwhmMm.toFixed(3)}mm (AR=${convRes.autocorr.aspectRatio.toFixed(2)})`,
  );

  assert.ok(Math.abs(linRes.stats.snr - THEORETICAL_RAYLEIGH_SNR) < 0.18, `Linear Rayleigh SNR out of range: ${linRes.stats.snr}`);
  assert.ok(Math.abs(convRes.stats.snr - THEORETICAL_RAYLEIGH_SNR) < 0.22, `Convex Rayleigh SNR out of range: ${convRes.stats.snr}`);
  assert.ok(linRes.stats.skewness > 0.40, `Expected positive Rayleigh skewness, got ${linRes.stats.skewness}`);
  assert.ok(linRes.autocorr.aspectRatio > convRes.autocorr.aspectRatio, 'Linear speckle AR should exceed convex speckle AR');

  // 0.2 mm lateral shift continuity NCC > 0.65
  const fieldA = evaluateHomogeneousSpeckleField({
    nx: 96, nz: 128, dxMm: 0.107, dzMm: 0.044,
    scatCellMm: scatterCellMm(TRANSDUCER_PROFILES.linear),
    sigmaLatMm: linRes.sigmaLatMm, sigmaAxMm: linRes.sigmaAxMm,
    baseAmp: 0.05, offsetMm: [10.0, 20.0, 30.0],
  }).env;
  const fieldB = evaluateHomogeneousSpeckleField({
    nx: 96, nz: 128, dxMm: 0.107, dzMm: 0.044,
    scatCellMm: scatterCellMm(TRANSDUCER_PROFILES.linear),
    sigmaLatMm: linRes.sigmaLatMm, sigmaAxMm: linRes.sigmaAxMm,
    baseAmp: 0.05, offsetMm: [10.2, 20.0, 30.0],
  }).env;
  let ma = 0, mb = 0;
  for (let i = 0; i < fieldA.length; i++) { ma += fieldA[i]; mb += fieldB[i]; }
  ma /= fieldA.length; mb /= fieldB.length;
  let cov = 0, va = 0, vb = 0;
  for (let i = 0; i < fieldA.length; i++) {
    const da = fieldA[i] - ma, db = fieldB[i] - mb;
    cov += da * db; va += da * da; vb += db * db;
  }
  const ncc = cov / Math.sqrt(va * vb);
  console.log(`[Speckle continuity] 0.2mm shift NCC=${ncc.toFixed(4)}`);
  assert.ok(ncc > 0.65, `0.2mm shift NCC too low: ${ncc}`);

  // Seed reproducibility & variation
  const [c0x, c0y] = cnoise3(12.3, 45.6, 7.8, 0, 0);
  const [c0x2, c0y2] = cnoise3(12.3, 45.6, 7.8, 0, 0);
  const [c1x, c1y] = cnoise3(12.3, 45.6, 7.8, 0, 1);
  assert.equal(c0x, c0x2);
  assert.equal(c0y, c0y2);
  assert.notEqual(c0x, c1x);
});

test('Point-Target PSF Phantom across depths: focal waist sharpness & frequency scaling', () => {
  const lin = TRANSDUCER_PROFILES.linear;
  const hockey = TRANSDUCER_PROFILES.hockey;
  const convex = TRANSDUCER_PROFILES.convex;

  const linPsf = evaluatePointTargetPsfPhantom(lin, [0.008, lin.transmitFocusM, 0.040], PHYSICS_OPS);
  const hockPsf = evaluatePointTargetPsfPhantom(hockey, [hockey.transmitFocusM], PHYSICS_OPS);
  const convPsf = evaluatePointTargetPsfPhantom(convex, [convex.transmitFocusM], PHYSICS_OPS);

  for (const m of linPsf) {
    console.log(
      `[PSF linear @ ${(m.depthM * 1000).toFixed(1)}mm] latFWHM=${m.measuredLatFwhmMm.toFixed(3)}mm (theory ${m.theoreticalLatFwhmMm.toFixed(3)}mm), ` +
      `axFWHM=${m.measuredAxFwhmMm.toFixed(3)}mm`,
    );
    assert.ok(Math.abs(m.measuredLatFwhmMm - m.theoreticalLatFwhmMm) < 0.04);
    assert.ok(Math.abs(m.measuredAxFwhmMm - m.theoreticalAxFwhmMm) < 0.03);
  }
  assert.ok(linPsf[1].measuredLatFwhmMm < linPsf[0].measuredLatFwhmMm, 'Focus must be narrower than near-field');
  assert.ok(linPsf[1].measuredLatFwhmMm < linPsf[2].measuredLatFwhmMm, 'Focus must be narrower than far-field');

  assert.ok(
    hockPsf[0].measuredLatFwhmMm < linPsf[1].measuredLatFwhmMm &&
    linPsf[1].measuredLatFwhmMm < convPsf[0].measuredLatFwhmMm,
    'Higher frequency + finer pitch probes must yield tighter lateral focal FWHM',
  );
  assert.ok(
    axialFwhmM(hockey) < axialFwhmM(lin) && axialFwhmM(lin) < axialFwhmM(convex),
    'Axial FWHM must improve strictly with frequency',
  );
  console.log(
    `[PSF focal comparison] hockey=${hockPsf[0].measuredLatFwhmMm.toFixed(3)}mm, linear=${linPsf[1].measuredLatFwhmMm.toFixed(3)}mm, convex=${convPsf[0].measuredLatFwhmMm.toFixed(3)}mm`,
  );
  assert.ok(rayleighRangeM(lin) > 0.01 && elevationSigmaM(lin, lin.elevationFocusM) > 0);
});

test('Angled Specular Interface & Fibre Anisotropy Phantom', () => {
  // Fresnel energy conservation
  const rI = fresnelIntensityReflection(1.42, 1.94);
  const tI = fresnelIntensityTransmission(1.42, 1.94);
  assert.ok(Math.abs(rI + tI - 1.0) < 1e-12);

  // Thin-fascia Fabry-Perot response (sub-quarter-wave 30 um membrane + half-wave destructive node)
  const thinLow = thinFasciaLayerResponse({ zHostMRayl: 1.55, zLayerMRayl: 1.90, thicknessM: 0.00003, freqMHz: 4.0, cosIncidence: 1.0 });
  const thinHigh = thinFasciaLayerResponse({ zHostMRayl: 1.55, zLayerMRayl: 1.90, thicknessM: 0.00003, freqMHz: 10.0, cosIncidence: 1.0 });
  const thinHalfWave = thinFasciaLayerResponse({ zHostMRayl: 1.55, zLayerMRayl: 1.90, thicknessM: 0.000081, freqMHz: 10.0, cosIncidence: 1.0 });
  assert.ok(thinHigh.reflectionMag > thinLow.reflectionMag);
  assert.ok(thinHalfWave.reflectionMag < thinHigh.reflectionMag);

  const res = evaluateAngledInterfacePhantom([0, 15, 30, 45, 60], PHYSICS_OPS);
  for (const r of res) {
    console.log(`[Anisotropy ${r.angleDeg}deg] echoAmp=${r.echoAmp.toFixed(4)}, drop=${r.anisotropyDropDb.toFixed(2)} dB`);
  }
  assert.ok(res[1].echoAmp < res[0].echoAmp);
  assert.ok(res[2].echoAmp < res[1].echoAmp);
  assert.ok(res[3].echoAmp < res[2].echoAmp);
  assert.ok(res[4].echoAmp < res[3].echoAmp);
  assert.ok(res[3].anisotropyDropDb >= 7.0, `Expected >=7 dB drop at 45 deg, got ${res[3].anisotropyDropDb.toFixed(2)} dB`);
  assert.ok(res[4].anisotropyDropDb >= 12.0, `Expected >=12 dB drop at 60 deg, got ${res[4].anisotropyDropDb.toFixed(2)} dB`);
});

test('Fluid Cyst / Vessel Phantom: CNR & Posterior Acoustic Enhancement', () => {
  const res = evaluateFluidCystPhantom(TRANSDUCER_PROFILES.linear, PHYSICS_OPS);
  console.log(
    `[Fluid Cyst] contrast=${res.contrastDb.toFixed(2)} dB, CNR_env=${res.cnrEnv.toFixed(2)}, CNR_gray=${res.cnrGray.toFixed(2)}, ` +
    `postEnhancement=${res.posteriorEnhancementDb.toFixed(2)} dB (theory=${res.theoreticalEnhancementDb.toFixed(2)} dB)`,
  );
  assert.ok(res.contrastDb >= 25.0, `Cyst contrast too low: ${res.contrastDb}`);
  assert.ok(res.cnrEnv >= 1.5, `Envelope CNR too low: ${res.cnrEnv}`);
  assert.ok(res.cnrGray >= 2.5, `Display gray CNR too low: ${res.cnrGray}`);
  assert.ok(res.posteriorEnhancementDb >= 2.0, `Posterior enhancement too low: ${res.posteriorEnhancementDb}`);
});

test('Attenuation & 3-Band TGC Slope Calibration Phantom', () => {
  const res = evaluateAttenuationTgcPhantom(10.0, 0.76, PHYSICS_OPS);
  console.log(
    `[Atten/TGC @ 10MHz] expectedSlope=${res.expectedSlopeDbPerCm.toFixed(3)} dB/cm, ` +
    `measuredSlope=${res.measuredUncompensatedSlopeDbPerCm.toFixed(3)} dB/cm, ` +
    `uncompSpread=${res.uncompensatedSpreadDb.toFixed(2)} dB, compSpread=${res.compensatedSpreadDb.toFixed(2)} dB, ` +
    `farBandBoost=${res.threeBandFarBoostDb.toFixed(2)} dB`,
  );
  assert.ok(Math.abs(res.measuredUncompensatedSlopeDbPerCm - res.expectedSlopeDbPerCm) < 0.15);
  assert.ok(res.uncompensatedSpreadDb > 60.0);
  assert.ok(res.compensatedSpreadDb < 0.8);
  assert.ok(Math.abs(res.threeBandFarBoostDb - 6.0) < 0.25);

  // Partition of unity for 3-band TGC
  for (const d of [0, 0.005, 0.015, 0.030, 0.045]) {
    assert.ok(Math.abs(evaluateThreeBandTgcDb(d, 0.045, { nearDb: 4, midDb: 4, farDb: 4 }) - 4.0) < 1e-9);
  }
});

test('Bone Shadow, Pleural A-Lines, Compounding, Scan Conversion & Physiology/Coupling Models', () => {
  const bp = evaluateBoneAndPleuraPhantom(10.0, PHYSICS_OPS);
  console.log(
    `[Bone/Pleura] boneShadowDrop=${bp.boneShadowDropDb.toFixed(2)} dB, ` +
    `expectedALines=${bp.expectedALineDepthsM.map((x) => (x * 1000).toFixed(1)).join('/')}mm, ` +
    `detectedALines=${bp.detectedALineDepthsM.map((x) => (x * 1000).toFixed(1)).join('/')}mm`,
  );
  assert.ok(bp.boneShadowDropDb > 20.0);
  assert.equal(bp.expectedALineDepthsM.length, 3);
  assert.equal(bp.detectedALineDepthsM.length, 3);
  for (let i = 0; i < 3; i++) {
    assert.ok(Math.abs(bp.detectedALineDepthsM[i] - bp.expectedALineDepthsM[i]) < 0.0003);
  }
  assert.ok(bp.aLineAmplitudes[0] > bp.aLineAmplitudes[1] && bp.aLineAmplitudes[1] > bp.aLineAmplitudes[2]);

  // Compounding speckle variance reduction
  const highSched = getCompoundingSchedule('linear', 'high');
  const medSched = getCompoundingSchedule('linear', 'medium');
  assert.ok(effectiveCompoundingCount(highSched.map((s) => s.weight)) > 4.0);
  assert.ok(effectiveCompoundingCount(medSched.map((s) => s.weight)) > 2.5);
  const compVal = powerMeanCompound([0.4, 0.6, 0.5, 0.7, 0.55], highSched.map((s) => s.weight));
  assert.ok(compVal > 0.45 && compVal < 0.60);

  // Scan conversion round-trip & bilinear sampling
  for (const profile of [TRANSDUCER_PROFILES.linear, TRANSDUCER_PROFILES.convex]) {
    const layout = computeViewportLayout(640, 720, profile);
    const css = planeToCss(0.006, 0.024, layout);
    const back = pxToPlaneCss(css.x, css.y, layout);
    assert.ok(Math.abs(back.uM - 0.006) < 1e-9);
    assert.ok(Math.abs(back.vM - 0.024) < 1e-9);

    const b = planeToBeam(0.005, 0.022, profile);
    assert.equal(b.inside, true);
    const pBack = beamToPlane(b.s, b.t * profile.defaultDepthM, profile, 0);
    assert.ok(Math.hypot(pBack.uM - 0.005, pBack.vM - 0.022) < 1e-6);
  }
  const bil = bilinearSampleBeam([0, 1, 2, 3], 2, 2, 0.5, 0.5);
  assert.ok(Math.abs(bil - 1.5) < 1e-9);

  // LUT round-trip inversion + SRI + artefacts + ML adapter
  const gray = clinicalGrayscaleLut(0.55);
  const gFromEnv = envelopeToDisplayGray({ envelope: 0.08, freqMHz: 10, depthCm: 2.0, gainDb: -6, dynamicRangeDb: 60 });
  const invDb = inverseGrayToDb(gFromEnv, -6, 60);
  assert.ok(Math.abs(invDb - 20 * Math.log10(0.08)) < 1e-5);
  assert.ok(gray > 0.1 && gray < 0.992);
  const N = 200;
  let prevLut = clinicalGrayscaleLut(0);
  for (let i = 1; i <= N; i++) {
    const gCurr = i / N;
    const gPrev = (i - 1) / N;
    const curLut = clinicalGrayscaleLut(gCurr);
    assert.ok(curLut > prevLut, `LUT not strictly monotonic at g=${gCurr}`);
    if (gPrev >= 0.05 && gCurr <= 0.95) {
      const slope = (curLut - prevLut) / (1 / N);
      assert.ok(slope > 0.20, `LUT slope floor violation at g=${gCurr}: slope=${slope}`);
    }
    if (gPrev >= 0.12 && gCurr <= 0.88) {
      const slope = (curLut - prevLut) / (1 / N);
      assert.ok(slope > 0.45, `LUT mid-toe plateau at g=${gCurr}: slope=${slope}`);
    }
    prevLut = curLut;
  }
  const gV5 = envelopeToDisplayGray({ envelope: 0.08, freqMHz: 10, depthCm: 2.0, gainDb: -6, dynamicRangeDb: 46, acousticsV5: true });
  const invDbV5 = inverseGrayToDb(gV5, -6 + 10.5, 46);
  assert.ok(Math.abs(invDbV5 - 20 * Math.log10(0.08)) < 1e-5);

  const sriIn = new Float64Array(32 * 32).fill(0.5);
  sriIn[16 * 32 + 16] = 1.2;
  const sriBypass = sriStructureTensorStep(sriIn, 32, 32, 0.0001, 0.00005, 0);
  const sriActive = sriStructureTensorStep(sriIn, 32, 32, 0.0001, 0.00005, 1.0);
  assert.equal(sriBypass[16 * 32 + 16], 1.2);
  assert.ok(sriActive[16 * 32 + 16] < 1.2);

  assert.ok(Math.abs(pleuralSlidingOffsetMm(0.25) - 6.5) < 1e-9);
  assert.ok(lateralEdgeShadowLossDb(0.1, 1.0, true) > lateralEdgeShadowLossDb(0.1, 1.0, false));
  assert.ok(veinCompressionRatio(8, 10) > 0.45);
  assert.ok(arterialPulseStrain(0.16) > 0.05 && arterialPulseStrain(0.85) < 0);
  assert.equal(acousticCouplingWeight(0.1, 0.0, 1.0, 1.0), 0);
  assert.equal(acousticCouplingWeight(0.8, 0.0, 1.0, 1.0), 1);

  assert.equal(DEFAULT_APPEARANCE_ADAPTER_METADATA.enabled, false);
  assert.equal(DEFAULT_APPEARANCE_ADAPTER_METADATA.status, 'no_licensed_corpus_loaded');
  const mlIn = new Float32Array([0.1, 0.2, 0.3]);
  const mlOut = NO_OP_APPEARANCE_ADAPTER.applyBoundedResidual({
    width: 3, height: 1, envelope: mlIn, tissueIds: new Uint16Array([1, 2, 3]),
  });
  assert.deepEqual(Array.from(mlOut), Array.from(mlIn));
  assert.notEqual(mlOut, mlIn);
});

async function withTsExtensionHook(fn) {
  const hookHandle = registerHooks({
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
    return await fn();
  } finally {
    if (typeof hookHandle?.deregister === 'function') hookHandle.deregister();
  }
}

test('v5 Acoustics: ?acoustics=v4|v5 switch, evalVessel wall/lumen/shadow/enhancement, evalFasciaV5 & evalMuscleV5', async () => {
  await withTsExtensionHook(async () => {
    const {
      USSim,
      resolveAcousticsMode,
      evalVesselAcousticModel,
      evalFasciaAcousticModel,
      evalMuscleAcousticModel,
    } = await import('../../src/usSim.ts');
    const { USDisplay } = await import('../../src/display.ts');

    assert.equal(resolveAcousticsMode(''), 'v5');
    assert.equal(resolveAcousticsMode('?preset=isb'), 'v5');
    assert.equal(resolveAcousticsMode('?acoustics=v4'), 'v4');
    assert.equal(resolveAcousticsMode('?preset=fem&acoustics=V4'), 'v4');
    assert.equal(resolveAcousticsMode('?acoustics=v5'), 'v5');

    const neckManifest = loadManifest('public/models/neck_bp_v1_manifest.json');
    const neckBuf = buildTissueTable(neckManifest.structures);
    const mockLabel = { rtA: { textures: [null, null] }, rtB: { textures: [null, null] } };
    const sim = new USSim(neckBuf, mockLabel, mockLabel);

    assert.equal(sim.getAcousticsMode(), 'v5');
    assert.equal(sim.common.uAcousticsV5.value, 1);
    sim.setAcousticsMode('v4');
    assert.equal(sim.getAcousticsMode(), 'v4');
    assert.equal(sim.common.uAcousticsV5.value, 0);
    sim.setAcousticsMode('v5');
    assert.equal(sim.getAcousticsMode(), 'v5');
    assert.equal(sim.common.uAcousticsV5.value, 1);

    const shaders = sim.getShaderSources();
    assert.ok(shaders.tissueField.includes('void evalVessel('));
    assert.ok(shaders.tissueField.includes('void evalFasciaV5('));
    assert.ok(shaders.tissueField.includes('void evalMuscleV5('));
    assert.ok(shaders.tissueField.includes('if (isV5)'));
    assert.ok(shaders.scatter.includes('uAcousticsV5 > 0.5'));
    assert.ok(shaders.transmit.includes('sumFluidCm'));

    // evalVessel: perpendicular wall vs blood lumen (>25 dB contrast) and lateral grazing refraction shadow
    const artPerpWall = evalVesselAcousticModel({ isArtery: true, wallDistMm: 0.14, cosWall: 1.0, fluidPathCm: 0.8, freqMHz: 10 });
    const artLumen = evalVesselAcousticModel({ isArtery: true, wallDistMm: 2.2, cosWall: 1.0, fluidPathCm: 0.8, freqMHz: 10 });
    const veinPerpWall = evalVesselAcousticModel({ isArtery: false, wallDistMm: 0.14, cosWall: 1.0, fluidPathCm: 0.8, freqMHz: 10 });
    const artGrazing = evalVesselAcousticModel({ isArtery: true, wallDistMm: 0.14, cosWall: 0.08, gradMagPerMm: 1.2, fluidPathCm: 0.8, freqMHz: 10 });

    const wallVsLumenDb = 20 * Math.log10(Math.max(artPerpWall.baseAmp, 1e-7) / Math.max(artLumen.baseAmp, 1e-7));
    assert.ok(wallVsLumenDb >= 35.0, `Expected arterial wall >> lumen (>=35 dB), got ${wallVsLumenDb.toFixed(1)} dB`);
    assert.ok(artPerpWall.baseAmp > veinPerpWall.baseAmp, 'Arterial wall should be thicker/brighter than venous wall');
    assert.ok(artGrazing.lamAmp < artPerpWall.lamAmp * 0.15, 'Grazing lateral vessel wall should drop specular lamella');
    assert.ok(artGrazing.edgeShadowDb > 2.5, `Expected grazing edge refraction shadow, got ${artGrazing.edgeShadowDb.toFixed(2)} dB`);
    assert.ok(artLumen.posteriorEnhancementDb >= 5.0, 'Fluid lumen should produce proportional posterior enhancement in v5');

    // evalFasciaV5: perpendicular specular interface vs oblique anisotropy
    const fPerp = evalFasciaAcousticModel({ wallDistMm: 0.12, cosIncidence: 1.0 });
    const fObl = evalFasciaAcousticModel({ wallDistMm: 0.12, cosIncidence: 0.20 });
    assert.ok(fPerp.lamAmp > fObl.lamAmp * 4.0, 'Fascia lamella must exhibit crisp incidence anisotropy');
    assert.ok(fPerp.m > fObl.m * 1.8, 'Fascia amplitude must attenuate cleanly at oblique incidence');

    // evalMuscleV5: 3D pennation angle fib incidence anisotropy
    const mPerp = evalMuscleAcousticModel({ beamDir: [0, 0, -1], fibreDir: [1, 0, 0] });
    const mObl45 = evalMuscleAcousticModel({ beamDir: [0, 0, -1], fibreDir: [1, 0, -1] });
    const mParallel = evalMuscleAcousticModel({ beamDir: [0, 0, -1], fibreDir: [0, 0, -1] });
    assert.ok(mPerp.m > mObl45.m && mObl45.m > mParallel.m, 'Muscle echo must decrease strictly as beam aligns with 3D fibre');
    assert.ok(mPerp.lamAmp > mParallel.lamAmp * 2.5, 'Muscle perimysium lamella must attenuate along parallel fibres');

    // Display ANAT_FS biomechanical sync verification
    const disp = new USDisplay(sim);
    const anatSrc = disp.getAnatShaderSource();
    const anatUniforms = disp.getAnatMaterial().uniforms;
    assert.ok(anatSrc.includes('inverseDeformWorld('), 'ANAT_FS must include inverseDeformWorld');
    assert.ok(anatSrc.includes('tContext'), 'ANAT_FS must sample tContext');
    assert.ok(anatSrc.includes('tSlice0'), 'ANAT_FS must sample tSlice0 for vessel wall rings');
    assert.equal(anatUniforms.uDeformOn, sim.common.uDeformOn);
    assert.equal(anatUniforms.uDeformIndent, sim.common.uDeformIndent);
    assert.equal(anatUniforms.uArteryPulse, sim.common.uArteryPulse);
    assert.equal(anatUniforms.uVeinCompress, sim.common.uVeinCompress);
    assert.equal(anatUniforms.tContext.value, sim.rtContext.texture);

    const v0 = sim.getVisualSyncVersion();
    sim.setDeformation({ enabled: true, indentM: 0.008 });
    assert.ok(sim.getVisualSyncVersion() > v0, 'setDeformation must advance visualSyncVersion');
    disp.dispose();
    sim.dispose();
  });
});

test('v5 Local Acoustic Field: curve spline calibre, wavelength resolution threshold, query & 404 fallback', async () => {
  await withTsExtensionHook(async () => {
    const {
      parseNeurovascularCurvesPayload,
      loadNeurovascularCurves,
      evalLocalCurveCalibre,
      computeAcousticResolutionThresholds,
      isAcousticallyResolved,
      querySubResolutionBranches,
      clearNeurovascularCurvesCache,
    } = await import('../../src/anatomy/localAcousticField.ts');

    // Graceful HTTP 404 degradation when ?modelsBase=/baseline_v4_models lacks neurovascular_curves_v5.json
    clearNeurovascularCurvesCache();
    const missingDs = await loadNeurovascularCurves('/baseline_v4_models', async (url) => {
      assert.equal(url, '/baseline_v4_models/neurovascular_curves_v5.json');
      return { ok: false, status: 404, json: async () => ({}) };
    });
    assert.equal(missingDs.allCurves.length, 0);

    // Wavelength resolution physics across 4 MHz vs 10 MHz vs 13 MHz
    const th4 = computeAcousticResolutionThresholds(4.0);
    const th13 = computeAcousticResolutionThresholds(13.0);
    assert.ok(th4.thresholdMm > th13.thresholdMm, '13 MHz probe must resolve finer calibres than 4 MHz probe');
    const branch05mmAt4 = isAcousticallyResolved(0.50, 4.0);
    const branch05mmAt13 = isAcousticallyResolved(0.50, 13.0);
    assert.equal(branch05mmAt4.resolvedOnBMode, false);
    assert.equal(branch05mmAt4.subResolutionAnatomical, true);
    assert.equal(branch05mmAt13.resolvedOnBMode, true);
    assert.equal(branch05mmAt13.subResolutionAnatomical, false);

    // Parse curve dataset and test spline interpolation + probe vicinity query
    const ds = parseNeurovascularCurvesPayload({
      schemaVersion: '5.0.0',
      units: 'm',
      curves: [
        {
          id: 'fn_art_1',
          region: 'hip',
          name: 'Femoral nerve articular branch 1',
          category: 'articular_nerve',
          coordinateSpace: 'whole_body_m',
          pointsM: [
            [-0.08, -0.14, 0.020],
            [-0.08, -0.14, 0.000],
            [-0.08, -0.14, -0.020],
          ],
          radiiMm: [0.32, 0.24, 0.16],
        },
        {
          id: 'fa',
          region: 'hip',
          name: 'Femoral artery',
          category: 'artery',
          coordinateSpace: 'whole_body_m',
          pointsM: [
            [-0.07, -0.14, 0.020],
            [-0.07, -0.14, 0.000],
            [-0.07, -0.14, -0.020],
          ],
          radiiMm: [3.6, 3.5, 3.4],
        },
      ],
    });

    const midCal = evalLocalCurveCalibre(ds.curvesByRegion.hip[0], 0.5);
    assert.ok(Math.abs(midCal.radiusMm - 0.24) < 1e-6);
    assert.ok(Math.abs(midCal.positionM[2] - 0.0) < 1e-6);
    assert.ok(Math.abs(Math.hypot(...midCal.tangent) - 1) < 1e-6);

    const hitsAt4MHz = querySubResolutionBranches(
      'hip',
      {
        origin: [-0.075, -0.14, 0.025],
        lat: [1, 0, 0],
        depth: [0, 0, -1],
        elev: [0, 1, 0],
      },
      0.024,
      0.050,
      4.0,
      { dataset: ds },
    );
    assert.equal(hitsAt4MHz.length, 2);
    const fineHit = hitsAt4MHz.find((h) => h.id === 'fn_art_1');
    const mainArt = hitsAt4MHz.find((h) => h.id === 'fa');
    assert.ok(fineHit && mainArt);
    assert.equal(fineHit.resolvedOnBMode, false);
    assert.equal(fineHit.subResolutionAnatomical, true);
    assert.ok(Math.abs(fineHit.radiusMm - 0.24) < 0.02);
    assert.equal(mainArt.resolvedOnBMode, true);
    assert.equal(mainArt.subResolutionAnatomical, false);

    // At 13 MHz, the 0.48 mm diameter articular branch crosses into resolvedOnBMode
    const hitsAt13MHz = querySubResolutionBranches(
      'hip',
      {
        origin: [-0.075, -0.14, 0.025],
        lat: [1, 0, 0],
        depth: [0, 0, -1],
        elev: [0, 1, 0],
      },
      0.024,
      0.050,
      13.0,
      { dataset: ds },
    );
    const fineHit13 = hitsAt13MHz.find((h) => h.id === 'fn_art_1');
    assert.equal(fineHit13.resolvedOnBMode, true);
  });
});

test('v5 ?modelsBase= validation, 3D-only Fine Branch Emphasis, and Mandibular V3 label disambiguation', async () => {
  await withTsExtensionHook(async () => {
    const {
      validateModelsBase,
      getModelsBaseOverride,
      resolveModelsUrl,
      loadJsonAsset,
    } = await import('../../src/anatomy/anatomyLoader.ts');
    const {
      DEFAULT_BRANCH_EMPHASIS_MM,
      isBranchEmphasisCategory,
      setBranchEmphasisMm,
      getBranchEmphasisMm,
      createAnatomyMaterial,
    } = await import('../../src/anatomy.ts');
    const {
      HEAD_FACE_V3_LABEL_OVERRIDES,
      resolveStructureDisplayLabel,
      validatePresetManifestCompleteness,
    } = await import('../../src/education/presets.ts');

    // ?modelsBase= security validation
    assert.equal(validateModelsBase('/baseline_v4_models'), '/baseline_v4_models');
    assert.equal(validateModelsBase('/baseline_v4_models/'), '/baseline_v4_models');
    assert.equal(validateModelsBase('/models'), '/models');
    assert.equal(validateModelsBase('baseline_v4_models'), null);
    assert.equal(validateModelsBase('//evil.example/models'), null);
    assert.equal(validateModelsBase('https://evil.example/models'), null);
    assert.equal(validateModelsBase('/models/../etc'), null);
    assert.equal(validateModelsBase('javascript:alert(1)'), null);
    assert.equal(getModelsBaseOverride('?preset=isb&modelsBase=/baseline_v4_models'), '/baseline_v4_models');
    assert.equal(getModelsBaseOverride('?modelsBase=//evil.com/x'), null);
    assert.equal(resolveModelsUrl('models/neck_bp_v1.glb', '/baseline_v4_models'), '/baseline_v4_models/neck_bp_v1.glb');
    assert.equal(resolveModelsUrl('/mock.json', '/baseline_v4_models'), '/mock.json');

    let fetchedUrl = '';
    await loadJsonAsset('models/hip_v2_manifest.json', async (u) => {
      fetchedUrl = u;
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    }, '/baseline_v4_models');
    assert.equal(fetchedUrl, '/baseline_v4_models/hip_v2_manifest.json');

    // Decoupled 3D-only Fine Branch Emphasis
    assert.equal(DEFAULT_BRANCH_EMPHASIS_MM, 0.35);
    assert.equal(isBranchEmphasisCategory('nerve'), true);
    assert.equal(isBranchEmphasisCategory('articular_nerve'), true);
    assert.equal(isBranchEmphasisCategory('artery'), true);
    assert.equal(isBranchEmphasisCategory('vein'), true);
    assert.equal(isBranchEmphasisCategory('muscle'), false);
    assert.equal(isBranchEmphasisCategory('bone'), false);
    assert.equal(isBranchEmphasisCategory('fascia'), false);

    const nerveMat = createAnatomyMaterial('nerve');
    const arteryMat = createAnatomyMaterial('artery');
    const muscleMat = createAnatomyMaterial('muscle');
    assert.equal(nerveMat.userData.uniforms.uBranchMask.value, 1);
    assert.equal(arteryMat.userData.uniforms.uBranchMask.value, 1);
    assert.equal(muscleMat.userData.uniforms.uBranchMask.value, 0);

    setBranchEmphasisMm(0.95);
    assert.equal(getBranchEmphasisMm(), 0.95);
    assert.equal(nerveMat.userData.uniforms.uBranchEmphasisMm.value, 0.95);
    assert.equal(arteryMat.userData.uniforms.uBranchEmphasisMm.value, 0.95);
    assert.equal(muscleMat.userData.uniforms.uBranchMask.value, 0);
    setBranchEmphasisMm(DEFAULT_BRANCH_EMPHASIS_MM);
    nerveMat.dispose();
    arteryMat.dispose();
    muscleMat.dispose();

    // Disambiguated Mandibular n. (V3) labels while keeping preset target IDs intact
    assert.notEqual(HEAD_FACE_V3_LABEL_OVERRIDES.mandibular_ant_n, HEAD_FACE_V3_LABEL_OVERRIDES.mandibular_post_n);
    assert.equal(resolveStructureDisplayLabel('mandibular_ant_n'), 'Mandibular n. (V3 ant.)');
    assert.equal(resolveStructureDisplayLabel('mandibular_post_n'), 'Mandibular n. (V3 post.)');
    assert.equal(validatePresetManifestCompleteness().ok, true);
  });
});

test('12. Shipped neurovascular_curves_v5.json: 7-region multi-spline calibre & sub-resolution query', async () => {
  await withTsExtensionHook(async () => {
    const {
      parseNeurovascularCurvesPayload,
      querySubResolutionBranches,
    } = await import('../../src/anatomy/localAcousticField.ts');

    const jsonPath = path.resolve(process.cwd(), 'public/models/neurovascular_curves_v5.json');
    const raw = JSON.parse(fs.readFileSync(jsonPath, 'utf8'));
    const dataset = parseNeurovascularCurvesPayload(raw, '/models/neurovascular_curves_v5.json');

    for (const region of ['head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'hip', 'lower_limb', 'upper_limb']) {
      assert.ok((dataset.curvesByRegion[region]?.length ?? 0) > 0, `Expected curves in ${region}`);
    }
    assert.ok(dataset.allCurves.length >= 300, `Expected >= 300 spline records, got ${dataset.allCurves.length}`);

    const byKey = (reg, id) => (dataset.curvesByRegion[reg] ?? []).filter((c) => c.id === id);
    const span = (recs) => {
      const allR = recs.flatMap((r) => r.radiiMm);
      return Math.max(...allR) - Math.min(...allR);
    };

    assert.ok(span(byKey('head_face', 'facial_a')) > 0.3, 'facial_a should preserve variable radii (~1.0-1.4 mm)');
    assert.ok(span(byKey('neck_bp', 'brachial_a')) > 0.3, 'brachial_a should preserve variable radii (~2.1-2.5 mm)');
    assert.ok(span(byKey('lower_limb', 'post_tibial_a')) > 1.5, 'post_tibial_a should preserve 1.0-3.0 mm span');

    const facialN = byKey('head_face', 'facial_n');
    assert.ok(facialN.length >= 2, `facial_n should expand multiple splines, got ${facialN.length}`);
    const saphHip = byKey('hip', 'saphenous');
    const saphLeg = byKey('lower_limb', 'saphenous_n');
    assert.ok(saphHip.length >= 1 && saphLeg.length >= 2, 'saphenous / saphenous_n must be present across seam');
    assert.ok(Math.min(...saphLeg.flatMap((r) => r.radiiMm)) < 0.6, 'distal saphenous branch < 0.6 mm radius');

    // Query transverse slice crossing facial_n in pod-local coordinates
    const target = facialN[0];
    const midPt = target.pointsM[Math.floor(target.pointsM.length / 2)];
    const prevPt = target.pointsM[Math.max(0, Math.floor(target.pointsM.length / 2) - 1)];
    const tang = [midPt[0] - prevPt[0], midPt[1] - prevPt[1], midPt[2] - prevPt[2]];
    const tlen = Math.hypot(tang[0], tang[1], tang[2]) || 1;
    const elev = [tang[0] / tlen, tang[1] / tlen, tang[2] / tlen];
    const ref = Math.abs(elev[2]) < 0.9 ? [0, 0, -1] : [1, 0, 0];
    const lat = [elev[1] * ref[2] - elev[2] * ref[1], elev[2] * ref[0] - elev[0] * ref[2], elev[0] * ref[1] - elev[1] * ref[0]];
    const lLen = Math.hypot(lat[0], lat[1], lat[2]) || 1;
    const latU = [lat[0] / lLen, lat[1] / lLen, lat[2] / lLen];
    const beam = [latU[1] * elev[2] - latU[2] * elev[1], latU[2] * elev[0] - latU[0] * elev[2], latU[0] * elev[1] - latU[1] * elev[0]];
    const origin = [midPt[0] - beam[0] * 0.015, midPt[1] - beam[1] * 0.015, midPt[2] - beam[2] * 0.015];
    const hits = querySubResolutionBranches('head_face', { origin, lat: latU, depth: beam, elev }, 0.03, 0.05, 10, {
      dataset,
      frameInPodLocal: true,
      elevToleranceM: 0.004,
    });
    assert.ok(hits.some((h) => h.id === 'facial_n'), 'facial_n should be detected by localAcousticField query');
    const fineHit = hits.find((h) => h.id === 'facial_n');
    assert.equal(typeof fineHit.resolvedOnBMode, 'boolean');
    assert.equal(fineHit.subResolutionAnatomical, !fineHit.resolvedOnBMode);
  });
});

test('ARCH-3D Phase 1: 4096-ID tiled R01, lossless signed-float16 IDs 0..4095, vesselKind, sheetLabel crossing & AnalyticTubeFieldPacker', async () => {
  const THREE = await import('three');
  const { PRIMITIVE_CODE, VESSEL_KIND_CODE } = await import('../../src/core/contracts.ts');

  assert.equal(TISSUE_TABLE_W, 4096);
  assert.equal(TISSUE_TABLE_ROWS, 5);
  assert.equal(TISSUE_TABLE_FLOATS, 4096 * 5 * 4);

  // Lossless signed-float16 roundtrip for every integer 0..4095 + tiled 1024x20 identity
  for (let id = 0; id < 4096; id++) {
    const enc = encodeHalfFloatId(id);
    const hf = THREE.DataUtils.toHalfFloat(enc);
    const back = THREE.DataUtils.fromHalfFloat(hf);
    assert.equal(decodeHalfFloatId(back), id, `float16 roundtrip failed for id=${id}`);
    assert.equal(decodeHalfFloatId(id), id, `decodeHalfFloatId should be idempotent on unsigned id=${id}`);
    for (let row = 0; row < TISSUE_TABLE_ROWS; row++) {
      const tx = id & 1023;
      const ty = row * 4 + (id >> 10);
      assert.equal(ty * 1024 + tx, row * 4096 + id);
      assert.ok(tx >= 0 && tx < 1024 && ty >= 0 && ty < 20);
    }
  }

  // Row-4 metadata & explicit vesselKind (including heart chambers = 'none')
  const synthetic = [
    { id: 'heart_lv', name: 'LV', category: 'blood', tris: 10, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] },
    { id: 'cca', name: 'CCA', category: 'artery', tris: 10, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] },
    { id: 'hepatic_portal_v', name: 'Portal V', category: 'vein', tris: 10, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0] },
    { id: 'fascia_s', name: 'Fascia S', category: 'fascia', tris: 10, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0], primitiveType: 'acoustic_sheet', sheetThicknessMm: 0.20, sheetAnisotropy: 0.90 },
    { id: 'tiny_n', name: 'Tiny N', category: 'nerve', tris: 10, center: [0, 0, 0], min: [0, 0, 0], max: [0, 0, 0], primitiveType: 'analytic_tube' },
  ];
  assert.equal(resolveVesselKind(synthetic[0], tissueFor(synthetic[0])), 'none');
  assert.equal(resolveVesselKind(synthetic[1], tissueFor(synthetic[1])), 'artery');
  assert.equal(resolveVesselKind(synthetic[2], tissueFor(synthetic[2])), 'vein');
  assert.equal(resolvePrimitiveType(synthetic[3]), 'acoustic_sheet');
  assert.equal(resolvePrimitiveType(synthetic[4]), 'analytic_tube');

  const tbl = buildTissueTable(synthetic);
  const row4 = (id) => {
    const o = (4 * TISSUE_TABLE_W + id) * 4;
    return [tbl[o], tbl[o + 1], tbl[o + 2], tbl[o + 3]];
  };
  assert.deepEqual(row4(1), [PRIMITIVE_CODE.volumetric_solid, VESSEL_KIND_CODE.none, 0.25, Math.fround(0.80)]);
  assert.deepEqual(row4(2), [PRIMITIVE_CODE.volumetric_solid, VESSEL_KIND_CODE.artery, 0.25, Math.fround(0.80)]);
  assert.deepEqual(row4(3), [PRIMITIVE_CODE.volumetric_solid, VESSEL_KIND_CODE.vein, 0.25, Math.fround(0.80)]);
  assert.equal(row4(4)[0], PRIMITIVE_CODE.acoustic_sheet);
  assert.ok(Math.abs(row4(4)[2] - 0.20) < 1e-6);
  assert.ok(Math.abs(row4(4)[3] - 0.90) < 1e-6);
  assert.equal(row4(5)[0], PRIMITIVE_CODE.analytic_tube);

  // Use registerHooks to test labelmap.ts & localAcousticField.ts pure helpers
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
    const { evalSheetCrossing } = await import('../../src/labelmap.ts');
    const {
      AnalyticTubeFieldPacker,
      TUBE_MAX_SEGMENTS,
      TUBE_TILE_CAPACITY,
      TUBE_TILE_TEXELS_X,
      decodeTubeTilePair,
      encodeTubeTilePair,
      evalEllipticalTubeSdf,
      parseNeurovascularCurvesPayload,
    } = await import('../../src/anatomy/localAcousticField.ts');

    assert.equal(TUBE_MAX_SEGMENTS, 512, 'TUBE_MAX_SEGMENTS must be 512');
    assert.equal(TUBE_TILE_TEXELS_X, 2, 'TUBE_TILE_TEXELS_X must be 2');
    assert.equal(TUBE_TILE_CAPACITY, 16, 'TUBE_TILE_CAPACITY must be 16');

    // Sheet crossing with high ID (>2048 encoded as negative float16)
    const highEnc = encodeHalfFloatId(3123);
    assert.ok(highEnc < 0);
    const crossHit = evalSheetCrossing(
      [highEnc, 0.0002, 0.22, 0.85], [0, 0, 1, 1],
      [highEnc, 0.0004, 0.22, 0.85], [0, 0, 1, 1],
      [1, 0, 0], [0, 1, 0], [0, 0, 1],
    );
    assert.equal(crossHit.crossed, true);
    assert.equal(crossHit.sheetId, 3123);
    assert.ok(Math.abs(crossHit.dPerpMm - 0.2) < 1e-5);
    assert.equal(crossHit.grazing, false);

    // Single-sided grazing hit within 0.45 mm vs miss beyond 0.45 mm
    const graze = evalSheetCrossing(
      [5, 0.00040, 0.25, 0.8], [0, 1, 0, 1],
      [0, 0, 0, 0], [0, 0, 0, 0],
      [1, 0, 0], [0, 1, 0], [0, 0, 1],
    );
    assert.equal(graze.crossed, true);
    assert.equal(graze.grazing, true);
    assert.ok(graze.dPerpMm < 0.1, 'oblique sheet perpendicular dist scaled by |n·E|');

    const miss = evalSheetCrossing(
      [5, 0.00050, 0.25, 0.8], [0, 0, 1, 1],
      [0, 0, 0, 0], [0, 0, 0, 0],
      [1, 0, 0], [0, 1, 0], [0, 0, 1],
    );
    assert.equal(miss.crossed, false);

    const outOfPlane = evalSheetCrossing(
      [5, 0.003, 0.25, 0.8], [0, 1, 0, 1],
      [5, 0.003, 0.25, 0.8], [0, 1, 0, 1],
      [1, 0, 0], [0, 1, 0], [0, 0, 1],
    );
    assert.equal(outOfPlane.crossed, false);

    // Tube tile pair lossless 10-bit packing up to 512
    for (const [a, b] of [[0, 0], [1, 256], [255, 17], [256, 256], [1, 512], [512, 512]]) {
      assert.deepEqual(decodeTubeTilePair(encodeTubeTilePair(a, b)), [a, b]);
    }

    // Elliptical SDF + arterial pulsation + venous collapse
    const sdfCenter = evalEllipticalTubeSdf([0, 0, 0], [0, 0, -0.01], 0.004, [0, 0, 0.01], 0.004, [1, 0, 0], 0.5, 0.5);
    assert.equal(sdfCenter.inside, true);
    const sdfMajor = evalEllipticalTubeSdf([0.003, 0, 0], [0, 0, -0.01], 0.004, [0, 0, 0.01], 0.004, [1, 0, 0], 0.5, 0.5);
    assert.equal(sdfMajor.inside, true, '3mm along major axis (4mm) is inside');
    const sdfMinorOut = evalEllipticalTubeSdf([0, 0.003, 0], [0, 0, -0.01], 0.004, [0, 0, 0.01], 0.004, [1, 0, 0], 0.5, 0.5);
    assert.equal(sdfMinorOut.inside, false, '3mm along minor axis (2mm) is outside');
    const sdfVeinCollapsed = evalEllipticalTubeSdf([0, 0.001, 0], [0, 0, -0.01], 0.004, [0, 0, 0.01], 0.004, [1, 0, 0], 0.5, 0.5, {
      vesselKindCode: 2, deformOn: true, veinCompress: 0.75,
    });
    assert.equal(sdfVeinCollapsed.inside, false, 'collapsed vein shrinks minor axis to 0.5mm');
    const sdfArtPulse = evalEllipticalTubeSdf([0.0041, 0, 0], [0, 0, -0.01], 0.004, [0, 0, 0.01], 0.004, [1, 0, 0], 0.5, 0.5, {
      vesselKindCode: 1, deformOn: true, arteryPulse: 0.08,
    });
    assert.equal(sdfArtPulse.inside, true, 'pulsing artery expands to 4.32mm');

    // Packer: skips legacy curves (primitiveType undefined), packs analytic_tube & bins tiles
    const packer = new AnalyticTubeFieldPacker();
    const frame = {
      origin: [0, 0, 0], lat: [1, 0, 0], depth: [0, 1, 0], elev: [0, 0, 1],
      uMin: -0.025, uMax: 0.025, vMin: 0, vMax: 0.05,
    };
    const idMap = new Map([['legacy_n', 10], ['tube_v', 2500], ['ell_n', 42], ['ell_n_roll0', 43]]);
    const resLegacy = packer.pack([
      { id: 'legacy_n', region: 'neck_bp', name: 'Legacy', category: 'nerve', pointsM: [[0, 0.02, -0.005], [0, 0.02, 0.005]], radiiMm: [0.5, 0.5], sNorm: [0, 1], totalLengthM: 0.01, minM: [0, 0.02, -0.005], maxM: [0, 0.02, 0.005], coordinateSpace: 'whole_body_m' },
    ], frame, idMap);
    assert.equal(resLegacy.segCount, 0);

    const resTube = packer.pack([
      { id: 'tube_v', region: 'neck_bp', name: 'Tube V', category: 'vein', primitiveType: 'analytic_tube', vesselKind: 'vein', pointsM: [[0, 0.025, -0.005], [0, 0.025, 0.005]], radiiMm: [2.0, 2.0], rMajorMm: [2.5, 2.5], rMinorMm: [1.2, 1.2], sNorm: [0, 1], totalLengthM: 0.01, minM: [0, 0.025, -0.005], maxM: [0, 0.025, 0.005], coordinateSpace: 'whole_body_m' },
    ], frame, idMap);
    assert.equal(resTube.segCount, 1);
    assert.equal(resTube.activeStructureIds.has('tube_v'), true);
    const r3Off = (3 * TUBE_MAX_SEGMENTS + 0) * 4;
    assert.equal(decodeHalfFloatId(resTube.segData[r3Off]), 2500);
    assert.equal(resTube.segData[r3Off + 2], 2); // vein
    let nonZeroTiles = 0;
    for (let i = 0; i < resTube.tileData.length; i += 4) {
      if (resTube.tileData[i] > 0) nonZeroTiles++;
    }
    assert.ok(nonZeroTiles >= 1, 'at least 1 spatial tile must index segment 0');

    // excludedSids filters tube out cleanly
    const resExcl = packer.pack([
      { id: 'tube_v', region: 'neck_bp', name: 'Tube V', category: 'vein', primitiveType: 'analytic_tube', vesselKind: 'vein', pointsM: [[0, 0.025, -0.005], [0, 0.025, 0.005]], radiiMm: [2.0, 2.0], sNorm: [0, 1], totalLengthM: 0.01, minM: [0, 0.025, -0.005], maxM: [0, 0.025, 0.005], coordinateSpace: 'whole_body_m' },
    ], frame, idMap, { excludedSids: new Set(['tube_v']) });
    assert.equal(resExcl.segCount, 0);

    // Per-spline ellipticity/roll roundtrip (rMajorMm/rMinorMm/rollRad live on sp, NOT parent raw)
    const parsedEll = parseNeurovascularCurvesPayload({
      schemaVersion: '5.0.0',
      units: 'm',
      bilateralNative: true,
      pods: {
        neck_bp: {
          structures: [
            {
              id: 'ell_n',
              name: 'Elliptical Nerve',
              category: 'nerve',
              primitiveType: 'analytic_tube',
              vesselKind: 'none',
              splines: [{
                splineIndex: 0,
                pointsLocalM: [[0, 0.025, -0.005], [0, 0.025, 0.005]],
                radiiMm: [1.5, 1.5],
                rMajorMm: [2.4, 2.0],
                rMinorMm: [1.0, 0.8],
                rollRad: [0.65, 0.65],
              }],
            },
            {
              id: 'ell_n_roll0',
              name: 'Elliptical Nerve Unrolled',
              category: 'nerve',
              primitiveType: 'analytic_tube',
              vesselKind: 'none',
              splines: [{
                splineIndex: 0,
                pointsLocalM: [[0, 0.025, -0.005], [0, 0.025, 0.005]],
                radiiMm: [1.5, 1.5],
                rMajorMm: [2.4, 2.0],
                rMinorMm: [1.0, 0.8],
                rollRad: [0.0, 0.0],
              }],
            },
          ],
        },
      },
    });
    assert.equal(parsedEll.allCurves.length, 2);
    assert.deepEqual(parsedEll.allCurves[0].rMajorMm, [2.4, 2.0]);
    assert.deepEqual(parsedEll.allCurves[0].rMinorMm, [1.0, 0.8]);
    assert.deepEqual(parsedEll.allCurves[0].rollRad, [0.65, 0.65]);
    const ellWorld = parsedEll.allCurves.map((c) => ({ ...c, coordinateSpace: 'whole_body_m' }));
    const resEll = packer.pack(ellWorld, frame, idMap);
    assert.equal(resEll.segCount, 2);
    const r2a = (2 * TUBE_MAX_SEGMENTS + 0) * 4;
    const r3a = (3 * TUBE_MAX_SEGMENTS + 0) * 4;
    const r2b = (2 * TUBE_MAX_SEGMENTS + 1) * 4;
    assert.ok(Math.abs(resEll.segData[r2a + 3] - (1.0 / 2.4)) < 1e-5, 'ratio0 preserved from spline rMinor/rMajor');
    assert.ok(Math.abs(resEll.segData[r3a + 1] - (0.8 / 2.0)) < 1e-5, 'ratio1 preserved from spline rMinor/rMajor');
    const nDot = resEll.segData[r2a] * resEll.segData[r2b] + resEll.segData[r2a + 1] * resEll.segData[r2b + 1] + resEll.segData[r2a + 2] * resEll.segData[r2b + 2];
    assert.ok(Math.abs(nDot - Math.cos(0.65)) < 1e-4, `refN rotated by rollRad=0.65 (got dot=${nDot})`);

    // Real neurovascular_curves_v5.json preserves elliptical & rolled analytic splines
    const realCurvesRaw = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), 'public/models/neurovascular_curves_v5.json'), 'utf8'));
    const realCurves = parseNeurovascularCurvesPayload(realCurvesRaw);
    const ellAnalytic = realCurves.allCurves.filter((c) => c.primitiveType === 'analytic_tube' && c.rMajorMm && c.rMinorMm && c.rMajorMm.some((rm, idx) => Math.abs(rm - c.rMinorMm[idx]) > 1e-4));
    const rolledAnalytic = realCurves.allCurves.filter((c) => c.primitiveType === 'analytic_tube' && c.rollRad && c.rollRad.some((r) => Math.abs(r) > 1e-4));
    assert.ok(ellAnalytic.length >= 60, `expected >=60 non-circular analytic splines, got ${ellAnalytic.length}`);
    assert.ok(rolledAnalytic.length >= 4, `expected >=4 rolled analytic splines, got ${rolledAnalytic.length}`);
    const firstEll = ellAnalytic[0];
    const ellPacked = packer.pack([{ ...firstEll, coordinateSpace: 'whole_body_m' }], {
      origin: firstEll.pointsM[0], lat: [1, 0, 0], depth: [0, 1, 0], elev: [0, 0, 1],
      uMin: -0.05, uMax: 0.05, vMin: -0.05, vMax: 0.05,
    }, new Map([[firstEll.id, 100]]));
    assert.ok(ellPacked.segCount >= 1);
    assert.ok(ellPacked.segData[(2 * TUBE_MAX_SEGMENTS + 0) * 4 + 3] < 0.999, 'packed real spline ratio0 must be < 1.0');

    // Tile capacity > 8 (12 overlapping segments in single tile populate texel 1)
    const densePts = Array.from({ length: 13 }, (_, k) => [0, 0.025, -0.004 + k * 0.0005]);
    const denseCurve = {
      id: 'tube_v', region: 'neck_bp', name: 'Dense', category: 'vein', primitiveType: 'analytic_tube', vesselKind: 'vein',
      pointsM: densePts, radiiMm: new Array(13).fill(0.4), sNorm: densePts.map((_, k) => k / 12),
      totalLengthM: 0.006, minM: [0, 0.025, -0.004], maxM: [0, 0.025, 0.002], coordinateSpace: 'whole_body_m',
    };
    const denseRes = packer.pack([denseCurve], frame, idMap);
    assert.equal(denseRes.segCount, 12);
    const tileIdx = 8 * 16 + 8; // u=0 -> tx=8, v=0.025 -> ty=8
    const tOff = tileIdx * TUBE_TILE_TEXELS_X * 4;
    const decodedSlots = [
      ...decodeTubeTilePair(denseRes.tileData[tOff]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 1]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 2]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 3]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 4]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 5]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 6]),
      ...decodeTubeTilePair(denseRes.tileData[tOff + 7]),
    ];
    assert.deepEqual(decodedSlots.slice(0, 12), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
    assert.equal(decodedSlots[12], 0);

    // Deformed tile binning shifts tube into deeper tile while keeping rest-pose p0/p1 in segData
    const defRes = packer.pack([
      { id: 'tube_v', region: 'neck_bp', name: 'Deform Tube', category: 'vein', primitiveType: 'analytic_tube', vesselKind: 'vein', pointsM: [[0, 0.020, -0.002], [0, 0.020, 0.002]], radiiMm: [0.4, 0.4], sNorm: [0, 1], totalLengthM: 0.004, minM: [0, 0.020, -0.002], maxM: [0, 0.020, 0.002], coordinateSpace: 'whole_body_m' },
    ], frame, idMap, {
      deform: { enabled: true, origin: [0, 0, 0], dir: [0, 1, 0], indentM: 0.012, radiusM: 0.04 },
    });
    assert.equal(defRes.segCount, 1);
    assert.ok(Math.abs(defRes.segData[1] - 0.020) < 1e-6, 'rest-pose p0.y preserved in segData');
    let maxTy = -1;
    for (let ty = 0; ty < 16; ty++) {
      for (let tx = 0; tx < 16; tx++) {
        if (defRes.tileData[(ty * 16 + tx) * TUBE_TILE_TEXELS_X * 4] > 0) maxTy = Math.max(maxTy, ty);
      }
    }
    assert.ok(maxTy >= 8, `deformed tube must bin into deeper tile row (got maxTy=${maxTy}, rest ty=6)`);
  } finally {
    if (typeof hook?.deregister === 'function') hook.deregister();
  }
});




