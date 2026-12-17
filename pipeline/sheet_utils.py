"""Crisp, watertight, anatomically thin sheet/shell geometry builders for fasciae & membranes.

Replaces coarse voxel SDF thickening (which bloated 0.5-1.0 mm fasciae to 2.5-4.5 mm slabs
and shattered thin curved structures below Nyquist) with boundary-preserving mid-surface
simplification + normal extrusion + exact side-wall quad stitching, backed by a sub-mm
narrow-band SDF fallback when Z-Anatomy inputs contain non-manifold branching T-junctions
or tight curvature self-intersections.
"""
import numpy as np
import trimesh
from scipy.ndimage import distance_transform_edt, gaussian_filter
from skimage.measure import marching_cubes

from process_neck_bp import (
    clean_manifold_components,
    is_strictly_manifold_watertight,
    keep_multi_for,
    manifold_simplify,
    mesh_topology_stats,
    repair_mesh,
    simplify_cap_watertight,
)


def mean_sheet_thickness(mesh: trimesh.Trimesh) -> float:
    """Exact mean wall thickness (meters) for a 2-sided sheet or thin hollow shell: 2*V / A."""
    area = max(float(mesh.area), 1e-12)
    vol = abs(float(mesh.volume))
    return float(2.0 * vol / area)


def _is_valid_manifold_solid(mesh: trimesh.Trimesh) -> bool:
    if len(mesh.faces) < 4 or not is_strictly_manifold_watertight(mesh):
        return False
    if mesh.volume <= 0.0:
        return False
    try:
        import manifold3d  # noqa: F401
        mf = manifold3d.Manifold(
            manifold3d.Mesh(
                vert_properties=np.asarray(mesh.vertices, dtype=np.float32),
                tri_verts=np.asarray(mesh.faces, dtype=np.uint32),
            )
        )
        if mf.is_empty() or mf.status() != manifold3d.Error.NoError or mf.volume() <= 0.0:
            return False
    except Exception:
        pass
    return True


def _edge_counts(F: np.ndarray):
    e0 = F[:, [0, 1]]
    e1 = F[:, [1, 2]]
    e2 = F[:, [2, 0]]
    directed = np.vstack([e0, e1, e2])
    undir = np.sort(directed, axis=1)
    _, inv, counts = np.unique(undir, axis=0, return_inverse=True, return_counts=True)
    return directed, counts[inv]


def _simplify_open_patch(comp: trimesh.Trimesh, target_mid_tris: int) -> trimesh.Trimesh:
    """Simplify open or closed manifold component while preserving boundary extents."""
    if len(comp.faces) <= max(int(target_mid_tris * 1.12), 40):
        return comp.copy()
    V = np.asarray(comp.vertices, dtype=np.float64)
    F = np.asarray(comp.faces, dtype=np.int64)
    try:
        import fast_simplification
        in_ext = float(comp.extents.max())
        V2, F2 = fast_simplification.simplify(V, F, target_count=int(max(40, target_mid_tris)))
        m2 = trimesh.Trimesh(V2, F2, process=True, validate=False)
        m2.update_faces(m2.nondegenerate_faces(height=1e-9))
        m2.update_faces(m2.unique_faces())
        m2.remove_unreferenced_vertices()
        if len(m2.faces) >= 8 and float(m2.extents.max()) >= 0.85 * in_ext:
            trimesh.repair.fix_winding(m2)
            return m2
    except Exception:
        pass
    return comp.copy()


