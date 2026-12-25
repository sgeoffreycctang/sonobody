#!/usr/bin/env python3
"""SonoBody Stage 1 anatomical precision, spatial-ordering, calibre & mesh-quality verifier.

Usage:
  /home/antigravity/.venv-sp/bin/python tests/anatomy/verify_anatomical_precision.py
  /home/antigravity/.venv-sp/bin/python tests/anatomy/verify_anatomical_precision.py --pods hip,neck_bp --json-out tmp_precision.json
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
sys.path.insert(0, str(ROOT / 'tests' / 'anatomy'))

from config import (  # noqa: E402
    NEUROVASCULAR_CURVES_PATH,
    PRESETS_MANIFEST_PATH,
    PROVENANCE_PATH,
    pod_manifest_path,
    pod_packed_glb_path,
    pod_raw_glb_path,
)
from unified_schema import NC_BLOCKED_RE, UNEXPECTED_LIC_RE  # noqa: E402
from validate_graph_and_presets import runtime_probe_origin  # noqa: E402

DEFAULT_REGISTRY = ROOT / 'pipeline' / 'anatomical_verification_registry.json'
DIAGNOSTIC_VIEWS_TS = ROOT / 'src' / 'education' / 'diagnosticViews.ts'


def load_diagnostic_views() -> list[dict[str, Any]]:
    cmd = [
        'node',
        '--experimental-strip-types',
        '-e',
        'import { DIAGNOSTIC_VIEWS } from "./src/education/diagnosticViews.ts"; console.log(JSON.stringify(DIAGNOSTIC_VIEWS));',
    ]
    out = subprocess.check_output(cmd, cwd=str(ROOT), text=True)
    return json.loads(out)


def resolve_side_id(sid: str, side: str, available: set[str]) -> str:
    if side == 'right':
        return sid
    if sid.endswith('_r') and (sid[:-2] + '_l') in available:
        return sid[:-2] + '_l'
    if (sid + '_l') in available:
        return sid + '_l'
    if sid in ('lung_sup', 'lung_mid') and 'lung_l_sup' in available:
        return 'lung_l_sup'
    if sid == 'lung_inf' and 'lung_l_inf' in available:
        return 'lung_l_inf'
    return sid


def resolve_any_side(aliases: list[str], side: str, available: set[str]) -> str | None:
    for a in aliases:
        cand = resolve_side_id(a, side, available)
        if cand in available:
            return cand
    return None


def probe_basis(lat: np.ndarray, beam: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    b = np.asarray(beam, dtype=np.float64)
    b = b / np.linalg.norm(b)
    l = np.asarray(lat, dtype=np.float64)
    l = l - b * np.dot(l, b)
    l = l / np.linalg.norm(l)
    elev = np.cross(l, b)
    elev = elev / np.linalg.norm(elev)
    return l, b, elev


def slice_points_mm(
    meshes: dict[str, trimesh.Trimesh],
    cats: dict[str, str],
    origin: np.ndarray,
    lat: np.ndarray,
    beam: np.ndarray,
    probe_kind: str,
    width_m: float,
    depth_m: float,
    tol_m: float = 0.0014,
    theta_max: float = 0.5,
    radius_m: float = 0.05,
) -> dict[str, dict[str, Any]]:
    """Intersect pod meshes with the runtime scan plane and return per-ID (u_mm, d_mm) stats + points."""
    l, b, elev = probe_basis(lat, beam)
    hw = width_m * 0.5
    hits: dict[str, dict[str, Any]] = {}

    for sid, m in meshes.items():
        if sid == 'skin' or cats.get(sid) == 'skin':
            continue
        V = np.asarray(m.vertices, dtype=np.float64)
        F = np.asarray(m.faces, dtype=np.int64)
        if len(F) == 0:
            continue
        e = (V - origin[None, :]) @ elev
        ef = e[F]
        cross = (ef.min(axis=1) <= tol_m) & (ef.max(axis=1) >= -tol_m)
        if not np.any(cross):
            continue
        Fc = F[cross]
        pts_list = []
        near_v = Fc[np.abs(ef[cross]) <= tol_m]
        if len(near_v):
            pts_list.append(V[near_v])
        for i0, i1 in ((0, 1), (1, 2), (2, 0)):
            ea = e[Fc[:, i0]]
            eb = e[Fc[:, i1]]
            me = ((ea <= 0.0) & (eb >= 0.0)) | ((ea >= 0.0) & (eb <= 0.0))
            if np.any(me):
                dn = ea[me] - eb[me]
                safe_dn = np.where(np.abs(dn) > 1e-12, dn, 1.0)
                t = np.where(np.abs(dn) > 1e-12, ea[me] / safe_dn, 0.5)
                pts_list.append(V[Fc[me, i0]] + t[:, None] * (V[Fc[me, i1]] - V[Fc[me, i0]]))
        if not pts_list:
            continue
        pts = np.vstack(pts_list)
        rp = pts - origin[None, :]
        u = rp @ l
        d = rp @ b

        if probe_kind == 'convex':
            r_tot = d + radius_m
            r_rad = np.hypot(u, r_tot)
            th = np.arctan2(u, r_tot)
            r_depth = r_rad - radius_m
            in_fov = (np.abs(th) <= theta_max + 0.02) & (r_depth >= 0.0) & (r_depth <= depth_m + tol_m)
            dh_src = r_depth
        else:
            in_fov = (u >= -hw - tol_m) & (u <= hw + tol_m) & (d >= 0.0) & (d <= depth_m + tol_m)
            dh_src = d

        if np.any(in_fov):
            uh = u[in_fov] * 1000.0
            dh = dh_src[in_fov] * 1000.0
            ud = np.column_stack([uh, dh])
            hits[sid] = {
                'count': int(in_fov.sum()),
                'uMinMm': float(uh.min()),
                'uMaxMm': float(uh.max()),
                'uMidMm': float(0.5 * (uh.min() + uh.max())),
                'dMinMm': float(dh.min()),
                'dMaxMm': float(dh.max()),
                'dMidMm': float(0.5 * (dh.min() + dh.max())),
                'ptsMm': ud,
                'pts3d': pts[in_fov],
            }
    return hits


def pca_extents_mm(pts_2d: np.ndarray) -> tuple[float, float]:
    if len(pts_2d) < 3:
        return 0.0, 0.0
    c = pts_2d.mean(axis=0)
    xc = pts_2d - c
    cov = np.cov(xc.T)
    if cov.shape != (2, 2) or not np.all(np.isfinite(cov)):
        ext = pts_2d.max(axis=0) - pts_2d.min(axis=0)
        return float(ext.max()), float(ext.min())
    vals, vecs = np.linalg.eigh(cov)
    proj = xc @ vecs
    ext = proj.max(axis=0) - proj.min(axis=0)
    major, minor = float(max(ext[0], ext[1])), float(min(ext[0], ext[1]))
    return major, minor


def min_dist_mm(pts_a: np.ndarray, pts_b: np.ndarray) -> float:
    if len(pts_a) == 0 or len(pts_b) == 0:
        return float('inf')
    return float(cKDTree(pts_b).query(pts_a)[0].min())


def mesh_surface_min_dist_mm(m_a: trimesh.Trimesh, m_b: trimesh.Trimesh) -> float:
    va = np.asarray(m_a.vertices, dtype=np.float64)
    vb = np.asarray(m_b.vertices, dtype=np.float64)
    sa, _ = trimesh.sample.sample_surface(m_a, min(6000, max(1500, len(m_a.faces))), seed=11)
    sb, _ = trimesh.sample.sample_surface(m_b, min(6000, max(1500, len(m_b.faces))), seed=13)
    pa = np.vstack([va, sa])
    pb = np.vstack([vb, sb])
    return float(cKDTree(pb).query(pa)[0].min()) * 1000.0


def horizontal_section_metrics(mesh: trimesh.Trimesh, y_local_m: float) -> dict[str, Any] | None:
    sec = mesh.section(plane_origin=[0.0, y_local_m, 0.0], plane_normal=[0.0, 1.0, 0.0])
    if sec is None or len(sec.vertices) < 3:
        return None
    pts = np.asarray(sec.vertices, dtype=np.float64)[:, [0, 2]] * 1000.0
    major, minor = pca_extents_mm(pts)
    ext = pts.max(axis=0) - pts.min(axis=0)
    return {
        'ncomp': len(sec.discrete),
        'wXMm': float(ext[0]),
        'dZMm': float(ext[1]),
        'majorMm': major,
        'minorMm': minor,
        'meanDiaMm': 0.5 * (major + minor),
        'xMinMm': float(pts[:, 0].min()),
        'xMaxMm': float(pts[:, 0].max()),
        'zMinMm': float(pts[:, 1].min()),
        'zMaxMm': float(pts[:, 1].max()),
    }


def connected_components_count(mesh: trimesh.Trimesh) -> int:
    try:
        return int(len(mesh.split(only_watertight=False)))
    except Exception:
        return 0


def check_mesh_edge_lengths_in_rois(
    mesh: trimesh.Trimesh,
    roi_boxes: list[dict[str, Any]],
    margin_m: float,
) -> tuple[float, float, int]:
    """Return (p95_mm, max_mm, edge_count) for unique edges with >=1 endpoint inside any ROI box."""
    V = np.asarray(mesh.vertices, dtype=np.float64)
    if len(V) == 0 or len(mesh.edges_unique) == 0:
        return 0.0, 0.0, 0
    v_lo = V.min(axis=0)
    v_hi = V.max(axis=0)
    in_any = np.zeros(len(V), dtype=bool)
    for box in roi_boxes:
        if np.any(v_hi < box['aabbLo']) or np.any(v_lo > box['aabbHi']):
            continue
        rp = V - box['origin'][None, :]
        u = rp @ box['l']
        d = rp @ box['b']
        e = np.abs(rp @ box['elev'])
        if box['probe'] == 'convex':
            r_tot = d + box['radius']
            r_rad = np.hypot(u, r_tot)
            th = np.arctan2(u, r_tot)
            r_depth = r_rad - box['radius']
            m = (
                (e <= margin_m)
                & (np.abs(th) <= box['thetaMax'] + 0.08)
                & (r_depth >= -margin_m)
                & (r_depth <= box['depth'] + margin_m)
            )
        else:
            hw = box['width'] * 0.5
            m = (
                (e <= margin_m)
                & (np.abs(u) <= hw + margin_m)
                & (d >= -margin_m)
                & (d <= box['depth'] + margin_m)
            )
        in_any |= m
    if not np.any(in_any):
        return 0.0, 0.0, 0
    edges = np.asarray(mesh.edges_unique, dtype=np.int64)
    em = in_any[edges[:, 0]] | in_any[edges[:, 1]]
    if not np.any(em):
        return 0.0, 0.0, 0
    lens_mm = np.linalg.norm(V[edges[em, 1]] - V[edges[em, 0]], axis=1) * 1000.0
    return float(np.percentile(lens_mm, 95)), float(lens_mm.max()), int(len(lens_mm))


def make_roi_box(
    origin: np.ndarray,
    lat: np.ndarray,
    beam: np.ndarray,
    probe: str,
    width_m: float,
    depth_m: float,
    margin_m: float,
    theta_max: float = 0.5,
    radius_m: float = 0.05,
) -> dict[str, Any]:
    l, b, elev = probe_basis(lat, beam)
    half_w = (width_m * 0.5) if probe != 'convex' else (depth_m + radius_m) * np.sin(theta_max + 0.08)
    corners = []
    for su in (-half_w - margin_m, half_w + margin_m):
        for sd in (-margin_m, depth_m + margin_m):
            for se in (-margin_m, margin_m):
                corners.append(origin + su * l + sd * b + se * elev)
    carr = np.asarray(corners, dtype=np.float64)
    return {
        'origin': origin,
        'l': l,
        'b': b,
        'elev': elev,
        'probe': probe,
        'width': width_m,
        'depth': depth_m,
        'thetaMax': theta_max,
        'radius': radius_m,
        'aabbLo': carr.min(axis=0),
        'aabbHi': carr.max(axis=0),
    }


class Verifier:
    def __init__(self, registry: dict[str, Any], pods: list[str]) -> None:
        self.reg = registry
        self.pods = pods
        self.checks: list[dict[str, Any]] = []
        self.warnings: list[str] = []

    def add(
        self,
        check_id: str,
        category: str,
        pod: str,
        target: str,
        passed: bool,
        expected: str,
        actual: str,
        message: str = '',
    ) -> None:
        self.checks.append({
            'id': check_id,
            'category': category,
            'pod': pod,
            'target': target,
            'passed': bool(passed),
            'expected': expected,
            'actual': actual,
            'message': message or ('' if passed else f'{target}: expected {expected}, got {actual}'),
        })

    def run(self) -> int:
        tol_m = float(self.reg['sliceFovToleranceMm']) * 0.001
        presets_doc = json.loads(PRESETS_MANIFEST_PATH.read_text())
        presets: list[dict[str, Any]] = presets_doc['presets']
        diag_views = load_diagnostic_views()

        # Counts
        self.add(
            'meta.preset_count',
            'fov',
            'all',
            'presets_manifest.json',
            len(presets) == int(self.reg['requiredPresetCount']),
            f'== {self.reg["requiredPresetCount"]}',
            str(len(presets)),
        )
        self.add(
            'meta.diagnostic_view_count',
            'fov',
            'all',
            'src/education/diagnosticViews.ts',
            len(diag_views) == int(self.reg['requiredDiagnosticViewCount']),
            f'== {self.reg["requiredDiagnosticViewCount"]}',
            str(len(diag_views)),
        )

        # Load requested pods
        meshes_by_pod: dict[str, dict[str, trimesh.Trimesh]] = {}
        cats_by_pod: dict[str, dict[str, str]] = {}
        meta_by_pod: dict[str, dict[str, dict[str, Any]]] = {}
        for pod in self.pods:
            raw_p = pod_raw_glb_path(pod)
            packed_p = pod_packed_glb_path(pod)
            man_p = pod_manifest_path(pod)
            if not raw_p.exists():
                self.add(f'load.{pod}', 'bundle', pod, str(raw_p), False, 'raw GLB present', 'MISSING')
                continue
            if packed_p.exists() and raw_p.stat().st_mtime > packed_p.stat().st_mtime + 2.0:
                self.warnings.append(f'{pod}: .cache raw GLB is newer than packed GLB; repack required')
            man = json.loads(man_p.read_text())
            meta_by_pod[pod] = {s['id']: s for s in man['structures']}
            cats_by_pod[pod] = {s['id']: s['category'] for s in man['structures']}
            sc = trimesh.load(str(raw_p), force='scene', process=False)
            meshes_by_pod[pod] = {sid: m for sid, m in sc.geometry.items() if isinstance(m, trimesh.Trimesh)}

        # Compute slice hits for presets (both sides) and diagnostic views
        preset_hits: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        diag_hits: dict[str, dict[str, dict[str, Any]]] = {}
        roi_boxes_by_pod: dict[str, list[dict[str, Any]]] = {p: [] for p in self.pods}
        margin_m = float(self.reg['meshQuality']['roiMarginMm']) * 0.001

        for p in presets:
            pod = p['region']
            if pod not in meshes_by_pod:
                continue
            pid = p['id']
            meshes = meshes_by_pod[pod]
            cats = cats_by_pod[pod]
            avail = set(cats.keys())
            pose = p['rightLocalPose']
            width_m = float(p.get('apertureWidthM', p.get('transducerWidthM', 0.048)))
            depth_m = float(p['depthM'])
            theta_max = float(p.get('thetaMaxRad', 0.5))
            radius_m = float(p.get('radiusM', 0.05))
            press_mm = float(p.get('pressMm', 0.0))
            for side in ('right', 'left'):
                sx = -1.0 if side == 'left' else 1.0
                anchor = np.asarray([pose['anchor'][0] * sx, pose['anchor'][1], pose['anchor'][2]], dtype=np.float64)
                lat = np.asarray([pose['lat'][0] * sx, pose['lat'][1], pose['lat'][2]], dtype=np.float64)
                beam = np.asarray([pose['beam'][0] * sx, pose['beam'][1], pose['beam'][2]], dtype=np.float64)
                origin = runtime_probe_origin(meshes['skin'], anchor, beam, press_mm)
                roi_boxes_by_pod[pod].append(
                    make_roi_box(origin, lat, beam, p['probe'], width_m, depth_m, margin_m, theta_max, radius_m)
                )
                hits = slice_points_mm(
                    meshes, cats, origin, lat, beam, p['probe'], width_m, depth_m, tol_m, theta_max, radius_m
                )
                preset_hits[(pid, side)] = hits
                side_req = [resolve_side_id(t, side, avail) for t in p.get('requiredTargets', [])]
                miss = [t for t in side_req if t not in hits]
                self.add(
                    f'fov.preset.{pid}.{side}',
                    'fov',
                    pod,
                    f'{pod}:{pid} ({side})',
                    len(miss) == 0,
                    f'0 missed of {len(side_req)}',
                    f'missed={miss}' if miss else f'{len(side_req)}/{len(side_req)} hit',
                )

        diag_by_id = {v['id']: v for v in diag_views}
        diag_reg = self.reg.get('diagnosticViews', {})
        for v in diag_views:
            pod = v['region']
            if pod not in meshes_by_pod:
                continue
            vid = v['id']
            meshes = meshes_by_pod[pod]
            cats = cats_by_pod[pod]
            width_m = 0.032 if v['probe'] == 'hockey' else (0.048 if v['probe'] == 'linear' else 0.05)
            depth_m = float(v['depthM'])
            anchor = np.asarray(v['anchorLocalM'], dtype=np.float64)
            lat = np.asarray(v['lat'], dtype=np.float64)
            beam = np.asarray(v['beam'], dtype=np.float64)
            origin = runtime_probe_origin(meshes['skin'], anchor, beam, float(v.get('pressMm', 0.0)))
            roi_boxes_by_pod[pod].append(
                make_roi_box(origin, lat, beam, v['probe'], width_m, depth_m, margin_m)
            )
            hits = slice_points_mm(meshes, cats, origin, lat, beam, v['probe'], width_m, depth_m, tol_m)
            diag_hits[vid] = hits
            req = diag_reg.get(vid, {}).get('required', v['labels'])
            miss = [t for t in req if t not in hits]
            self.add(
                f'fov.diag.{vid}',
                'fov',
                pod,
                f'diag:{vid}',
                len(miss) == 0,
                f'0 missed of {len(req)}',
                f'missed={miss}' if miss else f'{len(req)}/{len(req)} hit',
            )

        # Invariant suites
        inv = self.reg['invariants']
        if 'hip' in meshes_by_pod:
            self._check_hip(meshes_by_pod['hip'], cats_by_pod['hip'], preset_hits, inv)
        if 'neck_bp' in meshes_by_pod:
            self._check_neck_bp(meshes_by_pod['neck_bp'], cats_by_pod['neck_bp'], preset_hits, diag_hits, inv)
        if 'lower_limb' in meshes_by_pod:
            self._check_lower_limb(meshes_by_pod['lower_limb'], cats_by_pod['lower_limb'], preset_hits, inv)
        if 'thorax_abd' in meshes_by_pod:
            self._check_thorax_abd(meshes_by_pod['thorax_abd'], cats_by_pod['thorax_abd'], preset_hits, inv)
        if 'spine_pain' in meshes_by_pod or 'neck_bp' in meshes_by_pod:
            self._check_spine_and_cervical_mbb(meshes_by_pod, cats_by_pod, inv)
        if 'upper_limb' in meshes_by_pod:
            self._check_upper_limb(meshes_by_pod['upper_limb'], cats_by_pod['upper_limb'], preset_hits, inv)
        if 'head_face' in meshes_by_pod:
            self._check_head_face(meshes_by_pod['head_face'], cats_by_pod['head_face'], inv)

        # Head-to-toe v6.0.0 completeness, TA2 coverage, male baseline & body_shell
        if 'v6_head_to_toe_completeness' in inv:
            self._check_v6_completeness(meta_by_pod, cats_by_pod, inv['v6_head_to_toe_completeness'])

        # Whole-body mesh quality thresholds
        self._check_mesh_quality(meshes_by_pod, meta_by_pod, cats_by_pod, roi_boxes_by_pod)

        # Licensing & packed bundle budget
        self._check_licensing()
        self._check_bundle_budget()

        failed = sum(1 for c in self.checks if not c['passed'])
        return 0 if failed == 0 else 1

    def _check_hip(self, meshes: dict, cats: dict, preset_hits: dict, inv: dict) -> None:
        avail = set(cats.keys())
        # hip:ificb & hip:fem
        cfg = inv['hip_ificb_fem']
        for pid in cfg['presets']:
            for side in ('right', 'left'):
                hits = preset_hits.get((pid, side), {})
                req_s = [resolve_side_id(r, side, avail) for r in cfg['requiredInSlice']]
                miss = [r for r in req_s if r not in hits]
                self.add(
                    f'spatial.hip.{pid}.{side}.required',
                    'spatial',
                    'hip',
                    f'hip:{pid} ({side}) required',
                    not miss,
                    f'all {len(req_s)} hit',
                    f'missed={miss}' if miss else 'all hit',
                )
                fn_id = resolve_side_id('fn', side, avail)
                fa_id = resolve_side_id('fa', side, avail)
                fi_id = resolve_side_id('fascia_iliaca', side, avail)
                ip_id = resolve_side_id('iliopect_arch', side, avail)
                if fn_id in hits and fi_id in hits:
                    fn_pts = hits[fn_id]['ptsMm']
                    fi_pts = hits[fi_id]['ptsMm']
                    u_lo, u_hi = hits[fn_id]['uMinMm'] - 2.0, hits[fn_id]['uMaxMm'] + 2.0
                    local_fi = fi_pts[(fi_pts[:, 0] >= u_lo) & (fi_pts[:, 0] <= u_hi)]
                    fi_dmid = float(0.5 * (local_fi[:, 1].min() + local_fi[:, 1].max())) if len(local_fi) else hits[fi_id]['dMidMm']
                    fn_dmin = hits[fn_id]['dMinMm']
                    ok_deep = fn_dmin >= fi_dmid - float(cfg['fnDeepToleranceMm'])
                    self.add(
                        f'spatial.hip.{pid}.{side}.fn_deep_fi',
                        'spatial',
                        'hip',
                        f'hip:{pid} ({side}) fn deep to fascia_iliaca',
                        ok_deep,
                        f'fn.dMin >= fi.dMid - {cfg["fnDeepToleranceMm"]}mm ({fi_dmid - cfg["fnDeepToleranceMm"]:.2f}mm)',
                        f'fn.dMin={fn_dmin:.2f}mm, fi_local.dMid={fi_dmid:.2f}mm',
                    )
                    maj, mn = pca_extents_mm(fn_pts)
                    ar = (maj / mn) if mn > 1e-6 else 0.0
                    self.add(
                        f'calibre.hip.{pid}.{side}.fn_oval',
                        'calibre',
                        'hip',
                        f'hip:{pid} ({side}) fn flat-oval',
                        maj >= float(cfg['fnMinWidthMm']) and ar >= float(cfg['fnMinAspectRatio']),
                        f'width>={cfg["fnMinWidthMm"]}mm & ratio>={cfg["fnMinAspectRatio"]}',
                        f'width={maj:.2f}mm, thick={mn:.2f}mm, ratio={ar:.2f}',
                    )
                if fn_id in hits and fa_id in hits and ip_id in hits:
                    u_fa = hits[fa_id]['uMidMm']
                    u_fn = hits[fn_id]['uMidMm']
                    u_lo, u_hi = min(u_fa, u_fn), max(u_fa, u_fn)
                    ip_pts = hits[ip_id]['ptsMm']
                    between = np.any((ip_pts[:, 0] >= u_lo - 1.5) & (ip_pts[:, 0] <= u_hi + 1.5))
                    self.add(
                        f'spatial.hip.{pid}.{side}.iliopect_sep',
                        'spatial',
                        'hip',
                        f'hip:{pid} ({side}) iliopect_arch separates lacunae',
                        bool(between),
                        f'arch u intersects [{u_lo:.1f}, {u_hi:.1f}]mm',
                        f'arch u=[{hits[ip_id]["uMinMm"]:.1f}, {hits[ip_id]["uMaxMm"]:.1f}]mm',
                    )

        # hip:peng
        pcfg = inv['hip_peng']
        for absent in pcfg['absentFromPod']:
            self.add(
                f'absence.hip.{absent}',
                'absence',
                'hip',
                f'hip pod absent {absent}',
                absent not in avail and absent not in meshes,
                'absent from GLB & manifest',
                'PRESENT' if (absent in avail or absent in meshes) else 'absent',
            )
        for side in ('right', 'left'):
            hits = preset_hits.get((pcfg['preset'], side), {})
            req_s = [resolve_side_id(r, side, avail) for r in pcfg['requiredInSlice']]
            miss = [r for r in req_s if r not in hits]
            for grp in pcfg.get('requiredAnyInSlice', []):
                if resolve_any_side(grp, side, set(hits.keys())) is None:
                    miss.append('|'.join(grp))
            self.add(
                f'spatial.hip.peng.{side}.required',
                'spatial',
                'hip',
                f'hip:peng ({side}) required targets',
                not miss,
                'all hit',
                f'missed={miss}' if miss else 'all hit',
            )
            pt_id = resolve_side_id('psoas_tendon', side, avail)
            hb_id = resolve_side_id('hip_bone', side, avail)
            if pt_id in hits:
                maj, mn = pca_extents_mm(hits[pt_id]['ptsMm'])
                ok_pt = maj >= float(pcfg['psoasTendonMinWidthMm']) and mn >= float(pcfg['psoasTendonMinThicknessMm'])
                self.add(
                    f'calibre.hip.peng.{side}.psoas_tendon',
                    'calibre',
                    'hip',
                    f'hip:peng ({side}) psoas_tendon prominence',
                    ok_pt,
                    f'>= {pcfg["psoasTendonMinWidthMm"]}x{pcfg["psoasTendonMinThicknessMm"]}mm',
                    f'{maj:.2f}x{mn:.2f}mm',
                )
                if hb_id in hits:
                    gap = min_dist_mm(hits[pt_id]['ptsMm'], hits[hb_id]['ptsMm'])
                    self.add(
                        f'spatial.hip.peng.{side}.psoas_notch',
                        'spatial',
                        'hip',
                        f'hip:peng ({side}) psoas_tendon in AIIS-IPE notch',
                        gap <= float(pcfg['psoasTendonBoneGapMm']),
                        f'gap <= {pcfg["psoasTendonBoneGapMm"]}mm',
                        f'gap={gap:.2f}mm',
                    )
            spurious = [s for s in pcfg['absentFromSlice'] if s in hits]
            self.add(
                f'absence.hip.peng.{side}.spurious',
                'absence',
                'hip',
                f'hip:peng ({side}) no spurious spermatic/gonadal hits',
                not spurious,
                '0 spurious hits',
                f'hit={spurious}' if spurious else 'clean',
            )

        # hip:sficb
        scfg = inv['hip_sficb']
        for side in ('right', 'left'):
            hits = preset_hits.get((scfg['preset'], side), {})
            req_s = [resolve_side_id(r, side, avail) for r in scfg['requiredInSlice']]
            miss = [r for r in req_s if r not in hits]
            self.add(
                f'spatial.hip.sficb.{side}.required',
                'spatial',
                'hip',
                f'hip:sficb ({side}) required targets',
                not miss,
                f'all {len(req_s)} hit',
                f'missed={miss}' if miss else 'all hit',
            )
            lfcn_id = resolve_side_id('lfcn', side, avail)
            if lfcn_id in hits:
                max_u = float(np.abs(hits[lfcn_id]['ptsMm'][:, 0]).max())
                self.add(
                    f'spatial.hip.sficb.{side}.lfcn_fov',
                    'spatial',
                    'hip',
                    f'hip:sficb ({side}) lfcn inside 48mm FOV',
                    max_u <= float(scfg['linearHalfFovMm']),
                    f'|u| <= {scfg["linearHalfFovMm"]}mm',
                    f'|u|_max={max_u:.2f}mm',
                )
            fi_id = resolve_side_id('fascia_iliaca', side, avail)
            sa_id = resolve_side_id('sartorius', side, avail)
            io_id = resolve_side_id('int_oblique', side, avail)
            if fi_id in hits and sa_id in hits and io_id in hits:
                bow_d = min(hits[sa_id]['dMidMm'], hits[io_id]['dMidMm'])
                fi_d = hits[fi_id]['dMidMm']
                self.add(
                    f'spatial.hip.sficb.{side}.fi_deep_bowtie',
                    'spatial',
                    'hip',
                    f'hip:sficb ({side}) fascia_iliaca deep to bowtie',
                    fi_d >= bow_d,
                    f'fi.dMid >= min(sart,io).dMid ({bow_d:.2f}mm)',
                    f'fi.dMid={fi_d:.2f}mm, sart={hits[sa_id]["dMidMm"]:.2f}mm, io={hits[io_id]["dMidMm"]:.2f}mm',
                )

    def _check_neck_bp(self, meshes: dict, cats: dict, preset_hits: dict, diag_hits: dict, inv: dict) -> None:
        avail = set(cats.keys())
        # neck_bp:isb
        icfg = inv['neck_bp_isb']
        for absent in icfg['absentFromPod']:
            self.add(
                f'absence.neck_bp.{absent}',
                'absence',
                'neck_bp',
                f'neck_bp absent legacy {absent}',
                absent not in avail and absent not in meshes,
                'removed',
                'PRESENT' if (absent in avail or absent in meshes) else 'removed',
            )
        for side in ('right', 'left'):
            hits = preset_hits.get((icfg['preset'], side), {})
            req_s = [resolve_side_id(r, side, avail) for r in icfg['requiredInSlice']]
            miss = [r for r in req_s if r not in hits]
            for grp in icfg.get('requiredAnyInSlice', []):
                if resolve_any_side(grp, side, set(hits.keys())) is None:
                    miss.append('|'.join(grp))
            self.add(
                f'spatial.neck_bp.isb.{side}.required',
                'spatial',
                'neck_bp',
                f'neck_bp:isb ({side}) required targets',
                not miss,
                'all hit',
                f'missed={miss}' if miss else 'all hit',
            )
            r_ids = [resolve_side_id(r, side, avail) for r in icfg['roots']]
            for rid in r_ids:
                if rid in hits:
                    maj, mn = pca_extents_mm(hits[rid]['ptsMm'])
                    dia = 0.5 * (maj + mn)
                    ok = float(icfg['rootDiaMinMm']) <= dia <= float(icfg['rootDiaMaxMm'])
                    self.add(
                        f'calibre.neck_bp.isb.{side}.{rid}',
                        'calibre',
                        'neck_bp',
                        f'neck_bp:isb ({side}) {rid} diameter',
                        ok,
                        f'{icfg["rootDiaMinMm"]}-{icfg["rootDiaMaxMm"]}mm',
                        f'mean={dia:.2f}mm ({maj:.2f}x{mn:.2f}mm)',
                    )
            for a_id, b_id in zip(r_ids, r_ids[1:]):
                if a_id in hits and b_id in hits:
                    gap = min_dist_mm(hits[a_id]['ptsMm'], hits[b_id]['ptsMm'])
                    self.add(
                        f'spatial.neck_bp.isb.{side}.gap_{a_id}_{b_id}',
                        'spatial',
                        'neck_bp',
                        f'neck_bp:isb ({side}) {a_id}-{b_id} edge gap',
                        gap <= float(icfg['maxInterRootEdgeGapMm']),
                        f'<= {icfg["maxInterRootEdgeGapMm"]}mm',
                        f'{gap:.2f}mm',
                    )
            asm_id = resolve_side_id('scalenus_ant', side, avail)
            msm_id = resolve_side_id('scalenus_med', side, avail)
            phr_id = resolve_side_id('phrenic_n', side, avail)
            if asm_id in hits:
                maj, mn = pca_extents_mm(hits[asm_id]['ptsMm'])
                self.add(
                    f'calibre.neck_bp.isb.{side}.asm_width',
                    'calibre',
                    'neck_bp',
                    f'neck_bp:isb ({side}) scalenus_ant width',
                    maj >= float(icfg['asmMinWidthMm']),
                    f'>= {icfg["asmMinWidthMm"]}mm',
                    f'{maj:.2f}mm (thick={mn:.2f}mm)',
                )
            if asm_id in hits and msm_id in hits and all(r in hits for r in r_ids):
                u_asm, u_msm = hits[asm_id]['uMidMm'], hits[msm_id]['uMidMm']
                lo, hi = min(u_asm, u_msm) - 2.0, max(u_asm, u_msm) + 2.0
                r_u = [hits[r]['uMidMm'] for r in r_ids]
                self.add(
                    f'spatial.neck_bp.isb.{side}.roots_in_groove',
                    'spatial',
                    'neck_bp',
                    f'neck_bp:isb ({side}) C5-C7 between ASM & MSM',
                    all(lo <= u <= hi for u in r_u),
                    f'u in [{lo:.1f}, {hi:.1f}]mm',
                    f'roots u={[round(u,1) for u in r_u]}',
                )
            if phr_id in hits and asm_id in hits:
                gap = min_dist_mm(hits[phr_id]['ptsMm'], hits[asm_id]['ptsMm'])
                sup_ok = hits[phr_id]['dMidMm'] <= hits[asm_id]['dMidMm']
                self.add(
                    f'spatial.neck_bp.isb.{side}.phrenic_on_asm',
                    'spatial',
                    'neck_bp',
                    f'neck_bp:isb ({side}) phrenic_n anterior on ASM',
                    sup_ok and gap <= float(icfg['phrenicToAsmMaxGapMm']),
                    f'sup & gap<={icfg["phrenicToAsmMaxGapMm"]}mm',
                    f'phr.d={hits[phr_id]["dMidMm"]:.1f} asm.d={hits[asm_id]["dMidMm"]:.1f} gap={gap:.2f}mm',
                )

        # neck_bp:scb
        scfg = inv['neck_bp_scb']
        for side in ('right', 'left'):
            hits = preset_hits.get((scfg['preset'], side), {})
            req_s = [resolve_side_id(r, side, avail) for r in scfg['requiredInSlice']]
            miss = [r for r in req_s if r not in hits]
            for grp in scfg.get('requiredAnyInSlice', []):
                if resolve_any_side(grp, side, set(hits.keys())) is None:
                    miss.append('|'.join(grp))
            self.add(
                f'spatial.neck_bp.scb.{side}.required',
                'spatial',
                'neck_bp',
                f'neck_bp:scb ({side}) required targets',
                not miss,
                'all hit',
                f'missed={miss}' if miss else 'all hit',
            )
            sa_id = resolve_side_id('subclavian_a', side, avail)
            rib_id = resolve_side_id('rib1', side, avail)
            pl_id = resolve_side_id('parietal_pleura', side, avail)
            lg_id = resolve_side_id('lung_sup', side, avail)
            if sa_id in hits and rib_id in hits:
                gap = min_dist_mm(hits[sa_id]['ptsMm'], hits[rib_id]['ptsMm'])
                self.add(
                    f'spatial.neck_bp.scb.{side}.sa_on_rib1',
                    'spatial',
                    'neck_bp',
                    f'neck_bp:scb ({side}) subclavian_a on rib1',
                    gap <= float(scfg['subclavianToRib1MaxGapMm']),
                    f'gap <= {scfg["subclavianToRib1MaxGapMm"]}mm',
                    f'gap={gap:.2f}mm',
                )
            if pl_id in hits and lg_id in hits:
                self.add(
                    f'spatial.neck_bp.scb.{side}.pleura_sup_lung',
                    'spatial',
                    'neck_bp',
                    f'neck_bp:scb ({side}) parietal_pleura superficial to lung',
                    hits[pl_id]['dMinMm'] <= hits[lg_id]['dMinMm'],
                    f'pleura.dMin <= lung.dMin ({hits[lg_id]["dMinMm"]:.2f}mm)',
                    f'pleura.dMin={hits[pl_id]["dMinMm"]:.2f}mm, lung.dMin={hits[lg_id]["dMinMm"]:.2f}mm',
                )
            td_ids = [resolve_side_id(t, side, avail) for t in scfg['trunksAndDivisions']]
            hit_tds = [t for t in td_ids if t in hits]
            miss_tds = [t for t in td_ids if t not in hits]
            if sa_id in hits:
                far = []
                for t in hit_tds:
                    gd = min_dist_mm(hits[t]['ptsMm'], hits[sa_id]['ptsMm'])
                    if gd > float(scfg['maxClusterDistFromSubclavianMm']):
                        far.append(f'{t}:{gd:.1f}mm')
                self.add(
                    f'spatial.neck_bp.scb.{side}.cluster',
                    'spatial',
                    'neck_bp',
                    f'neck_bp:scb ({side}) trunks+divs <= {scfg["maxClusterDistFromSubclavianMm"]}mm from subclavian_a',
                    not miss_tds and not far,
                    'all 9 hit & <=10.0mm',
                    f'missed={miss_tds}, far={far}',
                )

        # neck_bp:neck_ijv_cca
        jcfg = inv['neck_bp_ijv_cca']
        y_c6 = float(jcfg['c6YLocalM'])
        y_sed = float(jcfg['sedillotYLocalM'])
        for side in ('right', 'left'):
            cca_id = resolve_side_id('cca', side, avail)
            ijv_id = resolve_side_id('ijv', side, avail)
            vag_id = resolve_side_id('vagus_n', side, avail)
            if cca_id in meshes:
                sec = horizontal_section_metrics(meshes[cca_id], y_c6)
                dia = sec['meanDiaMm'] if sec else 0.0
                self.add(
                    f'calibre.neck_bp.ijv_cca.{side}.cca_c6',
                    'calibre',
                    'neck_bp',
                    f'neck_bp {cca_id} C6 calibre',
                    bool(sec) and float(jcfg['ccaDiaMinMm']) <= dia <= float(jcfg['ccaDiaMaxMm']),
                    f'{jcfg["ccaDiaMinMm"]}-{jcfg["ccaDiaMaxMm"]}mm',
                    f'{dia:.2f}mm ({sec["majorMm"]:.2f}x{sec["minorMm"]:.2f}mm)' if sec else 'NO_SLICE',
                )
            if ijv_id in meshes:
                s_c6 = horizontal_section_metrics(meshes[ijv_id], y_c6)
                s_sd = horizontal_section_metrics(meshes[ijv_id], y_sed)
                ok_c6 = bool(s_c6) and s_c6['majorMm'] >= float(jcfg['ijvC6MinWidthMm']) and s_c6['minorMm'] >= float(jcfg['ijvC6MinDepthMm'])
                ok_sd = bool(s_sd) and s_sd['majorMm'] >= float(jcfg['ijvSedillotMinWidthMm']) and s_sd['minorMm'] >= float(jcfg['ijvSedillotMinDepthMm'])
                self.add(
                    f'calibre.neck_bp.ijv_cca.{side}.ijv_c6',
                    'calibre',
                    'neck_bp',
                    f'neck_bp {ijv_id} C6 calibre',
                    ok_c6,
                    f'>= {jcfg["ijvC6MinWidthMm"]}x{jcfg["ijvC6MinDepthMm"]}mm',
                    f'{s_c6["majorMm"]:.2f}x{s_c6["minorMm"]:.2f}mm' if s_c6 else 'NO_SLICE',
                )
                self.add(
                    f'calibre.neck_bp.ijv_cca.{side}.ijv_sedillot',
                    'calibre',
                    'neck_bp',
                    f'neck_bp {ijv_id} Sedillot calibre',
                    ok_sd,
                    f'>= {jcfg["ijvSedillotMinWidthMm"]}x{jcfg["ijvSedillotMinDepthMm"]}mm',
                    f'{s_sd["majorMm"]:.2f}x{s_sd["minorMm"]:.2f}mm' if s_sd else 'NO_SLICE',
                )
            if vag_id in meshes:
                s_c6 = horizontal_section_metrics(meshes[vag_id], y_c6)
                dia = s_c6['meanDiaMm'] if s_c6 else 0.0
                ok_v = bool(s_c6) and s_c6['ncomp'] == 1 and float(jcfg['vagusDiaMinMm']) <= dia <= float(jcfg['vagusDiaMaxMm'])
                self.add(
                    f'calibre.neck_bp.ijv_cca.{side}.vagus_c6',
                    'calibre',
                    'neck_bp',
                    f'neck_bp {vag_id} C6 clean single-comp calibre',
                    ok_v,
                    f'ncomp=1 & {jcfg["vagusDiaMinMm"]}-{jcfg["vagusDiaMaxMm"]}mm',
                    f'ncomp={s_c6["ncomp"]}, mean={dia:.2f}mm ({s_c6["majorMm"]:.2f}x{s_c6["minorMm"]:.2f}mm)' if s_c6 else 'NO_SLICE',
                )
        heads_found = [resolve_any_side(g, 'right', avail) for g in jcfg['scmHeadGroups']]
        self.add(
            'presence.neck_bp.scm_heads',
            'presence',
            'neck_bp',
            'neck_bp distinct SCM sternal & clavicular head meshes',
            all(h is not None for h in heads_found),
            '2 distinct SCM head meshes',
            f'found={heads_found}',
        )
        for req in jcfg['requiredInPod']:
            self.add(
                f'presence.neck_bp.{req}',
                'presence',
                'neck_bp',
                f'neck_bp {req}',
                req in avail,
                'present in pod',
                'present' if req in avail else 'MISSING',
            )
        for grp in jcfg['requiredAnyInPod']:
            found = resolve_any_side(grp, 'right', avail) or next((g for g in grp if g in avail), None)
            self.add(
                f'presence.neck_bp.{"_or_".join(grp)}',
                'presence',
                'neck_bp',
                f'neck_bp {"/".join(grp)}',
                found is not None,
                'present in pod',
                found or 'MISSING',
            )

    def _check_lower_limb(self, meshes: dict, cats: dict, preset_hits: dict, inv: dict) -> None:
        avail = set(cats.keys())
        acfg = inv['lower_limb_acb']
        for side in ('right', 'left'):
            hits = preset_hits.get((acfg['preset'], side), {})
            miss = [
                '|'.join(grp)
                for grp in acfg['requiredAnyInSlice']
                if resolve_any_side(grp, side, set(hits.keys())) is None
            ]
            self.add(
                f'spatial.lower_limb.acb.{side}',
                'spatial',
                'lower_limb',
                f'lower_limb:acb ({side}) required targets',
                not miss,
                'all 8 hit',
                f'missed={miss}' if miss else '8/8 hit',
            )
        pcfg = inv['lower_limb_pop_ipack']
        for side in ('right', 'left'):
            hits = preset_hits.get((pcfg['popPreset'], side), {})
            miss = [resolve_side_id(r, side, avail) for r in pcfg['requiredInPopSlice'] if resolve_side_id(r, side, avail) not in hits]
            self.add(
                f'spatial.lower_limb.pop.{side}.septum',
                'spatial',
                'lower_limb',
                f'lower_limb:pop ({side}) vl_paraneural + vl_tn_cpn_septum',
                not miss,
                'both hit',
                f'missed={miss}' if miss else 'both hit',
            )
        for gn in pcfg['genicularNerves']:
            present = gn in meshes
            if not present:
                self.add(f'calibre.lower_limb.{gn}', 'calibre', 'lower_limb', f'lower_limb {gn}', False, 'present & >=300 tris', 'MISSING')
                continue
            m = meshes[gn]
            ntris = len(m.faces)
            min_ext = float(m.extents.min()) * 1000.0
            ok = ntris >= int(pcfg['genicularMinTris']) and min_ext >= float(pcfg['genicularMinCalibreMm'])
            self.add(
                f'calibre.lower_limb.{gn}',
                'calibre',
                'lower_limb',
                f'lower_limb {gn} tris & calibre',
                ok,
                f'>={pcfg["genicularMinTris"]} tris & ext_min>={pcfg["genicularMinCalibreMm"]}mm',
                f'tris={ntris}, ext_min={min_ext:.2f}mm',
            )

    def _check_thorax_abd(self, meshes: dict, cats: dict, preset_hits: dict, inv: dict) -> None:
        avail = set(cats.keys())
        rcfg = inv['thorax_abd_rsb']
        max_ov = float(rcfg['maxTransAbdMedialOverlapBehindRectusMm'])
        for side in ('right', 'left'):
            hits = preset_hits.get((rcfg['preset'], side), {})
            ta_id = resolve_side_id('trans_abd', side, avail)
            ra_id = resolve_side_id('rectus_abd', side, avail)
            if ta_id in hits and ra_id in hits:
                ta_x = np.abs(hits[ta_id]['pts3d'][:, 0]) * 1000.0
                ra_x = np.abs(hits[ra_id]['pts3d'][:, 0]) * 1000.0
                ra_mid_x = float(0.5 * (ra_x.min() + ra_x.max()))
                overlap_mm = max(0.0, float(ra_mid_x - ta_x.min()))
                self.add(
                    f'spatial.thorax_abd.rsb.{side}.ta_stops_semilunaris',
                    'spatial',
                    'thorax_abd',
                    f'thorax_abd:rsb ({side}) trans_abd stops at linea semilunaris',
                    overlap_mm <= max_ov,
                    f'medial overlap past rectus midline <= {max_ov}mm',
                    f'overlap={overlap_mm:.2f}mm (ta_min|x|={ta_x.min():.1f}, ra_mid|x|={ra_mid_x:.1f})',
                )
        fcfg = inv['thorax_abd_fascia_and_rami']
        for req in fcfg['requiredInPod']:
            self.add(
                f'presence.thorax_abd.{req}',
                'presence',
                'thorax_abd',
                f'thorax_abd {req}',
                req in avail,
                'present in pod',
                'present' if req in avail else 'MISSING',
            )
        levels = fcfg['dorsalRamiLevels']
        indiv_r = [lv for lv in levels if f'{lv}_dorsal_ramus' in avail]
        indiv_l = [lv for lv in levels if f'{lv}_dorsal_ramus_l' in avail]
        if len(indiv_r) == len(levels) and len(indiv_l) == len(levels):
            self.add('presence.thorax_abd.t1_t12_dorsal_rami', 'presence', 'thorax_abd', 'thorax_abd T1-T12 dorsal rami (R+L)', True, '24 bilateral individual', f'{len(indiv_r)}R+{len(indiv_l)}L individual')
        elif len(indiv_r) == len(levels):
            self.add('presence.thorax_abd.t1_t12_dorsal_rami', 'presence', 'thorax_abd', 'thorax_abd T1-T12 dorsal rami (R+L)', False, '24 bilateral individual', f'{len(indiv_r)}R+{len(indiv_l)}L individual')
        else:
            gid = fcfg['dorsalRamiGroupedId']
            if gid in meshes:
                ncc = connected_components_count(meshes[gid])
                span_mm = float(meshes[gid].extents[1]) * 1000.0
                ok = ncc >= int(fcfg['dorsalRamiMinComponents']) and span_mm >= 180.0
                self.add(
                    'presence.thorax_abd.t1_t12_dorsal_rami',
                    'presence',
                    'thorax_abd',
                    'thorax_abd T1-T12 dorsal rami completeness',
                    ok,
                    f'12 individual OR >=12 comps & span>=180mm',
                    f'indiv={len(indiv_r)}R+{len(indiv_l)}L, {gid}: comps={ncc}, span_y={span_mm:.1f}mm',
                )
            else:
                self.add('presence.thorax_abd.t1_t12_dorsal_rami', 'presence', 'thorax_abd', 'thorax_abd T1-T12 dorsal rami', False, '24 bilateral individual', 'MISSING')

    def _check_spine_and_cervical_mbb(self, meshes_by_pod: dict, cats_by_pod: dict, inv: dict) -> None:
        scfg = inv['spine_pain_mbb_sij']
        all_avail = set()
        for pod in ('neck_bp', 'spine_pain'):
            if pod in cats_by_pod:
                all_avail.update(cats_by_pod[pod].keys())
        if 'neck_bp' in cats_by_pod or 'spine_pain' in cats_by_pod:
            miss_c = [m for m in scfg['cervicalMbbs'] if m not in all_avail]
            self.add(
                'presence.spine_neck.c3_c7_mbbs',
                'presence',
                'spine_pain',
                'C3-C7 individual MBBs (neck_bp/spine_pain)',
                not miss_c,
                'all 5 present',
                f'missed={miss_c}' if miss_c else '5/5 present',
            )
        if 'spine_pain' in cats_by_pod:
            sp_avail = set(cats_by_pod['spine_pain'].keys())
            miss_l = ['|'.join(g) for g in scfg['lumbarMbbGroups'] if not any(x in sp_avail for x in g)]
            self.add(
                'presence.spine_pain.l1_l5_mbbs',
                'presence',
                'spine_pain',
                'spine_pain L1-L5 individual MBBs',
                not miss_l,
                'all 5 present',
                f'missed={miss_l}' if miss_l else '5/5 present',
            )
            miss_s = [s for s in scfg['sacralLateralBranches'] if s not in sp_avail]
            self.add(
                'presence.spine_pain.s1_s3_lat_branches',
                'presence',
                'spine_pain',
                'spine_pain S1-S3 individual lateral branches',
                not miss_s,
                's1, s2, s3 individual',
                f'missed={miss_s}' if miss_s else '3/3 present',
            )
            present_grp = [g for g in scfg['absentGroupedIds'] if g in sp_avail]
            self.add(
                'absence.spine_pain.s1_s3_grouped',
                'absence',
                'spine_pain',
                'spine_pain grouped s1_s3_lat_branches removed',
                not present_grp,
                'removed',
                f'PRESENT={present_grp}' if present_grp else 'removed',
            )

    def _check_upper_limb(self, meshes: dict, cats: dict, preset_hits: dict, inv: dict) -> None:
        avail = set(cats.keys())
        ucfg = inv['upper_limb_branches_and_carpal']
        miss = ['|'.join(g) for g in ucfg['requiredAnyInPod'] if not any(x in avail for x in g)]
        self.add(
            'presence.upper_limb.named_branches',
            'presence',
            'upper_limb',
            'upper_limb named elbow/forearm/hand branches',
            not miss,
            'all 5 present',
            f'missed={miss}' if miss else '5/5 present',
        )
        bad_grp = [s for s in avail if any(p in s for p in ucfg['forbiddenCatchAllPatterns'])]
        self.add(
            'absence.upper_limb.catch_all',
            'absence',
            'upper_limb',
            'upper_limb no elbow/forearm catch-all nerves',
            not bad_grp,
            'none',
            f'PRESENT={bad_grp}' if bad_grp else 'clean',
        )
        for side in ('right', 'left'):
            hits = preset_hits.get((ucfg['wristCarpalPreset'], side), {})
            mn_id = resolve_side_id('median_n', side, avail)
            if mn_id in hits:
                maj, mn = pca_extents_mm(hits[mn_id]['ptsMm'])
                ar = (maj / mn) if mn > 1e-6 else 0.0
                ok = (
                    float(ucfg['medianCarpalMinWidthMm']) <= maj <= float(ucfg['medianCarpalMaxWidthMm'])
                    and float(ucfg['medianCarpalMinThicknessMm']) <= mn <= float(ucfg['medianCarpalMaxThicknessMm'])
                    and ar >= float(ucfg['medianCarpalMinAspectRatio'])
                )
                self.add(
                    f'calibre.upper_limb.wrist_carpal.{side}.median_n',
                    'calibre',
                    'upper_limb',
                    f'upper_limb:wrist_carpal ({side}) flattened median_n',
                    ok,
                    f'{ucfg["medianCarpalMinWidthMm"]}-{ucfg["medianCarpalMaxWidthMm"]} x {ucfg["medianCarpalMinThicknessMm"]}-{ucfg["medianCarpalMaxThicknessMm"]}mm, ar>={ucfg["medianCarpalMinAspectRatio"]}',
                    f'{maj:.2f}x{mn:.2f}mm, ar={ar:.2f}',
                )

    def _check_head_face(self, meshes: dict, cats: dict, inv: dict) -> None:
        avail = set(cats.keys())
        hcfg = inv['head_face_cranial_and_curves']
        for absent in hcfg['absentFromPod']:
            self.add(
                f'absence.head_face.{absent}',
                'absence',
                'head_face',
                f'head_face legacy {absent} ungrouped',
                absent not in avail and absent not in meshes,
                'absent',
                'PRESENT' if (absent in avail or absent in meshes) else 'absent',
            )
        miss_art = [a for a in hcfg['requiredCerebralArteries'] if a not in avail]
        self.add(
            'presence.head_face.cerebral_arteries',
            'presence',
            'head_face',
            'head_face named cerebral arteries',
            not miss_art,
            f'all {len(hcfg["requiredCerebralArteries"])} present',
            f'missed={miss_art}' if miss_art else 'all present',
        )
        # Curves in neurovascular_curves_v5.json
        curves_doc = json.loads(NEUROVASCULAR_CURVES_PATH.read_text())
        hf_curves = curves_doc.get('pods', {}).get('head_face', {}).get('structures', {})
        ckeys = set(hf_curves.keys()) if isinstance(hf_curves, dict) else {x.get('id') for x in hf_curves}
        miss_c = [c for c in hcfg['requiredCurvesInHeadFace'] if c not in ckeys]
        self.add(
            'curves.head_face.required',
            'curves',
            'head_face',
            'neurovascular_curves_v5.json head_face curves',
            not miss_c,
            f'all {len(hcfg["requiredCurvesInHeadFace"])} present',
            f'missed={miss_c}' if miss_c else 'all present',
        )
        min_st = int(hcfg['sternothyroidMinTris'])
        for sid in ('sternothyroid', 'sternothyroid_l'):
            nt = len(meshes[sid].faces) if sid in meshes else 0
            self.add(
                f'mesh_tris.head_face.{sid}',
                'mesh_tris',
                'head_face',
                f'head_face {sid} tris',
                nt >= min_st,
                f'>= {min_st} tris',
                f'{nt} tris',
            )

    def _check_v6_completeness(
        self,
        meta_by_pod: dict[str, dict[str, dict[str, Any]]],
        cats_by_pod: dict[str, dict[str, str]],
        cfg: dict[str, Any],
    ) -> None:
        # 1. Required IDs per pod
        for pod, req_ids in (cfg.get('requiredByPod') or {}).items():
            if pod not in meta_by_pod:
                continue
            avail = set(meta_by_pod[pod].keys())
            miss = [rid for rid in req_ids if rid not in avail]
            self.add(
                f'v6.complete.{pod}',
                'v6',
                pod,
                f'{pod} v6.0.0 required structures',
                not miss,
                f'all {len(req_ids)} present',
                f'missed={miss[:10]}' if miss else f'{len(req_ids)}/{len(req_ids)} present',
            )

        # 2. Retired duplicate IDs absent
        for pod, abs_ids in (cfg.get('absentByPod') or {}).items():
            if pod not in meta_by_pod:
                continue
            avail = set(meta_by_pod[pod].keys())
            found = [aid for aid in abs_ids if aid in avail]
            self.add(
                f'v6.absent.{pod}',
                'v6',
                pod,
                f'{pod} retired duplicate IDs absent',
                not found,
                '0 present',
                f'found={found}' if found else '0 present',
            )

        # 3. bp_c5 1-based manifest index >= 170
        if 'neck_bp' in meta_by_pod:
            nb_man = json.loads(pod_manifest_path('neck_bp').read_text())['structures']
            idxs = [i + 1 for i, s in enumerate(nb_man) if s['id'] == 'bp_c5']
            idx = idxs[0] if idxs else -1
            min_idx = int(cfg.get('bpC5MinIndex1Based', 170))
            self.add(
                'v6.neck_bp.bp_c5_index',
                'v6',
                'neck_bp',
                f'bp_c5 1-based manifest index >= {min_idx}',
                idx >= min_idx,
                f'>= {min_idx}',
                str(idx),
            )

        # 4. Reclassified categories
        for pod, cmap in (cfg.get('expectedCategories') or {}).items():
            if pod not in cats_by_pod:
                continue
            bad = [f'{sid}:{cats_by_pod[pod].get(sid)}!={exp}' for sid, exp in cmap.items() if cats_by_pod[pod].get(sid) != exp]
            self.add(
                f'v6.categories.{pod}',
                'v6',
                pod,
                f'{pod} v6.0.0 category reclassifications',
                not bad,
                'all match',
                f'bad={bad}' if bad else f'{len(cmap)}/{len(cmap)} match',
            )

        # 5. parentOrganId links (e.g., 8 Couinaud liver segments -> liver)
        for pod, pmap in (cfg.get('expectedParentOrgan') or {}).items():
            if pod not in meta_by_pod:
                continue
            bad = [
                f'{sid}:{meta_by_pod[pod].get(sid, {}).get("parentOrganId")}!={exp}'
                for sid, exp in pmap.items()
                if meta_by_pod[pod].get(sid, {}).get('parentOrganId') != exp
            ]
            self.add(
                f'v6.parent_organ.{pod}',
                'v6',
                pod,
                f'{pod} parentOrganId subdivisions',
                not bad,
                f'all {len(pmap)} linked',
                f'bad={bad}' if bad else f'{len(pmap)}/{len(pmap)} linked',
            )

        # 6. Adult male baseline: zero female reproductive organ IDs
        fem_re = re.compile(cfg.get('femaleOrganExcludeRegex', r'(?:^|_)(?:uterus|ovary|vagina|fallopian)(?:_|$)'), re.I)
        fem_hits = [f'{pod}:{sid}' for pod, smap in meta_by_pod.items() for sid in smap if fem_re.search(sid)]
        self.add(
            'v6.male_baseline.no_female_organs',
            'v6',
            'all',
            'Adult male baseline excludes female reproductive organs',
            not fem_hits,
            '0 hits',
            f'hits={fem_hits[:8]}' if fem_hits else '0 hits',
        )

        # 7. body_shell_manifest.json (12 meshes incl. clean-room shell_kidneys)
        bs_path = ROOT / 'public' / 'models' / 'body_shell_manifest.json'
        if bs_path.exists():
            bs_structs = json.loads(bs_path.read_text()).get('structures', [])
            bs_ids = {s['id'] for s in bs_structs}
            exp_cnt = int(cfg.get('bodyShellCount', 12))
            req_bs = list(cfg.get('bodyShellRequired') or [])
            miss_bs = [x for x in req_bs if x not in bs_ids]
            self.add(
                'v6.body_shell.completeness',
                'v6',
                'body_shell',
                f'body_shell {exp_cnt} meshes incl. {req_bs}',
                len(bs_structs) == exp_cnt and not miss_bs,
                f'{exp_cnt} meshes, 0 missed',
                f'{len(bs_structs)} meshes, missed={miss_bs}',
            )
        else:
            self.add('v6.body_shell.completeness', 'v6', 'body_shell', 'body_shell_manifest.json exists', False, 'present', 'MISSING')

        # 8. TA2 provenance coverage >= minTa2CoveragePct
        prov = json.loads(PROVENANCE_PATH.read_text())
        pstructs = prov.get('structures', [])
        ta2_n = sum(1 for s in pstructs if s.get('ta2Id'))
        pct = 100.0 * ta2_n / max(len(pstructs), 1)
        min_pct = float(cfg.get('minTa2CoveragePct', 85.0))
        self.add(
            'v6.provenance.ta2_coverage',
            'v6',
            'all',
            f'provenance.json ta2Id coverage >= {min_pct:.1f}%',
            pct >= min_pct,
            f'>= {min_pct:.1f}%',
            f'{ta2_n}/{len(pstructs)} ({pct:.1f}%)',
        )

    def _check_mesh_quality(
        self,
        meshes_by_pod: dict[str, dict[str, trimesh.Trimesh]],
        meta_by_pod: dict[str, dict[str, dict[str, Any]]],
        cats_by_pod: dict[str, dict[str, str]],
        roi_boxes_by_pod: dict[str, list[dict[str, Any]]],
    ) -> None:
        mq = self.reg['meshQuality']
        hard_floor = int(mq['hardFloorTris'])
        fine_target = int(mq['fineTargetTris'])
        muscle_target = int(mq['muscleTargetTris'])
        fine_cats = set(mq['fineCategories'])
        muscle_cats = set(mq['muscleCategories'])
        art_re = re.compile(mq['articularNervePattern'], re.I)
        margin_m = float(mq['roiMarginMm']) * 0.001
        global_bone_cap = float(mq.get('globalBoneEdgeP95Mm', 0.0))
        global_sheet_cap = float(mq.get('globalAcousticSheetEdgeP95Mm', 0.0))

        for pod, meshes in meshes_by_pod.items():
            cats = cats_by_pod[pod]
            metas = meta_by_pod[pod]
            below_300: list[str] = []
            below_600_fine: list[str] = []
            below_1200_muscle: list[str] = []
            bone_vert_over: list[str] = []
            roi_bone_p95_fail: list[str] = []
            roi_bone_max_fail: list[str] = []
            roi_sheet_fail: list[str] = []
            roi_pl_fail: list[str] = []
            roi_mus_fail: list[str] = []
            glob_bone_fail: list[str] = []
            glob_sheet_fail: list[str] = []

            boxes = roi_boxes_by_pod.get(pod, [])
            for sid, m in meshes.items():
                cat = cats.get(sid, '')
                if sid == 'skin' or cat == 'skin':
                    continue
                meta = metas.get(sid, {})
                prim = meta.get('primitiveType', 'volumetric_solid')
                nt = len(m.faces)
                is_art = bool(art_re.search(sid))
                is_fine = (cat in fine_cats) or is_art
                is_muscle = cat in muscle_cats

                if (is_fine or is_muscle) and nt < hard_floor:
                    below_300.append(f'{sid}({cat}:{nt})')
                if is_fine and nt < fine_target:
                    below_600_fine.append(f'{sid}({nt})')
                if is_muscle and nt < muscle_target:
                    below_1200_muscle.append(f'{sid}({nt})')

                if cat == 'bone' and len(m.vertices) >= int(mq['maxBoneVerts']):
                    bone_vert_over.append(f'{sid}({len(m.vertices)})')

                # Global off-ROI p95 caps on all bones & acoustic sheets
                if (global_bone_cap > 0 and cat == 'bone') or (global_sheet_cap > 0 and prim == 'acoustic_sheet'):
                    if len(m.edges_unique) > 0:
                        V = np.asarray(m.vertices, dtype=np.float64)
                        eu = np.asarray(m.edges_unique, dtype=np.int64)
                        gp95 = float(np.percentile(np.linalg.norm(V[eu[:, 1]] - V[eu[:, 0]], axis=1) * 1000.0, 95))
                        if global_bone_cap > 0 and cat == 'bone' and gp95 > global_bone_cap:
                            glob_bone_fail.append(f'{sid}({gp95:.2f}mm)')
                        if global_sheet_cap > 0 and prim == 'acoustic_sheet' and gp95 > global_sheet_cap:
                            glob_sheet_fail.append(f'{sid}({gp95:.2f}mm)')

                if not boxes:
                    continue
                is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'
                if cat == 'bone' or prim == 'acoustic_sheet' or is_pl or is_muscle:
                    p95, emax, ecnt = check_mesh_edge_lengths_in_rois(m, boxes, margin_m)
                    if ecnt == 0:
                        continue
                    if cat == 'bone':
                        if p95 > float(mq['roiBoneEdgeP95Mm']):
                            roi_bone_p95_fail.append(f'{sid}({p95:.2f}mm)')
                        if emax > float(mq['roiBoneEdgeMaxMm']):
                            roi_bone_max_fail.append(f'{sid}({emax:.2f}mm)')
                    if prim == 'acoustic_sheet' and p95 > float(mq['roiAcousticSheetEdgeP95Mm']):
                        roi_sheet_fail.append(f'{sid}({p95:.2f}mm)')
                    if is_pl and p95 > float(mq['roiPleuraLungEdgeP95Mm']):
                        roi_pl_fail.append(f'{sid}({p95:.2f}mm)')
                    if is_muscle and p95 > float(mq['roiMuscleEdgeP95Mm']):
                        roi_mus_fail.append(f'{sid}({p95:.2f}mm)')

            self.add(
                f'mesh_tris.{pod}.floor_300', 'mesh_tris', pod, f'{pod} <{hard_floor} tris (fine/muscle/art)',
                not below_300, '0 structures', f'{len(below_300)}: {below_300[:8]}' if below_300 else '0',
            )
            self.add(
                f'mesh_tris.{pod}.fine_600', 'mesh_tris', pod, f'{pod} fine <{fine_target} tris',
                not below_600_fine, '0 structures', f'{len(below_600_fine)}: {below_600_fine[:8]}' if below_600_fine else '0',
            )
            self.add(
                f'mesh_tris.{pod}.muscle_1200', 'mesh_tris', pod, f'{pod} muscle <{muscle_target} tris',
                not below_1200_muscle, '0 structures', f'{len(below_1200_muscle)}: {below_1200_muscle[:8]}' if below_1200_muscle else '0',
            )
            self.add(
                f'mesh_roi.{pod}.bone_verts', 'mesh_roi', pod, f'{pod} bone verts < {mq["maxBoneVerts"]}',
                not bone_vert_over, '0 over limit', f'{len(bone_vert_over)}: {bone_vert_over[:8]}' if bone_vert_over else '0',
            )
            self.add(
                f'mesh_roi.{pod}.bone_p95', 'mesh_roi', pod, f'{pod} ROI bone edge p95 <= {mq["roiBoneEdgeP95Mm"]}mm',
                not roi_bone_p95_fail, '0 failing', f'{len(roi_bone_p95_fail)}: {roi_bone_p95_fail[:8]}' if roi_bone_p95_fail else '0',
            )
            self.add(
                f'mesh_roi.{pod}.bone_max', 'mesh_roi', pod, f'{pod} ROI bone edge max <= {mq["roiBoneEdgeMaxMm"]}mm',
                not roi_bone_max_fail, '0 failing', f'{len(roi_bone_max_fail)}: {roi_bone_max_fail[:8]}' if roi_bone_max_fail else '0',
            )
            self.add(
                f'mesh_roi.{pod}.sheet_p95', 'mesh_roi', pod, f'{pod} ROI acoustic_sheet p95 <= {mq["roiAcousticSheetEdgeP95Mm"]}mm',
                not roi_sheet_fail, '0 failing', f'{len(roi_sheet_fail)}: {roi_sheet_fail[:8]}' if roi_sheet_fail else '0',
            )
            self.add(
                f'mesh_roi.{pod}.pleura_lung_p95', 'mesh_roi', pod, f'{pod} ROI pleura/lung p95 <= {mq["roiPleuraLungEdgeP95Mm"]}mm',
                not roi_pl_fail, '0 failing', f'{len(roi_pl_fail)}: {roi_pl_fail[:8]}' if roi_pl_fail else '0',
            )
            self.add(
                f'mesh_roi.{pod}.muscle_p95', 'mesh_roi', pod, f'{pod} ROI muscle p95 <= {mq["roiMuscleEdgeP95Mm"]}mm',
                not roi_mus_fail, '0 failing', f'{len(roi_mus_fail)}: {roi_mus_fail[:8]}' if roi_mus_fail else '0',
            )
            if global_bone_cap > 0:
                self.add(
                    f'mesh_global.{pod}.bone_p95', 'mesh_roi', pod, f'{pod} global bone edge p95 <= {global_bone_cap}mm',
                    not glob_bone_fail, '0 failing', f'{len(glob_bone_fail)}: {glob_bone_fail[:8]}' if glob_bone_fail else '0',
                )
            if global_sheet_cap > 0:
                self.add(
                    f'mesh_global.{pod}.sheet_p95', 'mesh_roi', pod, f'{pod} global acoustic_sheet p95 <= {global_sheet_cap}mm',
                    not glob_sheet_fail, '0 failing', f'{len(glob_sheet_fail)}: {glob_sheet_fail[:8]}' if glob_sheet_fail else '0',
                )

    def _check_licensing(self) -> None:
        prov = json.loads(PROVENANCE_PATH.read_text())
        leaks: list[str] = []
        for s in prov.get('structures', []):
            lic = str(s.get('license', ''))
            pcls = str(s.get('provenanceClass', ''))
            zobj = str(s.get('zAnatomyObject') or '')
            srcs = [str(x) for x in (s.get('srcObjects') or [])]
            if UNEXPECTED_LIC_RE.search(lic):
                leaks.append(f'{s.get("region")}:{s.get("id")}(lic={lic})')
                continue
            if zobj and NC_BLOCKED_RE.search(zobj):
                leaks.append(f'{s.get("region")}:{s.get("id")}(zObj={zobj})')
                continue
            if pcls.startswith('z_anatomy') and any(NC_BLOCKED_RE.search(x) for x in srcs):
                leaks.append(f'{s.get("region")}:{s.get("id")}(src={srcs})')
        self.add(
            'license.zero_cc_by_nc',
            'license',
            'all',
            'pipeline/provenance.json CC-BY-NC guard',
            not leaks,
            '0 leaks',
            f'{len(leaks)}: {leaks[:8]}' if leaks else '0 leaks',
        )

    def _check_bundle_budget(self) -> None:
        mq = self.reg['meshQuality']
        total_raw = 0
        total_gz = 0
        missing = []
        for pod in self.reg['pods']:
            p = pod_packed_glb_path(pod)
            if not p.exists():
                missing.append(pod)
                continue
            data = p.read_bytes()
            total_raw += len(data)
            total_gz += len(gzip.compress(data, compresslevel=6))
        raw_mb = total_raw / (1024.0 * 1024.0)
        gz_mb = total_gz / (1024.0 * 1024.0)
        ok = (
            not missing
            and raw_mb < float(mq['maxPackedTotalRawMb'])
            and gz_mb < float(mq['maxPackedTotalGzMb'])
        )
        self.add(
            'bundle.packed_glb_budget',
            'bundle',
            'all',
            '7 shipped Meshopt GLBs raw & gz budget',
            ok,
            f'<{mq["maxPackedTotalRawMb"]}MB raw / <{mq["maxPackedTotalGzMb"]}MB gz',
            f'{raw_mb:.2f}MB raw / {gz_mb:.2f}MB gz' + (f' missing={missing}' if missing else ''),
        )


def main() -> None:
    ap = argparse.ArgumentParser(description='Verify SonoBody anatomical precision invariants.')
    ap.add_argument('--registry', type=Path, default=DEFAULT_REGISTRY)
    ap.add_argument('--pods', type=str, default='', help='Comma-separated pod filter')
    ap.add_argument('--json-out', type=Path, default=None)
    args = ap.parse_args()

    registry = json.loads(args.registry.read_text())
    all_pods = list(registry['pods'])
    pods = [p.strip() for p in args.pods.split(',') if p.strip()] if args.pods else all_pods
    bad = [p for p in pods if p not in all_pods]
    if bad:
        ap.error(f'Unknown pods: {bad}')

    ver = Verifier(registry, pods)
    rc = ver.run()

    passed = [c for c in ver.checks if c['passed']]
    failed = [c for c in ver.checks if not c['passed']]
    report = {
        'schemaVersion': registry['schemaVersion'],
        'podsChecked': pods,
        'summary': {
            'total': len(ver.checks),
            'passed': len(passed),
            'failed': len(failed),
            'warnings': len(ver.warnings),
        },
        'warnings': ver.warnings,
        'failures': failed,
        'checks': ver.checks,
    }
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + '\n')

    for w in ver.warnings:
        print(f'[WARN] {w}')
    print(f'[verify_anatomical_precision] {len(passed)}/{len(ver.checks)} PASSED, {len(failed)} FAILED (pods={",".join(pods)})')
    if failed:
        print('FAILURES:')
        for f in failed:
            print(f'  [{f["category"]:9s}] {f["id"]:46s} | {f["actual"]} (expected: {f["expected"]})')
    sys.exit(rc)


if __name__ == '__main__':
    main()
