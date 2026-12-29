import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ORACLE_PATH = path.resolve(__dirname, '../../pipeline/physics_solver_oracle.json');
const oracle = JSON.parse(fs.readFileSync(ORACLE_PATH, 'utf8'));

test('oracle schema, solver provenance, and ICRU-61/Duck/IT\'IS media table are complete', () => {
  assert.equal(oracle.schema_version, '1.0.0');
  assert.ok(oracle.runtime_seconds.total > 0 && oracle.runtime_seconds.total < 120, `runtime ${oracle.runtime_seconds.total}s must be < 120s`);

  const requiredMedia = [
    'water_fluid', 'blood', 'fat', 'muscle', 'fascia_tendon',
    'nerve', 'liver', 'kidney', 'bone_cortex', 'lung_air',
  ];
  for (const key of requiredMedia) {
    const m = oracle.reference_media[key];
    assert.ok(m, `missing reference medium ${key}`);
    const zCheck = (m.density_kg_m3 * m.sound_speed_m_s) / 1e6;
    assert.ok(Math.abs(m.impedance_mrayl - zCheck) < 1e-4, `${key} impedance mismatch`);
    assert.ok(m.atten_db_cm_mhz > 0, `${key} attenuation must be positive`);
  }
  assert.ok(oracle.reference_media.bone_cortex.impedance_mrayl > 6.0);
  assert.ok(oracle.reference_media.lung_air.impedance_mrayl < 0.001);
});

test('Tier A: transducer profiles match SonoBody L12-5, C5-2, and L15-7 specifications', () => {
  const { linear, convex, hockey } = oracle.transducers;
  assert.equal(linear.f0_mhz, 10.0);
  assert.equal(linear.element_count, 160);
  assert.equal(linear.aperture_width_m, 0.048);
  assert.equal(linear.tx_focus_m, 0.022);
  assert.equal(linear.receive_f_number, 3.25);

  assert.equal(convex.f0_mhz, 4.0);
  assert.equal(convex.element_count, 128);
  assert.equal(convex.aperture_width_m, 0.05);
  assert.equal(convex.roc_m, 0.05);
  assert.equal(convex.tx_focus_m, 0.042);
  assert.equal(convex.receive_f_number, 1.95);

  assert.equal(hockey.f0_mhz, 13.0);
  assert.equal(hockey.element_count, 160);
  assert.equal(hockey.aperture_width_m, 0.032);
  assert.equal(hockey.tx_focus_m, 0.016);
  assert.equal(hockey.receive_f_number, 2.9);
});

test('Tier A: Rayleigh-Sommerfeld focal lateral FWHM is tighter than near and far field', () => {
  for (const [id, expectedFocus] of [['linear', 22.0], ['convex', 42.0], ['hockey', 16.0]]) {
    const entry = oracle.tier_a_rayleigh_sommerfeld.psf_vs_depth[id];
    assert.ok(entry, `missing PSF entry for ${id}`);
    const byDepth = new Map(entry.depths.map((d) => [d.depth_mm, d]));
    const atFocus = byDepth.get(expectedFocus);
    assert.ok(atFocus, `${id} missing focus depth ${expectedFocus} mm`);
    const near = entry.depths[0];
    const far = entry.depths[entry.depths.length - 1];
    assert.ok(
      atFocus.lateral_fwhm_mm < near.lateral_fwhm_mm,
      `${id} focus lat FWHM (${atFocus.lateral_fwhm_mm}) must be tighter than near (${near.lateral_fwhm_mm})`,
    );
    assert.ok(
      atFocus.lateral_fwhm_mm < far.lateral_fwhm_mm,
      `${id} focus lat FWHM (${atFocus.lateral_fwhm_mm}) must be tighter than far (${far.lateral_fwhm_mm})`,
    );
    assert.ok(atFocus.axial_fwhm_mm > 0.04 && atFocus.axial_fwhm_mm < 0.45, `${id} axial FWHM out of physical range`);
  }
});

test('Tier A: fully developed Rayleigh speckle vs K-distributed sparse speckle statistics', () => {
  const sp = oracle.tier_a_rayleigh_sommerfeld.speckle;
  assert.ok(
    sp.rayleigh.snr >= 1.65 && sp.rayleigh.snr <= 2.18,
    `Rayleigh SNR ${sp.rayleigh.snr} outside [1.65, 2.18] (theory 1.913)`,
  );
  assert.ok(
    sp.k_distributed_sparse.snr < sp.rayleigh.snr,
    `K-dist SNR (${sp.k_distributed_sparse.snr}) must be < Rayleigh SNR (${sp.rayleigh.snr})`,
  );
  assert.ok(
    sp.k_distributed_sparse.skewness > sp.rayleigh.skewness,
    `K-dist skewness (${sp.k_distributed_sparse.skewness}) must exceed Rayleigh (${sp.rayleigh.skewness})`,
  );
  assert.ok(sp.rayleigh.acf_lateral_fwhm_mm > sp.rayleigh.acf_axial_fwhm_mm);
});

