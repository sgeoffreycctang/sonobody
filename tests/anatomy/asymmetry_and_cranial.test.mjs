import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { ALL_REGION_IDS, REGION_POD_SPECS } from '../../src/anatomy/anatomyRegistry.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '../..');
const MODELS_DIR = path.join(ROOT, 'public', 'models');

function loadManifest(region) {
  const spec = REGION_POD_SPECS[region];
  const p = path.join(MODELS_DIR, `${spec.stem}_manifest.json`);
  const doc = JSON.parse(fs.readFileSync(p, 'utf8'));
  const byId = new Map(doc.structures.map((s) => [s.id, s]));
  return { spec, doc, byId };
}

test('all seven pods share midline X=0 origin and asymmetric bilateral registration', () => {
  assert.equal(ALL_REGION_IDS.length, 7);
  for (const region of ALL_REGION_IDS) {
    const spec = REGION_POD_SPECS[region];
    assert.equal(spec.podWorldOffset[0], 0, `${region} podWorldOffset[0] must be 0.0`);
    assert.equal(spec.originBlender[0], 0, `${region} originBlender[0] must be 0.0`);
    assert.equal(spec.asymmetricBilateral, true, `${region} must declare asymmetricBilateral: true`);
    const { doc } = loadManifest(region);
    assert.equal(doc.origin_blender[0], 0, `${region} manifest origin_blender[0] must be 0.0`);
  }
});

test('thorax_abd exhibits true asymmetric right/left visceral anatomy', () => {
  const { byId } = loadManifest('thorax_abd');

  // Liver (rightward bulk) & gallbladder (RUQ, X < 0) vs spleen & stomach (LUQ, X > 0)
  for (const req of [
    'liver', 'gallbladder', 'spleen', 'stomach', 'pancreas',
    'kidney', 'kidney_l', 'renal_sinus_r', 'renal_sinus_l', 'perirenal_fascia_r', 'perirenal_fascia_l',
    'myocardium', 'pericardium', 'heart_la', 'heart_lv', 'heart_ra', 'heart_rv',
    'lung_sup', 'lung_mid', 'lung_inf', 'lung_l_sup', 'lung_l_inf',
    'parietal_pleura', 'parietal_pleura_l', 'diaphragm', 'abd_aorta', 'ivc',
    'duodenum', 'small_bowel', 'ascending_colon', 'transverse_colon', 'descending_colon',
  ]) {
    assert.ok(byId.has(req), `thorax_abd missing restored internal organ: ${req}`);
  }

  const gb = byId.get('gallbladder');
  const spleen = byId.get('spleen');
  const liver = byId.get('liver');
  const stomach = byId.get('stomach');
  assert.ok(liver.center[0] < spleen.center[0], 'liver must sit right of spleen');
  assert.ok(gb.center[0] < -0.015, `gallbladder must be RUQ (X < -0.015), got ${gb.center[0]}`);
  assert.ok(spleen.center[0] > 0.045, `spleen must be LUQ (X > 0.045), got ${spleen.center[0]}`);
  assert.ok(stomach.center[0] > liver.center[0], 'stomach must lie left relative to liver bulk');

  // Right kidney sits lower (caudal) than left kidney due to liver
  const kr = byId.get('kidney');
  const kl = byId.get('kidney_l');
  assert.ok(kr.center[0] < -0.025, `kidney must be right-sided (X < -0.025), got ${kr.center[0]}`);
  assert.ok(kl.center[0] > 0.025, `kidney_l must be left-sided (X > 0.025), got ${kl.center[0]}`);
  assert.ok(kr.center[1] < kl.center[1], `kidney (${kr.center[1]}) must be lower than kidney_l (${kl.center[1]})`);

  // IVC is right of abdominal aorta
  const ivc = byId.get('ivc');
  const aorta = byId.get('abd_aorta');
  assert.ok(ivc.center[0] < aorta.center[0], `IVC (${ivc.center[0]}) must lie right of abdominal aorta (${aorta.center[0]})`);

  // Right 3-lobe lung vs Left 2-lobe lung
  assert.ok(byId.get('lung_mid').center[0] < -0.02, 'right middle lobe must be on anatomical right');
  assert.ok(byId.get('lung_l_sup').center[0] > 0.02, 'left superior lobe must be on anatomical left');
  assert.ok(byId.get('lung_l_inf').center[0] > 0.02, 'left inferior lobe must be on anatomical left');
  assert.ok(byId.get('parietal_pleura').center[0] < 0 && byId.get('parietal_pleura_l').center[0] > 0);
});

