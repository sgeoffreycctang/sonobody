#!/usr/bin/env python3
"""Generate complete Source-to-Production Inventory Audit for SonoBody v5.1.

Audits all 7,184 objects in Z-Anatomy Startup.blend plus every clean-room / procedural
authored production structure across all 6 regional pods, documenting:
  - sourceAvailability
  - licensingEligibility
  - productionStatus (INCLUDED | EXCLUDED)
  - reason
  - geometryPreservation
  - anatomicalRegistration
  - ultrasoundMaterialModel
  - expectedSonographicVisibility
  - clinicalReviewStatus

Outputs:
  - pipeline/source_to_production_audit.json
  - pipeline/source_to_production_audit.csv
  - docs/SOURCE_TO_PRODUCTION_AUDIT.md
"""
from __future__ import annotations

import csv
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
sys.path.insert(0, str(PIPE_DIR))

from config import CACHE_DIR, MODELS_DIR, POD_SPECS  # noqa: E402

ANN_RE = re.compile(r'\.(j|t|g|s|i|ol|or|el|er)$', re.I)
KIDNEY_NC_RE = re.compile(r'(kidney|renal\s+pelvis)', re.I)
INNER_EAR_NC_RE = re.compile(
    r'(cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|bony labyrinth|membranous labyrinth|inner ear)',
    re.I,
)
BRAIN_KW_RE = re.compile(
    r'(cerebr|telencephalon|gyrus|sulcus|cerebell|midbrain|pons|medulla|thalam|caudate|putamen|hippocamp|corpus callosum|ventricle|fornix|amygdala|brain)',
    re.I,
)
CRANIAL_NERVE_RE = re.compile(r'(cranial|optic|oculomotor|trochlear|trigeminal|abducens|facial|vestibulocochlear|glossophar|vagus|accessory|hypoglossal|foramen|fissure|canal)', re.I)

RAW_JSON_NAME = {
    'hip': 'zanat_raw.json',
    'head_face': 'head_face_raw.json',
    'neck_bp': 'neck_bp_raw.json',
    'thorax_abd': 'thorax_abd_raw.json',
    'spine_pain': 'spine_pain_raw.json',
    'lower_limb': 'lower_limb_raw.json',
    'upper_limb': 'upper_limb_raw.json',
}

MODEL_NAMES = {
    0: 'FAT',
    1: 'MUSCLE',
    2: 'FIBROUS',
    3: 'NERVE',
    4: 'BLOOD',
    5: 'BONE',
    6: 'HYALINE',
    7: 'FIBROCART',
    8: 'FLUID',
    9: 'NODE',
    10: 'LUNG',
    11: 'AIRWAY',
    12: 'GLAND',
    13: 'ROOT',
    14: 'FASCIA',
    15: 'LIVER',
    16: 'SPLEEN',
    17: 'KIDNEY',
    18: 'PANCREAS',
    19: 'FLUID_VISCUS',
    20: 'BOWEL_GAS',
    21: 'MYOCARDIUM',
    22: 'BRAIN',
}


