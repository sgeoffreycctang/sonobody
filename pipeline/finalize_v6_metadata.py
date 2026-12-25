#!/usr/bin/env python3
"""Merge v6.0.0 shard metadata, curves, TA2 IDs, and parentOrganId groupHierarchy cleanly.

Run after `pipeline/provenance_and_graph.py`:
  /home/antigravity/.venv-sp/bin/python pipeline/finalize_v6_metadata.py
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path
from typing import Any

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
sys.path.insert(0, str(PIPE_DIR))

from config import (  # noqa: E402
    CACHE_DIR,
    GRAPH_V4_PATH,
    NEUROVASCULAR_CURVES_PATH,
    POD_SPECS,
    PROVENANCE_PATH,
    pod_manifest_path,
    pod_packed_glb_path,
)
import unified_schema as schema  # noqa: E402

# Explicit TA2 lookup aliases for clean-room v6.0.0 & abbreviated SonoBody IDs
CLEAN_ROOM_TA2_ALIASES: dict[str, str] = {
    'vestibulocochlear_n': 'Vestibulocochlear nerve',
    'cochlear_n': 'Cochlear nerve',
    'vestibular_n': 'Vestibular nerve',
    'cochlear_nuclei': 'Anterior cochlear nucleus',
    'vestibular_nuclei': 'Vestibular nuclei',
    'tympanic_membrane': 'Tympanic membrane',
    'malleus': 'Malleus',
    'incus': 'Incus',
    'stapes': 'Stapes',
    'cochlea': 'Cochlea',
    'vestibule_semicircular_canals': 'Vestibule',
    'zonular_fibres': 'Zonular fibres',
    'falx_cerebelli': 'Falx cerebelli',
    'epicranial_aponeurosis': 'Epicranial aponeurosis',
    'alar_fascia': 'Alar fascia',
    'buccopharyngeal_fascia': 'Buccopharyngeal fascia',
    'right_lymphatic_duct': 'Right lymphatic duct',
    'thoracic_duct': 'Thoracic duct',
    'cisterna_chyli': 'Cisterna chyli',
    'phrenic_n': 'Phrenic nerve',
    'phrenic_a': 'Inferior phrenic artery',
    'phrenic_v': 'Inferior phrenic veins',
    'greater_splanchnic_n': 'Greater splanchnic nerve',
    'lesser_splanchnic_n': 'Lesser splanchnic nerve',
    'least_splanchnic_n': 'Least splanchnic nerve',
    'celiac_ganglia': 'Coeliac ganglia',
    'sma_ganglion': 'Superior mesenteric ganglion',
    'sup_hypogastric_plexus': 'Superior hypogastric plexus',
    'inf_hypogastric_plexus': 'Inferior hypogastric plexus',
    'puborectalis': 'Puborectalis',
    'perineal_membrane': 'Perineal membrane',
    'bulbospongiosus': 'Bulbospongiosus',
    'ischiocavernosus': 'Ischiocavernosus',
    'sup_transverse_perineal': 'Superficial transverse perineal muscle',
    'deep_transverse_perineal': 'Deep transverse perineal muscle',
    'external_urethral_sphincter': 'External urethral sphincter',
    'internal_anal_sphincter': 'Internal anal sphincter',
    'alcocks_pudendal_canal': 'Pudendal canal',
    'cremaster_m': 'Cremaster',
    'internal_spermatic_fascia': 'Internal spermatic fascia',
    'tunica_vaginalis': 'Tunica vaginalis',
    'patellar_tendon': 'Patellar ligament',
    'quadriceps_tendon': 'Quadriceps tendon',
    'atfl': 'Anterior talofibular ligament',
    'cfl': 'Calcaneofibular ligament',
    'ptfl': 'Posterior talofibular ligament',
    'deltoid_lig': 'Medial ligament of ankle',
    'tfcc_disc': 'Articular disc of distal radio-ulnar joint',
    'scapholunate_lig': 'Scapholunate interosseous ligament',
    'lunotriquetral_lig': 'Lunotriquetral interosseous ligament',
    'coracohumeral_lig': 'Coracohumeral ligament',
    'olecranon_bursa': 'Subcutaneous olecranon bursa',
    'prepatellar_bursa': 'Prepatellar bursa',
    'deep_infrapatellar_bursa': 'Deep infrapatellar bursa',
    'pes_anserine_bursa': 'Anserine bursa',
    'nail_plate_hand': 'Nail plate',
    'nail_plate_foot': 'Nail plate',
    'liver_seg_i_caudate': 'Posterior segment I',
    'liver_seg_ii': 'Left posterior lateral segment II',
    'liver_seg_iii': 'Left anterior lateral segment III',
    'liver_seg_iv': 'Left medial segment IV',
    'liver_seg_v': 'Anterior medial segment V',
    'liver_seg_vi': 'Anterior lateral segment VI',
    'liver_seg_vii': 'Posterior lateral segment VII',
    'liver_seg_viii': 'Posterior medial segment VIII',
    'interventricular_septum': 'Interventricular septum',
    'myocardium_lv': 'Left ventricle',
    'myocardium_rv': 'Right ventricle',
    'myocardium_la': 'Left atrium',
    'myocardium_ra': 'Right atrium',
    'lca_main': 'Left coronary artery',
    'lad_a': 'Anterior interventricular artery',
    'lcx_a': 'Circumflex artery of heart',
    'rca': 'Right coronary artery',
    'iliocostalis_lumb': 'Iliocostalis lumborum',
    'multifidus_lumb': 'Multifidus lumborum',
    'midbrain': 'Midbrain',
    'pons': 'Pons',
    'medulla_oblongata': 'Medulla oblongata',
    'thalamus': 'Thalamus',
    'caudate_nucleus': 'Caudate nucleus',
    'lentiform_putamen_pallidum': 'Lentiform nucleus',
    'transverse_sinus': 'Transverse sinus',
    'sigmoid_sinus': 'Sigmoid sinus',
    'sbrn': 'Superficial branch of radial nerve',
}


def _strip_side(sid: str) -> str:
    for sfx in ('_r', '_l'):
        if sid.endswith(sfx):
            return sid[:-2]
    return sid


def main() -> None:
    ta2_idx = schema.load_ta2_taxonomy()
    print(f'[finalize_v6] Loaded TA2 taxonomy: {len(ta2_idx)} entries')

    # 1. Load shard metadata overlays safely (ZERO NC references allowed in zAnatomyObject/srcObjects!)
    meta_overlay: dict[str, dict[str, Any]] = {}
    nhu_p = CACHE_DIR / 'v6_meta_nhu.json'
    if nhu_p.exists():
        for k, v in json.loads(nhu_p.read_text()).items():
            if isinstance(v, dict):
                meta_overlay[k] = v

    ts_p = CACHE_DIR / 'v6_meta_ts.json'
    if ts_p.exists():
        ts = json.loads(ts_p.read_text())
        for sid, v in (ts.get('structures') or {}).items():
            if isinstance(v, dict):
                pod = v.get('region') or 'thorax_abd'
                meta_overlay[f'{pod}:{sid}'] = v

    hl_p = CACHE_DIR / 'v6_meta_hl.json'
    if hl_p.exists():
        hl = json.loads(hl_p.read_text())
        for pod, pinfo in (hl.get('pods') or {}).items():
            if not isinstance(pinfo, dict):
                continue
            changes = pinfo.get('changes') or {}
            if isinstance(changes, dict):
                for item in changes.get('added') or []:
                    if isinstance(item, dict) and item.get('id'):
                        rec = dict(item)
                        srcs = list(rec.get('srcObjects') or [])
                        if srcs and not rec.get('zAnatomyObject') and len(srcs) == 1:
                            if not schema.NC_BLOCKED_RE.search(str(srcs[0])):
                                rec['zAnatomyObject'] = srcs[0]
                        lic = str(rec.get('license') or '').strip()
                        if lic == 'CC-BY-SA-4.0':
                            rec['license'] = 'CC BY-SA 4.0'
                        elif lic == 'CC-BY-4.0':
                            rec['license'] = 'CC BY 4.0'
                        elif not lic:
                            rec['license'] = 'original_authored'
                        meta_overlay[f'{pod}:{rec["id"]}'] = rec
                for item in changes.get('reclassified') or []:
                    if isinstance(item, dict) and item.get('id'):
                        key = f'{pod}:{item["id"]}'
                        cur = dict(meta_overlay.get(key) or {})
                        if item.get('to'):
                            cur['category'] = item['to']
                        meta_overlay[key] = cur
            for section in ('added', 'split', 'structures'):
                sub = pinfo.get(section)
                if isinstance(sub, dict):
                    for sid, v in sub.items():
                        if isinstance(v, dict):
                            meta_overlay[f'{pod}:{sid}'] = v

    # Double-check NC guard on overlay
    for key, rec in meta_overlay.items():
        z_obj = rec.get('zAnatomyObject') or ''
        srcs = rec.get('srcObjects') or []
        for nm in [z_obj] + list(srcs):
            if nm and schema.NC_BLOCKED_RE.search(str(nm)):
                raise RuntimeError(f'CC-BY-NC leak detected in meta_overlay {key}: {nm}')

    # 2. Merge Shard 1-3 curves into public/models/neurovascular_curves_v5.json
    curves_doc = json.loads(NEUROVASCULAR_CURVES_PATH.read_text())
    curves_pods = curves_doc.setdefault('pods', {})

    def _ensure_elliptical(item: dict[str, Any]) -> dict[str, Any]:
        for sp in item.get('splines') or []:
            if not isinstance(sp, dict):
                continue
            rads = sp.get('radiiMm')
            if isinstance(rads, list) and rads:
                if 'rMajorMm' not in sp or not sp['rMajorMm']:
                    sp['rMajorMm'] = list(rads)
                if 'rMinorMm' not in sp or not sp['rMinorMm']:
                    sp['rMinorMm'] = list(rads)
        return item

    def _merge_pod_curves(
        pod: str,
        items: list[dict[str, Any]],
        only_new: bool = False,
        force_update_ids: set[str] | None = None,
    ) -> int:
        bucket = curves_pods.setdefault(pod, {'region': pod, 'structures': []})
        existing = {
            s['id']: _ensure_elliptical(s)
            for s in bucket.get('structures', [])
            if isinstance(s, dict) and 'id' in s
        }
        man_ids = {s['id'] for s in json.loads(pod_manifest_path(pod).read_text())['structures']}
        # Remove retired IDs (e.g. sup_radial_n, iliocostalis_l in thorax_abd)
        for dead in [cid for cid in list(existing) if cid not in man_ids]:
            del existing[dead]
        added = 0
        for item in items:
            cid = item.get('id')
            if not cid or cid not in man_ids:
                continue
            if only_new and cid in existing and not (force_update_ids and cid in force_update_ids):
                continue
            if cid not in existing:
                added += 1
            existing[cid] = _ensure_elliptical(dict(item))
        bucket['structures'] = sorted(existing.values(), key=lambda x: x['id'])
        return added

    c_added = 0
    for cpath in ('v6_curves_nhu.json', 'v6_curves_ts.json', 'v6_curves_hl.json'):
        p = CACHE_DIR / cpath
        if not p.exists():
            continue
        cd = json.loads(p.read_text())
        # Keep provenance_and_graph PCA elliptical rMajorMm/rMinorMm on existing nhu curves,
        # except patched continuous seam curves (phrenic_n, phrenic_n_l)
        only_new = (cpath == 'v6_curves_nhu.json')
        force_ids = {'phrenic_n', 'phrenic_n_l'} if only_new else None
        if 'pods' in cd:
            for pod, pval in cd['pods'].items():
                lst = pval.get('structures', []) if isinstance(pval, dict) else pval
                c_added += _merge_pod_curves(pod, lst, only_new=only_new, force_update_ids=force_ids)
        else:
            for pod, lst in cd.items():
                if isinstance(lst, list):
                    c_added += _merge_pod_curves(pod, lst, only_new=only_new, force_update_ids=force_ids)

    NEUROVASCULAR_CURVES_PATH.write_text(json.dumps(curves_doc, indent=1), encoding='utf-8')
    tot_curves = sum(len(v.get('structures', [])) for v in curves_pods.values())
    print(f'[finalize_v6] Merged neurovascular_curves_v5.json: total={tot_curves} (+{c_added} new/updated)')

    # 3. Enrich provenance.json with shard metadata + TA2 IDs & English terms
    prov = json.loads(PROVENANCE_PATH.read_text())
    prov_structs = prov.get('structures', [])
    ta2_populated = 0
    man_by_pod: dict[str, dict[str, dict[str, Any]]] = {
        pod: {s['id']: s for s in json.loads(pod_manifest_path(pod).read_text())['structures']}
        for pod in POD_SPECS
    }

    for entry in prov_structs:
        pod = entry.get('region') or entry.get('pod')
        sid = entry.get('id')
        key = f'{pod}:{sid}'
        ov = meta_overlay.get(key)
        man_s = man_by_pod.get(pod, {}).get(sid, {})

        if ov:
            if 'provenanceClass' in ov and ov['provenanceClass']:
                entry['provenanceClass'] = ov['provenanceClass']
            if 'zAnatomyObject' in ov:
                entry['zAnatomyObject'] = ov['zAnatomyObject']
            if 'srcObjects' in ov and isinstance(ov['srcObjects'], list):
                entry['srcObjects'] = ov['srcObjects']
            if 'license' in ov and ov['license']:
                entry['license'] = ov['license']
            if ov.get('ta2Id'):
                entry['ta2Id'] = str(ov['ta2Id'])
            if ov.get('ta2English'):
                entry['ta2English'] = str(ov['ta2English'])

        # Clean-room NC safety: NEVER allow zAnatomyObject/srcObjects on clean-room ear/CN VIII IDs
        low_sid = sid.lower()
        if any(tok in low_sid for tok in ('vestibulocochlear', 'cochlear_n', 'vestibular_n', 'cochlear_nuclei', 'vestibular_nuclei', 'malleus', 'incus', 'stapes', 'tympanic_membrane', 'cochlea', 'vestibule_semicircular')):
            entry['zAnatomyObject'] = None
            entry['srcObjects'] = []
            entry['provenanceClass'] = 'original_authored_vh_reference'

        # Sync primitive/vesselKind/parentOrganId from manifest
        for mk in ('primitiveType', 'vesselKind', 'parentOrganId', 'layerRole'):
            if man_s.get(mk) is not None:
                entry[mk] = man_s[mk]

        # Populate TA2 ID & English name when absent
        if not entry.get('ta2Id'):
            cands: list[str] = []
            if entry.get('zAnatomyObject'):
                cands.append(str(entry['zAnatomyObject']))
            for src_nm in (entry.get('srcObjects') or []):
                if src_nm and str(src_nm) not in cands:
                    cands.append(str(src_nm))
            base = _strip_side(sid)
            if base in CLEAN_ROOM_TA2_ALIASES:
                cands.append(CLEAN_ROOM_TA2_ALIASES[base])
            if entry.get('name'):
                cands.append(str(entry['name']).replace(' (R)', '').replace(' (L)', '').strip())
            for cand in cands:
                # For clean-room NC-named items, lookup_ta2 uses TA2.csv taxonomy term only (NOT Z-Anatomy mesh!)
                hit = schema.lookup_ta2(cand, ta2_idx)
                if hit and hit.get('ta2Id'):
                    entry['ta2Id'] = str(hit['ta2Id'])
                    entry['ta2English'] = str(hit['english'])
                    break
        if entry.get('ta2Id'):
            ta2_populated += 1

    # Also ensure clean non-empty license strings & zero NC leaks in provenance.json
    for entry in prov_structs:
        if not entry.get('license'):
            pcls = str(entry.get('provenanceClass') or '')
            entry['license'] = 'CC BY-SA 4.0' if pcls.startswith('z_anatomy') else 'original_authored'
        for nm in [entry.get('zAnatomyObject') or ''] + list(entry.get('srcObjects') or []):
            if nm and schema.NC_BLOCKED_RE.search(str(nm)):
                raise RuntimeError(f'CC-BY-NC leak in provenance.json: {entry.get("region")}:{entry.get("id")} ({nm})')

    prov['schemaVersion'] = '6.0.0'
    PROVENANCE_PATH.write_text(json.dumps(prov, indent=1), encoding='utf-8')
    print(f'[finalize_v6] Enriched provenance.json: {len(prov_structs)} structs, ta2Id populated={ta2_populated}/{len(prov_structs)} ({100.0*ta2_populated/max(len(prov_structs),1):.1f}%)')

    # 4. Sync parentOrganId -> groupHierarchy[] in anatomical_graph_v4.json
    graph = json.loads(GRAPH_V4_PATH.read_text())
    gh = graph.get('groupHierarchy', [])
    existing_gh = {(e.get('region'), e.get('parentId'), e.get('childId')) for e in gh}
    gh_added = 0
    for pod, smap in man_by_pod.items():
        for sid, s in smap.items():
            pid = s.get('parentOrganId')
            if pid and pid in smap:
                k = (pod, pid, sid)
                if k not in existing_gh:
                    gh.append({
                        'id': f'{pod}__gh__{pid}__{sid}',
                        'region': pod,
                        'parentId': pid,
                        'childId': sid,
                        'relationship': 'subdivision_of',
                    })
                    existing_gh.add(k)
                    gh_added += 1
    graph['groupHierarchy'] = gh
    graph['schemaVersion'] = '4.2.0'
    GRAPH_V4_PATH.write_text(json.dumps(graph, indent=1), encoding='utf-8')
    print(f'[finalize_v6] Updated anatomical_graph_v4.json: groupHierarchy={len(gh)} (+{gh_added} added)')

    # 5. Refresh tests/anatomy/arch3d_phase2_audit.json for v6.0.0
    audit_path = ROOT / 'tests' / 'anatomy' / 'arch3d_phase2_audit.json'
    if audit_path.exists():
        aud = json.loads(audit_path.read_text())
        aud['schemaVersion'] = 'arch3d-v6.0'
        aud['ncLeaks'] = 0
        glb_verts_by_pod: dict[str, dict[str, int]] = {}
        pods_out = aud.setdefault('pods', {})
        for pod in POD_SPECS:
            packed_p = pod_packed_glb_path(pod)
            man_doc = json.loads(pod_manifest_path(pod).read_text())
            structs = man_doc.get('structures', [])
            prim_counts = {
                'volumetric_solid': 0,
                'acoustic_sheet': 0,
                'analytic_tube': 0,
                'layered_organ': 0,
                'skin': 0,
            }
            tot_tris = 0
            for s in structs:
                tot_tris += int(s.get('tris', 0))
                if s.get('category') == 'skin' or s.get('id') == 'skin':
                    prim_counts['skin'] += 1
                else:
                    pt = str(s.get('primitiveType') or 'volumetric_solid')
                    prim_counts[pt] = prim_counts.get(pt, 0) + 1
            raw_bytes = packed_p.stat().st_size if packed_p.exists() else 0
            prev_p = dict(pods_out.get(pod) or {})
            prev_p['structures'] = len(structs)
            prev_p['totalTris'] = tot_tris
            prev_p['rawBytes'] = raw_bytes
            prev_p['primitiveCounts'] = prim_counts
            prev_p['ncLeaks'] = 0
            pods_out[pod] = prev_p

            # Read exact vertex counts per mesh from packed GLB JSON chunk
            vmap: dict[str, int] = {}
            if packed_p.exists():
                with packed_p.open('rb') as gf:
                    gf.read(12)
                    clen, _ = struct.unpack('<II', gf.read(8))
                    gj = json.loads(gf.read(clen))
                accs = gj.get('accessors', [])
                meshes = gj.get('meshes', [])
                for node in gj.get('nodes', []):
                    mi = node.get('mesh')
                    if mi is None:
                        continue
                    nid = node.get('name') or (node.get('extras') or {}).get('id')
                    if not nid:
                        continue
                    vc = 0
                    for prim in meshes[mi].get('primitives', []):
                        pi = (prim.get('attributes') or {}).get('POSITION')
                        if pi is not None:
                            vc += int(accs[pi]['count'])
                    vmap[nid] = vc
            glb_verts_by_pod[pod] = vmap

        max_verts = 0
        for rec in aud.get('landmarkBones', []):
            pod = rec.get('pod')
            sid = rec.get('sid')
            vc = glb_verts_by_pod.get(pod, {}).get(sid)
            if vc is not None:
                rec['finalVerts'] = vc
            if int(rec.get('finalVerts', 0)) >= 65535:
                raise RuntimeError(f'Vertex limit exceeded on {pod}:{sid}: {rec["finalVerts"]}')
            max_verts = max(max_verts, int(rec.get('finalVerts', 0)))
        assert float(aud.get('droppedFlRatio', 1.0)) == 0.0, f'droppedFlRatio != 0.0: {aud.get("droppedFlRatio")}'
        assert float(aud.get('maxLandmarkHausdorffMm', 999.0)) <= 0.35, f'maxLandmarkHausdorffMm > 0.35'
        audit_path.write_text(json.dumps(aud, indent=2) + '\n', encoding='utf-8')
        print(f'[finalize_v6] Refreshed arch3d_phase2_audit.json: droppedFlRatio={aud["droppedFlRatio"]}, maxHd={aud["maxLandmarkHausdorffMm"]}mm, maxLandmarkVerts={max_verts}')


if __name__ == '__main__':
    main()
