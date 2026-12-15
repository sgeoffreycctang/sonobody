"""Variable-calibre Bishop parallel-transport swept elliptical tube generator.

Uses smooth PCHIP arc-length interpolation of centerline geometry and
cross-sectional calibre profiles (semiMajorM, semiMinorM, rollRad, areaM2 = pi*a*b),
propagated along minimal-rotation Bishop frames so brachial plexus and peripheral
nerves preserve true physiological calibers without constant-radius or uniform-floor
distortion.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator


@dataclass(frozen=True)
class CalibreProfileSample:
    sM: float
    sNorm: float
    semiMajorM: float
    semiMinorM: float
    rollRad: float
    areaM2: float


@dataclass
class NerveProfile:
    structureId: str
    waypoints: np.ndarray        # (N, 3) float64 in Blender world metres
    semiMajorM: np.ndarray       # (N,) float64
    semiMinorM: np.ndarray       # (N,) float64
    rollRad: np.ndarray          # (N,) float64
    refNormal: tuple[float, float, float] = (0.0, -1.0, 0.0)

    def __post_init__(self) -> None:
        self.waypoints = np.asarray(self.waypoints, dtype=np.float64)
        self.semiMajorM = np.asarray(self.semiMajorM, dtype=np.float64)
        self.semiMinorM = np.asarray(self.semiMinorM, dtype=np.float64)
        self.rollRad = np.asarray(self.rollRad, dtype=np.float64)
        n = len(self.waypoints)
        if n < 2:
            raise ValueError(f'{self.structureId}: need >= 2 waypoints, got {n}')
        if not (len(self.semiMajorM) == len(self.semiMinorM) == len(self.rollRad) == n):
            raise ValueError(f'{self.structureId}: profile lengths must match waypoints ({n})')
        if np.any(self.semiMajorM <= 0) or np.any(self.semiMinorM <= 0):
            raise ValueError(f'{self.structureId}: semi-axes must be strictly positive')

    def arc_lengths(self) -> np.ndarray:
        diffs = np.linalg.norm(np.diff(self.waypoints, axis=0), axis=1)
        diffs = np.maximum(diffs, 1e-7)
        s = np.concatenate([[0.0], np.cumsum(diffs)])
        return s

    def evaluate(self, ds: float = 0.00075, min_samples: int = 14) -> tuple[np.ndarray, np.ndarray, list[CalibreProfileSample]]:
        """Resample centerline & PCHIP calibre profiles at uniform arc-length steps."""
        s = self.arc_lengths()
        total_len = float(s[-1])
        n_steps = max(min_samples, int(np.ceil(total_len / max(ds, 1e-4))) + 1)
        s_eval = np.linspace(0.0, total_len, n_steps)

        if len(s) >= 2:
            px = PchipInterpolator(s, self.waypoints[:, 0])
            py = PchipInterpolator(s, self.waypoints[:, 1])
            pz = PchipInterpolator(s, self.waypoints[:, 2])
            pa = PchipInterpolator(s, self.semiMajorM)
            pb = PchipInterpolator(s, self.semiMinorM)
            pr = PchipInterpolator(s, self.rollRad)

            C = np.column_stack([px(s_eval), py(s_eval), pz(s_eval)])
            T = np.column_stack([px(s_eval, 1), py(s_eval, 1), pz(s_eval, 1)])
            a_eval = np.maximum(pa(s_eval), 1e-5)
            b_eval = np.maximum(pb(s_eval), 1e-5)
            roll_eval = pr(s_eval)
        else:
            C = self.waypoints.copy()
            T = np.gradient(C, axis=0)
            a_eval = self.semiMajorM.copy()
            b_eval = self.semiMinorM.copy()
            roll_eval = self.rollRad.copy()

        tnorm = np.linalg.norm(T, axis=1, keepdims=True)
        bad_t = tnorm[:, 0] < 1e-9
        if np.any(bad_t):
            T_fb = np.gradient(C, axis=0)
            T[bad_t] = T_fb[bad_t]
            tnorm = np.linalg.norm(T, axis=1, keepdims=True)
        T = T / np.maximum(tnorm, 1e-12)

        samples = [
            CalibreProfileSample(
                sM=float(s_eval[i]),
                sNorm=float(s_eval[i] / max(total_len, 1e-9)),
                semiMajorM=float(a_eval[i]),
                semiMinorM=float(b_eval[i]),
                rollRad=float(roll_eval[i]),
                areaM2=float(np.pi * a_eval[i] * b_eval[i]),
            )
            for i in range(len(s_eval))
        ]
        return C, T, samples

    def summary_dict(self) -> dict:
        _, _, samples = self.evaluate()
        areas = [s.areaM2 for s in samples]
        majors = [s.semiMajorM for s in samples]
        minors = [s.semiMinorM for s in samples]
        return {
            'structureId': self.structureId,
            'lengthM': round(float(samples[-1].sM), 6),
            'proximalSemiMajorM': round(float(samples[0].semiMajorM), 6),
            'proximalSemiMinorM': round(float(samples[0].semiMinorM), 6),
            'proximalAreaM2': float(f'{samples[0].areaM2:.6e}'),
            'distalSemiMajorM': round(float(samples[-1].semiMajorM), 6),
            'distalSemiMinorM': round(float(samples[-1].semiMinorM), 6),
            'distalAreaM2': float(f'{samples[-1].areaM2:.6e}'),
            'minAreaM2': float(f'{min(areas):.6e}'),
            'maxAreaM2': float(f'{max(areas):.6e}'),
            'meanSemiMajorMm': round(float(np.mean(majors) * 1000.0), 3),
            'meanSemiMinorMm': round(float(np.mean(minors) * 1000.0), 3),
            'samples': [
                {
                    'sNorm': round(s.sNorm, 4),
                    'semiMajorM': round(s.semiMajorM, 6),
                    'semiMinorM': round(s.semiMinorM, 6),
                    'rollRad': round(s.rollRad, 4),
                    'areaM2': float(f'{s.areaM2:.6e}'),
                }
                for s in (samples[0], samples[len(samples) // 2], samples[-1])
            ],
        }


def bishop_frames(T: np.ndarray, ref_normal: Sequence[float] = (0.0, -1.0, 0.0)) -> tuple[np.ndarray, np.ndarray]:
    """Compute minimal-rotation Bishop parallel-transport orthonormal frames (U, V) along unit tangents T."""
    n = len(T)
    ref = np.asarray(ref_normal, dtype=np.float64)
    if np.linalg.norm(ref) < 1e-8:
        ref = np.array([0.0, -1.0, 0.0])
    ref /= np.linalg.norm(ref)

    u0 = ref - np.dot(ref, T[0]) * T[0]
    if np.linalg.norm(u0) < 1e-4:
        alt = np.array([1.0, 0.0, 0.0]) if abs(T[0, 0]) < 0.85 else np.array([0.0, 0.0, 1.0])
        u0 = alt - np.dot(alt, T[0]) * T[0]
    u0 /= np.linalg.norm(u0)

    U = np.zeros((n, 3), dtype=np.float64)
    V = np.zeros((n, 3), dtype=np.float64)
    U[0] = u0
    V[0] = np.cross(T[0], U[0])
    V[0] /= max(np.linalg.norm(V[0]), 1e-12)

    for i in range(1, n):
        t_prev = T[i - 1]
        t_cur = T[i]
        axis = np.cross(t_prev, t_cur)
        sin_th = float(np.linalg.norm(axis))
        cos_th = float(np.clip(np.dot(t_prev, t_cur), -1.0, 1.0))
        u_rot = U[i - 1].copy()
        if sin_th > 1e-10:
            k = axis / sin_th
            theta = float(np.arctan2(sin_th, cos_th))
            # Rodrigues rotation formula
            u_rot = (
                u_rot * np.cos(theta)
                + np.cross(k, u_rot) * np.sin(theta)
                + k * np.dot(k, u_rot) * (1.0 - np.cos(theta))
            )
        elif cos_th < 0.0:
            # 180-degree reversal fallback
            u_rot = -u_rot
        u_rot = u_rot - np.dot(u_rot, t_cur) * t_cur
        un = float(np.linalg.norm(u_rot))
        if un < 1e-9:
            alt = np.array([1.0, 0.0, 0.0]) if abs(t_cur[0]) < 0.85 else np.array([0.0, 0.0, 1.0])
            u_rot = alt - np.dot(alt, t_cur) * t_cur
            un = float(np.linalg.norm(u_rot))
        U[i] = u_rot / un
        V[i] = np.cross(t_cur, U[i])
        V[i] /= max(np.linalg.norm(V[i]), 1e-12)

    return U, V


def sweep_variable_elliptical_tube(
    profile: NerveProfile,
    ds: float = 0.00075,
    n_seg: int = 20,
    min_samples: int = 16,
    dome_cap: bool = True,
) -> tuple[np.ndarray, np.ndarray, list[CalibreProfileSample]]:
    """Build strictly manifold watertight elliptical tube with PCHIP calibre profile + Bishop frames."""
    C, T, samples = profile.evaluate(ds=ds, min_samples=min_samples)
    U, V = bishop_frames(T, profile.refNormal)

    a = np.array([s.semiMajorM for s in samples], dtype=np.float64)
    b = np.array([s.semiMinorM for s in samples], dtype=np.float64)
    roll = np.array([s.rollRad for s in samples], dtype=np.float64)

    cr = np.cos(roll)[:, None]
    sr = np.sin(roll)[:, None]
    E1 = cr * U + sr * V
    E2 = -sr * U + cr * V

    ang = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    ca = np.cos(ang)[None, :, None]
    sa = np.sin(ang)[None, :, None]

    # Optionally insert bevel/dome rings at both ends for clean rounded watertight termination
    if dome_cap:
        cap0_r = 0.68
        cap0_d = 0.35 * min(a[0], b[0])
        cap0_tip = 0.58 * min(a[0], b[0])
        cap1_r = 0.68
        cap1_d = 0.35 * min(a[-1], b[-1])
        cap1_tip = 0.58 * min(a[-1], b[-1])

        ring_start_bevel = (
            (C[0] - T[0] * cap0_d)[None, :]
            + (a[0] * cap0_r) * ca[0] * E1[0][None, :]
            + (b[0] * cap0_r) * sa[0] * E2[0][None, :]
        )
        ring_end_bevel = (
            (C[-1] + T[-1] * cap1_d)[None, :]
            + (a[-1] * cap1_r) * ca[0] * E1[-1][None, :]
            + (b[-1] * cap1_r) * sa[0] * E2[-1][None, :]
        )
        body_rings = (
            C[:, None, :]
            + a[:, None, None] * ca * E1[:, None, :]
            + b[:, None, None] * sa * E2[:, None, :]
        )
        all_rings = np.vstack([ring_start_bevel[None, :, :], body_rings, ring_end_bevel[None, :, :]])
        tip0 = C[0] - T[0] * cap0_tip
        tip1 = C[-1] + T[-1] * cap1_tip
    else:
        all_rings = (
            C[:, None, :]
            + a[:, None, None] * ca * E1[:, None, :]
            + b[:, None, None] * sa * E2[:, None, :]
        )
        tip0 = C[0]
        tip1 = C[-1]

    n_rings = len(all_rings)
    verts = all_rings.reshape(-1, 3)
    c0_idx = len(verts)
    c1_idx = c0_idx + 1
    verts = np.vstack([verts, tip0[None, :], tip1[None, :]])

    faces = []
    for r in range(n_rings - 1):
        b0 = r * n_seg
        b1 = (r + 1) * n_seg
        for k in range(n_seg):
            k1 = (k + 1) % n_seg
            faces.append([b0 + k, b1 + k, b0 + k1])
            faces.append([b0 + k1, b1 + k, b1 + k1])

    last_ring = (n_rings - 1) * n_seg
    for k in range(n_seg):
        k1 = (k + 1) % n_seg
        faces.append([c0_idx, k1, k])
        faces.append([c1_idx, last_ring + k, last_ring + k1])

    m = trimesh.Trimesh(verts, np.asarray(faces, dtype=np.int64), process=True, validate=False)
    trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices, dtype=np.float64), np.asarray(m.faces, dtype=np.int64), samples


def build_profile_from_endpoints(
    structure_id: str,
    waypoints: Sequence[Sequence[float]],
    a0: float,
    b0: float,
    a1: Optional[float] = None,
    b1: Optional[float] = None,
    roll_start: float = 0.0,
    roll_end: float = 0.0,
    ref_normal: tuple[float, float, float] = (0.0, -1.0, 0.0),
) -> NerveProfile:
    pts = np.asarray(waypoints, dtype=np.float64)
    n = len(pts)
    a1 = a0 if a1 is None else a1
    b1 = b0 if b1 is None else b1
    diffs = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(np.maximum(diffs, 1e-7))])
    u = s / max(float(s[-1]), 1e-9)
    semi_major = a0 + (a1 - a0) * u
    semi_minor = b0 + (b1 - b0) * u
    roll = roll_start + (roll_end - roll_start) * u
    return NerveProfile(
        structureId=structure_id,
        waypoints=pts,
        semiMajorM=semi_major,
        semiMinorM=semi_minor,
        rollRad=roll,
        refNormal=ref_normal,
    )


def build_variable_tube(
    structure_id: str,
    waypoints: Sequence[Sequence[float]],
    semi_major: Sequence[float] | float,
    semi_minor: Sequence[float] | float,
    roll_rad: Sequence[float] | float = 0.0,
    ref_normal: tuple[float, float, float] = (0.0, -1.0, 0.0),
    ds: float = 0.00075,
    n_seg: int = 20,
) -> tuple[np.ndarray, np.ndarray, dict]:
    pts = np.asarray(waypoints, dtype=np.float64)
    n = len(pts)
    a_arr = np.full(n, float(semi_major), dtype=np.float64) if np.ndim(semi_major) == 0 else np.asarray(semi_major, dtype=np.float64)
    b_arr = np.full(n, float(semi_minor), dtype=np.float64) if np.ndim(semi_minor) == 0 else np.asarray(semi_minor, dtype=np.float64)
    r_arr = np.full(n, float(roll_rad), dtype=np.float64) if np.ndim(roll_rad) == 0 else np.asarray(roll_rad, dtype=np.float64)
    prof = NerveProfile(
        structureId=structure_id,
        waypoints=pts,
        semiMajorM=a_arr,
        semiMinorM=b_arr,
        rollRad=r_arr,
        refNormal=ref_normal,
    )
    V, F, _ = sweep_variable_elliptical_tube(prof, ds=ds, n_seg=n_seg)
    return V, F, prof.summary_dict()
