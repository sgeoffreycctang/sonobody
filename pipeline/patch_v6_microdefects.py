#!/usr/bin/env python3
"""Surgical v6.0.0 micro-defect patcher for the 4 deterministic gate issues:
1. head_face:mental_n -> inf_alveolar_n gap (1.850 mm -> < 0.4 mm)
2. thorax_abd:myocardium_la / _ra / _rv -> keep primary closed component (comps=1)
3. thorax_abd:peritoneum -> eliminate 3 quantized degenerate sliver tris
4. neck_bp <-> thorax_abd: phrenic_n & phrenic_n_l continuous seam curves & meshes
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

PIPE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE_DIR))

from config import CACHE_DIR, NEUROVASCULAR_CURVES_PATH, POD_SPECS  # noqa: E402
from mesh_repair import open_sheet_topology_stats, welded_topology_stats  # noqa: E402
from precision_roi import (  # noqa: E402
    _rebake_missing_attrs,
    load_pod_scene_raw,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)


def _master_mm_to_three_local(pts_mm: np.ndarray, pod: str) -> np.ndarray:
    orig_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    p = np.asarray(pts_mm, dtype=np.float64) * 1e-3
    x = p[:, 0] - orig_b[0]
    y = p[:, 2] - orig_b[2]
    z = -(p[:, 1] - orig_b[1])
    return np.column_stack([x, y, z])


def _compact_mesh_and_attrs(
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict[str, np.ndarray],
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    used = np.zeros(len(V), dtype=bool)
    used[F.ravel()] = True
    keep = np.flatnonzero(used)
    remap = np.full(len(V), -1, dtype=np.int64)
    remap[keep] = np.arange(len(keep), dtype=np.int64)
    V_new = np.ascontiguousarray(V[keep], dtype=np.float64)
    F_new = np.ascontiguousarray(remap[F], dtype=np.int64)
    attrs_new: dict[str, np.ndarray] = {}
    for k, arr in (attrs or {}).items():
        if isinstance(arr, np.ndarray) and len(arr) == len(V):
            attrs_new[k] = np.ascontiguousarray(arr[keep])
    return V_new, F_new, attrs_new


def _keep_largest_component(entry: dict[str, Any]) -> tuple[int, int]:
    V = np.asarray(entry['V'], dtype=np.float64)
    F = np.asarray(entry['F'], dtype=np.int64)
    # Weld vertices identically to welded_topology_stats, then group faces by shared edges
    Vq = np.round(V, 7)
    _, inv = np.unique(Vq, axis=0, return_inverse=True)
    Fw = inv[F]
    edge_to_face: dict[tuple[int, int], int] = {}
    rows: list[int] = []
    cols: list[int] = []
    for fi in range(len(Fw)):
        a, b, c = int(Fw[fi, 0]), int(Fw[fi, 1]), int(Fw[fi, 2])
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            prev = edge_to_face.get(key)
            if prev is None:
                edge_to_face[key] = fi
            else:
                rows.append(prev)
                cols.append(fi)
                rows.append(fi)
                cols.append(prev)
    nf = len(F)
    adj = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(nf, nf))
    n_cc, f_labels = connected_components(adj, directed=False)
    if n_cc <= 1:
        return n_cc, nf
    counts = np.bincount(f_labels, minlength=n_cc)
    best_cc = int(np.argmax(counts))
    F_keep = F[f_labels == best_cc]
    V_new, F_new, attrs_new = _compact_mesh_and_attrs(V, F_keep, entry.get('attrs') or {})
    entry['V'] = V_new
    entry['F'] = F_new
    entry['attrs'] = attrs_new
    return n_cc, len(F_new)


def _collapse_quantized_degen_tris(
    entry: dict[str, Any],
    scene_lo: np.ndarray,
    scene_hi: np.ndarray,
    max_iters: int = 80,
) -> tuple[int, int]:
    V = np.asarray(entry['V'], dtype=np.float64).copy()
    F = np.asarray(entry['F'], dtype=np.int64).copy()
    attrs = dict(entry.get('attrs') or {})
    span = np.maximum(scene_hi - scene_lo, 1e-9)
    iso_step = float(np.max(span)) / 65535.0
    step = np.array([iso_step, iso_step, iso_step], dtype=np.float64)
    collapsed = 0

    for _ in range(max_iters):
        Vq = np.round((V - scene_lo) / step) * step + scene_lo
        a, b, c = Vq[F[:, 0]], Vq[F[:, 1]], Vq[F[:, 2]]
        same_v = (
            np.all(a == b, axis=1)
            | np.all(b == c, axis=1)
            | np.all(c == a, axis=1)
        )
        cr = np.cross(b - a, c - a)
        cr2 = np.sum(cr * cr, axis=1)
        bad = np.flatnonzero(same_v | (cr2 < 1e-18))
        if len(bad) == 0:
            break

        # Build edge -> face count & vertex -> neighbor sets once per pass
        e_count: dict[tuple[int, int], int] = defaultdict(int)
        v_nbrs: dict[int, set[int]] = defaultdict(set)
        for fi in range(len(F)):
            i0, i1, i2 = int(F[fi, 0]), int(F[fi, 1]), int(F[fi, 2])
            for u, v in ((i0, i1), (i1, i2), (i2, i0)):
                lo, hi = (u, v) if u < v else (v, u)
                e_count[(lo, hi)] += 1
                v_nbrs[u].add(v)
                v_nbrs[v].add(u)

        did_any = False
        dead_v: set[int] = set()
        for fi in bad:
            tri = [int(F[fi, 0]), int(F[fi, 1]), int(F[fi, 2])]
            if any(v in dead_v for v in tri):
                continue
            cand_edges = [(tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])]
            cand_edges.sort(key=lambda uv: float(np.linalg.norm(V[uv[0]] - V[uv[1]])))
            for u, v in cand_edges:
                lo, hi = (u, v) if u < v else (v, u)
                cnt = e_count.get((lo, hi), 0)
                if cnt not in (1, 2):
                    continue
                common = v_nbrs[u] & v_nbrs[v]
                if len(common) != cnt:
                    continue
                # Collapse u -> v (keep V[v] unchanged for minimal drift)
                F[F == u] = v
                dead_v.add(u)
                dead_v.add(v)
                collapsed += 1
                did_any = True
                break

        if not did_any:
            # Fallback: slightly nudge unique vertices of remaining bad tris on non-quantized grid?
            # Safer: check if any edge can be flipped or nudge farthest vertex off collinear line
            for fi in bad:
                i0, i1, i2 = int(F[fi, 0]), int(F[fi, 1]), int(F[fi, 2])
                e_lens = [
                    (float(np.linalg.norm(V[i1] - V[i0])), i2, i0, i1),
                    (float(np.linalg.norm(V[i2] - V[i1])), i0, i1, i2),
                    (float(np.linalg.norm(V[i0] - V[i2])), i1, i2, i0),
                ]
                e_lens.sort(reverse=True)
                _, apex, p0, p1 = e_lens[0]
                # Shift apex by 1.5 quantization steps perpendicular to edge
                ed = V[p1] - V[p0]
                en = np.linalg.norm(ed)
                if en < 1e-9:
                    continue
                ed = ed / en
                ref = np.array([0.0, 0.0, 1.0]) if abs(ed[2]) < 0.8 else np.array([1.0, 0.0, 0.0])
                perp = np.cross(ed, ref)
                perp = perp / max(np.linalg.norm(perp), 1e-9)
                V[apex] = V[apex] + perp * (float(np.max(step)) * 2.0)
                did_any = True
            if not did_any:
                break

        # Drop degenerate faces where two vertex indices match
        valid = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])
        F = F[valid]

    # Verify zero quantized degenerates remain
    Vq = np.round((V - scene_lo) / step) * step + scene_lo
    a, b, c = Vq[F[:, 0]], Vq[F[:, 1]], Vq[F[:, 2]]
    same_v = np.all(a == b, axis=1) | np.all(b == c, axis=1) | np.all(c == a, axis=1)
    cr = np.cross(b - a, c - a)
    rem_bad = int(np.sum(same_v | (np.sum(cr * cr, axis=1) < 1e-18)))

    V_new, F_new, attrs_new = _compact_mesh_and_attrs(V, F, attrs)
    entry['V'] = V_new
    entry['F'] = F_new
    entry['attrs'] = attrs_new
    return collapsed, rem_bad


def _update_tube_entry(entry: dict[str, Any], pts_local_m: np.ndarray, r_maj_mm: np.ndarray, r_min_mm: np.ndarray) -> None:
    V_t, F_t, attrs_t = make_elliptical_tube_mesh(
        pts_local_m,
        r_maj_mm,
        r_min_mm,
        roll_rad=np.zeros(len(pts_local_m), dtype=np.float64),
        n_ring=16,
        min_tris=720,
    )
    entry['V'] = V_t
    entry['F'] = F_t
    entry['attrs'] = dict(attrs_t)
    _rebake_missing_attrs(V_t, F_t, entry['category'], entry['primitiveType'], entry['attrs'])


def main() -> None:
    # ------------------------------------------------------------------
    # 1. head_face: inf_alveolar_n -> mental_n gap (1.850 mm -> < 0.4 mm)
    # ------------------------------------------------------------------
    hf_man, hf_entries = load_pod_scene_raw('head_face')
    ia_V = np.asarray(hf_entries['inf_alveolar_n']['V'], dtype=np.float64)
    mn_V = np.asarray(hf_entries['mental_n']['V'], dtype=np.float64).copy()
    d_pre, idx_pre = cKDTree(ia_V).query(mn_V)
    i_min = int(np.argmin(d_pre))
    if d_pre[i_min] * 1000.0 < 0.4:
        print(f'[patch] head_face:mental_n already patched (gap={d_pre[i_min]*1000:.3f}mm); skipping repack')
    else:
        mn_pt = mn_V[i_min].copy()
        ia_pt = ia_V[int(idx_pre[i_min])].copy()
        dist_to_anchor = np.linalg.norm(mn_V - mn_pt[None, :], axis=1)
        w = np.clip(1.0 - dist_to_anchor / 0.0045, 0.0, 1.0) ** 2
        mn_V = mn_V + w[:, None] * 0.85 * (ia_pt - mn_pt)[None, :]
        hf_entries['mental_n']['V'] = mn_V
        d_post = float(cKDTree(ia_V).query(mn_V)[0].min()) * 1000.0
        topo_mn = welded_topology_stats(mn_V, hf_entries['mental_n']['F'], count_comps=True)
        print(f'[patch] head_face:mental_n gap {d_pre[i_min]*1000:.3f}mm -> {d_post:.3f}mm, topo={topo_mn}')
        assert d_post < 0.4, f'mental_n gap still {d_post:.3f}mm'
        assert topo_mn[1] == 0 and topo_mn[2] == 0 and topo_mn[3] == 0 and topo_mn[4] == 1 and topo_mn[5] > 0
        hf_ordered = [hf_entries[s['id']] for s in hf_man['structures']]
        save_and_pack_pod('head_face', hf_man, hf_ordered)
        print('[patch] Saved & packed head_face')

    # ------------------------------------------------------------------
    # 2. thorax_abd & neck_bp load
    # ------------------------------------------------------------------
    ta_man, ta_entries = load_pod_scene_raw('thorax_abd')
    nb_man, nb_entries = load_pod_scene_raw('neck_bp')

    # 2a. myocardium_la/ra/rv primary closed component only
    for sid in ('myocardium_la', 'myocardium_ra', 'myocardium_rv'):
        old_cc, new_tris = _keep_largest_component(ta_entries[sid])
        topo = welded_topology_stats(ta_entries[sid]['V'], ta_entries[sid]['F'], count_comps=True)
        print(f'[patch] thorax_abd:{sid} cc {old_cc} -> {topo[4]}, tris={new_tris}, topo={topo}')
        assert new_tris >= 1200
        assert topo[1] == 0 and topo[2] == 0 and topo[3] == 0 and topo[4] == 1 and topo[5] > 0

    # 2b. peritoneum: remove 3 quantized degenerate sliver tris
    scene_lo = np.min([np.asarray(e['V'], dtype=np.float64).min(axis=0) for e in ta_entries.values()], axis=0)
    scene_hi = np.max([np.asarray(e['V'], dtype=np.float64).max(axis=0) for e in ta_entries.values()], axis=0)
    collapsed, rem_bad = _collapse_quantized_degen_tris(ta_entries['peritoneum'], scene_lo, scene_hi)
    ptopo = open_sheet_topology_stats(ta_entries['peritoneum']['V'], ta_entries['peritoneum']['F'], count_comps=True)
    print(f'[patch] thorax_abd:peritoneum collapsed={collapsed}, rem_bad_quant={rem_bad}, tris={len(ta_entries["peritoneum"]["F"])}, topo={ptopo}')
    assert rem_bad == 0, f'peritoneum still has {rem_bad} quantized degenerate tris'
    assert ptopo[1] == 0 and ptopo[3] == 0 and ptopo[4] == 0, f'peritoneum open sheet topology bad: {ptopo}'

    # 2c. Continuous phrenic_n & phrenic_n_l curves & meshes across neck_bp <-> thorax_abd
    curves_v5 = json.loads(NEUROVASCULAR_CURVES_PATH.read_text())
    nb_c_map = {s['id']: s for s in curves_v5['pods']['neck_bp']['structures']}
    ta_c_map = {s['id']: s for s in curves_v5['pods']['thorax_abd']['structures']}

    new_nb_recs: dict[str, dict[str, Any]] = {}
    new_ta_recs: dict[str, dict[str, Any]] = {}

    for sid in ('phrenic_n', 'phrenic_n_l'):
        nb_sp = nb_c_map[sid]['splines'][0]
        ta_sp = ta_c_map[sid]['splines'][0]
        nb_pts = np.asarray(nb_sp['pointsMasterMm'], dtype=np.float64)
        nb_r = np.asarray(nb_sp['radiiMm'], dtype=np.float64)
        nb_rmaj = np.asarray(nb_sp['rMajorMm'], dtype=np.float64)
        nb_rmin = np.asarray(nb_sp['rMinorMm'], dtype=np.float64)
        ta_pts_orig = np.asarray(ta_sp['pointsMasterMm'], dtype=np.float64)

        assert len(nb_pts) == 4 and len(ta_pts_orig) == 7, f'Unexpected phrenic waypoint counts: {len(nb_pts)}, {len(ta_pts_orig)}'

        # Thorax: replace waypoint 0 with exact neck_bp waypoint 3 (Z = 1418.0 mm)
        ta_pts = np.vstack([nb_pts[3:4], ta_pts_orig[1:]])
        ta_r = np.linspace(float(nb_r[3]), 1.05, 7)
        ta_rmaj = np.linspace(float(nb_rmaj[3]), 1.12, 7)
        ta_rmin = np.linspace(float(nb_rmin[3]), 0.98, 7)

        # Neck: keep untouched cervical [0..3], append thorax [1..6]
        nb_ext_pts = np.vstack([nb_pts, ta_pts[1:]])
        nb_ext_r = np.concatenate([nb_r, ta_r[1:]])
        nb_ext_rmaj = np.concatenate([nb_rmaj, ta_rmaj[1:]])
        nb_ext_rmin = np.concatenate([nb_rmin, ta_rmin[1:]])

        ta_pts_local = _master_mm_to_three_local(ta_pts, 'thorax_abd')
        nb_pts_local = _master_mm_to_three_local(nb_ext_pts, 'neck_bp')

        _update_tube_entry(ta_entries[sid], ta_pts_local, ta_rmaj, ta_rmin)
        _update_tube_entry(nb_entries[sid], nb_pts_local, nb_ext_rmaj, nb_ext_rmin)

        ta_topo = welded_topology_stats(ta_entries[sid]['V'], ta_entries[sid]['F'], count_comps=True)
        nb_topo = welded_topology_stats(nb_entries[sid]['V'], nb_entries[sid]['F'], count_comps=True)
        print(f'[patch] {sid}: ta_tris={len(ta_entries[sid]["F"])} topo={ta_topo} | nb_tris={len(nb_entries[sid]["F"])} topo={nb_topo}')
        assert ta_topo[1] == 0 and ta_topo[2] == 0 and ta_topo[3] == 0 and ta_topo[4] == 1 and ta_topo[5] > 0
        assert nb_topo[1] == 0 and nb_topo[2] == 0 and nb_topo[3] == 0 and nb_topo[4] == 1 and nb_topo[5] > 0

        ta_rec = dict(ta_c_map[sid])
        ta_rec['minRadiusMm'] = round(float(ta_r.min()), 4)
        ta_rec['maxRadiusMm'] = round(float(ta_r.max()), 4)
        ta_rec['splines'] = [{
            'splineIndex': 0,
            'pointsLocalM': np.round(ta_pts_local, 6).tolist(),
            'pointsMasterMm': np.round(ta_pts, 4).tolist(),
            'radiiMm': np.round(ta_r, 4).tolist(),
            'rMajorMm': np.round(ta_rmaj, 4).tolist(),
            'rMinorMm': np.round(ta_rmin, 4).tolist(),
            'rollRad': [0.0] * len(ta_pts),
        }]
        new_ta_recs[sid] = ta_rec

        nb_rec = dict(nb_c_map[sid])
        nb_rec['minRadiusMm'] = round(float(nb_ext_r.min()), 4)
        nb_rec['maxRadiusMm'] = round(float(nb_ext_r.max()), 4)
        nb_rec['splines'] = [{
            'splineIndex': 0,
            'pointsLocalM': np.round(nb_pts_local, 6).tolist(),
            'pointsMasterMm': np.round(nb_ext_pts, 4).tolist(),
            'radiiMm': np.round(nb_ext_r, 4).tolist(),
            'rMajorMm': np.round(nb_ext_rmaj, 4).tolist(),
            'rMinorMm': np.round(nb_ext_rmin, 4).tolist(),
            'rollRad': [0.0] * len(nb_ext_pts),
        }]
        new_nb_recs[sid] = nb_rec

    # Save & pack thorax_abd and neck_bp preserving exact manifest order
    ta_ordered = [ta_entries[s['id']] for s in ta_man['structures']]
    nb_ordered = [nb_entries[s['id']] for s in nb_man['structures']]
    save_and_pack_pod('thorax_abd', ta_man, ta_ordered)
    print('[patch] Saved & packed thorax_abd')
    save_and_pack_pod('neck_bp', nb_man, nb_ordered)
    print('[patch] Saved & packed neck_bp')

    # Sync curve caches: v6_curves_ts.json, v6_curves_nhu.json, *_elliptical_curves.json
    ts_c_path = CACHE_DIR / 'v6_curves_ts.json'
    ts_c = json.loads(ts_c_path.read_text())
    ts_list = ts_c['pods']['thorax_abd']['structures']
    ts_by_id = {x['id']: x for x in ts_list}
    for sid, rec in new_ta_recs.items():
        ts_by_id[sid] = rec
    ts_c['pods']['thorax_abd']['structures'] = [ts_by_id[k] for k in sorted(ts_by_id)]
    ts_c_path.write_text(json.dumps(ts_c, indent=2), encoding='utf-8')

    nhu_c_path = CACHE_DIR / 'v6_curves_nhu.json'
    nhu_c = json.loads(nhu_c_path.read_text())
    nb_list = nhu_c['neck_bp']
    nb_by_id = {x['id']: x for x in nb_list}
    for sid, rec in new_nb_recs.items():
        nb_by_id[sid] = rec
    nhu_c['neck_bp'] = [nb_by_id[k] for k in sorted(nb_by_id)]
    nhu_c_path.write_text(json.dumps(nhu_c, indent=1), encoding='utf-8')

    nb_ell_p = CACHE_DIR / 'neck_bp_elliptical_curves.json'
    if nb_ell_p.exists():
        nb_ell = json.loads(nb_ell_p.read_text())
        for sid, rec in new_nb_recs.items():
            nb_ell.setdefault('curves', {})[sid] = rec
        nb_ell_p.write_text(json.dumps(nb_ell, indent=1), encoding='utf-8')

    ta_ell_p = CACHE_DIR / 'thorax_abd_elliptical_curves.json'
    ta_ell = json.loads(ta_ell_p.read_text()) if ta_ell_p.exists() else {'curves': {}}
    for sid, rec in new_ta_recs.items():
        ta_ell.setdefault('curves', {})[sid] = rec
    ta_ell_p.write_text(json.dumps(ta_ell, indent=1), encoding='utf-8')

    print('[patch] Synced all phrenic curve caches cleanly!')


if __name__ == '__main__':
    main()
