import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { registerHooks } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {
  MODEL,
  TISSUE_TABLE_W,
  TISSUE_TABLE_FLOATS,
  tissueFor,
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
  assert.equal(bpC5Id, 170);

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

  // Tail slots beyond hip structure count (155..1023) in USSim's working buffer must be zeroed
  const workingAfterHip = sim.getTissueWorkingBufferCopy();
  for (let row = 0; row < 4; row++) {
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
  assert.ok(gray > 0.1 && gray < 0.965);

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
