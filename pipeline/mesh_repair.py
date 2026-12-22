"""Unified welded-manifold topology validation, repair, and Meshopt-quantization safety utilities."""
from __future__ import annotations

import numpy as np
import trimesh
from scipy.spatial import cKDTree


def welded_topology_stats(V: np.ndarray, F: np.ndarray, count_comps: bool = True) -> tuple[int, int, int, int, int, float]:
    """Return (dup_verts, degen_faces, open_edges, nonman_edges, components, signed_volume) after exact XYZ welding."""
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    if len(F) < 4 or len(V) < 4:
        return (0, len(F), len(F) * 3, 0, 0, 0.0)
    uv, inv = np.unique(V, axis=0, return_inverse=True)
    dup_v = int(len(V) - len(uv))
    fw = inv[F]
    degen_mask = (fw[:, 0] == fw[:, 1]) | (fw[:, 1] == fw[:, 2]) | (fw[:, 2] == fw[:, 0])
    degen_f = int(np.sum(degen_mask))
    fw_valid = fw[~degen_mask]
    if len(fw_valid) < 4:
        return (dup_v, degen_f, len(fw_valid) * 3, 0, 0, 0.0)
    e = np.sort(np.vstack([fw_valid[:, [0, 1]], fw_valid[:, [1, 2]], fw_valid[:, [2, 0]]]), axis=1)
    views = np.ascontiguousarray(e).view(np.dtype((np.void, e.dtype.itemsize * 2)))
    _, c = np.unique(views, return_counts=True)
    open_e = int((c == 1).sum())
    nonman_e = int((c > 2).sum())
    mw = trimesh.Trimesh(uv, fw_valid, process=False, validate=False)
    comps = len(mw.split(only_watertight=False)) if count_comps else 1
    vol = float(mw.volume)
    return (dup_v, degen_f, open_e, nonman_e, comps, vol)


def is_strictly_welded_manifold_watertight(m: trimesh.Trimesh) -> bool:
    """True iff raw AND exact-XYZ-welded meshes are closed, 2-manifold, non-degenerate, and positive volume."""
    if len(m.faces) < 4:
        return False
    V = np.asarray(m.vertices, dtype=np.float64)
    F = np.asarray(m.faces, dtype=np.int64)
    dup_v, degen_f, open_e, nonman_e, _, vol = welded_topology_stats(V, F, count_comps=False)
    return dup_v == 0 and degen_f == 0 and open_e == 0 and nonman_e == 0 and vol > 0.0


def strip_nonmanifold_and_repair(m: trimesh.Trimesh) -> trimesh.Trimesh:
    """Weld identical vertices, strip degenerate/non-manifold triangles, fill small holes, fix winding."""
    mw = trimesh.Trimesh(np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64), process=True, validate=False)
    mw.update_faces(mw.nondegenerate_faces(height=1e-10))
    mw.merge_vertices()
    mw.update_faces(mw.unique_faces())
    mw.remove_unreferenced_vertices()
    for _ in range(4):
        if len(mw.faces) < 4:
            break
        F = np.asarray(mw.faces, dtype=np.int64)
        e0 = np.sort(F[:, [0, 1]], axis=1)
        e1 = np.sort(F[:, [1, 2]], axis=1)
        e2 = np.sort(F[:, [2, 0]], axis=1)
        k0 = (e0[:, 0].astype(np.uint64) << np.uint64(32)) | e0[:, 1].astype(np.uint64)
        k1 = (e1[:, 0].astype(np.uint64) << np.uint64(32)) | e1[:, 1].astype(np.uint64)
        k2 = (e2[:, 0].astype(np.uint64) << np.uint64(32)) | e2[:, 1].astype(np.uint64)
        all_k = np.concatenate([k0, k1, k2])
        uk, counts = np.unique(all_k, return_counts=True)
        if np.any(counts > 2):
            bad_k = uk[counts > 2]
            keep = ~(np.isin(k0, bad_k) | np.isin(k1, bad_k) | np.isin(k2, bad_k))
            if not np.all(keep) and keep.sum() >= 4:
                mw.update_faces(keep)
                mw.remove_unreferenced_vertices()
                continue
        break
    trimesh.repair.fill_holes(mw)
    trimesh.repair.fix_normals(mw)
    if mw.is_watertight and mw.volume < 0:
        mw.faces = mw.faces[:, ::-1].copy()
    return mw