def _clean_open_manifold_patch(comp: trimesh.Trimesh) -> trimesh.Trimesh:
    """Iteratively strip non-manifold edges and pinched (deg!=2) boundary vertices from an open surface."""
    m = comp.copy()
    for _ in range(10):
        m.update_faces(m.nondegenerate_faces(height=1e-9))
        m.merge_vertices()
        m.update_faces(m.unique_faces())
        m.remove_unreferenced_vertices()
        if len(m.faces) < 4:
            break
        comps = [c for c in m.split(only_watertight=False) if len(c.faces) >= 4]
        if len(comps) > 1:
            m = max(comps, key=lambda c: c.area)
            m.remove_unreferenced_vertices()

        V = np.asarray(m.vertices, dtype=np.float64)
        F = np.asarray(m.faces, dtype=np.int64)
        directed, ecounts = _edge_counts(F)
        if np.any(ecounts > 2):
            undir = np.sort(directed, axis=1)
            bad_edges = undir[ecounts > 2]
            bad_set = set(map(tuple, bad_edges.tolist()))
            keep_f = np.ones(len(F), dtype=bool)
            for fi, tri in enumerate(F):
                e0 = (min(int(tri[0]), int(tri[1])), max(int(tri[0]), int(tri[1])))
                e1 = (min(int(tri[1]), int(tri[2])), max(int(tri[1]), int(tri[2])))
                e2 = (min(int(tri[2]), int(tri[0])), max(int(tri[2]), int(tri[0])))
                if e0 in bad_set or e1 in bad_set or e2 in bad_set:
                    keep_f[fi] = False
            if not np.all(keep_f):
                m.update_faces(keep_f)
                m.remove_unreferenced_vertices()
                continue

        bnd_edges = directed[ecounts == 1]
        if len(bnd_edges) == 0:
            break
        v_deg = np.bincount(bnd_edges.ravel(), minlength=len(V))
        bad_v = (v_deg == 1) | (v_deg > 2)
        if not np.any(bad_v):
            break
        keep_f = ~np.any(bad_v[F], axis=1)
        if np.all(keep_f) or keep_f.sum() < 4:
            break
        m.update_faces(keep_f)
        m.remove_unreferenced_vertices()

    if len(m.faces) >= 4:
        comps = [c for c in m.split(only_watertight=False) if len(c.faces) >= 4]
        if len(comps) > 1:
            m = max(comps, key=lambda c: c.area)
            m.remove_unreferenced_vertices()
    return m


def _extrude_open_component(comp: trimesh.Trimesh, thickness: float, smooth_iters: int = 3) -> trimesh.Trimesh | None:
    """Extrude a clean open manifold component along smoothed vertex normals and stitch boundaries."""
    m = _clean_open_manifold_patch(comp)
    if len(m.faces) < 4:
        return None

    trimesh.repair.fix_winding(m)
    V = np.asarray(m.vertices, dtype=np.float64)
    F = np.asarray(m.faces, dtype=np.int64)

    directed, ecounts = _edge_counts(F)
    if np.any(ecounts > 2):
        return None  # non-manifold branching edge in input surface

    # Check boundary loops have strictly degree-2 per boundary vertex (no pinched bowties)
    bnd_edges = directed[ecounts == 1]
    if len(bnd_edges) == 0:
        return None  # already closed; shouldn't use open extrusion
    v_deg = np.bincount(bnd_edges.ravel(), minlength=len(V))
    if np.any((v_deg != 0) & (v_deg != 2)):
        return None

    if smooth_iters > 0 and len(m.faces) >= 12:
        try:
            v_pre = np.asarray(m.vertices, dtype=np.float64).copy()
            b_pre = np.asarray(m.bounds, dtype=np.float64).copy()
            trimesh.smoothing.filter_taubin(m, lamb=0.45, nu=-0.48, iterations=smooth_iters)
            v_post = np.asarray(m.vertices, dtype=np.float64)
            if not np.all(np.isfinite(v_post)) or float(np.abs(m.bounds - b_pre).max()) > 0.008:
                m.vertices = v_pre
        except Exception:
            pass
    # Clamp tiny normal flip spikes using area-weighted vertex normals
    vn = np.asarray(m.vertex_normals, dtype=np.float64)
    nlen = np.linalg.norm(vn, axis=1, keepdims=True)
    ok_n = nlen[:, 0] > 1e-9
    if not np.all(ok_n):
        vn[~ok_n] = np.array([0.0, 1.0, 0.0])
        nlen[~ok_n] = 1.0
    vn = vn / nlen

    V = np.asarray(m.vertices, dtype=np.float64)
    n_v = len(V)
    half = 0.5 * float(thickness)
    V_top = V + half * vn
    V_bot = V - half * vn
    V_all = np.vstack([V_top, V_bot])

    F_top = F
    F_bot = F[:, ::-1] + n_v
    sides = []
    for a, b in bnd_edges:
        at, bt = int(a), int(b)
        ab, bb = at + n_v, bt + n_v
        sides.append([at, ab, bb])
        sides.append([at, bb, bt])
    F_all = np.vstack([F_top, F_bot, np.asarray(sides, dtype=np.int64)])

    out = trimesh.Trimesh(V_all, F_all, process=True, validate=False)
    repair_mesh(out)
    if out.is_watertight and out.volume < 0:
        out.faces = out.faces[:, ::-1].copy()
    return out


