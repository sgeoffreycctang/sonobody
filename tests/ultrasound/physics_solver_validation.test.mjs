import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { registerHooks } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {
  MODEL,
  TISSUE_TABLE_FLOATS,
  buildTissueTable,
  hashTissueTable,
} from '../../src/anatomy/tissueProperties.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '../..');

function loadManifest(relPath) {
  return JSON.parse(fs.readFileSync(path.join(ROOT, relPath), 'utf8'));
}

async function withTsExtensionHook(fn) {
  const hookHandle = registerHooks({
    resolve(specifier, context, nextResolve) {
      if (
        (specifier.startsWith('./') || specifier.startsWith('../')) &&
        !path.extname(specifier) &&
        context.parentURL?.startsWith('file://')
      ) {
        const parentDir = path.dirname(fileURLToPath(context.parentURL));
        const candidateTs = path.join(parentDir, `${specifier}.ts`);
        if (fs.existsSync(candidateTs)) {
          return { url: pathToFileURL(candidateTs).href, shortCircuit: true };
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

test('R02 Physical Medium Table: all 23 MODEL classes, ICRU-61 bounds, bank layout & R01 immutability', async () => {
  await withTsExtensionHook(async () => {
    const {
      PHYS_TABLE_W,
      PHYS_TABLE_ROWS,
      PHYS_TABLE_FLOATS,
      PHYSICAL_MEDIUM_PRIORS,
      PHYSICAL_ID_OVERRIDES,
      buildPhysicalMediumTable,
      hashPhysicalMediumTable,
    } = await import('../../src/ultrasound/physicalMedium.ts');

    const neckManifest = loadManifest('public/models/neck_bp_v1_manifest.json');
    const r01Before = buildTissueTable(neckManifest.structures);
    const r01HashBefore = hashTissueTable(r01Before);

    assert.equal(r01Before.length, TISSUE_TABLE_FLOATS);
    assert.equal(PHYS_TABLE_W, 1024);
    assert.equal(PHYS_TABLE_ROWS, 8);
    assert.equal(PHYS_TABLE_FLOATS, 32768);

    // Verify all 23 MODEL.* classes exist with exact Z = rho * c / 1e6
    const modelEntries = Object.entries(MODEL);
    assert.equal(modelEntries.length, 23);
    for (const [name, code] of modelEntries) {
      const p = PHYSICAL_MEDIUM_PRIORS[code];
      assert.ok(p, `Missing PHYSICAL_MEDIUM_PRIORS entry for MODEL.${name} (${code})`);
      assert.ok(p.rhoKgM3 > 0 && p.rhoKgM3 < 2500, `rho out of bounds for ${name}: ${p.rhoKgM3}`);
      assert.ok(p.cMS >= 300 && p.cMS <= 4200, `c out of bounds for ${name}: ${p.cMS}`);
      assert.ok(Math.abs(p.zMRayl - (p.rhoKgM3 * p.cMS) / 1e6) < 1e-6, `Z != rho*c/1e6 for ${name}`);
      assert.ok(p.alpha0DbCmMhz >= 0 && p.alpha0DbCmMhz <= 25, `alpha0 out of bounds for ${name}`);
      assert.ok(p.attenPowerN >= 1.0 && p.attenPowerN <= 2.0, `attenPowerN out of bounds for ${name}`);
      assert.ok(p.backscatterEta > 0 && p.backscatterEta < 1.0, `eta out of bounds for ${name}`);
      assert.ok(p.effScattererNeff >= 3.0 && p.effScattererNeff <= 40.0, `Neff out of bounds for ${name}`);
      assert.ok(p.anisotropyGamma >= 1.0 && p.anisotropyGamma <= 5.0, `gamma out of bounds for ${name}`);
    }

    // Dense homogeneous tissue has higher Neff than sparse lobular fat/fascia/nerve
    assert.ok(PHYSICAL_MEDIUM_PRIORS[MODEL.LIVER].effScattererNeff >= 18);
    assert.ok(PHYSICAL_MEDIUM_PRIORS[MODEL.SPLEEN].effScattererNeff >= 18);
    assert.ok(PHYSICAL_MEDIUM_PRIORS[MODEL.MUSCLE].effScattererNeff >= 18);
    assert.ok(PHYSICAL_MEDIUM_PRIORS[MODEL.FAT].effScattererNeff <= 6);
    assert.ok(PHYSICAL_MEDIUM_PRIORS[MODEL.FASCIA].effScattererNeff <= 6);
    assert.ok(PHYSICAL_MEDIUM_PRIORS[MODEL.NERVE].effScattererNeff <= 6);

    // Key ID overrides present
    for (const key of ['skin', 'cort_bone', 'subcutis', 'psoas_tendon', 'parietal_pleura', 'trachea', 'csf', 'artery', 'vein']) {
      assert.ok(PHYSICAL_ID_OVERRIDES[key], `Missing PHYSICAL_ID_OVERRIDES.${key}`);
    }

    const phys1 = buildPhysicalMediumTable(neckManifest.structures);
    const phys2 = buildPhysicalMediumTable(neckManifest.structures);
    assert.equal(phys1.length, PHYS_TABLE_FLOATS);
    assert.equal(hashPhysicalMediumTable(phys1), hashPhysicalMediumTable(phys2), 'R02 table must be deterministic');

    // Verify bank indexing for slot 0 (background fat)
    assert.equal(phys1[0], Math.fround(PHYSICAL_MEDIUM_PRIORS[MODEL.FAT].rhoKgM3));
    const row1Off = (4 * PHYS_TABLE_W + 0) * 4;
    assert.equal(phys1[row1Off], Math.fround(PHYSICAL_MEDIUM_PRIORS[MODEL.FAT].attenPowerN));

    // R01 bit-identical invariant
    const r01After = buildTissueTable(neckManifest.structures);
    let changedFloats = 0;
    for (let i = 0; i < r01Before.length; i++) {
      if (r01Before[i] !== r01After[i]) changedFloats++;
    }
    assert.equal(changedFloats, 0);
    assert.equal(hashTissueTable(r01After), r01HashBefore);
  });
});

test('R02 Physical Evaluators: Fresnel/Snell, Downshift, Fat Aberration & Reverberation', async () => {
  await withTsExtensionHook(async () => {
    const {
      evalFresnelSnellInterface,
      evalCenterFreqDownshiftMHz,
      evalFatAberrationSigmaM,
      evalReverberationEcho,
    } = await import('../../src/ultrasound/physicalMedium.ts');

    // Normal soft->bone reflection
    const bone = evalFresnelSnellInterface({ z1: 1.7222, z2: 6.1056, c1: 1580, c2: 3200, cosThetaI: 1.0 });
    assert.ok(bone.rp > 0.5 && bone.rp < 0.65, `Expected bone rp ~0.56, got ${bone.rp}`);
    assert.equal(bone.totalInternalReflection, false);
    assert.equal(bone.criticalShadowDb, 0);
    const expectedLoss = -20 * Math.log10(Math.max(1 - bone.rp * bone.rp, 0.01));
    assert.ok(Math.abs(bone.insertionLossDb - expectedLoss) < 1e-6);

    // Phase inversion soft->air (Z2 < Z1)
    const air = evalFresnelSnellInterface({ z1: 1.7222, z2: 0.00042, c1: 1580, c2: 343, cosThetaI: 1.0 });
    assert.ok(air.rp < -0.99, `Expected air rp < -0.99, got ${air.rp}`);
    assert.ok(air.insertionLossDb >= 39.9, `Expected insertion loss clamped to 40 dB, got ${air.insertionLossDb}`);

    // Snell critical-angle TIR & shadow ramp
    const grazing = evalFresnelSnellInterface({ z1: 1.321, z2: 1.8256, c1: 1450, c2: 1630, cosThetaI: 0.25 });
    assert.equal(grazing.totalInternalReflection, true);
    assert.ok(grazing.sinThetaT >= 1.0);
    assert.ok(grazing.criticalShadowDb >= 6.5);

    // Downshift monotonic & clamped at 0.55 * f0
    const fc0 = evalCenterFreqDownshiftMHz({ f0MHz: 10, bandwidthFrac: 0.66, cumAlpha0Cm: 0 });
    const fc2 = evalCenterFreqDownshiftMHz({ f0MHz: 10, bandwidthFrac: 0.66, cumAlpha0Cm: 1.1 });
    const fcExtreme = evalCenterFreqDownshiftMHz({ f0MHz: 10, bandwidthFrac: 0.66, cumAlpha0Cm: 20 });
    assert.equal(fc0, 10);
    assert.ok(fc2 < fc0 && fc2 > 5.5);
    assert.equal(fcExtreme, 5.5);

    // Fat aberration monotonic in fatPathCm and fcMHz
    const ab0 = evalFatAberrationSigmaM({ fatPathCm: 0, fcMHz: 10 });
    const ab1 = evalFatAberrationSigmaM({ fatPathCm: 1, fcMHz: 10 });
    const ab4 = evalFatAberrationSigmaM({ fatPathCm: 4, fcMHz: 10 });
    const abLowF = evalFatAberrationSigmaM({ fatPathCm: 4, fcMHz: 4 });
    assert.equal(ab0, 0);
    assert.ok(ab4 > ab1 && ab1 > ab0);
    assert.ok(ab4 > abLowF);

    // Two-bounce reverberation echo
    const rNear = evalReverberationEcho({ r1: 0.99, r2: 0.4, alphaDbCmMhz: 0.5, fcMHz: 4, roundTripCm: 2 });
    const rFar = evalReverberationEcho({ r1: 0.99, r2: 0.4, alphaDbCmMhz: 0.5, fcMHz: 4, roundTripCm: 6 });
    assert.ok(rNear > rFar && rFar > 0);
  });
});

test('R02 Coherent IQ Phantom Evaluators cover all 9 canonical scenarios', async () => {
  await withTsExtensionHook(async () => {
    const { evalCoherentIqPhantom } = await import('../../src/ultrasound/physicalMedium.ts');

    const spkRayleigh = evalCoherentIqPhantom({ kind: 'homogeneous_speckle', effScattererNeff: 24, nSamples: 2048, seed: 42 });
    const spkSparse = evalCoherentIqPhantom({ kind: 'homogeneous_speckle', effScattererNeff: 4, nSamples: 2048, seed: 42 });
    assert.ok(spkRayleigh.snr > 1.72 && spkRayleigh.snr < 2.12, `Expected Rayleigh SNR ~1.91, got ${spkRayleigh.snr}`);
    assert.ok(spkSparse.snr < spkRayleigh.snr, `Expected sparse K-dist SNR < Rayleigh SNR (${spkSparse.snr} vs ${spkRayleigh.snr})`);

    const psf = evalCoherentIqPhantom({ kind: 'psf_vs_depth', f0MHz: 10, focusM: 0.022 });
    assert.equal(psf.points.length, 5);
    assert.ok(psf.points[2].latFwhmMm < psf.points[4].latFwhmMm, 'Lateral FWHM must broaden beyond focal depth');
    assert.ok(psf.points[0].axialFwhmMm < psf.points[4].axialFwhmMm, 'Axial FWHM must broaden with downshift');

    const cmp = evalCoherentIqPhantom({ kind: 'compounding_snr', compoundAngles: 5, nSamples: 1024, seed: 7 });
    assert.ok(cmp.snrCompounded > cmp.snrSingle * 1.4, `Expected compounding SNR gain > 1.4x, got ${cmp.snrGain}`);

    const cyst = evalCoherentIqPhantom({ kind: 'cyst_contrast', cystRadiusMm: 6, f0MHz: 10 });
    assert.ok(cyst.contrastDb > 25, `Expected cyst contrast > 25 dB, got ${cyst.contrastDb}`);
    assert.ok(cyst.posteriorEnhancementDb > 2.0, `Expected posterior enhancement > 2 dB, got ${cyst.posteriorEnhancementDb}`);

    const att = evalCoherentIqPhantom({ kind: 'attenuation_downshift', f0MHz: 10, alpha0DbCmMhz: 0.55 });
    assert.ok(att.profile[4].fcMHz < att.profile[0].fcMHz);
    assert.ok(att.profile[4].amp < att.profile[0].amp);

    const fr = evalCoherentIqPhantom({ kind: 'fresnel_interface', z1: 1.72, z2: 0.00042, c1: 1580, c2: 343 });
    assert.equal(fr.phaseInverted, true);
    assert.ok(fr.iqEnv > 0.99);

    const crit = evalCoherentIqPhantom({ kind: 'critical_edge_shadow' });
    assert.equal(crit.criticalTest.totalInternalReflection, true);

    const al = evalCoherentIqPhantom({ kind: 'pleural_alines', pleuraDepthCm: 2.2 });
    assert.equal(al.lines.length, 4);
    assert.ok(al.lines[0].amp > al.lines[1].amp && al.lines[1].amp > al.lines[2].amp);

    const an = evalCoherentIqPhantom({ kind: 'anisotropy', anisotropyGamma: 2.6 });
    assert.ok(an.curve[0].amp > an.curve[an.curve.length - 1].amp * 8);
  });
});

test('R02 Cross-Validation against Worker 2 physics_solver_oracle.json (when present)', async () => {
  await withTsExtensionHook(async () => {
    const {
      evalCenterFreqDownshiftMHz,
      evalCoherentIqPhantom,
      evalFresnelSnellInterface,
    } = await import('../../src/ultrasound/physicalMedium.ts');

    const oraclePath = path.join(ROOT, 'pipeline/physics_solver_oracle.json');
    if (!fs.existsSync(oraclePath)) {
      return;
    }
    const oracle = JSON.parse(fs.readFileSync(oraclePath, 'utf8'));
    const linAtt = oracle?.tier_a_rayleigh_sommerfeld?.attenuation_and_downshift?.probes?.linear;
    assert.ok(linAtt, 'Oracle missing linear attenuation_and_downshift');
    const rows = linAtt.linear_law_b1_0;
    assert.ok(Array.isArray(rows) && rows.length >= 3);
    for (const row of rows) {
      if (row.depth_cm > 4.5) continue; // model clamps fc >= 0.55 * f0
      const fc = evalCenterFreqDownshiftMHz({
        f0MHz: linAtt.f0_mhz,
        bandwidthFrac: 0.66,
        cumAlpha0Cm: oracle.tier_a_rayleigh_sommerfeld.attenuation_and_downshift.alpha_db_cm_mhz * row.depth_cm,
      });
      assert.ok(
        Math.abs(fc - row.fc_analytical_linear_mhz) < 0.05,
        `Downshift mismatch at ${row.depth_cm}cm: got ${fc.toFixed(4)} vs oracle ${row.fc_analytical_linear_mhz}`,
      );
    }
    const spkOracle = oracle?.tier_a_rayleigh_sommerfeld?.speckle;
    if (spkOracle?.rayleigh?.snr) {
      const iqSpk = evalCoherentIqPhantom({ kind: 'homogeneous_speckle', effScattererNeff: 24, nSamples: 2048, seed: 1337 });
      assert.ok(
        Math.abs(iqSpk.snr - spkOracle.rayleigh.snr) < 0.25,
        `Speckle SNR drift vs oracle: ${iqSpk.snr.toFixed(3)} vs ${spkOracle.rayleigh.snr}`,
      );
    }
    const frOracle = oracle?.tier_b_fdtd_2d?.fresnel;
    if (frOracle?.cases?.length) {
      for (const c of frOracle.cases) {
        if (typeof c.z1 === 'number' && typeof c.z2 === 'number' && typeof c.analytical_r === 'number') {
          const res = evalFresnelSnellInterface({ z1: c.z1, z2: c.z2, c1: c.c1 ?? 1540, c2: c.c2 ?? 1540, cosThetaI: 1.0 });
          assert.ok(Math.abs(Math.abs(res.rp) - Math.abs(c.analytical_r)) < 0.02);
        }
      }
    }
  });
});

test('USSim & USDisplay: 4-engine mode resolver, R02 bindings, dual-engine rtEnvCompare & GLSL safety guards', async () => {
  await withTsExtensionHook(async () => {
    const { USSim, resolveAcousticsMode } = await import('../../src/usSim.ts');
    const { USDisplay } = await import('../../src/display.ts');
    const { buildPhysicalMediumTable, hashPhysicalMediumTable } = await import('../../src/ultrasound/physicalMedium.ts');

    assert.equal(resolveAcousticsMode(''), 'iq');
    assert.equal(resolveAcousticsMode('?acoustics=v4'), 'v4');
    assert.equal(resolveAcousticsMode('?acoustics=v5'), 'v5');
    assert.equal(resolveAcousticsMode('?acoustics=hybrid'), 'hybrid');
    assert.equal(resolveAcousticsMode('?acoustics=iq'), 'iq');
    assert.equal(resolveAcousticsMode('?acoustics=IQ'), 'iq');
    assert.equal(resolveAcousticsMode('?acoustics=unknown'), 'iq');

    const neckManifest = loadManifest('public/models/neck_bp_v1_manifest.json');
    const r01Buf = buildTissueTable(neckManifest.structures);
    const r01Hash = hashTissueTable(r01Buf);
    const physBuf = buildPhysicalMediumTable(neckManifest.structures);
    const mockLabel = { rtA: { textures: [null, null] }, rtB: { textures: [null, null] } };
    const sim = new USSim(r01Buf, mockLabel, mockLabel, physBuf);

    assert.equal(sim.getAcousticsMode(), 'iq');
    assert.equal(sim.common.uAcousticsMode.value, 3);
    assert.equal(sim.common.uAcousticsV5.value, 1);
    assert.equal(sim.getPhysTableHash(), hashPhysicalMediumTable(physBuf));
    assert.equal(sim.getTissueTableHash(), r01Hash);
    assert.ok(sim.rtBlock2 && sim.rtBlockGroup2 && sim.rtBlockPrefix2 && sim.rtEnvCompare);

    sim.setAcousticsMode('hybrid');
    assert.equal(sim.common.uAcousticsMode.value, 2);
    assert.equal(sim.common.uAcousticsV5.value, 1);
    sim.setAcousticsMode('iq');
    assert.equal(sim.common.uAcousticsMode.value, 3);
    assert.equal(sim.common.uAcousticsV5.value, 1);
    sim.setCompareAcousticsMode('v5');
    assert.equal(sim.getCompareAcousticsMode(), 'v5');

    const disp = new USDisplay(sim);
    disp.setCompareSplit(true, 0.35, 'v4');
    assert.deepEqual(disp.getCompareSplit(), { on: true, splitX: 0.35, rightMode: 'v4' });
    assert.equal(disp.mat.uniforms.uCompareSplitOn.value, 1);
    assert.equal(disp.mat.uniforms.uCompareSplitX.value, 0.35);
    assert.equal(disp.mat.uniforms.uCompareV5.value, 0);

    // Shader source verification + WebGL2 safety guards (no gl.getParameter, no pow(..., 2.0))
    const shaders = sim.getShaderSources();
    for (const [name, src] of Object.entries(shaders)) {
      assert.ok(!src.includes('gl.getParameter'), `Forbidden gl.getParameter in ${name}`);
      assert.ok(!/pow\([^,]+,\s*2\.0\)/.test(src), `Use sq(x) instead of pow(..., 2.0) in ${name}`);
    }
    assert.ok(shaders.scatter.includes('evalFresnelSnell('));
    assert.ok(shaders.scatter.includes('evalReverbEcho('));
    assert.ok(shaders.scatter.includes('if (isIQ)'));
    assert.ok(shaders.lateral.includes('evalFatAberrSigmaM('));
    assert.ok(shaders.axial.includes('evalDownshiftFc('));
    assert.ok(shaders.block2.includes('tphys('));

    // Confirm R01 buffer untouched by USSim + updatePod
    sim.updatePod(r01Buf, mockLabel, mockLabel, physBuf);
    assert.equal(hashTissueTable(r01Buf), r01Hash);

    disp.dispose();
    sim.dispose();
  });
});