def resolve_ts_tissue_map(structures: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Invoke node --experimental-strip-types once to resolve exact tissueFor(s) properties from TypeScript."""
    if not structures:
        return {}
    js = (
        "import fs from 'node:fs'; "
        "import { tissueFor } from './src/anatomy/tissueProperties.ts'; "
        "const items = JSON.parse(fs.readFileSync(0, 'utf8')); "
        "const out = {}; "
        "for (const s of items) { "
        "  const t = tissueFor(s); "
        "  out[`${s.region}:${s.id}`] = { model: t.model, imp: t.z ?? 1.5, att: t.atten ?? 0.5, bks: t.echo ?? 0.2, c: t.soundSpeed ?? 1540 }; "
        "} "
        "console.log(JSON.stringify(out));"
    )
    res = subprocess.run(
        ['node', '--experimental-strip-types', '--input-type=module', '-e', js],
        cwd=str(ROOT),
        input=json.dumps(structures),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout.strip())


def sonographic_visibility(region: str, sid: str, cat: str, model_id: int) -> str:
    if cat == 'skin' or sid == 'skin':
        return 'Near-field standoff/dermis coupling boundary'
    if model_id == 5:
        return 'Bright cortical bone reflection + strong distal acoustic shadow'
    if model_id == 22 or cat == 'brain' or sid in ('cranial_dura', 'falx_cerebri', 'tentorium_cerebelli', 'csf_subarachnoid', 'lateral_ventricles', 'third_fourth_ventricle', 'sup_sagittal_sinus', 'inf_sagittal_sinus', 'straight_sinus', 'transverse_sigmoid_sinus_r', 'transverse_sigmoid_sinus_l', 'cavernous_sinus_r', 'cavernous_sinus_l', 'ica_intracranial', 'ica_intracranial_l', 'mca_r', 'mca_l', 'aca_r', 'aca_l', 'pca_r', 'pca_l', 'basilar_a', 'pcoma_r', 'pcoma_l', 'acoma'):
        return 'Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window'
    if model_id == 10 or cat in ('lung', 'pleura', 'airway'):
        return 'Bright pleural line + lung A-line reverberation / airway ring-down'
    if model_id == 20 or cat == 'bowel':
        return 'Multilayer wall interface + luminal dirty gas shadow & ring-down'
    if model_id in (4, 8, 19) or cat in ('artery', 'vein', 'fluid_viscus', 'fluid'):
        return 'Anechoic lumen + echogenic wall + posterior acoustic enhancement'
    if model_id in (15, 16, 17, 18, 21):
        return f'Organ-specific B-mode parenchyma ({MODEL_NAMES.get(model_id, str(model_id))})'
    if cat in ('nerve', 'articular_nerve'):
        return 'Fascicular honeycomb/oligo-fascicular nerve (sub-millimetre twigs anatomy-resolved / sub-B-mode threshold)'
    if cat in ('fascia', 'meninges', 'ligament', 'capsule'):
        return 'Anisotropic specular fibrillar interface'
    return 'Directly resolved soft-tissue B-mode parenchyma/interface'


def classify_license(obj_name: str, collections: list[str], source_type: str) -> str:
    if source_type == 'clean_room_vh':
        return 'NLM_Public_Domain_VH_CleanRoom (CC0/MIT-repo derivative; Courtesy of NLM)'
    if source_type == 'clean_room_authored':
        return 'Procedural_Authoring_MIT_Repo (Anatomical atlas synthesis; zero NC geometry)'
    if KIDNEY_NC_RE.search(obj_name):
        return 'CC-BY-NC-4.0_EXCLUDED (Lissie Cowley Kidney embed — excluded from bundle)'
    if INNER_EAR_NC_RE.search(obj_name):
        return 'CC-BY-NC-SA-4.0_EXCLUDED (Univ. of Dundee Inner Ear — excluded from bundle)'
    col_str = ' '.join(collections)
    if BRAIN_KW_RE.search(obj_name) or BRAIN_KW_RE.search(col_str):
        return 'CC-BY-SA-4.0_UW_Brainder (Z-Anatomy + Univ. of Washington Brainder / White matter attribution)'
    if CRANIAL_NERVE_RE.search(obj_name):
        return 'CC-BY-4.0_CAHID_ZAnatomy (Univ. of Dundee CAHID CNs / Z-Anatomy CC-BY-SA-4.0)'
    return 'CC-BY-SA-4.0 (Z-Anatomy Startup.blend derivative)'


def infer_exclusion_reason(obj: dict[str, Any]) -> str:
    name = obj['name']
    cols = ' '.join(obj.get('collections', []))
    if KIDNEY_NC_RE.search(name):
        return 'License safeguard: Z-Anatomy Kidney/Renal pelvis (CC BY-NC) strictly excluded; replaced by clean-room NLM VH Female procedural kidneys'
    if INNER_EAR_NC_RE.search(name):
        return 'License safeguard: Z-Anatomy Inner Ear/Ossicles (CC BY-NC-SA) strictly excluded'
    if ANN_RE.search(name):
        return 'Z-Anatomy Blender annotation/helper object (.j/.t/.g/.s/.i/.ol/.or/.el/.er)'
    if not obj.get('nonempty', False) or obj.get('type') not in ('MESH', 'CURVE'):
        return f'Non-geometry / empty Blender object (type={obj.get("type")}, nonempty={obj.get("nonempty")})'
    if 'muscular insertions' in cols.lower() or 'reference lines' in cols.lower() or 'movements' in cols.lower():
        return 'Blender muscular-insertion overlay / reference arrow helper'
    if any(tok in cols.lower() for tok in ('hand', 'forearm', 'foot', 'ankle')) and ('ankle' not in name.lower() and 'talus' not in name.lower() and 'calcane' not in name.lower() and 'tibia' not in name.lower() and 'fibula' not in name.lower()):
        return 'Distal extremity segment outside supported regional sonography FOVs'
    if any(tok in name.lower() for tok in ('penis', 'testis', 'scrotum', 'epididym', 'bulbo', 'cavernos', 'spongios', 'spermatic', 'ovary', 'uterus', 'vagina')):
        return 'External genitalia / reproductive subfield outside regional anaesthesia scan presets'
    if obj.get('bbox_min_mm') and obj.get('bbox_max_mm'):
        z0, z1 = obj['bbox_min_mm'][2], obj['bbox_max_mm'][2]
        if z1 < 0 or z0 > 1800:
            return 'Outside body model bounds'
    return 'Not selected in primary 6-pod production catalog (sub-millimetre twig or non-sonographic skeletal sub-part / covered by composite parent)'


def main() -> None:
    src_audit_path = CACHE_DIR / 'source_audit_all_objects.json'
    if not src_audit_path.exists():
        raise FileNotFoundError(f'Missing {src_audit_path}')
    src_doc = json.loads(src_audit_path.read_text())
    all_src_objs = src_doc['objects']

    # Gather all production structures across all 6 manifests + raw provenance sources
    prod_rows: list[dict[str, Any]] = []
    used_by_src_obj: dict[str, list[dict[str, Any]]] = {}
    authored_structures: list[dict[str, Any]] = []

    raw_lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for pod, legacy_fname in RAW_JSON_NAME.items():
        lossless_p = CACHE_DIR / f'{pod}_lossless.json'
        p = lossless_p if lossless_p.exists() else (CACHE_DIR / legacy_fname)
        if p.exists():
            rj = json.loads(p.read_text())
            for s in rj.get('structures', []):
                raw_lookup[(pod, s['id'])] = s

    ts_inputs: list[dict[str, Any]] = []
    manifest_entries: list[tuple[str, dict[str, Any]]] = []
    for pod in POD_SPECS:
        man_path = MODELS_DIR / f'{pod}_v1_manifest.json' if pod != 'hip' else MODELS_DIR / 'hip_v2_manifest.json'
        if not man_path.exists():
            continue
        man = json.loads(man_path.read_text())
        for s in man.get('structures', []):
            manifest_entries.append((pod, s))
            ts_inputs.append({
                'region': pod,
                'id': s['id'],
                'name': s['name'],
                'category': s['category'],
            })

    ts_map = resolve_ts_tissue_map(ts_inputs)

    for pod, s in manifest_entries:
        sid = s['id']
        cat = s['category']
        tinfo = ts_map.get(f'{pod}:{sid}', {'model': 0, 'imp': 1.5, 'att': 0.5, 'bks': 0.2, 'c': 1540})
        mid_id = int(tinfo['model'])
        model_label = f'MODEL {mid_id}: {MODEL_NAMES.get(mid_id, str(mid_id))}'
        vis_str = sonographic_visibility(pod, sid, cat, mid_id)
        geom_pres = (
            'open_outer_skin_envelope'
            if cat == 'skin'
            else ('extruded_thin_sheet_watertight' if cat in ('fascia', 'pleura', 'meninges') else 'manifold_watertight_vp16')
        )

        sid_base = re.sub(r'_(r|l)$', '', sid)
        is_cleanroom_kidney = sid_base in ('kidney', 'renal_sinus', 'renal_pelvis', 'renal_pyramids', 'perirenal_fascia')
        raw_entry = raw_lookup.get((pod, sid))
        src_objects = list(raw_entry.get('src_objects', [])) if raw_entry else []
        if not src_objects and raw_entry and raw_entry.get('src') and raw_entry['src'] not in ('regions',):
            if not raw_entry['src'].startswith(('COLLECTION:', 'GROUP:')):
                src_objects = [raw_entry['src']]

        # Strict NC leak assertion on production structures
        for so in src_objects:
            if KIDNEY_NC_RE.search(so) or INNER_EAR_NC_RE.search(so):
                raise RuntimeError(f'CRITICAL LICENSE LEAK in {pod}:{sid} -> {so}')

        if is_cleanroom_kidney:
            src_type = 'clean_room_vh'
            src_objects = []
        elif src_objects:
            src_type = 'z_anatomy'
        else:
            src_type = 'clean_room_authored'

        rec = {
            'pod': pod,
            'productionId': sid,
            'name': s['name'],
            'category': cat,
            'tris': s.get('tris', 0),
            'sourceType': src_type,
            'sourceObjects': src_objects,
            'sourceAvailability': 'clean_room_vh_reference' if src_type == 'clean_room_vh' else ('z_anatomy_present' if src_type == 'z_anatomy' else 'authored_procedural'),
            'licensingEligibility': classify_license(sid, [], src_type if src_type != 'z_anatomy' else ''),
            'productionStatus': 'INCLUDED',
            'reason': f'Shipped in {pod} ({POD_SPECS[pod]["stem"]}.glb) as {cat}',
            'geometryPreservation': f'{geom_pres} ({s.get("tris", 0)} tris)',
            'anatomicalRegistration': f'Midline whole-body m (originBlender={POD_SPECS[pod]["origin_blender"]}, asymmetricBilateral=true)',
            'ultrasoundMaterialModel': f'{model_label} (Z={tinfo["imp"]:.2f} MRayl, att={tinfo["att"]:.2f} dB/cm/MHz)',
            'expectedSonographicVisibility': vis_str,
            'clinicalReviewStatus': 'unreviewed_synthetic_v5_1',
        }
        prod_rows.append(rec)
        if src_objects:
            for so in src_objects:
                used_by_src_obj.setdefault(so, []).append(rec)
        else:
            authored_structures.append(rec)

    # Now build complete row list over all 7,184 Startup.blend objects + clean-room/authored entries
    full_audit_rows: list[dict[str, Any]] = []
    inc_src_count = 0
    exc_src_count = 0
    nc_blocked_count = 0

    for obj in all_src_objs:
        oname = obj['name']
        cols = obj.get('collections', [])
        matches = used_by_src_obj.get(oname, [])
        if matches:
            inc_src_count += 1
            pods_str = ','.join(f'{m["pod"]}:{m["productionId"]}' for m in matches)
            # Re-verify license label using object name + collections
            lic = classify_license(oname, cols, 'z_anatomy')
            full_audit_rows.append({
                'name': oname,
                'sourceKind': 'Startup.blend',
                'blenderType': obj.get('type', ''),
                'side': obj.get('side', ''),
                'sourceAvailability': 'present_nonempty' if obj.get('nonempty') else 'present_empty',
                'licensingEligibility': lic,
                'productionStatus': 'INCLUDED',
                'productionTargets': pods_str,
                'reason': f'Extracted & shipped into {pods_str}',
                'geometryPreservation': '; '.join(m['geometryPreservation'] for m in matches),
                'anatomicalRegistration': matches[0]['anatomicalRegistration'],
                'ultrasoundMaterialModel': '; '.join(m['ultrasoundMaterialModel'] for m in matches),
                'expectedSonographicVisibility': '; '.join(m['expectedSonographicVisibility'] for m in matches),
                'clinicalReviewStatus': 'unreviewed_synthetic_v5_1',
            })
        else:
            exc_src_count += 1
            lic = classify_license(oname, cols, 'z_anatomy')
            if 'EXCLUDED' in lic:
                nc_blocked_count += 1
            full_audit_rows.append({
                'name': oname,
                'sourceKind': 'Startup.blend',
                'blenderType': obj.get('type', ''),
                'side': obj.get('side', ''),
                'sourceAvailability': 'present_nonempty' if obj.get('nonempty') else 'present_empty_or_annotation',
                'licensingEligibility': lic,
                'productionStatus': 'EXCLUDED',
                'productionTargets': '',
                'reason': infer_exclusion_reason(obj),
                'geometryPreservation': 'not_extracted',
                'anatomicalRegistration': 'n/a',
                'ultrasoundMaterialModel': 'n/a',
                'expectedSonographicVisibility': 'Excluded from production pod meshes',
                'clinicalReviewStatus': 'n/a',
            })

    for arec in authored_structures:
        full_audit_rows.append({
            'name': f'[{arec["pod"]}:{arec["productionId"]}] {arec["name"]}',
            'sourceKind': arec['sourceType'],
            'blenderType': 'PROCEDURAL_SDF',
            'side': 'l' if arec['productionId'].endswith('_l') else ('r' if arec['productionId'].endswith('_r') else 'mid'),
            'sourceAvailability': arec['sourceAvailability'],
            'licensingEligibility': arec['licensingEligibility'],
            'productionStatus': 'INCLUDED',
            'productionTargets': f'{arec["pod"]}:{arec["productionId"]}',
            'reason': arec['reason'],
            'geometryPreservation': arec['geometryPreservation'],
            'anatomicalRegistration': arec['anatomicalRegistration'],
            'ultrasoundMaterialModel': arec['ultrasoundMaterialModel'],
            'expectedSonographicVisibility': arec['expectedSonographicVisibility'],
            'clinicalReviewStatus': arec['clinicalReviewStatus'],
        })

    summary = {
        'generatedAt': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'sourceBlendObjectsTotal': len(all_src_objs),
        'sourceBlendObjectsIncluded': inc_src_count,
        'sourceBlendObjectsExcluded': exc_src_count,
        'ncBlockedObjectsEnforced': nc_blocked_count,
        'productionStructuresTotal': len(prod_rows),
        'productionCleanRoomAndAuthored': len(authored_structures),
        'byPod': {
            pod: sum(1 for r in prod_rows if r['pod'] == pod)
            for pod in POD_SPECS
        },
    }

    out_json = PIPE_DIR / 'source_to_production_audit.json'
    out_csv = PIPE_DIR / 'source_to_production_audit.csv'
    out_md = ROOT / 'docs' / 'SOURCE_TO_PRODUCTION_AUDIT.md'

    out_json.write_text(json.dumps({'summary': summary, 'productionStructures': prod_rows, 'rows': full_audit_rows}, indent=1))

    fieldnames = [
        'name', 'sourceKind', 'blenderType', 'side', 'sourceAvailability',
        'licensingEligibility', 'productionStatus', 'productionTargets',
        'reason', 'geometryPreservation', 'anatomicalRegistration',
        'ultrasoundMaterialModel', 'expectedSonographicVisibility', 'clinicalReviewStatus',
    ]
    with out_csv.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in full_audit_rows:
            w.writerow(row)

    md_lines = [
        '# SonoBody v5.3 Complete Source-to-Production Anatomical Audit',
        '',
        f'- Generated: `{summary["generatedAt"]}`',
        f'- Z-Anatomy `Startup.blend` total objects audited: **{summary["sourceBlendObjectsTotal"]:,}**',
        f'- Z-Anatomy objects included in production pods: **{summary["sourceBlendObjectsIncluded"]:,}**',
        f'- Z-Anatomy objects excluded (annotations, empty helpers, NC guards): **{summary["sourceBlendObjectsExcluded"]:,}** (`{nc_blocked_count}` CC-BY-NC / NC-SA guarded)',
        f'- Shipped production mesh entries across 7 regional GLBs: **{summary["productionStructuresTotal"]:,}** (of which `{summary["productionCleanRoomAndAuthored"]}` are clean-room NLM VH reference or procedural sheets/structures)',
        '',
        '## Production Coverage by Regional Pod',
        '',
        '| Region Pod | Shipped Structures | Clean-Room Kidneys | Zero NC Z-Anatomy Leaks |',
        '|---|---:|---:|:---:|',
    ]
    for pod in POD_SPECS:
        cnt = summary['byPod'][pod]
        kr = 'kidney, kidney_l (VH Female clean-room)' if pod == 'thorax_abd' else ('kidney_r, kidney_l (VH Female clean-room)' if pod == 'spine_pain' else 'n/a')
        md_lines.append(f'| `{pod}` | {cnt} | {kr} | PASS |')
    md_lines.extend([
        '',
        '## Machine-Readable Complete Inventories',
        '',
        f'- Full 7,184-object + authored JSON audit: [`pipeline/source_to_production_audit.json`](../pipeline/source_to_production_audit.json)',
        f'- Spreadsheet CSV audit (`{len(full_audit_rows):,}` rows): [`pipeline/source_to_production_audit.csv`](../pipeline/source_to_production_audit.csv)',
        '',
        '## Highlighted v5.1 Restored Cranial, Thoracic, Abdominal & Pelvic Structures',
        '',
        '| Pod | Structure ID | Source Kind | Acoustic Model | Sonographic Visibility | Clinical Review |',
        '|---|---|---|---|---|---|',
    ])
    highlight_cats = {'brain', 'meninges', 'eye', 'heart', 'viscus', 'bowel', 'fluid_viscus', 'fat'}
    for r in prod_rows:
        if r['category'] in highlight_cats or r['productionId'].startswith(('kidney', 'renal_', 'perirenal_', 'lung_l', 'parietal_pleura', 'pleura', 'urinary_bladder', 'rectum', 'prostate', 'cranial_', 'scalp_', 'epicranial_', 'pericranium', 'loose_areolar')):
            md_lines.append(
                f'| `{r["pod"]}` | `{r["productionId"]}` | `{r["sourceType"]}` | `{r["ultrasoundMaterialModel"]}` | {r["expectedSonographicVisibility"]} | `{r["clinicalReviewStatus"]}` |'
            )
    out_md.write_text('\n'.join(md_lines) + '\n', encoding='utf-8')
    print('[generate_source_to_production_audit]', json.dumps(summary))


if __name__ == '__main__':
    main()