def _narrow_band_sdf_sheet(
    comp: trimesh.Trimesh,
    thickness: float,
    target_tris: int,
    keep_multi: bool = False,
    sid: str = '',
) -> trimesh.Trimesh | None:
    """Sub-mm narrow-band SDF sheet fallback for complex/branching surfaces."""
    V = np.asarray(comp.vertices, dtype=np.float64)
    F = np.asarray(comp.faces, dtype=np.int64)
    if len(F) < 4:
        return None
    for seed, sigma, pscale in ((7, 0.65, 1.0), (17, 0.85, 1.05)):
        half = max(0.5 * float(thickness), 0.00038)
        pitch = min(half * 0.65, 0.00045) * pscale

        lo = V.min(0) - half - 3.0 * pitch
        hi = V.max(0) + half + 3.0 * pitch
        shape = np.ceil((hi - lo) / pitch).astype(int) + 1
        while int(np.prod(shape)) > 8_000_000:
            pitch *= 1.12
            half = max(half, 0.85 * pitch)
            lo = V.min(0) - half - 3.0 * pitch
            hi = V.max(0) + half + 3.0 * pitch
            shape = np.ceil((hi - lo) / pitch).astype(int) + 1

        # Oversample mid-surface triangles to avoid gaps at pitch resolution
        n_pts = max(35000, min(180000, int(comp.area / max(pitch * pitch, 1e-10) * 3.0)))
        pts, _ = trimesh.sample.sample_surface(comp, n_pts, seed=seed)
        pts = np.vstack([pts, V])
        grid = np.zeros(shape, dtype=bool)
        idx = np.clip(np.floor((pts - lo) / pitch + 0.5).astype(int), 0, shape - 1)
        grid[idx[:, 0], idx[:, 1], idx[:, 2]] = True

        dist = distance_transform_edt(~grid) * pitch
        sdf = dist - half
        sdf = gaussian_filter(np.pad(sdf, 2, constant_values=half + pitch), sigma=sigma)
        lo_pad = lo - 2.0 * pitch

        try:
            Vm, Fm, _, _ = marching_cubes(sdf, level=0.0, spacing=(pitch, pitch, pitch), allow_degenerate=False)
        except Exception:
            continue
        Vm = Vm + lo_pad
        mm = trimesh.Trimesh(Vm, Fm, process=False)
        if mm.is_watertight and mm.volume < 0:
            mm.faces = mm.faces[:, ::-1].copy()
        if not _is_valid_manifold_solid(mm):
            mm = trimesh.Trimesh(Vm, Fm, process=True, validate=False)
            repair_mesh(mm)
            if mm.is_watertight and mm.volume < 0:
                mm.faces = mm.faces[:, ::-1].copy()
            mm = clean_manifold_components(mm, keep_multi=keep_multi)
        if not _is_valid_manifold_solid(mm):
            continue
        if len(mm.faces) > int(target_tris * 1.5):
            ms0 = manifold_simplify(mm, int(target_tris), keep_multi=keep_multi)
            if ms0 is not None and _is_valid_manifold_solid(ms0):
                mm = ms0
        try:
            Vs, Fs = simplify_cap_watertight(
                np.asarray(mm.vertices, np.float64),
                np.asarray(mm.faces, np.int64),
                int(target_tris),
                require_wt=True,
                cat='fascia',
                allow_remesh=False,
                sid=sid,
            )
            ms = trimesh.Trimesh(Vs, Fs, process=False)
            if ms.is_watertight and ms.volume < 0:
                ms.faces = ms.faces[:, ::-1].copy()
            if _is_valid_manifold_solid(ms) and len(ms.faces) <= max(int(target_tris * 2.5), 4000):
                return ms
        except Exception:
            pass
    return None


