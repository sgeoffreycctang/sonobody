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


def _gltfpack_quantize_f32(V_arr: np.ndarray, all_lo: np.ndarray, step: float) -> np.ndarray:
    lo_f = np.asarray(all_lo, dtype=np.float32)
    step_f = np.float32(step)
    return np.floor((np.asarray(V_arr, dtype=np.float32) - lo_f) / step_f + np.float32(0.5)).astype(np.int64)


def _fix_quantized_collinear(
    V: np.ndarray,
    F: np.ndarray,
    all_lo: np.ndarray,
    step: float,
    all_hi: np.ndarray | None = None,
    max_iters: int = 8,
) -> np.ndarray:
    """Nudge vertices of triangles whose quantized integer vertices collapse or become collinear.

    Applies deterministic micro-nudges of ±0.55–1.1 quantized steps along perpendicular
    directions, clamped strictly inside the pod ROI `[all_lo, all_hi]` when provided, while
    avoiding breaking valid incident triangles or creating duplicate quantized cells.
    """
    V = np.asarray(V, dtype=np.float64).copy()
    F = np.asarray(F, dtype=np.int64)
    all_lo = np.asarray(all_lo, dtype=np.float64)
    roi_hi = np.asarray(all_hi, dtype=np.float64) if all_hi is not None else None
    if len(F) == 0 or len(V) == 0 or step <= 0.0:
        return V

    n_v = len(V)
    v_faces: list[list[int]] | None = None
    cardinals = (
        np.array([1.0, 0.0, 0.0], dtype=np.float64),
        np.array([0.0, 1.0, 0.0], dtype=np.float64),
        np.array([0.0, 0.0, 1.0], dtype=np.float64),
    )
    mags = (0.55, -0.55, 0.80, -0.80, 1.05, -1.05, 1.10, -1.10)

    def _tri_qarea2(vq_arr: np.ndarray, fi: int) -> int:
        a, b, c = int(F[fi, 0]), int(F[fi, 1]), int(F[fi, 2])
        cr = np.cross(vq_arr[b] - vq_arr[a], vq_arr[c] - vq_arr[a])
        return int(cr[0] * cr[0] + cr[1] * cr[1] + cr[2] * cr[2])

    for _ in range(max_iters):
        Vq = _gltfpack_quantize_f32(V, all_lo, step)
        qa = Vq[F[:, 0]]
        qb = Vq[F[:, 1]]
        qc = Vq[F[:, 2]]
        qcross = np.cross(qb - qa, qc - qa)
        qarea2 = np.sum(qcross * qcross, axis=1)
        bad = np.where(qarea2 < 1)[0]
        if len(bad) == 0:
            break

        if v_faces is None:
            v_faces = [[] for _ in range(n_v)]
            for fi_all in range(len(F)):
                a0, b0, c0 = int(F[fi_all, 0]), int(F[fi_all, 1]), int(F[fi_all, 2])
                v_faces[a0].append(fi_all)
                v_faces[b0].append(fi_all)
                v_faces[c0].append(fi_all)

        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        vn = np.zeros_like(V)
        for k in range(3):
            np.add.at(vn, F[:, k], fn)
        vn_len = np.linalg.norm(vn, axis=1, keepdims=True)
        vn /= np.maximum(vn_len, 1e-12)

        occ_counts: dict[tuple[int, int, int], int] = {}
        for row in Vq:
            key = (int(row[0]), int(row[1]), int(row[2]))
            occ_counts[key] = occ_counts.get(key, 0) + 1

        progressed = False
        for fi in bad:
            fi_i = int(fi)
            if _tri_qarea2(Vq, fi_i) >= 1:
                continue
            a, b, c = int(F[fi_i, 0]), int(F[fi_i, 1]), int(F[fi_i, 2])
            # Prefer moving the vertex opposite the longest edge (middle vertex of collinear triplet)
            lab = float(np.sum((V[a] - V[b]) ** 2))
            lbc = float(np.sum((V[b] - V[c]) ** 2))
            lca = float(np.sum((V[c] - V[a]) ** 2))
            if lca >= lab and lca >= lbc:
                tri_order = ((b, a, c), (c, a, b), (a, b, c))
            elif lab >= lbc:
                tri_order = ((c, a, b), (b, a, c), (a, b, c))
            else:
                tri_order = ((a, b, c), (b, a, c), (c, a, b))

            fn_i = fn[fi_i]
            fn_i_len = float(np.linalg.norm(fn_i))
            fn_u = fn_i / fn_i_len if fn_i_len > 1e-15 else None

            accepted = False
            for strict_tier in (True, False):
                for vid, o1, o2 in tri_order:
                    axis = (Vq[o2] - Vq[o1]).astype(np.float64)
                    ax_len = float(np.linalg.norm(axis))
                    if ax_len < 1e-12:
                        axis = V[o2] - V[o1]
                        ax_len = float(np.linalg.norm(axis))

                    cand_dirs: list[np.ndarray] = []
                    if ax_len >= 1e-12:
                        ax_u = axis / ax_len
                        # Primary perpendicular candidates: vertex normal, face normal, orthonormal basis
                        if float(vn_len[vid, 0]) > 1e-12:
                            vp_dir = vn[vid] - float(np.dot(vn[vid], ax_u)) * ax_u
                            vp_norm = float(np.linalg.norm(vp_dir))
                            if vp_norm > 0.1:
                                cand_dirs.append(vp_dir / vp_norm)
                        if fn_u is not None:
                            fp_dir = fn_u - float(np.dot(fn_u, ax_u)) * ax_u
                            fp_norm = float(np.linalg.norm(fp_dir))
                            if fp_norm > 0.1:
                                cand_dirs.append(fp_dir / fp_norm)
                        least = min(cardinals, key=lambda e: abs(float(np.dot(e, ax_u))))
                        p1 = np.cross(ax_u, least)
                        p1_norm = float(np.linalg.norm(p1))
                        if p1_norm > 1e-9:
                            p1 /= p1_norm
                            p2 = np.cross(ax_u, p1)
                            p2_norm = float(np.linalg.norm(p2))
                            cand_dirs.append(p1)
                            if p2_norm > 1e-9:
                                cand_dirs.append(p2 / p2_norm)
                        # Cardinal axes non-parallel to the edge guarantee exact ±1 lattice shifts at small mag
                        for e_dir in cardinals:
                            if abs(float(np.dot(e_dir, ax_u))) < 0.9:
                                cand_dirs.append(e_dir)
                    else:
                        if float(vn_len[vid, 0]) > 1e-12:
                            cand_dirs.append(vn[vid])
                        cand_dirs.extend(cardinals)

                    inc_fs = v_faces[vid]
                    old_q = Vq[vid].copy()
                    old_key = (int(old_q[0]), int(old_q[1]), int(old_q[2]))
                    old_bad_inc = sum(1 for fj in inc_fs if _tri_qarea2(Vq, fj) < 1)
                    old_pos = V[vid].copy()

                    best_cand: tuple[int, np.ndarray, np.ndarray] | None = None
                    for mag in mags:
                        for d_vec in cand_dirs:
                            cand_p = old_pos + d_vec * (mag * step)
                            if roi_hi is not None:
                                cand_p = np.clip(cand_p, all_lo, roi_hi)
                            cand_q = _gltfpack_quantize_f32(cand_p, all_lo, step)
                            cand_p = (np.asarray(all_lo, dtype=np.float32) + cand_q.astype(np.float32) * np.float32(step)).astype(np.float64)
                            if roi_hi is not None:
                                cand_p = np.clip(cand_p, all_lo, roi_hi)
                            cand_q = _gltfpack_quantize_f32(cand_p, all_lo, step)
                            cand_key = (int(cand_q[0]), int(cand_q[1]), int(cand_q[2]))
                            if cand_key == old_key:
                                continue
                            if occ_counts.get(cand_key, 0) > 0:
                                continue

                            V[vid] = cand_p
                            Vq[vid] = cand_q
                            ok = _tri_qarea2(Vq, fi_i) >= 1
                            if ok:
                                new_bad_inc = 0
                                broke_valid = False
                                flipped = False
                                for fj in inc_fs:
                                    qa2_new = _tri_qarea2(Vq, fj)
                                    if qa2_new < 1:
                                        new_bad_inc += 1
                                        if fj != fi_i and int(qarea2[fj]) >= 1:
                                            broke_valid = True
                                    if strict_tier:
                                        fn_old_j = fn[fj]
                                        ol_j = float(np.linalg.norm(fn_old_j))
                                        if ol_j > 1e-15:
                                            tj = F[fj]
                                            fn_new_j = np.cross(V[tj[1]] - V[tj[0]], V[tj[2]] - V[tj[0]])
                                            nl_j = float(np.linalg.norm(fn_new_j))
                                            if nl_j <= 1e-15 or float(np.dot(fn_old_j, fn_new_j)) <= 0.0:
                                                flipped = True
                                if strict_tier and not broke_valid and not flipped and new_bad_inc < old_bad_inc:
                                    best_cand = (new_bad_inc, cand_p, cand_q)
                                    V[vid] = old_pos
                                    Vq[vid] = old_q
                                    break
                                if not strict_tier and not broke_valid and new_bad_inc < old_bad_inc:
                                    if best_cand is None or new_bad_inc < best_cand[0]:
                                        best_cand = (new_bad_inc, cand_p, cand_q)
                            V[vid] = old_pos
                            Vq[vid] = old_q
                        if strict_tier and best_cand is not None:
                            break

                    if best_cand is not None:
                        _, new_p, new_q = best_cand
                        new_key = (int(new_q[0]), int(new_q[1]), int(new_q[2]))
                        occ_counts[old_key] -= 1
                        if occ_counts[old_key] <= 0:
                            del occ_counts[old_key]
                        occ_counts[new_key] = occ_counts.get(new_key, 0) + 1
                        V[vid] = new_p
                        Vq[vid] = new_q
                        for fj in inc_fs:
                            tj = F[fj]
                            fn[fj] = np.cross(V[tj[1]] - V[tj[0]], V[tj[2]] - V[tj[0]])
                            qarea2[fj] = _tri_qarea2(Vq, fj)
                        accepted = True
                        progressed = True
                        break
                if accepted:
                    break
        if not progressed:
            break
    return V