test('Tier A: multi-angle spatial compounding reduces speckle variance and increases SNR', () => {
  const comp = oracle.tier_a_rayleigh_sommerfeld.spatial_compounding;
  const byN = new Map(comp.schedules.map((s) => [s.num_angles, s]));
  const s1 = byN.get(1);
  const s3 = byN.get(3);
  const s5 = byN.get(5);
  const s7 = byN.get(7);
  assert.ok(s1 && s3 && s5 && s7);
  assert.ok(s1.snr < s3.snr && s3.snr < s5.snr && s5.snr < s7.snr, 'SNR must grow monotonically with angle count');
  assert.ok(s7.variance_ratio < 0.70, `7-angle varRatio ${s7.variance_ratio} must be < 0.70`);
  assert.ok(s7.snr_improvement_ratio > 1.3);
});

test('Tier A: anechoic cyst contrast > 20 dB and positive posterior acoustic enhancement', () => {
  const cyst = oracle.tier_a_rayleigh_sommerfeld.anechoic_cyst;
  assert.ok(cyst.cyst_contrast_db > 20.0, `cyst contrast ${cyst.cyst_contrast_db} dB must be > 20 dB`);
  assert.ok(cyst.cnr_linear_envelope > 1.0, `CNR ${cyst.cnr_linear_envelope} must be > 1.0`);
  assert.ok(cyst.posterior_enhancement_db > 0.0, `posterior enhancement ${cyst.posterior_enhancement_db} dB must be > 0`);
  assert.ok(
    Math.abs(cyst.posterior_enhancement_db - cyst.analytical_enhancement_at_fc_db) < 2.0,
    'measured enhancement should track downshifted analytical prediction within 2 dB',
  );
});

test('Tier A: depth-dependent attenuation downshifts fc(z) and broadens axial pulse', () => {
  const att = oracle.tier_a_rayleigh_sommerfeld.attenuation_and_downshift;
  for (const pid of ['linear', 'convex']) {
    const p = att.probes[pid];
    assert.ok(p.measured_slope_b1_db_cm < 0, `${pid} attenuation slope must be negative`);
    const lin = new Map(p.linear_law_b1_0.map((r) => [r.depth_cm, r]));
    const pow = new Map(p.power_law_b1_15.map((r) => [r.depth_cm, r]));
    assert.ok(
      lin.get(6.0).fc_measured_mhz < lin.get(2.0).fc_measured_mhz &&
        lin.get(2.0).fc_measured_mhz < p.f0_mhz,
      `${pid} b=1.0 fc must decrease monotonically with depth`,
    );
    assert.ok(
      Math.abs(lin.get(2.0).fc_measured_mhz - lin.get(2.0).fc_analytical_linear_mhz) < 0.15,
      `${pid} fc(2cm) should closely match analytical Gaussian downshift`,
    );
    assert.ok(
      pow.get(6.0).fc_measured_mhz < pow.get(2.0).fc_measured_mhz &&
        pow.get(2.0).fc_measured_mhz < p.f0_mhz,
      `${pid} b=1.15 fc must decrease monotonically with depth`,
    );
    assert.ok(
      pow.get(6.0).broadening_ratio > 1.0,
      `${pid} power-law broadening_ratio at 6 cm (${pow.get(6.0).broadening_ratio}) must be > 1.0`,
    );
  }
});

test('Tier A: tendon/fascia fibre-tilt anisotropy drops monotonically across 0..75 deg', () => {
  const aniso = oracle.tier_a_rayleigh_sommerfeld.anisotropy;
  assert.equal(aniso.angles.length, 6);
  for (let i = 1; i < aniso.angles.length; i++) {
    assert.ok(
      aniso.angles[i].drop_db < aniso.angles[i - 1].drop_db,
      `anisotropy not monotone decreasing at ${aniso.angles[i].tilt_deg} deg`,
    );
  }
  assert.ok(aniso.angles[aniso.angles.length - 1].drop_db < -15.0);
});