def open_sheet_topology_stats(V: np.ndarray, F: np.ndarray, count_comps: bool = True) -> tuple[int, int, int, int, int, int]:
    """Return (dup_verts, degen_faces, open_edges, nonman_edges, bad_bnd_verts, components) after exact XYZ welding.

    `bad_bnd_verts` counts vertices incident to open (count == 1) edges whose open-edge degree != 2
    (i.e. dangling spikes with deg == 1 or bowtie pinches with deg > 2).
    """
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    if len(F) < 1 or len(V) < 3:
        return (0, len(F), len(F) * 3, 0, 0, 0)
    uv, inv = np.unique(V, axis=0, return_inverse=True)
    dup_v = int(len(V) - len(uv))
    fw = inv[F]
    degen_mask = (fw[:, 0] == fw[:, 1]) | (fw[:, 1] == fw[:, 2]) | (fw[:, 2] == fw[:, 0])
    degen_f = int(np.sum(degen_mask))
    fw_valid = fw[~degen_mask]
    if len(fw_valid) < 1:
        return (dup_v, degen_f, 0, 0, 0, 0)
    e = np.sort(np.vstack([fw_valid[:, [0, 1]], fw_valid[:, [1, 2]], fw_valid[:, [2, 0]]]), axis=1)
    ue, c = np.unique(e, axis=0, return_counts=True)
    open_mask = c == 1
    open_e = int(np.sum(open_mask))
    nonman_e = int(np.sum(c > 2))
    bad_bnd_verts = 0
    if open_e > 0:
        oe = ue[open_mask]
        deg = np.bincount(oe.ravel(), minlength=len(uv))
        inc = deg[deg > 0]
        bad_bnd_verts = int(np.sum(inc != 2))
    mw = trimesh.Trimesh(uv, fw_valid, process=False, validate=False)
    comps = len(mw.split(only_watertight=False)) if count_comps else 1
    return (dup_v, degen_f, open_e, nonman_e, bad_bnd_verts, comps)


def _edge_open_degree_map(F: np.ndarray, n_v: int) -> np.ndarray:
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    ue, c = np.unique(e, axis=0, return_counts=True)
    oe = ue[c == 1]
    if len(oe) == 0:
        return np.zeros(n_v, dtype=np.int32)
    return np.bincount(oe.ravel(), minlength=n_v).astype(np.int32)