test('head_face restores complete scalp-to-vertex, multi-part eye, oral/tongue, spinal & cranial anatomy', () => {
  const { spec, byId } = loadManifest('head_face');
  const skin = byId.get('skin');
  assert.ok(skin, 'head_face missing skin');
  const skinMaxWorldY = skin.max[1] + spec.originBlender[2];
  assert.ok(skinMaxWorldY >= 1.69, `scalp skin must extend to vertex (>= 1.69m), got ${skinMaxWorldY.toFixed(4)}m`);

  for (const req of [
    'epicranial_aponeurosis', 'pericranium', 'loose_areolar_scalp', 'scalp_subcutis',
    'cranial_dura', 'falx_cerebri', 'tentorium_cerebelli', 'csf_subarachnoid',
    'brain_cerebrum_r', 'brain_cerebrum_l', 'cerebellum_r', 'cerebellum_l',
    'brainstem', 'corpus_callosum', 'lateral_ventricles', 'third_fourth_ventricle',
    'sup_sagittal_sinus', 'ica_intracranial', 'ica_intracranial_l', 'mca_r', 'mca_l', 'aca_r', 'aca_l', 'pca_r', 'pca_l', 'basilar_a', 'pcoma_r', 'pcoma_l', 'acoma', 'mid_meningeal_a', 'mid_meningeal_a_l',
    'sclera_r', 'sclera_l', 'cornea_r', 'cornea_l', 'iris_r', 'iris_l',
    'lens_r', 'lens_l', 'eyeball_r', 'eyeball_l', 'anterior_chamber_r', 'anterior_chamber_l',
    'retina_r', 'retina_l', 'optic_nerve_r', 'optic_nerve_l', 'orbital_fat_r', 'orbital_fat_l',
    'sup_rectus_r', 'inf_rectus_r', 'med_rectus_r', 'lat_rectus_r',
    'sup_oblique_r', 'inf_oblique_r', 'levator_palpebrae_r',
    'sup_rectus_l', 'inf_rectus_l', 'med_rectus_l', 'lat_rectus_l',
    'sup_oblique_l', 'inf_oblique_l', 'levator_palpebrae_l',
    'ophthalmic_a_r', 'ophthalmic_a_l', 'central_retinal_a_r', 'central_retinal_a_l',
    'tongue', 'genioglossus', 'genioglossus_l', 'hyoglossus', 'hyoglossus_l', 'geniohyoid', 'geniohyoid_l',
    'lingual_a', 'lingual_a_l', 'cervical_spinal_cord', 'cervical_spinal_dura',
  ]) {
    assert.ok(byId.has(req), `head_face missing v5.2 cranial/orbital/oral structure: ${req}`);
  }
  assert.ok(byId.get('brain_cerebrum_r').center[0] < 0 && byId.get('brain_cerebrum_l').center[0] > 0);
  assert.ok(byId.get('sclera_r').center[0] < -0.015 && byId.get('sclera_l').center[0] > 0.015);
  assert.ok(byId.get('eyeball_r').center[0] < -0.015 && byId.get('eyeball_l').center[0] > 0.015);
});

test('neck_bp & body_shell include complete larynx, oral floor, spinal cord, small vessels & shell eyes/tongue', () => {
  const neck = loadManifest('neck_bp').byId;
  for (const req of [
    'epiglottis', 'arytenoid_cart', 'thyroarytenoid_m', 'cricothyroid_m',
    'sup_thyroid_a', 'sup_thyroid_a_l', 'lingual_a', 'lingual_a_l',
    'tongue', 'cervical_spinal_cord', 'cervical_spinal_dura', 'glenoid_labrum',
  ]) {
    assert.ok(neck.has(req), `neck_bp missing v5.2 structure: ${req}`);
  }

  const shellDoc = JSON.parse(fs.readFileSync(path.join(MODELS_DIR, 'body_shell_manifest.json'), 'utf8'));
  const shellIds = new Set(shellDoc.structures.map((s) => s.id));
  assert.ok(shellIds.has('shell_eyes'), 'body_shell missing shell_eyes');
  assert.ok(shellIds.has('shell_tongue'), 'body_shell missing shell_tongue');
});

test('hip & spine_pain preserve bilateral nerves and asymmetric pelvic/retroperitoneal viscera', () => {
  const hip = loadManifest('hip').byId;
  for (const req of ['urinary_bladder', 'rectum', 'prostate', 'endopelvic_fascia', 'peritoneum_pelvic', 'fn', 'fn_l']) {
    assert.ok(hip.has(req), `hip missing v5.1 structure: ${req}`);
  }
  assert.ok(hip.get('fn').center[0] < -0.02 && hip.get('fn_l').center[0] > 0.02, 'bilateral femoral nerves must flank midline');

  const sp = loadManifest('spine_pain').byId;
  for (const req of ['abd_aorta', 'ivc', 'kidney_r', 'kidney_l']) {
    assert.ok(sp.has(req), `spine_pain missing anterior retroperitoneal structure: ${req}`);
  }

  const ll = loadManifest('lower_limb').byId;
  for (const req of ['hoffa_fat_pad', 'suprapatellar_bursa', 'plantar_aponeurosis', 'tendon_sheaths_foot']) {
    assert.ok(ll.has(req), `lower_limb missing v5.3 structure: ${req}`);
  }

  const ul = loadManifest('upper_limb').byId;
  for (const req of ['humerus', 'radius', 'ulna', 'median_n', 'ulnar_n', 'radial_n', 'brachial_a', 'radial_a', 'ulnar_a', 'flexor_retinaculum_hand', 'palmar_aponeurosis', 'median_n_l']) {
    assert.ok(ul.has(req), `upper_limb missing v5.3 structure: ${req}`);
  }
});

test('clean-room provenance & zero CC-BY-NC Z-Anatomy leaks in provenance.json and source audit', () => {
  const provPath = path.join(ROOT, 'pipeline', 'provenance.json');
  assert.ok(fs.existsSync(provPath), 'Missing pipeline/provenance.json');
  const prov = JSON.parse(fs.readFileSync(provPath, 'utf8'));
  const blocked = /(cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|inner ear)/i;
  for (const s of prov.structures) {
    const z = String(s.zAnatomyObject || '');
    assert.ok(!/kidney|renal pelvis/i.test(z), `Blocked Z-Anatomy kidney leak: ${JSON.stringify(s)}`);
    assert.ok(!blocked.test(z), `Blocked Z-Anatomy inner ear leak: ${JSON.stringify(s)}`);
  }
});