def extrude_surface_to_thin_sheet(
    V: np.ndarray,
    F: np.ndarray,
    thickness: float = 0.00065,
    target_tris: int = 3000,
    keep_multi: bool = True,
    sid: str = '',
) -> tuple[np.ndarray, np.ndarray]:
    """Convert an open or closed thin fascia/pleura surface into a crisp watertight sheet."""
    m = trimesh.Trimesh(np.asarray(V, dtype=np.float64), np.asarray(F, dtype=np.int64), process=True, validate=False)
    m.update_faces(m.nondegenerate_faces(height=1e-9))
    m.merge_vertices()
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    if len(m.faces) < 4:
        return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)

    in_ext = max(float(m.extents.max()), 1e-6)
    max_t_allow = 0.00480 if sid == 'it_tract' else (0.00300 if sid == 'linea_alba' else 0.00150)

    # Fast path: already watertight thin sheet
    if is_strictly_manifold_watertight(m):
        if m.volume < 0:
            m.faces = m.faces[:, ::-1].copy()
        thick = mean_sheet_thickness(m)
        if 0.00025 <= thick <= max_t_allow:
            Vs, Fs = simplify_cap_watertight(
                np.asarray(m.vertices, np.float64),
                np.asarray(m.faces, np.int64),
                int(target_tris),
                require_wt=True,
                cat='fascia',
                allow_remesh=False,
                sid=sid,
            )
            ms = trimesh.Trimesh(Vs, Fs, process=False)
            if _is_valid_manifold_solid(ms) and 0.00025 <= mean_sheet_thickness(ms) <= max_t_allow:
                return Vs, Fs

    comps = list(m.split(only_watertight=False))
    if not comps:
        comps = [m]
    tot_area = max(sum(float(c.area) for c in comps), 1e-12)
    if keep_multi:
        comps = [c for c in comps if len(c.faces) >= 8 and float(c.area) >= 0.01 * tot_area]
        if not comps:
            comps = [max(m.split(only_watertight=False), key=lambda c: c.area)]
    else:
        comps = [max(comps, key=lambda c: c.area)]

    out_parts = []
    comp_areas = [max(float(c.area), 1e-12) for c in comps]
    area_sum = sum(comp_areas)

    for ci, comp in enumerate(comps):
        c_ext = max(float(comp.extents.max()), 1e-6)
        c_budget = max(160, int(round(target_tris * comp_areas[ci] / area_sum)))

        built = None
        # Path A: Simplify open patch -> normal extrude -> verify strictly manifold & thin
        mid_budget = max(80, int(c_budget * 0.44))
        mid = _simplify_open_patch(comp, mid_budget)
        for scale in (1.0, 0.80, 0.62):
            cand = _extrude_open_component(mid, thickness * scale, smooth_iters=3)
            if cand is not None and _is_valid_manifold_solid(cand):
                th = mean_sheet_thickness(cand)
                if 0.00022 <= th <= max_t_allow and float(cand.extents.max()) >= 0.70 * c_ext:
                    built = cand
                    break

        # Path B: Sub-mm narrow-band SDF fallback (handles T-junctions & sharp self-folding bends)
        if built is None:
            cand_sdf = _narrow_band_sdf_sheet(comp, max(thickness, 0.00065), c_budget, keep_multi=keep_multi, sid=sid)
            if cand_sdf is not None and _is_valid_manifold_solid(cand_sdf):
                if float(cand_sdf.extents.max()) >= 0.68 * c_ext:
                    built = cand_sdf

        if built is not None:
            out_parts.append(built)

    if not out_parts:
        # Emergency component-level narrow-band SDF
        cand_sdf = _narrow_band_sdf_sheet(m, max(thickness, 0.00075), target_tris, keep_multi=keep_multi, sid=sid)
        if cand_sdf is not None:
            out_parts = [cand_sdf]
        else:
            raise RuntimeError(f'extrude_surface_to_thin_sheet failed for {sid}')

    res = trimesh.util.concatenate(out_parts) if len(out_parts) > 1 else out_parts[0]
    repair_mesh(res)
    if res.is_watertight and res.volume < 0:
        res.faces = res.faces[:, ::-1].copy()
    res = clean_manifold_components(res, keep_multi=keep_multi)
    op, nm, cc, vol = mesh_topology_stats(res)
    th = mean_sheet_thickness(res)
    ext_ratio = float(res.extents.max()) / in_ext
    if op != 0 or nm != 0 or vol <= 0.0 or ext_ratio < 0.70:
        print(f'  [sheet_utils WARN] {sid}: op={op} nm={nm} vol={vol:.2e} th={th*1000:.2f}mm ext_ratio={ext_ratio:.2f}')
    return np.asarray(res.vertices, dtype=np.float64), np.asarray(res.faces, dtype=np.int64)