def quantization_safe_polish_scene(collected: list, vp: int = 16) -> list:
    """Polish all non-skin meshes in `collected` so -vp `vp` quantization introduces 0 defects.

    Supports both watertight solids and open 2-manifold `primitiveType == "acoustic_sheet"` meshes.
    `collected` entries are `(s, sid, cat, Vt, F2, attrs2)`. Updates entries in place and returns `collected`.
    """
    if not collected:
        return collected
    lo_f = np.min([item[3].astype(np.float32).min(0) for item in collected], axis=0)
    hi_f = np.max([item[3].astype(np.float32).max(0) for item in collected], axis=0)
    all_lo = lo_f.astype(np.float64)
    all_hi = hi_f.astype(np.float64)
    extent_f = np.float32(max(float((hi_f - lo_f).max()), 1e-6))
    step = float(np.float32(extent_f / np.float32((1 << vp) - 1)))
    min_sep = 2.25 * step

    for idx_item, (s, sid, cat, Vt, F2, attrs2) in enumerate(collected):
        if sid == 'skin' or cat == 'skin':
            V_sk = np.asarray(Vt, np.float64)
            F_sk = np.asarray(F2, np.int64)
            m_sk = trimesh.Trimesh(V_sk, F_sk, process=False, validate=False)
            keep_f = m_sk.nondegenerate_faces(height=1e-10)
            Vq_sk = _gltfpack_quantize_f32(V_sk, all_lo, step)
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
            Vq = _gltfpack_quantize_f32(V, all_lo, step)
            qcross = np.cross(Vq[F[:, 1]] - Vq[F[:, 0]], Vq[F[:, 2]] - Vq[F[:, 0]])
            if np.any(np.sum(qcross * qcross, axis=1) < 0.25):
                needs_work = True

        if needs_work:
            V, F, attrs = _collapse_short_edges(V, F, attrs, min_len=min_sep, is_sheet=is_sheet)
            V = _sep_quantized_pairs(V, F, step)
            V = np.clip(V, all_lo, all_hi)
            # Bounded micro-nudge verification loop matching gltfpack -vp quantization grid
            for _q_iter in range(8):
                V = _fix_quantized_collinear(V, F, all_lo, step, all_hi=all_hi, max_iters=8)
                Vq_chk = _gltfpack_quantize_f32(V, all_lo, step)
                qcr_chk = np.cross(Vq_chk[F[:, 1]] - Vq_chk[F[:, 0]], Vq_chk[F[:, 2]] - Vq_chk[F[:, 0]])
                has_bad_tri = bool(np.any(np.sum(qcr_chk * qcr_chk, axis=1) < 1))
                _, inv_chk = np.unique(Vq_chk, axis=0, return_inverse=True)
                has_dup_q = int(inv_chk.max()) + 1 < len(V) if len(V) > 0 else False
                if not has_bad_tri and not has_dup_q:
                    break
                if has_dup_q:
                    V = _sep_quantized_pairs(V, F, step)
                    V = np.clip(V, all_lo, all_hi)
                else:
                    break
            # Final safeguard so pair separation cannot reintroduce a collinear quantized triangle
            V = _fix_quantized_collinear(V, F, all_lo, step, all_hi=all_hi, max_iters=8)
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