def _collapse_short_edges(
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict,
    min_len: float,
    is_sheet: bool = False,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Topologically collapse edges shorter than min_len when 2-manifold link condition holds."""
    V = np.asarray(V, dtype=np.float64).copy()
    F = np.asarray(F, dtype=np.int64).copy()
    min_faces = 8 if is_sheet else 24
    if len(F) < min_faces:
        return V, F, attrs

    for _pass in range(6):
        e_all = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        e_sorted = np.sort(e_all, axis=1)
        e_uniq = np.unique(e_sorted, axis=0)
        lens = np.linalg.norm(V[e_uniq[:, 0]] - V[e_uniq[:, 1]], axis=1)
        short = e_uniq[lens < min_len]
        if len(short) == 0:
            break

        n_v = len(V)
        open_deg = _edge_open_degree_map(F, n_v) if is_sheet else np.zeros(n_v, dtype=np.int32)
        v_faces: list[list[int]] = [[] for _ in range(n_v)]
        for fi, (a, b, c) in enumerate(F):
            v_faces[a].append(fi)
            v_faces[b].append(fi)
            v_faces[c].append(fi)

        alive_f = np.ones(len(F), dtype=bool)
        alive_v = np.ones(n_v, dtype=bool)
        collapsed_any = False

        order = np.argsort(lens[lens < min_len])
        for idx_s in order:
            u, v = int(short[idx_s, 0]), int(short[idx_s, 1])
            if not (alive_v[u] and alive_v[v]) or u == v:
                continue
            if np.linalg.norm(V[u] - V[v]) >= min_len:
                continue

            fu = [fi for fi in v_faces[u] if alive_f[fi]]
            fv = [fi for fi in v_faces[v] if alive_f[fi]]
            if not fu or not fv:
                continue
            shared = set(fu) & set(fv)
            is_bnd_edge = False
            if len(shared) == 2:
                # Interior edge: prevent pinching two boundary loops together on open sheets
                if is_sheet and open_deg[u] > 0 and open_deg[v] > 0:
                    continue
            elif is_sheet and len(shared) == 1:
                if open_deg[u] != 2 or open_deg[v] != 2:
                    continue
                is_bnd_edge = True
            else:
                continue

            nu = set()
            for fi in fu:
                for x in F[fi]:
                    if x != u:
                        nu.add(int(x))
            nv = set()
            for fi in fv:
                for x in F[fi]:
                    if x != v:
                        nv.add(int(x))
            expected_common = 1 if is_bnd_edge else 2
            if len(nu & nv) != expected_common:
                continue

            # Preserve boundary geometry gently when collapsing a boundary edge
            if is_bnd_edge:
                mid = 0.5 * (V[u] + V[v])
            elif is_sheet and open_deg[u] > 0:
                mid = V[u].copy()
            elif is_sheet and open_deg[v] > 0:
                mid = V[v].copy()
            else:
                mid = 0.5 * (V[u] + V[v])

            ok_flip = True
            for fi in set(fu) | set(fv):
                if fi in shared:
                    continue
                tri = F[fi]
                n_old = np.cross(V[tri[1]] - V[tri[0]], V[tri[2]] - V[tri[0]])
                p = [mid if (x == u or x == v) else V[x] for x in tri]
                n_new = np.cross(p[1] - p[0], p[2] - p[0])
                lo_n = np.linalg.norm(n_old)
                ln_n = np.linalg.norm(n_new)
                if ln_n < 1e-16 or lo_n < 1e-16 or float(np.dot(n_old, n_new)) <= 0.3 * lo_n * ln_n:
                    ok_flip = False
                    break
            if not ok_flip:
                continue

            V[u] = mid
            for k, arr in attrs.items():
                if hasattr(arr, '__len__') and len(arr) == n_v and isinstance(arr, np.ndarray):
                    arr[u] = 0.5 * (arr[u] + arr[v])
            for fi in shared:
                alive_f[fi] = False
            for fi in fv:
                if alive_f[fi]:
                    F[fi] = np.where(F[fi] == v, u, F[fi])
                    v_faces[u].append(fi)
            if is_sheet and open_deg[v] > 0 and open_deg[u] == 0:
                open_deg[u] = open_deg[v]
            alive_v[v] = False
            collapsed_any = True

        if not collapsed_any:
            break

        F = F[alive_f]
        used = np.unique(F.ravel())
        remap = np.full(n_v, -1, dtype=np.int64)
        remap[used] = np.arange(len(used), dtype=np.int64)
        V = V[used]
        F = remap[F]
        new_attrs = {}
        for k, arr in attrs.items():
            new_attrs[k] = arr[used] if (isinstance(arr, np.ndarray) and len(arr) == n_v) else arr
        attrs = new_attrs

    return V, F, attrs


def _sep_quantized_pairs(V: np.ndarray, F: np.ndarray, step: float) -> np.ndarray:
    """Nudge sub-quantum distinct vertex pairs so every distinct vertex lands in a distinct -vp 16 cell."""
    V = V.copy()
    min_sep = 2.25 * step
    for _ in range(18):
        pairs = list(cKDTree(V).query_pairs(r=min_sep))
        if not pairs:
            break
        disp = np.zeros_like(V)
        counts = np.zeros(len(V), dtype=np.float64)
        for u, v in pairs:
            dvec = V[v] - V[u]
            dlen = float(np.linalg.norm(dvec))
            if dlen < 1e-10:
                dir_uv = np.array([1.0, 0.37, 0.19], dtype=np.float64)
                dir_uv /= np.linalg.norm(dir_uv)
            else:
                dir_uv = dvec / dlen
            push = 0.55 * (min_sep - dlen + 0.15 * step)
            disp[u] -= dir_uv * push
            disp[v] += dir_uv * push
            counts[u] += 1.0
            counts[v] += 1.0
        nz = counts > 0
        disp[nz] /= counts[nz, None]
        dnorm = np.linalg.norm(disp, axis=1, keepdims=True)
        too_big = dnorm[:, 0] > 1.8 * step
        if np.any(too_big):
            disp[too_big] *= (1.8 * step) / np.maximum(dnorm[too_big], 1e-12)
        V += disp
    return V


def _fix_quantized_collinear(V: np.ndarray, F: np.ndarray, all_lo: np.ndarray, step: float) -> np.ndarray:
    """Nudge middle vertices of triangles whose quantized integer vertices become collinear."""
    V = V.copy()
    for _ in range(6):
        Vq = np.round((V - all_lo) / step)
        qa = Vq[F[:, 0]]
        qb = Vq[F[:, 1]]
        qc = Vq[F[:, 2]]
        qcross = np.cross(qb - qa, qc - qa)
        qarea2 = np.sum(qcross * qcross, axis=1)
        bad = np.where(qarea2 < 0.25)[0]
        if len(bad) == 0:
            break
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        vn = np.zeros_like(V)
        for k in range(3):
            np.add.at(vn, F[:, k], fn)
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
        touched = set()
        for fi in bad:
            a, b, c = int(F[fi, 0]), int(F[fi, 1]), int(F[fi, 2])
            for vid in (b, c, a):
                if vid not in touched:
                    touched.add(vid)
                    nrm = vn[vid]
                    if np.linalg.norm(nrm) < 0.5:
                        nrm = np.array([0.577, 0.577, 0.577], dtype=np.float64)
                    V[vid] += nrm * (1.25 * step)
                    break
    return V


def quantization_safe_polish_scene(collected: list, vp: int = 16) -> list:
    """Polish all non-skin meshes in `collected` so -vp `vp` quantization introduces 0 defects.

    Supports both watertight solids and open 2-manifold `primitiveType == "acoustic_sheet"` meshes.
    `collected` entries are `(s, sid, cat, Vt, F2, attrs2)`. Updates entries in place and returns `collected`.
    """
    if not collected:
        return collected
    all_lo = np.min([item[3].min(0) for item in collected], axis=0)
    all_hi = np.max([item[3].max(0) for item in collected], axis=0)
    extent = max(float((all_hi - all_lo).max()), 1e-6)
    step = extent / float((1 << vp) - 1)
    min_sep = 2.25 * step

    for idx_item, (s, sid, cat, Vt, F2, attrs2) in enumerate(collected):
        if sid == 'skin' or cat == 'skin':
            V_sk = np.asarray(Vt, np.float64)
            F_sk = np.asarray(F2, np.int64)
            m_sk = trimesh.Trimesh(V_sk, F_sk, process=False, validate=False)
            keep_f = m_sk.nondegenerate_faces(height=1e-10)
            Vq_sk = np.round((V_sk - all_lo) / step)
            qcr = np.cross(Vq_sk[F_sk[:, 1]] - Vq_sk[F_sk[:, 0]], Vq_sk[F_sk[:, 2]] - Vq_sk[F_sk[:, 0]])
            keep_f = keep_f & (np.sum(qcr * qcr, axis=1) >= 0.25)
            if not np.all(keep_f) and keep_f.sum() >= 500:
                F2 = F_sk[keep_f]
                collected[idx_item] = (s, sid, cat, Vt, F2, attrs2)
            continue

        is_sheet = isinstance(s, dict) and s.get('primitiveType') == 'acoustic_sheet'
        V = np.asarray(Vt, dtype=np.float64)
        F = np.asarray(F2, dtype=np.int64)
        attrs = dict(attrs2)

        uv = np.unique(V, axis=0)
        needs_work = len(uv) != len(V)
        if not needs_work and len(uv) > 1:
            dists, _ = cKDTree(uv).query(uv, k=2)
            if float(dists[:, 1].min()) < min_sep:
                needs_work = True
        if not needs_work:
            Vq = np.round((V - all_lo) / step)
            qcross = np.cross(Vq[F[:, 1]] - Vq[F[:, 0]], Vq[F[:, 2]] - Vq[F[:, 0]])
            if np.any(np.sum(qcross * qcross, axis=1) < 0.25):
                needs_work = True

        if needs_work:
            V, F, attrs = _collapse_short_edges(V, F, attrs, min_len=min_sep, is_sheet=is_sheet)
            V = _sep_quantized_pairs(V, F, step)
            V = _fix_quantized_collinear(V, F, all_lo, step)
            V = _sep_quantized_pairs(V, F, step)
            if not is_sheet:
                m_chk = trimesh.Trimesh(V, F, process=False, validate=False)
                if m_chk.is_watertight and m_chk.volume < 0:
                    F = F[:, ::-1].copy()
            fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
            vn = np.zeros_like(V)
            for k in range(3):
                np.add.at(vn, F[:, k], fn)
            vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
            attrs['normal'] = vn
            collected[idx_item] = (s, sid, cat, V, F, attrs)

    return collected