def extract_submesh_and_extrude(
    parent_mesh: trimesh.Trimesh,
    face_mask_fn,
    offset: float = 0.0006,
    thickness: float = 0.00065,
    target_tris: int = 2400,
    smooth_iters: int = 4,
    keep_multi: bool = False,
    sid: str = '',
) -> tuple[np.ndarray, np.ndarray]:
    """Extract oriented faces from a parent watertight mesh, offset along normals, and extrude to thin sheet."""
    m = parent_mesh
    fc = np.asarray(m.triangles_center, dtype=np.float64)
    fn = np.asarray(m.face_normals, dtype=np.float64)
    sel = np.asarray(face_mask_fn(fc, fn), dtype=bool)
    if sel.sum() < 8:
        raise RuntimeError(f'extract_submesh_and_extrude selected too few faces ({sel.sum()}) for {sid}')

    # Morphological 1-ring hole closing on face adjacency graph (1 pass avoids sealing intentional windows)
    adj = m.face_adjacency
    n_f = len(m.faces)
    nbr_sel = np.zeros(n_f, dtype=int)
    np.add.at(nbr_sel, adj[:, 0], sel[adj[:, 1]].astype(int))
    np.add.at(nbr_sel, adj[:, 1], sel[adj[:, 0]].astype(int))
    sel = sel | (nbr_sel >= 2)

    sub = m.submesh([sel], append=True)
    if isinstance(sub, list):
        sub = sub[0]
    comps = list(sub.split(only_watertight=False))
    if comps:
        tot_a = max(sum(float(c.area) for c in comps), 1e-12)
        if keep_multi:
            comps = [_clean_open_manifold_patch(c) for c in comps if len(c.faces) >= 8 and float(c.area) >= 0.05 * tot_a]
        else:
            comps = [_clean_open_manifold_patch(max(comps, key=lambda c: c.area))]
        comps = [c for c in comps if len(c.faces) >= 8]
        if comps:
            sub = trimesh.util.concatenate(comps) if len(comps) > 1 else comps[0]

    trimesh.repair.fix_winding(sub)
    if abs(offset) > 1e-7:
        vn = np.asarray(sub.vertex_normals, dtype=np.float64)
        nlen = np.linalg.norm(vn, axis=1, keepdims=True)
        vn = vn / np.maximum(nlen, 1e-9)
        sub = trimesh.Trimesh(np.asarray(sub.vertices, np.float64) + offset * vn, np.asarray(sub.faces, np.int64), process=True, validate=False)
    if smooth_iters > 0 and len(sub.faces) >= 12:
        try:
            v_pre = np.asarray(sub.vertices, dtype=np.float64).copy()
            b_pre = np.asarray(sub.bounds, dtype=np.float64).copy()
            trimesh.smoothing.filter_taubin(sub, lamb=0.45, nu=-0.48, iterations=smooth_iters)
            v_post = np.asarray(sub.vertices, dtype=np.float64)
            if not np.all(np.isfinite(v_post)) or float(np.abs(sub.bounds - b_pre).max()) > 0.008:
                sub.vertices = v_pre
        except Exception:
            pass

    return extrude_surface_to_thin_sheet(
        np.asarray(sub.vertices, np.float64),
        np.asarray(sub.faces, np.int64),
        thickness=thickness,
        target_tris=target_tris,
        keep_multi=keep_multi,
        sid=sid,
    )