test('Tier B: 2D FDTD grid parameters obey CFL <= 0.35 and dx <= lambda_min / 8', () => {
  const tb = oracle.tier_b_fdtd_2d;
  assert.equal(tb.pml_cells, 12);
  for (const row of tb.fresnel.interfaces) {
    assert.ok(row.cfl <= 0.35);
    assert.ok(row.pts_per_lambda_min >= 8.0, `${row.interface} pts/lambda ${row.pts_per_lambda_min} < 8`);
  }
  assert.ok(tb.reverberation.pleura_tissue_air.pts_per_lambda_min >= 8.0);
  assert.ok(tb.reverberation.parallel_fascia_pair.pts_per_lambda_min >= 8.0);
  for (const key of ['snell_edge_shadow', 'fat_aberration', 'bone_shadow']) {
    assert.ok(tb[key].cfl <= 0.35, `${key} CFL > 0.35`);
    assert.ok(tb[key].pts_per_lambda_min >= 8.0, `${key} pts/lambda < 8`);
  }
});

test('Tier B: 2D FDTD planar Fresnel |R_p| agrees with analytical theory and energy conservation', () => {
  const byIf = new Map(oracle.tier_b_fdtd_2d.fresnel.interfaces.map((r) => [r.interface, r]));
  for (const key of ['fat_muscle', 'muscle_fascia', 'muscle_bone', 'tissue_air']) {
    const r = byIf.get(key);
    assert.ok(r, `missing Fresnel interface ${key}`);
    const absOk = r.rp_abs_error < 0.06;
    const relOk = r.rp_rel_error_pct < 8.0;
    assert.ok(absOk || relOk, `${key} |R_p| error too high: abs=${r.rp_abs_error}, rel=${r.rp_rel_error_pct}%`);
    assert.ok(
      Math.abs(r.energy_balance_ri_plus_ti_fdtd - 1.0) < 0.05,
      `${key} energy balance R_I+T_I=${r.energy_balance_ri_plus_ti_fdtd} drifted from 1.0`,
    );
  }
  assert.ok(byIf.get('tissue_air').rp_fdtd_abs > 0.90, '|R_air| must be > 0.90');
  assert.ok(byIf.get('muscle_bone').rp_fdtd_abs > 0.55, '|R_bone| must be > 0.55');
});

test('Tier B: 2D FDTD reverberation A-line bounce spacing error < 1.5 mm and decay matches R1*R2', () => {
  const pleura = oracle.tier_b_fdtd_2d.reverberation.pleura_tissue_air;
  assert.equal(pleura.bounces.length, 3);
  for (const b of pleura.bounces) {
    assert.ok(b.depth_error_mm < 1.5, `pleura bounce ${b.harmonic_k} error ${b.depth_error_mm} mm >= 1.5`);
  }
  assert.ok(
    Math.abs(pleura.measured_decay_ratio_1_to_2 - pleura.theoretical_decay_ratio_rprobe_rair) < 0.05,
    'pleura bounce 1->2 decay ratio drifted from |R_probe * R_air|',
  );

  const fascia = oracle.tier_b_fdtd_2d.reverberation.parallel_fascia_pair;
  assert.equal(fascia.bounces.length, 3);
  for (const b of fascia.bounces) {
    assert.ok(b.depth_error_mm < 1.5, `fascia bounce ${b.harmonic_k} error ${b.depth_error_mm} mm >= 1.5`);
  }
  assert.ok(
    Math.abs(fascia.measured_decay_ratio_1_to_2 - fascia.theoretical_decay_ratio_r1_r2) < 0.002,
    `fascia bounce 1->2 decay ${fascia.measured_decay_ratio_1_to_2} vs theory ${fascia.theoretical_decay_ratio_r1_r2}`,
  );
});

test('Tier B: 2D FDTD Snell refractive edge shadow, fat aberration broadening, and bone shadow drop', () => {
  const snell = oracle.tier_b_fdtd_2d.snell_edge_shadow;
  assert.ok(snell.edge_shadow_dip_db < -2.0, `Snell edge shadow dip ${snell.edge_shadow_dip_db} dB must be < -2 dB`);
  assert.ok(snell.center_behind_inclusion_db > snell.edge_shadow_dip_db);

  const ab = oracle.tier_b_fdtd_2d.fat_aberration;
  assert.ok(ab.fat_thickness_min_mm >= 7.5 && ab.fat_thickness_max_mm <= 14.5, 'fat layer must span ~8-14 mm');
  assert.ok(ab.broadening_ratio > 1.05, `fat broadening ratio ${ab.broadening_ratio} must be > 1.05`);

  const bone = oracle.tier_b_fdtd_2d.bone_shadow;
  assert.ok(bone.bone_shadow_drop_db > 25.0, `bone shadow drop ${bone.bone_shadow_drop_db} dB must be > 25 dB`);
});
