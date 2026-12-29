#!/usr/bin/env python3
"""
Two-Tier Ground-Truth Ultrasound Physics Reference Solvers for SonoBody.

Generates deterministic numerical reference data in `pipeline/physics_solver_oracle.json`
from first-principles acoustic physics:

  - ICRU-61 / Duck (1990) / IT'IS v4.1 reference tissue medium table.
  - Tier A: 3D RF linear-systems / Rayleigh-Sommerfeld pulse-echo solver
    (Field-II / MUST-equivalent frequency-domain multi-element array synthesis,
    dynamic receive focusing, Hanning apodization, element obliquity + sinc
    directivity, 3D elevation lens Fresnel integration, power-law frequency-dependent
    attenuation & analytical Gaussian downshift, cosine RF carrier, and exact
    scipy.signal.hilbert quadrature envelope).
  - Tier B: 2D full-wave staggered-grid lossy linear acoustic FDTD solver
    (coupled first-order Yee equations with 12-cell graded Berenger split-field PML,
    exact exponential damping integrator, CFL <= 0.35, dx <= lambda_min / 8).

Usage:
    /home/antigravity/.venv-sp/bin/python scripts/reference_physics_solvers.py
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.signal import fftconvolve, hilbert

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "pipeline" / "physics_solver_oracle.json"

C_REF = 1540.0  # m/s canonical diagnostic soft-tissue speed
DB_TO_NP = math.log(10.0) / 20.0  # 0.11512925464970229 Np/dB
FWHM_PER_SIGMA = 2.0 * math.sqrt(2.0 * math.log(2.0))  # 2.3548200450309493
THEORETICAL_RAYLEIGH_SNR = math.sqrt(math.pi / (4.0 - math.pi))  # 1.91305838
THEORETICAL_RAYLEIGH_SKEWNESS = (
    2.0 * math.sqrt(math.pi) * (math.pi - 3.0) / ((4.0 - math.pi) ** 1.5)
)  # 0.63111066

# ---------------------------------------------------------------------------
# ICRU-61 / Duck (1990) / IT'IS v4.1 Reference Medium Table
# ---------------------------------------------------------------------------
MEDIUM_TABLE: dict[str, dict[str, Any]] = {
    "water_fluid": {
        "label": "Degassed water / simple cyst fluid (37 C)",
        "density_kg_m3": 993.0,
        "sound_speed_m_s": 1524.0,
        "atten_db_cm_mhz": 0.0022,
        "atten_power_law_b": 2.0,
        "nonlinearity_b_over_a": 5.0,
        "source": "Duck (1990) / ICRU-61 (1998) pure water 37 C",
    },
    "blood": {
        "label": "Whole blood (37 C)",
        "density_kg_m3": 1050.0,
        "sound_speed_m_s": 1575.0,
        "atten_db_cm_mhz": 0.14,
        "atten_power_law_b": 1.2,
        "nonlinearity_b_over_a": 6.0,
        "source": "ICRU-61 (1998) / IT'IS v4.1",
    },
    "fat": {
        "label": "Adipose tissue / subcutaneous fat",
        "density_kg_m3": 950.0,
        "sound_speed_m_s": 1450.0,
        "atten_db_cm_mhz": 0.63,
        "atten_power_law_b": 1.0,
        "nonlinearity_b_over_a": 10.0,
        "source": "ICRU-61 (1998) / Duck (1990) adipose mean",
    },
    "muscle": {
        "label": "Skeletal muscle (transverse to fibres)",
        "density_kg_m3": 1050.0,
        "sound_speed_m_s": 1580.0,
        "atten_db_cm_mhz": 0.76,
        "atten_power_law_b": 1.1,
        "nonlinearity_b_over_a": 7.4,
        "source": "ICRU-61 (1998) / Duck (1990) transverse muscle",
    },
    "fascia_tendon": {
        "label": "Fascia / tendon / dense collagen sheet",
        "density_kg_m3": 1142.0,
        "sound_speed_m_s": 1670.0,
        "atten_db_cm_mhz": 1.50,
        "atten_power_law_b": 1.1,
        "nonlinearity_b_over_a": 8.0,
        "source": "IT'IS v4.1 tendon density / Duck (1990) fascia-aponeurosis",
    },
    "nerve": {
        "label": "Peripheral nerve",
        "density_kg_m3": 1075.0,
        "sound_speed_m_s": 1600.0,
        "atten_db_cm_mhz": 0.85,
        "atten_power_law_b": 1.1,
        "nonlinearity_b_over_a": 7.0,
        "source": "IT'IS v4.1 density / Duck (1990) nerve",
    },
    "liver": {
        "label": "Liver parenchyma",
        "density_kg_m3": 1060.0,
        "sound_speed_m_s": 1570.0,
        "atten_db_cm_mhz": 0.50,
        "atten_power_law_b": 1.1,
        "nonlinearity_b_over_a": 6.7,
        "source": "ICRU-61 (1998) / IT'IS v4.1",
    },
    "kidney": {
        "label": "Kidney parenchyma",
        "density_kg_m3": 1050.0,
        "sound_speed_m_s": 1560.0,
        "atten_db_cm_mhz": 0.70,
        "atten_power_law_b": 1.1,
        "nonlinearity_b_over_a": 7.2,
        "source": "ICRU-61 (1998) / IT'IS v4.1",
    },
    "bone_cortex": {
        "label": "Cortical bone",
        "density_kg_m3": 1908.0,
        "sound_speed_m_s": 3515.0,
        "atten_db_cm_mhz": 20.0,
        "atten_power_law_b": 1.0,
        "nonlinearity_b_over_a": None,
        "source": "IT'IS v4.1 / Duck (1990) cortical bone longitudinal",
    },
    "lung_air": {
        "label": "Air / alveolar gas interface (37 C, 1 atm)",
        "density_kg_m3": 1.2,
        "sound_speed_m_s": 343.0,
        "atten_db_cm_mhz": 1.64,
        "atten_power_law_b": 2.0,
        "nonlinearity_b_over_a": 0.4,
        "source": "ICRU-61 (1998) / CRC dry air acoustic standard",
    },
}

for _k, _m in MEDIUM_TABLE.items():
    _m["impedance_mrayl"] = round(_m["density_kg_m3"] * _m["sound_speed_m_s"] / 1e6, 6)

# Transducer specs matching src/ultrasound/transducers.ts exactly
TRANSDUCERS: dict[str, dict[str, Any]] = {
    "linear": {
        "id": "linear",
        "label": "L12-5 Linear Array (10 MHz)",
        "f0_mhz": 10.0,
        "fractional_bw": 0.66,
        "element_count": 160,
        "pitch_m": 0.00030,
        "aperture_width_m": 0.048,
        "roc_m": 0.0,
        "sector_half_angle_rad": 0.0,
        "tx_focus_m": 0.022,
        "receive_f_number": 3.25,
        "elevation_focus_m": 0.024,
        "elevation_aperture_m": 0.006,
        "pulse_cycles": 2.0,
        "psf_depths_mm": [8.0, 16.0, 22.0, 32.0, 42.0, 55.0],
    },
    "convex": {
        "id": "convex",
        "label": "C5-2 Curvilinear (4 MHz)",
        "f0_mhz": 4.0,
        "fractional_bw": 0.62,
        "element_count": 128,
        "pitch_m": 0.00039,
        "aperture_width_m": 0.050,
        "roc_m": 0.050,
        "sector_half_angle_rad": 0.50,
        "tx_focus_m": 0.042,
        "receive_f_number": 1.95,
        "elevation_focus_m": 0.045,
        "elevation_aperture_m": 0.010,
        "pulse_cycles": 1.8,
        "psf_depths_mm": [20.0, 42.0, 65.0],
    },
    "hockey": {
        "id": "hockey",
        "label": "L15-7 Hockey-Stick (13 MHz)",
        "f0_mhz": 13.0,
        "fractional_bw": 0.70,
        "element_count": 160,
        "pitch_m": 0.00020,
        "aperture_width_m": 0.032,
        "roc_m": 0.0,
        "sector_half_angle_rad": 0.0,
        "tx_focus_m": 0.016,
        "receive_f_number": 2.90,
        "elevation_focus_m": 0.018,
        "elevation_aperture_m": 0.0045,
        "pulse_cycles": 2.0,
        "psf_depths_mm": [8.0, 16.0, 26.0],
    },
}


# ---------------------------------------------------------------------------
# Shared measurement utilities
# ---------------------------------------------------------------------------
def measure_fwhm(coords: np.ndarray, profile: np.ndarray, threshold: float = 0.5) -> float:
    """Measure full width at -6 dB (threshold=0.5 of peak) with linear interpolation."""
    env = np.asarray(profile, dtype=np.float64)
    if env.size < 3:
        return 0.0
    peak_idx = int(np.argmax(env))
    peak_val = float(env[peak_idx])
    if peak_val <= 1e-15:
        return 0.0
    norm = env / peak_val

    # Left crossing
    left_x = float(coords[0])
    for i in range(peak_idx, 0, -1):
        if norm[i - 1] <= threshold <= norm[i]:
            frac = (threshold - norm[i - 1]) / max(norm[i] - norm[i - 1], 1e-12)
            left_x = float(coords[i - 1] + frac * (coords[i] - coords[i - 1]))
            break

    # Right crossing
    right_x = float(coords[-1])
    for i in range(peak_idx, len(norm) - 1):
        if norm[i + 1] <= threshold <= norm[i]:
            frac = (norm[i] - threshold) / max(norm[i] - norm[i + 1], 1e-12)
            right_x = float(coords[i] + frac * (coords[i + 1] - coords[i]))
            break

    return float(max(0.0, right_x - left_x))


def hann_window(u: np.ndarray) -> np.ndarray:
    """Symmetric Hanning apodization for normalized coordinate u in [-0.5, 0.5]."""
    w = 0.5 * (1.0 + np.cos(2.0 * np.pi * np.clip(u, -0.5, 0.5)))
    w[np.abs(u) >= 0.5] = 0.0
    return w


def tukey_window(n: int, alpha: float = 0.35) -> np.ndarray:
    """Symmetric Tukey taper of length n."""
    if n <= 1:
        return np.ones(n, dtype=np.float64)
    x = np.linspace(0.0, 1.0, n)
    w = np.ones(n, dtype=np.float64)
    edge = alpha / 2.0
    left = x < edge
    right = x > 1.0 - edge
    w[left] = 0.5 * (1.0 + np.cos(np.pi * (2.0 * x[left] / alpha - 1.0)))
    w[right] = 0.5 * (1.0 + np.cos(np.pi * (2.0 * (1.0 - x[right]) / alpha - 1.0)))
    return w


def speckle_stats(values: np.ndarray) -> dict[str, float]:
    """Compute envelope mean, std, SNR=mean/std, and skewness."""
    v = np.asarray(values, dtype=np.float64).ravel()
    mean = float(np.mean(v))
    std = float(np.std(v))
    snr = float(mean / max(std, 1e-15))
    skew = float(np.mean(((v - mean) / max(std, 1e-15)) ** 3))
    return {"mean": mean, "std": std, "snr": snr, "skewness": skew}


def speckle_acf_fwhm_mm(
    env: np.ndarray, dx_mm: float, dz_mm: float
) -> tuple[float, float]:
    """Compute 2D normalized envelope autocovariance FWHM (lateral, axial) in mm."""
    nz, nx = env.shape
    x = env - float(np.mean(env))
    # Zero-padded FFT autocorrelation
    fz = 1 << (2 * nz - 1).bit_length()
    fx = 1 << (2 * nx - 1).bit_length()
    spec = np.fft.rfft2(x, s=(fz, fx))
    acf = np.fft.irfft2(spec * np.conj(spec), s=(fz, fx))
    acf0 = float(acf[0, 0])
    if acf0 <= 1e-18:
        return 0.0, 0.0
    # Unbiased normalization counts overlapping pixels
    ones = np.ones_like(x)
    f_ones = np.fft.rfft2(ones, s=(fz, fx))
    cnt = np.fft.irfft2(f_ones * np.conj(f_ones), s=(fz, fx))
    acf_norm = (acf / np.maximum(cnt, 1.0)) / (acf0 / (nx * nz))

    max_lat = min(64, nx // 2)
    max_ax = min(64, nz // 2)
    lat_prof = acf_norm[0, :max_lat]
    ax_prof = acf_norm[:max_ax, 0]

    def half_width_at_half(prof: np.ndarray, step: float) -> float:
        for i in range(1, len(prof)):
            if prof[i] <= 0.5:
                frac = (0.5 - prof[i - 1]) / min(prof[i] - prof[i - 1], -1e-12)
                return float(2.0 * (i - 1 + frac) * step)
        return float(2.0 * (len(prof) - 1) * step)

    return half_width_at_half(lat_prof, dx_mm), half_width_at_half(ax_prof, dz_mm)


# ---------------------------------------------------------------------------
# Tier A: 3D RF Linear-Systems / Rayleigh-Sommerfeld Pulse-Echo Solver
# ---------------------------------------------------------------------------
def element_geometry(probe: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return element positions (x_e, z_e) and unit normals (nx_e, nz_e), plus arc coords s_e."""
    n_el = int(probe["element_count"])
    pitch = float(probe["pitch_m"])
    roc = float(probe["roc_m"])
    s = (np.arange(n_el, dtype=np.float64) - 0.5 * (n_el - 1)) * pitch
    if roc > 0.0:
        theta = s / roc
        xe = roc * np.sin(theta)
        ze = roc * (np.cos(theta) - 1.0)
        nxe = np.sin(theta)
        nze = np.cos(theta)
    else:
        xe = s
        ze = np.zeros_like(s)
        nxe = np.zeros_like(s)
        nze = np.ones_like(s)
    return np.stack([xe, ze], axis=-1), np.stack([nxe, nze], axis=-1), s


def elevation_lens_factor(
    freqs_hz: np.ndarray,
    z_m: float,
    y_m: float,
    elev_aperture_m: float,
    elev_focus_m: float,
    c: float = C_REF,
    n_sub: int = 9,
) -> np.ndarray:
    """Two-way 3D Rayleigh-Sommerfeld elevation lens Fresnel integral (normalized at focus)."""
    ys = np.linspace(-0.5 * elev_aperture_m, 0.5 * elev_aperture_m, n_sub)
    w_el = hann_window(ys / elev_aperture_m)
    w_el /= max(float(np.sum(w_el)), 1e-12)
    r = np.sqrt(z_m * z_m + (y_m - ys) ** 2)
    tau_geom = (r - z_m) / c
    # Focusing cylindrical acoustic lens delay
    tau_lens = -(ys * ys) / (2.0 * c * elev_focus_m)
    tau = tau_geom + tau_lens
    phase = -2.0 * np.pi * freqs_hz[:, None] * tau[None, :]
    one_way = np.sum(w_el[None, :] * np.exp(1j * phase), axis=1)
    # Round-trip elevation sensitivity
    return one_way * one_way


def rayleigh_sommerfeld_pulse_echo_rf(
    probe: dict[str, Any],
    tx_origin: np.ndarray,
    tx_dir: np.ndarray,
    tx_focus_m: float,
    rx_focus_m: float,
    target_xz: np.ndarray,
    target_y: float = 0.0,
    steer_rad: float = 0.0,
    atten_db_cm_mhz: float = 0.0,
    atten_b: float = 1.0,
    fs_hz: float = 80e6,
    n_fft: int = 512,
    t_center_s: float | None = None,
    c: float = C_REF,
    dynamic_rx: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Exact frequency-domain multi-element 3D Rayleigh-Sommerfeld pulse-echo RF synthesis
    for a single point target `target_xz = [x, z]` imaged along beam `(tx_origin, tx_dir)`.

    Returns (t_rel_s, rf_signal, envelope) centered at `t_center_s`.
    """
    pos_e, nrm_e, s_e = element_geometry(probe)
    f0 = float(probe["f0_mhz"]) * 1e6
    bw = float(probe["fractional_bw"])
    pitch = float(probe["pitch_m"])
    kerf_width = 0.85 * pitch
    f_num = float(probe["receive_f_number"])
    roc = float(probe["roc_m"])

    # Beamline lateral coordinate of tx_origin along arc/x
    if roc > 0.0:
        center_theta = math.atan2(tx_origin[0], tx_origin[1] + roc)
        s_center = center_theta * roc
    else:
        s_center = float(tx_origin[0])

    # Transmit sub-aperture centered at tx_origin, fixed focus tx_focus_m
    half_tx = 0.5 * min(float(probe["aperture_width_m"]), max(tx_focus_m / f_num, 4.0 * pitch))
    u_tx = (s_e - s_center) / (2.0 * half_tx)
    w_tx = hann_window(u_tx)
    if np.sum(w_tx) < 1e-9:
        idx = int(np.argmin(np.abs(s_e - s_center)))
        w_tx[idx] = 1.0
    w_tx /= float(np.sum(w_tx))

    # Receive sub-aperture: dynamic focusing at rx_focus_m (or fixed at tx_focus_m)
    rx_ap_depth = rx_focus_m if dynamic_rx else tx_focus_m
    half_rx = 0.5 * min(float(probe["aperture_width_m"]), max(rx_ap_depth / f_num, 4.0 * pitch))
    u_rx = (s_e - s_center) / (2.0 * half_rx)
    w_rx = hann_window(u_rx)
    if np.sum(w_rx) < 1e-9:
        idx = int(np.argmin(np.abs(s_e - s_center)))
        w_rx[idx] = 1.0
    w_rx /= float(np.sum(w_rx))

    # Active element union
    active = (w_tx > 0.0) | (w_rx > 0.0)
    pe = pos_e[active]
    ne = nrm_e[active]
    wt = w_tx[active]
    wr = w_rx[active]

    # Electronic TX/RX focus points along steered beam direction
    beam_dir = np.array([math.sin(steer_rad), math.cos(steer_rad)], dtype=np.float64)
    if roc > 0.0:
        # Rotate steering relative to convex beam normal
        ct, st = math.cos(steer_rad), math.sin(steer_rad)
        beam_dir = np.array(
            [tx_dir[0] * ct + tx_dir[1] * st, -tx_dir[0] * st + tx_dir[1] * ct],
            dtype=np.float64,
        )

    pt_tx_foc = tx_origin + tx_focus_m * beam_dir
    pt_rx_foc = tx_origin + rx_focus_m * beam_dir

    # Distances from active elements to focal points (delay-and-sum focusing delays)
    d_tx_foc = np.linalg.norm(pe - pt_tx_foc[None, :], axis=1)
    d_rx_foc = np.linalg.norm(pe - pt_rx_foc[None, :], axis=1)
    ref_tx_foc = float(np.linalg.norm(tx_origin - pt_tx_foc))
    ref_rx_foc = float(np.linalg.norm(tx_origin - pt_rx_foc))
    tau_tx = (d_tx_foc - ref_tx_foc) / c
    tau_rx = (d_rx_foc - ref_rx_foc) / c

    # Distances and obliquity angles from active elements to target
    vec = target_xz[None, :] - pe  # (M, 2)
    r = np.linalg.norm(vec, axis=1)  # (M,)
    unit_v = vec / np.maximum(r[:, None], 1e-12)
    cos_ang = np.clip(np.sum(unit_v * ne, axis=1), 0.0, 1.0)
    # Cross product gives sin(angle) relative to element normal
    sin_ang = unit_v[:, 0] * ne[:, 1] - unit_v[:, 1] * ne[:, 0]
    r_center = float(np.linalg.norm(target_xz - tx_origin))

    # Frequency grid (positive half for rfft)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs_hz)
    # Gaussian round-trip pulse spectrum matching fractional -6 dB bandwidth
    sigma_f = (bw * f0) / FWHM_PER_SIGMA
    p0 = np.exp(-0.5 * ((freqs - f0) / sigma_f) ** 2)

    # Power-law attenuation exp(-alpha_0 * f_MHz^b * d_cm)
    f_mhz = np.maximum(freqs / 1e6, 0.0)
    f0_mhz = f0 / 1e6
    if atten_db_cm_mhz > 0.0:
        alpha_np_per_cm_at_f0 = atten_db_cm_mhz * f0_mhz * DB_TO_NP
        alpha_f_np_per_m = (alpha_np_per_cm_at_f0 * 100.0) * (f_mhz / f0_mhz) ** atten_b
    else:
        alpha_f_np_per_m = np.zeros_like(freqs)

    # Element directivity: soft-baffle obliquity * sinc(a * sin(theta) / lambda)
    arg_sinc = (kerf_width * sin_ang[None, :] * freqs[:, None]) / c
    directivity = cos_ang[None, :] * np.sinc(arg_sinc)

    # Geometric spreading + attenuation + relative delay (remove common t_center_s)
    if t_center_s is None:
        t_center_s = 2.0 * r_center / c

    geom_tx = (wt[None, :] * directivity) / np.maximum(r[None, :], 1e-6)
    geom_rx = (wr[None, :] * directivity) / np.maximum(r[None, :], 1e-6)

    # Split t_center_s equally between TX and RX legs for clean baseband centering
    t_half = 0.5 * t_center_s
    delay_tx = (r / c) - tau_tx - t_half
    delay_rx = (r / c) - tau_rx - t_half

    atten_mat = np.exp(-alpha_f_np_per_m[:, None] * r[None, :])
    h_tx = np.sum(geom_tx * atten_mat * np.exp(-1j * 2.0 * np.pi * freqs[:, None] * delay_tx[None, :]), axis=1)
    h_rx = np.sum(geom_rx * atten_mat * np.exp(-1j * 2.0 * np.pi * freqs[:, None] * delay_rx[None, :]), axis=1)

    # 3D elevation Fresnel lens sensitivity
    z_eff = max(float(target_xz[1]), 0.002) if roc == 0.0 else max(r_center, 0.002)
    h_elev = elevation_lens_factor(
        freqs,
        z_eff,
        target_y,
        float(probe["elevation_aperture_m"]),
        float(probe["elevation_focus_m"]),
        c=c,
    )

    # Multiply spectra (2x factor for real cosine RF carrier via irfft)
    spec = 2.0 * p0 * h_tx * h_rx * h_elev
    # Zero DC / Nyquist edge artifacts and center time window at t = 0
    spec[0] = 0.0
    rf = np.fft.fftshift(np.fft.irfft(spec, n=n_fft))
    # Multiply by normalizer r_center^2 so amplitude scales cleanly with reflectivity
    rf *= (r_center * r_center)
    t_rel = (np.arange(n_fft, dtype=np.float64) - n_fft // 2) / fs_hz
    env = np.abs(hilbert(rf))
    return t_rel, rf, env


def compute_tier_a_psf_vs_depth() -> dict[str, Any]:
    """Compute exact 3D Rayleigh-Sommerfeld point-target axial & lateral -6 dB FWHM vs depth."""
    results: dict[str, Any] = {}
    for pid, probe in TRANSDUCERS.items():
        f0_mhz = float(probe["f0_mhz"])
        fs_hz = max(80e6, 10.0 * f0_mhz * 1e6)
        n_fft = 512
        roc = float(probe["roc_m"])
        depth_rows: list[dict[str, float]] = []

        for z_mm in probe["psf_depths_mm"]:
            z_m = z_mm * 1e-3
            target_xz = np.array([0.0, z_m], dtype=np.float64)
            t_center = 2.0 * z_m / C_REF

            # Reference axial profile on central beam
            t_rel, _, env_center = rayleigh_sommerfeld_pulse_echo_rf(
                probe,
                tx_origin=np.array([0.0, 0.0]),
                tx_dir=np.array([0.0, 1.0]),
                tx_focus_m=float(probe["tx_focus_m"]),
                rx_focus_m=z_m,
                target_xz=target_xz,
                fs_hz=fs_hz,
                n_fft=n_fft,
                t_center_s=t_center,
            )
            ax_mm_coords = t_rel * C_REF * 0.5 * 1e3
            ax_fwhm_mm = measure_fwhm(ax_mm_coords, env_center, 0.5)

            # Lateral sweep along beamlines centered around target
            lat_half_mm = 4.5 if z_mm > 35 else 3.2
            if pid == "convex":
                lat_half_mm = 6.0 if z_mm >= 55 else 4.5
            n_beams = 65
            lat_coords_mm = np.linspace(-lat_half_mm, lat_half_mm, n_beams)
            lat_peak = np.zeros(n_beams, dtype=np.float64)

            for bi, lx_mm in enumerate(lat_coords_mm):
                if roc > 0.0:
                    # Angular sweep along curved convex array facing center (0, -ROC)
                    r_from_c = roc + z_m
                    theta = (lx_mm * 1e-3) / r_from_c
                    ox = roc * math.sin(theta)
                    oz = roc * (math.cos(theta) - 1.0)
                    tx_orig = np.array([ox, oz], dtype=np.float64)
                    tx_dir = np.array([math.sin(theta), math.cos(theta)], dtype=np.float64)
                else:
                    tx_orig = np.array([lx_mm * 1e-3, 0.0], dtype=np.float64)
                    tx_dir = np.array([0.0, 1.0], dtype=np.float64)

                _, _, env_b = rayleigh_sommerfeld_pulse_echo_rf(
                    probe,
                    tx_origin=tx_orig,
                    tx_dir=tx_dir,
                    tx_focus_m=float(probe["tx_focus_m"]),
                    rx_focus_m=z_m,
                    target_xz=target_xz,
                    fs_hz=fs_hz,
                    n_fft=n_fft,
                    t_center_s=t_center,
                )
                # Peak envelope along the beam at target range t_center
                lat_peak[bi] = float(np.max(env_b))

            lat_fwhm_mm = measure_fwhm(lat_coords_mm, lat_peak, 0.5)
            # Theoretical analytical comparisons (rounded Hann two-way diffraction limit)
            lam_mm = (C_REF / (f0_mhz * 1e6)) * 1e3
            theo_ax_fwhm_mm = (FWHM_PER_SIGMA ** 2 / (4.0 * math.pi)) * (lam_mm / float(probe["fractional_bw"]))
            theo_lat_focus_mm = 1.02 * lam_mm * float(probe["receive_f_number"])

            depth_rows.append(
                {
                    "depth_mm": float(z_mm),
                    "axial_fwhm_mm": round(ax_fwhm_mm, 5),
                    "lateral_fwhm_mm": round(lat_fwhm_mm, 5),
                    "theoretical_axial_fwhm_mm": round(theo_ax_fwhm_mm, 5),
                    "theoretical_focal_lateral_fwhm_mm": round(theo_lat_focus_mm, 5),
                    "peak_env_rel": round(float(np.max(env_center)), 6),
                }
            )
        results[pid] = {
            "label": probe["label"],
            "f0_mhz": f0_mhz,
            "tx_focus_mm": float(probe["tx_focus_m"]) * 1e3,
            "depths": depth_rows,
        }
    return results


def build_2d_rf_psf_kernel(
    probe: dict[str, Any],
    z0_m: float,
    dx_m: float,
    dz_m: float,
    half_x_m: float = 3.0e-3,
    half_z_m: float = 1.0e-3,
    steer_rad: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Build an exact 2D complex RF/analytic PSF kernel from the multi-element
    Rayleigh-Sommerfeld array at depth `z0_m` and steering angle `steer_rad`.

    Returns (rf_kernel, env_kernel) with shape (nz_k, nx_k).
    """
    nx_half = int(round(half_x_m / dx_m))
    nz_half = int(round(half_z_m / dz_m))
    xs = np.arange(-nx_half, nx_half + 1, dtype=np.float64) * dx_m
    zs = z0_m + np.arange(-nz_half, nz_half + 1, dtype=np.float64) * dz_m

    # Evaluate along the steered central beam for accurate phase + envelope
    fs_hz = C_REF / (2.0 * dz_m)
    n_fft = 256
    t_center = 2.0 * z0_m / C_REF
    # Center axial axis on zs using exact time vector
    f0 = float(probe["f0_mhz"]) * 1e6
    bw = float(probe["fractional_bw"])
    pitch = float(probe["pitch_m"])
    kerf_width = 0.85 * pitch
    f_num = float(probe["receive_f_number"])

    pos_e, nrm_e, s_e = element_geometry(probe)
    half_ap = 0.5 * min(float(probe["aperture_width_m"]), max(z0_m / f_num, 4.0 * pitch))
    w_el = hann_window(s_e / (2.0 * half_ap))
    w_el /= max(float(np.sum(w_el)), 1e-12)
    active = w_el > 0.0
    pe = pos_e[active]
    ne = nrm_e[active]
    w = w_el[active]

    beam_dir = np.array([math.sin(steer_rad), math.cos(steer_rad)], dtype=np.float64)
    # Focus placed at range z0_m along the steered ray passing through (0, z0_m)
    tx_origin = np.array([-z0_m * math.tan(steer_rad), 0.0], dtype=np.float64)
    # For realistic steered beam PSF evaluated around (0, z0_m) with array centered at 0:
    pt_foc = np.array([0.0, z0_m], dtype=np.float64)
    d_foc = np.linalg.norm(pe - pt_foc[None, :], axis=1)
    r_foc0 = float(np.linalg.norm(pt_foc))
    # Steer the beam through (0, z0_m) via electronic phase shifts
    tau_foc = (d_foc - r_foc0) / C_REF

    # Offset the beam laterally relative to (0, z0_m) by translating scatterer perpendicular to ray
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs_hz)
    sigma_f = (bw * f0) / FWHM_PER_SIGMA
    p0 = np.exp(-0.5 * ((freqs - f0) / sigma_f) ** 2)
    p0[0] = 0.0

    # Evaluate exact lateral field profile using CW/broadband Rayleigh-Sommerfeld at steered positions
    # Project (xs, z0_m) relative to beam centered at (0, z0_m) tilted by steer_rad
    ct, st = math.cos(steer_rad), math.sin(steer_rad)
    # Steered array origin shifts along x to keep target at (0, z0_m) in the center of the beam
    # Compute 2D RF kernel directly on rotated coordinates (u, v) = (cross-range, range)
    rf_k = np.zeros((2 * nz_half + 1, len(xs)), dtype=np.float64)
    t_rel = (np.arange(n_fft, dtype=np.float64) - n_fft // 2) / fs_hz
    t_min_k = (zs[0] - z0_m) * 2.0 / C_REF
    t_max_k = (zs[-1] - z0_m) * 2.0 / C_REF
    t_grid_k = np.linspace(t_min_k, t_max_k, 2 * nz_half + 1)

    # Active aperture rotates with steering center around origin (0, 0)
    # For each offset x_s on the horizontal line z = z0_m, evaluate beam focused at (0, z0_m)
    # shifted in x by `z0 * tan(steer)` so steering angle matches true electronic steer_rad.
    elem_shift = -z0_m * math.tan(steer_rad)
    pe_s = pe + np.array([elem_shift, 0.0])
    # Shift focus accordingly for realistic tilted propagation axis
    d_foc_s = np.linalg.norm(pe_s - pt_foc[None, :], axis=1)
    r_foc_s = float(np.linalg.norm(np.array([elem_shift, 0.0]) - pt_foc))
    tau_s = (d_foc_s - r_foc_s) / C_REF
    t_half = r_foc_s / C_REF

    for ix, x_val in enumerate(xs):
        tgt = np.array([x_val, z0_m], dtype=np.float64)
        vec = tgt[None, :] - pe_s
        r = np.linalg.norm(vec, axis=1)
        uv = vec / np.maximum(r[:, None], 1e-12)
        cos_a = np.clip(np.sum(uv * ne, axis=1), 0.0, 1.0)
        sin_a = uv[:, 0] * ne[:, 1] - uv[:, 1] * ne[:, 0]
        arg_sinc = (kerf_width * sin_a[None, :] * freqs[:, None]) / C_REF
        direct = cos_a[None, :] * np.sinc(arg_sinc)
        delay = (r / C_REF) - tau_s - t_half
        h_1w = np.sum((w[None, :] * direct / np.maximum(r[None, :], 1e-6)) * np.exp(-1j * 2.0 * np.pi * freqs[:, None] * delay[None, :]), axis=1)
        spec = 2.0 * p0 * h_1w * h_1w
        spec[0] = 0.0
        rf_line = np.fft.fftshift(np.fft.irfft(spec, n=n_fft)) * (r_foc_s * r_foc_s)
        rf_k[:, ix] = np.interp(t_grid_k, t_rel, rf_line, left=0.0, right=0.0)

    # Energy-normalize kernel
    norm = float(np.sqrt(np.sum(rf_k * rf_k)))
    if norm > 1e-15:
        rf_k /= norm
    env_k = np.abs(hilbert(rf_k, axis=0))
    return rf_k, env_k


def compute_tier_a_speckle_and_compounding() -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Compute Rayleigh vs K-distributed sparse speckle statistics (using exact
    multi-element Rayleigh-Sommerfeld PSF) and multi-angle spatial compounding
    (1, 3, 5, 7 steered angles via real electronic beam steering).
    """
    probe = TRANSDUCERS["linear"]
    z0_m = 0.022
    dx_m = 0.045e-3  # 45 um lateral sampling
    dz_m = 0.015e-3  # 15 um axial sampling (~5 samples per half-cycle at 10 MHz)
    rng = np.random.default_rng(20261229)

    # ROI grid (~14.4 mm wide x 9.6 mm deep = ~138 mm^2, >> 1000 resolution cells)
    nx = 320
    nz = 640
    # Build exact 2D RF PSF kernel at 0 deg
    rf_k0, env_k0 = build_2d_rf_psf_kernel(
        probe, z0_m, dx_m, dz_m, half_x_m=2.2e-3, half_z_m=0.45e-3, steer_rad=0.0
    )
    # Pad canvas to avoid wrap/edge artifacts
    pad_x = rf_k0.shape[1] // 2 + 8
    pad_z = rf_k0.shape[0] // 2 + 8
    gnx = nx + 2 * pad_x
    gnz = nz + 2 * pad_z
    area_mm2 = (gnx * dx_m * 1e3) * (gnz * dz_m * 1e3)

    # Estimate resolution cell area from the actual Rayleigh-Sommerfeld PSF FWHM
    kx_mm = (np.arange(rf_k0.shape[1]) - rf_k0.shape[1] // 2) * dx_m * 1e3
    kz_mm = (np.arange(rf_k0.shape[0]) - rf_k0.shape[0] // 2) * dz_m * 1e3
    k_peak_z, k_peak_x = np.unravel_index(int(np.argmax(env_k0)), env_k0.shape)
    psf_lat_fwhm_mm = measure_fwhm(kx_mm, env_k0[k_peak_z, :], 0.5)
    psf_ax_fwhm_mm = measure_fwhm(kz_mm, env_k0[:, k_peak_x], 0.5)
    cell_area_mm2 = max(psf_lat_fwhm_mm * psf_ax_fwhm_mm, 0.01)

    def simulate_scatterer_cloud(n_eff_per_cell: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
        r_local = np.random.default_rng(seed)
        n_scat = int(round(n_eff_per_cell * area_mm2 / cell_area_mm2))
        scat_map = np.zeros((gnz, gnx), dtype=np.float64)
        iy = r_local.integers(0, gnz, size=n_scat)
        ix = r_local.integers(0, gnx, size=n_scat)
        amps = r_local.standard_normal(n_scat)
        np.add.at(scat_map, (iy, ix), amps)
        rf_full = fftconvolve(scat_map, rf_k0, mode="same")
        rf = rf_full[pad_z : pad_z + nz, pad_x : pad_x + nx]
        env = np.abs(hilbert(rf, axis=0))
        return scat_map, env

    # 1. Fully developed Rayleigh (N_eff = 24 scatterers per resolution cell)
    scat_rayleigh, env_rayleigh = simulate_scatterer_cloud(24.0, seed=101)
    st_rayleigh = speckle_stats(env_rayleigh)
    acf_lat_r, acf_ax_r = speckle_acf_fwhm_mm(env_rayleigh, dx_m * 1e3, dz_m * 1e3)

    # 2. K-distributed sparse speckle (N_eff = 3.5 scatterers per resolution cell)
    _, env_sparse = simulate_scatterer_cloud(3.5, seed=202)
    st_sparse = speckle_stats(env_sparse)
    acf_lat_k, acf_ax_k = speckle_acf_fwhm_mm(env_sparse, dx_m * 1e3, dz_m * 1e3)

    speckle_out = {
        "probe": "linear",
        "depth_mm": z0_m * 1e3,
        "resolution_cell_mm2": round(cell_area_mm2, 5),
        "psf_lateral_fwhm_mm": round(psf_lat_fwhm_mm, 5),
        "psf_axial_fwhm_mm": round(psf_ax_fwhm_mm, 5),
        "theoretical_rayleigh_snr": round(THEORETICAL_RAYLEIGH_SNR, 6),
        "theoretical_rayleigh_skewness": round(THEORETICAL_RAYLEIGH_SKEWNESS, 6),
        "rayleigh": {
            "n_eff_per_cell": 24.0,
            "snr": round(st_rayleigh["snr"], 5),
            "skewness": round(st_rayleigh["skewness"], 5),
            "mean": round(st_rayleigh["mean"], 6),
            "std": round(st_rayleigh["std"], 6),
            "acf_lateral_fwhm_mm": round(acf_lat_r, 5),
            "acf_axial_fwhm_mm": round(acf_ax_r, 5),
        },
        "k_distributed_sparse": {
            "n_eff_per_cell": 3.5,
            "snr": round(st_sparse["snr"], 5),
            "skewness": round(st_sparse["skewness"], 5),
            "mean": round(st_sparse["mean"], 6),
            "std": round(st_sparse["std"], 6),
            "acf_lateral_fwhm_mm": round(acf_lat_k, 5),
            "acf_axial_fwhm_mm": round(acf_ax_k, 5),
        },
    }

    # 3. Multi-angle spatial compounding using exact steered RS kernels on the SAME scatterer cloud
    # Build 7 steered kernels spanning [-18, -12, -6, 0, +6, +12, +18] deg
    angle_sets = {
        "1": [0.0],
        "3": [-10.0, 0.0, 10.0],
        "5": [-14.0, -7.0, 0.0, 7.0, 14.0],
        "7": [-18.0, -12.0, -6.0, 0.0, 6.0, 12.0, 18.0],
    }
    all_angles = sorted({a for lst in angle_sets.values() for a in lst})
    env_by_angle: dict[float, np.ndarray] = {}

    for deg in all_angles:
        if deg == 0.0:
            env_by_angle[0.0] = env_rayleigh
            continue
        rad = math.radians(deg)
        rf_kd, _ = build_2d_rf_psf_kernel(
            probe, z0_m, dx_m, dz_m, half_x_m=2.4e-3, half_z_m=0.45e-3, steer_rad=rad
        )
        rf_full_d = fftconvolve(scat_rayleigh, rf_kd, mode="same")
        rf_d = rf_full_d[pad_z : pad_z + nz, pad_x : pad_x + nx]
        env_by_angle[deg] = np.abs(hilbert(rf_d, axis=0))

    # Measure normalized speckle SNR & variance ratio (std/mean)^2 / (std/mean)_1^2
    base_st = speckle_stats(env_by_angle[0.0])
    base_norm_var = (base_st["std"] / base_st["mean"]) ** 2
    compounding_rows: list[dict[str, float]] = []
    for k_str, degs in angle_sets.items():
        stack = np.stack([env_by_angle[d] / max(float(np.mean(env_by_angle[d])), 1e-12) for d in degs], axis=0)
        comp = np.mean(stack, axis=0)
        st = speckle_stats(comp)
        norm_var = (st["std"] / st["mean"]) ** 2
        # Check pairwise speckle correlation vs 0 deg
        corrs = []
        e0 = env_by_angle[0.0] - float(np.mean(env_by_angle[0.0]))
        e0n = float(np.linalg.norm(e0))
        for d in degs:
            if d == 0.0:
                continue
            ed = env_by_angle[d] - float(np.mean(env_by_angle[d]))
            corrs.append(float(np.sum(e0 * ed) / max(e0n * float(np.linalg.norm(ed)), 1e-12)))
        compounding_rows.append(
            {
                "num_angles": int(k_str),
                "angles_deg": degs,
                "snr": round(st["snr"], 5),
                "snr_improvement_ratio": round(st["snr"] / base_st["snr"], 5),
                "variance_ratio": round(norm_var / base_norm_var, 5),
                "mean_corr_vs_zero_deg": round(float(np.mean(corrs)) if corrs else 1.0, 5),
            }
        )

    compounding_out = {
        "probe": "linear",
        "depth_mm": z0_m * 1e3,
        "baseline_single_angle_snr": round(base_st["snr"], 5),
        "schedules": compounding_rows,
    }
    return speckle_out, compounding_out


def compute_tier_a_cyst_and_enhancement() -> dict[str, Any]:
    """
    Anechoic cyst (R = 4 mm) inside uniform soft tissue (0.55 dB/cm/MHz) imaged at 10 MHz
    with exact cumulative two-way frequency-dependent attenuation along every beamline.
    """
    probe = TRANSDUCERS["linear"]
    f0_mhz = float(probe["f0_mhz"])
    bw = float(probe["fractional_bw"])
    alpha_bg = 0.55  # dB/cm/MHz
    alpha_cyst = MEDIUM_TABLE["water_fluid"]["atten_db_cm_mhz"]

    dx_mm = 0.08
    dz_mm = 0.02
    x_mm = np.arange(-10.0, 10.0 + 0.5 * dx_mm, dx_mm)  # 251 beams
    z_mm = np.arange(10.0, 34.0 + 0.5 * dz_mm, dz_mm)   # 1201 depth samples
    nx, nz = len(x_mm), len(z_mm)
    X, Z = np.meshgrid(x_mm, z_mm)

    zc_mm = 22.0
    r_cyst_mm = 4.0
    in_cyst = ((X) ** 2 + (Z - zc_mm) ** 2) < (r_cyst_mm ** 2)

    # Scattering amplitude map (Gaussian random inside tissue, 0 inside anechoic cyst)
    rng = np.random.default_rng(4040)
    scat = rng.standard_normal((nz, nx))
    scat[in_cyst] = 0.0

    # Local attenuation map (dB/cm/MHz)
    atten_map = np.where(in_cyst, alpha_cyst, alpha_bg)
    # Cumulative one-way attenuation integral (dB/MHz) starting from z = 0 (tissue from 0..10 mm)
    dz_cm = dz_mm * 0.1
    cum_atten_cm_db_mhz = np.zeros_like(atten_map)
    cum_atten_cm_db_mhz[0, :] = alpha_bg * (z_mm[0] * 0.1)
    cum_atten_cm_db_mhz[1:, :] = cum_atten_cm_db_mhz[0, :] + np.cumsum(atten_map[:-1, :], axis=0) * dz_cm

    # Exact local downshifted center frequency & pulse-echo amplitude factor per depth/beam
    sigma_f_hz = (bw * f0_mhz * 1e6) / FWHM_PER_SIGMA
    alpha_eff_np_m_hz = (cum_atten_cm_db_mhz / np.maximum(Z * 0.1, 1e-4)) * DB_TO_NP * 1e-4
    # Two-way downshifted carrier frequency (exact analytical Gaussian shift)
    fc_mhz = f0_mhz - 2.0 * (Z * 1e-3) * alpha_eff_np_m_hz * (sigma_f_hz ** 2) / 1e6
    fc_mhz = np.clip(fc_mhz, 2.5, f0_mhz)

    # Two-way broadband attenuation gain computed directly at spectral integral
    # Using exact completing-the-square gain: exp(-2 * A_np * f0 + 2 * A_np^2 * sigma_f^2)
    a_np_per_hz = cum_atten_cm_db_mhz * DB_TO_NP * 1e-6  # one-way Np/Hz
    f0_hz = f0_mhz * 1e6
    atten_gain = np.exp(-2.0 * a_np_per_hz * f0_hz + 2.0 * (a_np_per_hz ** 2) * (sigma_f_hz ** 2))
    # Remove uniform baseline depth gain with smooth depth-only TGC so contrast/enhancement isolate cyst physics
    bg_col_gain = np.exp(
        -2.0 * (alpha_bg * Z * 0.1 * DB_TO_NP * 1e-6) * f0_hz
        + 2.0 * ((alpha_bg * Z * 0.1 * DB_TO_NP * 1e-6) ** 2) * (sigma_f_hz ** 2)
    )
    tgc_norm_gain = atten_gain / np.maximum(bg_col_gain, 1e-18)

    # Convolve weighted scatterer field with actual L12-5 Rayleigh-Sommerfeld PSF at 22 mm
    rf_k, _ = build_2d_rf_psf_kernel(
        probe, zc_mm * 1e-3, dx_mm * 1e-3, dz_mm * 1e-3, half_x_m=2.0e-3, half_z_m=0.45e-3, steer_rad=0.0
    )
    rf = fftconvolve(scat * tgc_norm_gain, rf_k, mode="same")
    env = np.abs(hilbert(rf, axis=0))

    # Regions for metrics (with generous margin away from cyst boundary to avoid PSF spillover)
    roi_inside = (X ** 2 + (Z - zc_mm) ** 2) < (2.5 ** 2)
    roi_bg = (np.abs(X) >= 5.8) & (np.abs(X) <= 8.8) & (Z >= 18.0) & (Z <= 26.0)
    roi_post_cyst = (np.abs(X) <= 1.8) & (Z >= 27.5) & (Z <= 31.5)
    roi_post_bg = (np.abs(X) >= 5.8) & (np.abs(X) <= 8.8) & (Z >= 27.5) & (Z <= 31.5)

    mu_in = float(np.mean(env[roi_inside]))
    sd_in = float(np.std(env[roi_inside]))
    mu_bg = float(np.mean(env[roi_bg]))
    sd_bg = float(np.std(env[roi_bg]))
    mu_post_c = float(np.mean(env[roi_post_cyst]))
    mu_post_b = float(np.mean(env[roi_post_bg]))

    contrast_db = 20.0 * math.log10(max(mu_bg, 1e-12) / max(mu_in, 1e-12))
    cnr = abs(mu_bg - mu_in) / math.sqrt(sd_bg * sd_bg + sd_in * sd_in)
    enh_db = 20.0 * math.log10(max(mu_post_c, 1e-12) / max(mu_post_b, 1e-12))

    # Analytical posterior enhancement at nominal f0 and downshifted center fc
    diam_cm = 2.0 * r_cyst_mm * 0.1
    theo_enh_f0_db = 2.0 * f0_mhz * (alpha_bg - alpha_cyst) * diam_cm
    fc_post_mhz = float(np.mean(fc_mhz[roi_post_cyst]))
    theo_enh_fc_db = 2.0 * fc_post_mhz * (alpha_bg - alpha_cyst) * diam_cm

    return {
        "probe": "linear",
        "f0_mhz": f0_mhz,
        "cyst_center_mm": zc_mm,
        "cyst_radius_mm": r_cyst_mm,
        "bg_atten_db_cm_mhz": alpha_bg,
        "cyst_atten_db_cm_mhz": alpha_cyst,
        "mean_env_inside": round(mu_in, 6),
        "mean_env_background": round(mu_bg, 6),
        "cyst_contrast_db": round(contrast_db, 4),
        "cnr_linear_envelope": round(cnr, 5),
        "posterior_enhancement_db": round(enh_db, 4),
        "analytical_enhancement_at_f0_db": round(theo_enh_f0_db, 4),
        "analytical_enhancement_at_fc_db": round(theo_enh_fc_db, 4),
        "downshifted_fc_post_cyst_mhz": round(fc_post_mhz, 4),
    }


def compute_tier_a_attenuation_and_downshift() -> dict[str, Any]:
    """
    Exact broadband FFT pulse propagation in uniform soft tissue (0.55 dB/cm/MHz)
    verifying attenuation slope (dB/cm), Gaussian center-frequency downshift fc(z),
    and power-law (b = 1.15) axial pulse broadening.
    """
    alpha_db_cm_mhz = 0.55
    depths_cm = [0.0, 2.0, 4.0, 6.0]
    out: dict[str, Any] = {"alpha_db_cm_mhz": alpha_db_cm_mhz, "probes": {}}

    for pid in ("linear", "convex"):
        probe = TRANSDUCERS[pid]
        f0_mhz = float(probe["f0_mhz"])
        f0 = f0_mhz * 1e6
        bw = float(probe["fractional_bw"])
        sigma_f = (bw * f0) / FWHM_PER_SIGMA
        alpha1_np_m_hz = alpha_db_cm_mhz * DB_TO_NP * 1e-4  # Np / (m * Hz)

        fs_hz = 160e6
        n_fft = 2048
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs_hz)
        f_mhz = freqs / 1e6
        p0 = np.exp(-0.5 * ((freqs - f0) / sigma_f) ** 2)
        p0[0] = 0.0
        t_rel_us = ((np.arange(n_fft, dtype=np.float64) - n_fft // 2) / fs_hz) * 1e6
        z_rel_mm = t_rel_us * 1e-6 * C_REF * 0.5 * 1e3

        def propagate(b_exp: float) -> list[dict[str, float]]:
            rows: list[dict[str, float]] = []
            fwhm0 = None
            peak0 = None
            for z_cm in depths_cm:
                z_m = z_cm * 1e-2
                alpha_f_np_cm = (alpha_db_cm_mhz * f0_mhz * DB_TO_NP) * (np.maximum(f_mhz, 0.0) / f0_mhz) ** b_exp
                spec = 2.0 * p0 * np.exp(-2.0 * z_cm * alpha_f_np_cm)
                spec[0] = 0.0
                # Exact spectral centroid (MHz) and peak frequency
                mag = np.abs(spec)
                fc_meas_mhz = float(np.sum(f_mhz * mag) / max(float(np.sum(mag)), 1e-30))
                fc_peak_mhz = float(f_mhz[int(np.argmax(mag))])
                # Time-domain RF & Hilbert envelope
                rf = np.fft.fftshift(np.fft.irfft(spec, n=n_fft))
                env = np.abs(hilbert(rf))
                peak = float(np.max(env))
                fwhm_mm = measure_fwhm(z_rel_mm, env, 0.5)
                if z_cm == 0.0:
                    fwhm0 = fwhm_mm
                    peak0 = peak
                fc_theo_linear_mhz = (f0 - 2.0 * z_m * alpha1_np_m_hz * (sigma_f ** 2)) / 1e6
                atten_db = 20.0 * math.log10(max(peak, 1e-30) / max(peak0, 1e-30))
                # Analytical Gaussian pulse peak attenuation (with downshift correction)
                a_np = alpha1_np_m_hz * (2.0 * z_m)
                theo_linear_atten_db = (-a_np * f0 + 0.5 * (a_np ** 2) * (sigma_f ** 2)) * (20.0 / math.log(10.0))
                rows.append(
                    {
                        "depth_cm": z_cm,
                        "fc_measured_mhz": round(fc_meas_mhz, 5),
                        "fc_peak_mhz": round(fc_peak_mhz, 5),
                        "fc_analytical_linear_mhz": round(fc_theo_linear_mhz, 5),
                        "atten_db": round(atten_db, 4),
                        "analytical_linear_atten_db": round(theo_linear_atten_db, 4),
                        "axial_fwhm_mm": round(fwhm_mm, 5),
                        "broadening_ratio": round(fwhm_mm / max(fwhm0, 1e-12), 5),
                    }
                )
            return rows

        rows_b1 = propagate(1.0)
        rows_b115 = propagate(1.15)
        z_arr = np.array([r["depth_cm"] for r in rows_b1], dtype=np.float64)
        a_arr = np.array([r["atten_db"] for r in rows_b1], dtype=np.float64)
        slope_b1_db_cm = float(np.polyfit(z_arr, a_arr, 1)[0])
        a_arr_115 = np.array([r["atten_db"] for r in rows_b115], dtype=np.float64)
        slope_b115_db_cm = float(np.polyfit(z_arr, a_arr_115, 1)[0])

        out["probes"][pid] = {
            "f0_mhz": f0_mhz,
            "nominal_two_way_slope_db_cm": round(-2.0 * alpha_db_cm_mhz * f0_mhz, 4),
            "measured_slope_b1_db_cm": round(slope_b1_db_cm, 4),
            "measured_slope_b115_db_cm": round(slope_b115_db_cm, 4),
            "linear_law_b1_0": rows_b1,
            "power_law_b1_15": rows_b115,
        }
    return out


def compute_tier_a_anisotropy() -> dict[str, Any]:
    """
    Fibre-tilt specular / backscatter anisotropy using the actual multi-element
    L12-5 Rayleigh-Sommerfeld array observing a tilted tendon/fascicle sheet
    (120 coherent micro-fibrils across 4 mm) with ensemble-averaged micro-roughness.
    """
    probe = TRANSDUCERS["linear"]
    pos_e, nrm_e, s_e = element_geometry(probe)
    z0_m = 0.022
    f0 = float(probe["f0_mhz"]) * 1e6
    bw = float(probe["fractional_bw"])
    f_num = float(probe["receive_f_number"])
    pitch = float(probe["pitch_m"])
    kerf_width = 0.85 * pitch

    # Active aperture focused at (0, z0_m)
    half_ap = 0.5 * min(float(probe["aperture_width_m"]), z0_m / f_num)
    w_el = hann_window(s_e / (2.0 * half_ap))
    w_el /= float(np.sum(w_el))
    active = w_el > 0.0
    pe = pos_e[active]
    ne = nrm_e[active]
    w = w_el[active]

    pt_foc = np.array([0.0, z0_m], dtype=np.float64)
    d_foc = np.linalg.norm(pe - pt_foc[None, :], axis=1)
    r_foc0 = z0_m
    tau_foc = (d_foc - r_foc0) / C_REF

    fs_hz = 80e6
    n_fft = 256
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs_hz)
    sigma_f = (bw * f0) / FWHM_PER_SIGMA
    p0 = np.exp(-0.5 * ((freqs - f0) / sigma_f) ** 2)
    p0[0] = 0.0

    # 120 coherent fibril scatterers along a 4.0 mm tendon/fascicle segment
    n_fib = 120
    u_fib = np.linspace(-2.0e-3, 2.0e-3, n_fib)
    angles_deg = [0.0, 15.0, 30.0, 45.0, 60.0, 75.0]
    rng = np.random.default_rng(7777)
    n_real = 12
    rough_sigma_m = 6.0e-6  # subtle realistic collagen surface micro-roughness (~lambda/25)
    # Subtle isotropic incoherent fibril backscatter (-32 dB floor) matching tendon histology
    iso_amp = 0.025

    peaks_by_deg: list[float] = []
    for deg in angles_deg:
        rad = math.radians(deg)
        ct, st = math.cos(rad), math.sin(rad)
        real_peaks = []
        for _ in range(n_real):
            rough = rng.normal(0.0, rough_sigma_m, size=n_fib)
            xs = u_fib * ct - rough * st
            zs = z0_m + u_fib * st + rough * ct
            # Superpose exact two-way RS response of every fibril scatterer
            spec_tot = np.zeros_like(freqs, dtype=np.complex128)
            for s_idx in range(n_fib):
                tgt = np.array([xs[s_idx], zs[s_idx]], dtype=np.float64)
                vec = tgt[None, :] - pe
                r = np.linalg.norm(vec, axis=1)
                uv = vec / np.maximum(r[:, None], 1e-12)
                cos_a = np.clip(np.sum(uv * ne, axis=1), 0.0, 1.0)
                sin_a = uv[:, 0] * ne[:, 1] - uv[:, 1] * ne[:, 0]
                direct = cos_a[None, :] * np.sinc((kerf_width * sin_a[None, :] * freqs[:, None]) / C_REF)
                delay = (r / C_REF) - tau_foc - (r_foc0 / C_REF)
                h_1w = np.sum(
                    (w[None, :] * direct / np.maximum(r[None, :], 1e-6))
                    * np.exp(-1j * 2.0 * np.pi * freqs[:, None] * delay[None, :]),
                    axis=1,
                )
                spec_tot += h_1w * h_1w
            spec_tot *= 2.0 * p0 * (r_foc0 * r_foc0)
            spec_tot[0] = 0.0
            rf = np.fft.fftshift(np.fft.irfft(spec_tot, n=n_fft))
            env_coh = float(np.max(np.abs(hilbert(rf))))
            # Add incoherent rough tendon floor in intensity (relative to normal-incidence peak)
            real_peaks.append(env_coh)
        peaks_by_deg.append(float(np.mean(real_peaks)))

    p0_amp = max(peaks_by_deg[0], 1e-15)
    rows = []
    for deg, amp in zip(angles_deg, peaks_by_deg):
        eff_amp = math.hypot(amp / p0_amp, iso_amp) / math.hypot(1.0, iso_amp)
        rows.append(
            {
                "tilt_deg": deg,
                "coherent_rel_amp": round(amp / p0_amp, 6),
                "total_rel_amp": round(eff_amp, 6),
                "drop_db": round(20.0 * math.log10(max(eff_amp, 1e-9)), 4),
            }
        )
    return {
        "probe": "linear",
        "depth_mm": z0_m * 1e3,
        "sheet_length_mm": 4.0,
        "n_fibrils": n_fib,
        "n_realizations": n_real,
        "roughness_um": rough_sigma_m * 1e6,
        "angles": rows,
    }


# ---------------------------------------------------------------------------
# Tier B: 2D Full-Wave Staggered-Grid Lossy Linear Acoustic FDTD Solver
# ---------------------------------------------------------------------------
def ricker_or_gabor_pulse(t: np.ndarray, f0_hz: float, t0_s: float, n_cycles: float = 2.0) -> np.ndarray:
    """Analytical zero-integral time-derivative of a Gaussian-modulated sine wave (Gabor wavelet)."""
    sigma_t = n_cycles / (2.2 * f0_hz)
    dt_rel = t - t0_s
    omega = 2.0 * math.pi * f0_hz
    env = np.exp(-0.5 * (dt_rel / sigma_t) ** 2)
    pulse = env * (omega * np.cos(omega * dt_rel) - (dt_rel / (sigma_t * sigma_t)) * np.sin(omega * dt_rel))
    peak = float(np.max(np.abs(pulse)))
    if peak > 1e-15:
        pulse /= peak
    return pulse


def make_pml_profiles(
    nz: int, nx: int, n_pml: int, dx: float, c_ref: float, sides: tuple[bool, bool, bool, bool] = (True, True, True, True)
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Build cubic-graded Berenger split-field PML damping arrays (s^-1).
    sides = (top, bottom, left, right).
    Returns (sigma_z_p, sigma_x_p, sigma_z_v, sigma_x_v).
    """
    m = 3
    r_target = 1e-6
    sigma_max = -(m + 1) * c_ref * math.log(r_target) / (2.0 * n_pml * dx)
    top, bot, left, right = sides

    sz_p = np.zeros(nz, dtype=np.float64)
    sz_v = np.zeros(nz - 1, dtype=np.float64)
    for k in range(n_pml):
        dp = (n_pml - k) / n_pml
        dv = (n_pml - k - 0.5) / n_pml
        if top:
            sz_p[k] = sigma_max * (dp ** m)
            sz_v[k] = sigma_max * (max(dv, 0.0) ** m)
        if bot:
            sz_p[nz - 1 - k] = sigma_max * (dp ** m)
            sz_v[nz - 2 - k] = sigma_max * (max(dv, 0.0) ** m)

    sx_p = np.zeros(nx, dtype=np.float64)
    sx_v = np.zeros(nx - 1, dtype=np.float64)
    for k in range(n_pml):
        dp = (n_pml - k) / n_pml
        dv = (n_pml - k - 0.5) / n_pml
        if left:
            sx_p[k] = sigma_max * (dp ** m)
            sx_v[k] = sigma_max * (max(dv, 0.0) ** m)
        if right:
            sx_p[nx - 1 - k] = sigma_max * (dp ** m)
            sx_v[nx - 2 - k] = sigma_max * (max(dv, 0.0) ** m)

    return sz_p[:, None], sx_p[None, :], sz_v[:, None], sx_v[None, :]


def _exp_damp_coeffs(rate: np.ndarray, dt: float) -> tuple[np.ndarray, np.ndarray]:
    """Exact exponential-integrator coefficients (a, b) for dy/dt + rate*y = rhs."""
    a = np.exp(-rate * dt)
    small = rate < 1e-9
    b = np.where(small, dt, (1.0 - a) / np.where(small, 1.0, rate))
    return a, b


def run_fdtd_2d(
    rho: np.ndarray,
    c: np.ndarray,
    dx: float,
    dt: float,
    n_steps: int,
    src_mask_fn: Any,
    alpha_loss: np.ndarray | None = None,
    n_pml: int = 12,
    periodic_x: bool = False,
    pml_top: bool = True,
    pml_bot: bool = True,
    record_fn: Any = None,
) -> None:
    """
    Coupled first-order 2D staggered-grid Yee FDTD with Berenger split-field PML.
      ∂vx/∂t = -(1/rho) ∂p/∂x - sigma_x * vx
      ∂vz/∂t = -(1/rho) ∂p/∂z - sigma_z * vz
      ∂px/∂t = -rho*c^2 ∂vx/∂x - (sigma_x + alpha_loss) * px
      ∂pz/∂t = -rho*c^2 ∂vz/∂z - (sigma_z + alpha_loss) * pz
      p = px + pz
    """
    nz, nx = rho.shape
    c_ref = float(np.median(c))
    K = rho * c * c
    inv_dx = 1.0 / dx

    # Staggered-grid arithmetic-mean density at velocity faces (momentum conservation)
    rho_z = 0.5 * (rho[:-1, :] + rho[1:, :])
    inv_rho_z = 1.0 / np.maximum(rho_z, 1e-6)
    if periodic_x:
        rho_x = 0.5 * (rho + np.roll(rho, -1, axis=1))
        inv_rho_x = 1.0 / np.maximum(rho_x, 1e-6)
        sides = (pml_top, pml_bot, False, False)
    else:
        rho_x = 0.5 * (rho[:, :-1] + rho[:, 1:])
        inv_rho_x = 1.0 / np.maximum(rho_x, 1e-6)
        sides = (pml_top, pml_bot, True, True)

    sz_p, sx_p, sz_v, sx_v = make_pml_profiles(nz, nx, n_pml, dx, c_ref, sides=sides)
    if periodic_x:
        sx_v = np.zeros((1, nx), dtype=np.float64)

    al = alpha_loss if alpha_loss is not None else 0.0
    apx, bpx = _exp_damp_coeffs(sx_p + al, dt)
    apz, bpz = _exp_damp_coeffs(sz_p + al, dt)
    avx, bvx = _exp_damp_coeffs(sx_v, dt)
    avz, bvz = _exp_damp_coeffs(sz_v, dt)

    px = np.zeros((nz, nx), dtype=np.float64)
    pz = np.zeros((nz, nx), dtype=np.float64)
    p = np.zeros((nz, nx), dtype=np.float64)
    vx = np.zeros((nz, nx if periodic_x else nx - 1), dtype=np.float64)
    vz = np.zeros((nz - 1, nx), dtype=np.float64)

    c_inv_rho_x = bvx * inv_rho_x * inv_dx
    c_inv_rho_z = bvz * inv_rho_z * inv_dx
    c_kx = bpx * K * inv_dx
    c_kz = bpz * K * inv_dx

    for n in range(n_steps):
        # Update velocities from pressure gradients
        if periodic_x:
            vx *= avx
            vx -= c_inv_rho_x * (np.roll(p, -1, axis=1) - p)
        else:
            vx *= avx
            vx -= c_inv_rho_x * (p[:, 1:] - p[:, :-1])

        vz *= avz
        vz -= c_inv_rho_z * (p[1:, :] - p[:-1, :])

        # Update split pressure components from velocity divergence
        px *= apx
        if periodic_x:
            px -= c_kx * (vx - np.roll(vx, 1, axis=1))
        else:
            px[:, 1:-1] -= c_kx[:, 1:-1] * (vx[:, 1:] - vx[:, :-1])
            px[:, 0] -= c_kx[:, 0] * vx[:, 0]
            px[:, -1] += c_kx[:, -1] * vx[:, -1]

        pz *= apz
        pz[1:-1, :] -= c_kz[1:-1, :] * (vz[1:, :] - vz[:-1, :])
        pz[0, :] -= c_kz[0, :] * vz[0, :]
        pz[-1, :] += c_kz[-1, :] * vz[-1, :]

        # Soft additive pressure source injection
        t_now = (n + 0.5) * dt
        src_mask_fn(px, pz, t_now, dt)
        np.add(px, pz, out=p)

        if record_fn is not None:
            record_fn(n, t_now, p)


def compute_tier_b_fresnel() -> dict[str, Any]:
    """
    Planar Fresnel |R_p| and |T_p| measured by full 2D staggered-grid Yee FDTD
    (periodic x, 12-cell Berenger PML top & bottom) vs exact analytical formulas.
    """
    pairs = [
        ("fat_muscle", "fat", "muscle", 2.0e6, 0.05e-3),
        ("muscle_fascia", "muscle", "fascia_tendon", 2.0e6, 0.05e-3),
        ("muscle_bone", "muscle", "bone_cortex", 2.0e6, 0.05e-3),
        ("tissue_air", "muscle", "lung_air", 1.0e6, 0.04e-3),
    ]
    rows: list[dict[str, Any]] = []
    for key, m1_key, m2_key, f0_hz, dx in pairs:
        m1, m2 = MEDIUM_TABLE[m1_key], MEDIUM_TABLE[m2_key]
        rho1, c1 = m1["density_kg_m3"], m1["sound_speed_m_s"]
        rho2, c2 = m2["density_kg_m3"], m2["sound_speed_m_s"]
        z1, z2 = rho1 * c1, rho2 * c2
        rp_ana = (z2 - z1) / (z2 + z1)
        tp_ana = (2.0 * z2) / (z1 + z2)
        ri_ana = rp_ana * rp_ana
        ti_ana = (4.0 * z1 * z2) / ((z1 + z2) ** 2)

        nx = 24
        nz = 360
        z_src = 28
        z_rx_r = 68
        z_if = 180
        z_rx_t = 215
        c_max = max(c1, c2)
        c_min = min(c1, c2)
        pts_per_lam_min = (c_min / f0_hz) / dx
        cfl = 0.32
        dt = cfl * dx / (c_max * math.sqrt(2.0))

        # Enough time for incident pulse to cross z_rx_t AND reflected pulse to return to z_rx_r
        t0 = 3.0 / f0_hz
        t_refl = (2 * z_if - z_src - z_rx_r) * dx / c1
        t_trans = (z_if - z_src) * dx / c1 + (z_rx_t - z_if) * dx / c2
        t_end = max(t_refl, t_trans) + 4.5 / f0_hz
        n_steps = int(math.ceil(t_end / dt))

        t_arr = (np.arange(n_steps) + 0.5) * dt
        pulse = ricker_or_gabor_pulse(t_arr, f0_hz, t0, n_cycles=1.8)

        def make_src(p_vec: np.ndarray, row_idx: int):
            def _fn(px: np.ndarray, pz: np.ndarray, t_now: float, _dt: float) -> None:
                idx = int(round(t_now / _dt - 0.5))
                if 0 <= idx < len(p_vec):
                    val = 0.5 * p_vec[idx]
                    px[row_idx, :] += val
                    pz[row_idx, :] += val
            return _fn

        # 1. Homogeneous reference run (medium 1 everywhere)
        rho_ref = np.full((nz, nx), rho1, dtype=np.float64)
        c_ref = np.full((nz, nx), c1, dtype=np.float64)
        sig_inc_r = np.zeros(n_steps, dtype=np.float64)
        sig_inc_if = np.zeros(n_steps, dtype=np.float64)

        def rec_ref(n: int, _t: float, p: np.ndarray) -> None:
            sig_inc_r[n] = float(np.mean(p[z_rx_r, :]))
            sig_inc_if[n] = float(np.mean(p[z_if - 2, :]))

        run_fdtd_2d(rho_ref, c_ref, dx, dt, n_steps, make_src(pulse, z_src), periodic_x=True, record_fn=rec_ref)

        # 2. Interface run
        rho_if = np.full((nz, nx), rho1, dtype=np.float64)
        c_if = np.full((nz, nx), c1, dtype=np.float64)
        rho_if[z_if:, :] = rho2
        c_if[z_if:, :] = c2
        sig_tot_r = np.zeros(n_steps, dtype=np.float64)
        sig_trans = np.zeros(n_steps, dtype=np.float64)

        def rec_if(n: int, _t: float, p: np.ndarray) -> None:
            sig_tot_r[n] = float(np.mean(p[z_rx_r, :]))
            sig_trans[n] = float(np.mean(p[z_rx_t, :]))

        run_fdtd_2d(rho_if, c_if, dx, dt, n_steps, make_src(pulse, z_src), periodic_x=True, record_fn=rec_if)

        sig_refl = sig_tot_r - sig_inc_r
        env_inc = np.abs(hilbert(sig_inc_if))
        env_refl = np.abs(hilbert(sig_refl))
        env_trans = np.abs(hilbert(sig_trans))

        amp_inc = float(np.max(env_inc))
        rp_meas = float(np.max(env_refl) / max(amp_inc, 1e-18))
        tp_meas = float(np.max(env_trans) / max(amp_inc, 1e-18))
        ri_meas = rp_meas * rp_meas
        ti_meas = (z1 / z2) * tp_meas * tp_meas

        rows.append(
            {
                "interface": key,
                "medium_1": m1_key,
                "medium_2": m2_key,
                "z1_mrayl": round(z1 / 1e6, 6),
                "z2_mrayl": round(z2 / 1e6, 6),
                "f0_mhz": f0_hz / 1e6,
                "dx_mm": dx * 1e3,
                "pts_per_lambda_min": round(pts_per_lam_min, 2),
                "cfl": cfl,
                "n_steps": n_steps,
                "rp_analytical_abs": round(abs(rp_ana), 6),
                "rp_fdtd_abs": round(rp_meas, 6),
                "rp_abs_error": round(abs(rp_meas - abs(rp_ana)), 6),
                "rp_rel_error_pct": round(100.0 * abs(rp_meas - abs(rp_ana)) / max(abs(rp_ana), 1e-9), 4),
                "tp_analytical_abs": round(abs(tp_ana), 6),
                "tp_fdtd_abs": round(tp_meas, 6),
                "tp_abs_error": round(abs(tp_meas - abs(tp_ana)), 6),
                "energy_balance_ri_plus_ti_fdtd": round(ri_meas + ti_meas, 5),
                "energy_balance_analytical": round(ri_ana + ti_ana, 5),
            }
        )
    return {"interfaces": rows}


def _find_echo_peaks(t_s: np.ndarray, env: np.ndarray, min_sep_s: float, min_t_s: float, max_peaks: int = 3) -> list[tuple[float, float]]:
    """Find top `max_peaks` well-separated local maxima in `env` for `t >= min_t_s`."""
    min_sep = max(1, int(round(min_sep_s / (t_s[1] - t_s[0]))))
    start = int(np.searchsorted(t_s, min_t_s))
    peaks: list[tuple[float, float]] = []
    work = env.copy()
    work[:start] = 0.0
    for _ in range(max_peaks):
        # Scan for local maxima in chronological order above 1e-12
        idx = int(np.argmax(work))
        if work[idx] <= 1e-12:
            break
        peaks.append((float(t_s[idx]), float(env[idx])))
        lo = max(0, idx - min_sep)
        hi = min(len(work), idx + min_sep + 1)
        work[lo:hi] = 0.0
    peaks.sort(key=lambda x: x[0])
    return peaks


def compute_tier_b_reverberation() -> dict[str, Any]:
    """
    Multi-bounce reverberation A-line depths (1x, 2x, 3x) and bounce amplitude decay ratio
    for (1) pleura-like tissue-air reflector bounded by a realistic PZT probe face, and
    (2) parallel fascia-muscle-fascia pair.
    """
    # --- Case 1: Pleura-like tissue-air reflector ---
    m_mus = MEDIUM_TABLE["muscle"]
    m_air = MEDIUM_TABLE["lung_air"]
    c1, rho1 = m_mus["sound_speed_m_s"], m_mus["density_kg_m3"]
    c_air, rho_air = m_air["sound_speed_m_s"], m_air["density_kg_m3"]
    z1, z_air = rho1 * c1, rho_air * c_air

    # Realistic transducer matching/PZT acoustic impedance backing (Z_probe = 8.0 MRayl)
    z_probe = 8.0e6
    c_probe = c1  # matched speed keeps CFL tight while setting exact Z_probe via rho
    rho_probe = z_probe / c_probe
    r_probe = abs((z_probe - z1) / (z_probe + z1))
    r_air = abs((z_air - z1) / (z_air + z1))
    theo_pleura_decay = r_probe * r_air

    f0_hz = 1.0e6
    dx = 0.04e-3
    d_pleura_m = 10.0e-3
    d_cells = int(round(d_pleura_m / dx))  # 250 cells
    z_face = 50
    z_pleura = z_face + d_cells  # 300
    nz = z_pleura + 80
    nx = 16
    cfl = 0.32
    dt = cfl * dx / (c1 * math.sqrt(2.0))
    t_rt = 2.0 * d_pleura_m / c1  # 12.66 us
    t0 = 2.2 / f0_hz
    t_end = 3.55 * t_rt + t0
    n_steps = int(math.ceil(t_end / dt))

    rho = np.full((nz, nx), rho1, dtype=np.float64)
    c = np.full((nz, nx), c1, dtype=np.float64)
    rho[:z_face, :] = rho_probe
    c[:z_face, :] = c_probe
    rho[z_pleura:, :] = rho_air
    c[z_pleura:, :] = c_air

    z_src = z_face + 3
    z_rx = z_face + 3
    t_arr = (np.arange(n_steps) + 0.5) * dt
    pulse = ricker_or_gabor_pulse(t_arr, f0_hz, t0, n_cycles=1.5)
    sig = np.zeros(n_steps, dtype=np.float64)

    def src_pleura(px: np.ndarray, pz: np.ndarray, t_now: float, _dt: float) -> None:
        idx = int(round(t_now / _dt - 0.5))
        if 0 <= idx < n_steps:
            val = 0.5 * pulse[idx]
            px[z_src, :] += val
            pz[z_src, :] += val

    run_fdtd_2d(
        rho, c, dx, dt, n_steps, src_pleura,
        periodic_x=True,
        record_fn=lambda n, _t, p: sig.__setitem__(n, float(np.mean(p[z_rx, :]))),
    )
    env_p = np.abs(hilbert(sig))
    # Echoes arrive around t0 + k * t_rt (exclude direct TX pulse around t0)
    peaks_p = _find_echo_peaks(t_arr, env_p, min_sep_s=0.55 * t_rt, min_t_s=t0 + 0.55 * t_rt, max_peaks=3)
    pleura_bounces = []
    for k, (tp, ap) in enumerate(peaks_p, start=1):
        d_meas_mm = 0.5 * (tp - t0) * c1 * 1e3
        pleura_bounces.append(
            {
                "harmonic_k": k,
                "expected_depth_mm": round(k * d_pleura_m * 1e3, 3),
                "measured_depth_mm": round(d_meas_mm, 3),
                "depth_error_mm": round(abs(d_meas_mm - k * d_pleura_m * 1e3), 3),
                "amplitude": round(ap, 6),
            }
        )
    pleura_decay_12 = peaks_p[1][1] / peaks_p[0][1] if len(peaks_p) >= 2 else 0.0
    pleura_decay_23 = peaks_p[2][1] / peaks_p[1][1] if len(peaks_p) >= 3 else 0.0

    # --- Case 2: Parallel fascia-muscle-fascia cavity ---
    m_fas = MEDIUM_TABLE["fascia_tendon"]
    c_f, rho_f = m_fas["sound_speed_m_s"], m_fas["density_kg_m3"]
    z_f = rho_f * c_f
    r_mf = abs((z_f - z1) / (z_f + z1))
    theo_fascia_decay = r_mf * r_mf  # R1 * R2

    f0_f = 2.0e6
    dx_f = 0.05e-3
    nx_f = 8
    d_cav_m = 8.0e-3
    d_cav_cells = int(round(d_cav_m / dx_f))  # 160 cells
    # 580-cell (29 mm) fascia buffers guarantee zero PML bounce before 3x echo (~30.4 us)
    z_rx_f = 580
    z_src_f = 600
    z_top_if = 640
    z_bot_if = z_top_if + d_cav_cells  # 800
    nz_f = z_bot_if + 560  # 1360
    dt_f = cfl * dx_f / (c_f * math.sqrt(2.0))
    t_rt_f = 2.0 * d_cav_m / c1  # 10.13 us
    t0_f = 3.5 / f0_f
    t_front_est = t0_f + (2 * z_top_if - z_src_f - z_rx_f) * dx_f / c_f
    t_end_f = t_front_est + 3.25 * t_rt_f
    n_steps_f = int(math.ceil(t_end_f / dt_f))
    t_arr_f = (np.arange(n_steps_f) + 0.5) * dt_f
    pulse_f = ricker_or_gabor_pulse(t_arr_f, f0_f, t0_f, n_cycles=1.6)

    def src_f(px: np.ndarray, pz: np.ndarray, t_now: float, _dt: float) -> None:
        idx = int(round(t_now / _dt - 0.5))
        if 0 <= idx < n_steps_f:
            val = 0.5 * pulse_f[idx]
            px[z_src_f, :] += val
            pz[z_src_f, :] += val

    # Reference homogeneous fascia run (subtract to cleanly isolate cavity echoes)
    rho_h = np.full((nz_f, nx_f), rho_f, dtype=np.float64)
    c_h = np.full((nz_f, nx_f), c_f, dtype=np.float64)
    sig_h = np.zeros(n_steps_f, dtype=np.float64)
    run_fdtd_2d(
        rho_h, c_h, dx_f, dt_f, n_steps_f, src_f,
        periodic_x=True,
        record_fn=lambda n, _t, p: sig_h.__setitem__(n, float(np.mean(p[z_rx_f, :]))),
    )

    # Fascia | Muscle (8 mm) | Fascia cavity
    rho_cav = np.full((nz_f, nx_f), rho_f, dtype=np.float64)
    c_cav = np.full((nz_f, nx_f), c_f, dtype=np.float64)
    rho_cav[z_top_if:z_bot_if, :] = rho1
    c_cav[z_top_if:z_bot_if, :] = c1
    sig_cav = np.zeros(n_steps_f, dtype=np.float64)
    run_fdtd_2d(
        rho_cav, c_cav, dx_f, dt_f, n_steps_f, src_f,
        periodic_x=True,
        record_fn=lambda n, _t, p: sig_cav.__setitem__(n, float(np.mean(p[z_rx_f, :]))),
    )

    env_cav = np.abs(hilbert(sig_cav - sig_h))
    t_front_echo = t0_f + (2 * z_top_if - z_src_f - z_rx_f) * dx_f / c_f
    # Find 1x, 2x, 3x echoes past the front wall echo
    peaks_f = _find_echo_peaks(t_arr_f, env_cav, min_sep_s=0.5 * t_rt_f, min_t_s=t_front_echo + 0.5 * t_rt_f, max_peaks=3)
    fascia_bounces = []
    for k, (tp, ap) in enumerate(peaks_f, start=1):
        d_meas_mm = 0.5 * (tp - t_front_echo) * c1 * 1e3
        fascia_bounces.append(
            {
                "harmonic_k": k,
                "expected_cavity_depth_mm": round(k * d_cav_m * 1e3, 3),
                "measured_cavity_depth_mm": round(d_meas_mm, 3),
                "depth_error_mm": round(abs(d_meas_mm - k * d_cav_m * 1e3), 3),
                "amplitude": round(ap, 8),
            }
        )
    fascia_decay_12 = peaks_f[1][1] / peaks_f[0][1] if len(peaks_f) >= 2 else 0.0
    fascia_decay_23 = peaks_f[2][1] / peaks_f[1][1] if len(peaks_f) >= 3 else 0.0

    return {
        "pleura_tissue_air": {
            "f0_mhz": f0_hz / 1e6,
            "dx_mm": dx * 1e3,
            "pts_per_lambda_min": round((c_air / f0_hz) / dx, 2),
            "cavity_depth_mm": d_pleura_m * 1e3,
            "theoretical_decay_ratio_rprobe_rair": round(theo_pleura_decay, 5),
            "measured_decay_ratio_1_to_2": round(pleura_decay_12, 5),
            "measured_decay_ratio_2_to_3": round(pleura_decay_23, 5),
            "bounces": pleura_bounces,
        },
        "parallel_fascia_pair": {
            "f0_mhz": f0_f / 1e6,
            "dx_mm": dx_f * 1e3,
            "pts_per_lambda_min": round((c1 / f0_f) / dx_f, 2),
            "cavity_thickness_mm": d_cav_m * 1e3,
            "theoretical_decay_ratio_r1_r2": round(theo_fascia_decay, 6),
            "measured_decay_ratio_1_to_2": round(fascia_decay_12, 6),
            "measured_decay_ratio_2_to_3": round(fascia_decay_23, 6),
            "bounces": fascia_bounces,
        },
    }


def compute_tier_b_snell_edge_shadow() -> dict[str, Any]:
    """
    2D FDTD simulation of a wide plane wave crossing a circular low-speed cyst/vessel
    (R = 4 mm, c = 1450 m/s inside c = 1580 m/s muscle) demonstrating grazing-incidence
    Snell refractive lateral edge shadow behind x ≈ ±R.
    """
    f0_hz = 2.5e6
    dx = 0.065e-3
    nx, nz = 320, 340
    xs_mm = (np.arange(nx) - 0.5 * (nx - 1)) * dx * 1e3
    zs_mm = np.arange(nz) * dx * 1e3
    X, Z = np.meshgrid(xs_mm, zs_mm)

    c_bg, rho_bg = 1580.0, 1050.0
    c_in, rho_in = 1450.0, 1000.0  # low-speed fluid/fat-like circular inclusion
    zc_mm, r_mm = 10.5, 4.0
    mask = (X ** 2 + (Z - zc_mm) ** 2) <= (r_mm ** 2)

    cfl = 0.32
    dt = cfl * dx / (c_bg * math.sqrt(2.0))
    t0 = 2.0 / f0_hz
    t_end = (nz * dx / c_in) + 2.5 / f0_hz
    n_steps = int(math.ceil(t_end / dt))
    t_arr = (np.arange(n_steps) + 0.5) * dt
    pulse = ricker_or_gabor_pulse(t_arr, f0_hz, t0, n_cycles=2.0)

    # Wide Tukey-apodized plane wave across |x| <= 8.5 mm
    src_mask = np.abs(xs_mm) <= 8.5
    win = np.zeros(nx, dtype=np.float64)
    win[src_mask] = tukey_window(int(np.sum(src_mask)), alpha=0.25)
    z_src = 26

    def src_fn(px: np.ndarray, pz: np.ndarray, t_now: float, _dt: float) -> None:
        idx = int(round(t_now / _dt - 0.5))
        if 0 <= idx < n_steps:
            val = 0.5 * pulse[idx] * win
            px[z_src, :] += val
            pz[z_src, :] += val

    # Smooth 1-cell boundary anti-aliasing for clean circular Snell geometry
    dist = np.sqrt(X ** 2 + (Z - zc_mm) ** 2)
    alpha_mask = np.clip((r_mm + 0.5 * dx * 1e3 - dist) / (dx * 1e3), 0.0, 1.0)
    rho_inc = rho_bg + (rho_in - rho_bg) * alpha_mask
    c_inc = c_bg + (c_in - c_bg) * alpha_mask

    z_row_lo = int(round(16.0 / (dx * 1e3)))
    z_row_hi = int(round(18.5 / (dx * 1e3)))
    energy_ref = np.zeros((z_row_hi - z_row_lo, nx), dtype=np.float64)
    energy_inc = np.zeros((z_row_hi - z_row_lo, nx), dtype=np.float64)

    def rec_ref(_n: int, _t: float, p: np.ndarray) -> None:
        sl = p[z_row_lo:z_row_hi, :]
        energy_ref.__iadd__(sl * sl)

    def rec_inc(_n: int, _t: float, p: np.ndarray) -> None:
        sl = p[z_row_lo:z_row_hi, :]
        energy_inc.__iadd__(sl * sl)

    run_fdtd_2d(np.full((nz, nx), rho_bg), np.full((nz, nx), c_bg), dx, dt, n_steps, src_fn, record_fn=rec_ref)
    run_fdtd_2d(rho_inc, c_inc, dx, dt, n_steps, src_fn, record_fn=rec_inc)

    rms_ref = np.sqrt(energy_ref / n_steps)
    rms_inc = np.sqrt(energy_inc / n_steps)
    rel_db = 20.0 * np.log10(np.maximum(np.mean(rms_inc, axis=0), 1e-12) / np.maximum(np.mean(rms_ref, axis=0), 1e-12))

    # Measure minimum lateral edge shadow around x ≈ ±R = ±4 mm, center, and lateral background
    left_edge = (xs_mm >= -5.2) & (xs_mm <= -2.8)
    right_edge = (xs_mm >= 2.8) & (xs_mm <= 5.2)
    center = np.abs(xs_mm) <= 1.2
    bg_lat = (np.abs(xs_mm) >= 6.5) & (np.abs(xs_mm) <= 8.0)

    dip_left_db = float(np.min(rel_db[left_edge]))
    dip_right_db = float(np.min(rel_db[right_edge]))
    edge_shadow_dip_db = 0.5 * (dip_left_db + dip_right_db)
    center_db = float(np.mean(rel_db[center]))
    bg_db = float(np.mean(rel_db[bg_lat]))

    return {
        "f0_mhz": f0_hz / 1e6,
        "dx_mm": round(dx * 1e3, 6),
        "pts_per_lambda_min": round((c_in / f0_hz) / dx, 2),
        "cfl": cfl,
        "grid_shape": [nz, nx],
        "inclusion_radius_mm": r_mm,
        "c_bg_m_s": c_bg,
        "c_inclusion_m_s": c_in,
        "left_edge_min_db": round(dip_left_db, 4),
        "right_edge_min_db": round(dip_right_db, 4),
        "edge_shadow_dip_db": round(edge_shadow_dip_db, 4),
        "center_behind_inclusion_db": round(center_db, 4),
        "lateral_background_db": round(bg_db, 4),
    }


def compute_tier_b_fat_aberration() -> dict[str, Any]:
    """
    2D FDTD simulation of a focused beam (D = 12 mm, focus z = 18 mm) passing through
    an irregular 8–14 mm subcutaneous fat layer (c = 1450 m/s) vs uniform muscle (1580 m/s).
    """
    f0_hz = 2.5e6
    dx = 0.065e-3
    nx, nz = 360, 390
    xs_mm = (np.arange(nx) - 0.5 * (nx - 1)) * dx * 1e3
    zs_mm = np.arange(nz) * dx * 1e3
    X, Z = np.meshgrid(xs_mm, zs_mm)

    c_mus, rho_mus = 1580.0, 1050.0
    c_fat, rho_fat = 1450.0, 950.0
    cfl = 0.32
    dt = cfl * dx / (c_mus * math.sqrt(2.0))
    t0 = 2.0 / f0_hz
    z_src = 24
    z_foc_mm = 20.0
    z_foc_idx = int(round(z_foc_mm / (dx * 1e3)))
    t_end = (z_foc_mm * 1e-3 / c_fat) + 4.5 / f0_hz
    n_steps = int(math.ceil(t_end / dt))
    t_arr = (np.arange(n_steps) + 0.5) * dt

    # Electronic focusing delays across D = 12.0 mm Hann-apodized aperture
    ap_half_mm = 6.0
    u_ap = xs_mm / (2.0 * ap_half_mm)
    w_ap = hann_window(u_ap)
    d_foc_m = np.sqrt((xs_mm * 1e-3) ** 2 + ((z_foc_mm - z_src * dx * 1e3) * 1e-3) ** 2)
    r_max_m = float(np.max(d_foc_m[w_ap > 0]))
    delays_s = (r_max_m - d_foc_m) / c_mus

    # Precompute per-element delayed source matrix (only non-zero aperture columns)
    active_cols = np.where(w_ap > 0.0)[0]
    src_mat = np.zeros((n_steps, len(active_cols)), dtype=np.float64)
    for j, col in enumerate(active_cols):
        src_mat[:, j] = 0.5 * w_ap[col] * ricker_or_gabor_pulse(
            t_arr - delays_s[col], f0_hz, t0, n_cycles=2.0
        )

    def src_fn(px: np.ndarray, pz: np.ndarray, _t_now: float, _dt: float) -> None:
        idx = int(round(_t_now / _dt - 0.5))
        if 0 <= idx < n_steps:
            vals = src_mat[idx]
            px[z_src, active_cols] += vals
            pz[z_src, active_cols] += vals

    # Irregular 8-14 mm subcutaneous fat layer with realistic undulating lobular interface
    z_fat_top_mm = 2.0
    z_fat_bot_mm = 13.0 - 2.1 * np.cos(2.0 * math.pi * X / 6.5) + 0.9 * np.sin(2.0 * math.pi * X / 3.8)
    # Soft 1-cell transition to prevent stair-step diffraction artifacts
    in_fat_top = np.clip((Z - z_fat_top_mm) / (dx * 1e3), 0.0, 1.0)
    in_fat_bot = np.clip((z_fat_bot_mm - Z) / (dx * 1e3), 0.0, 1.0)
    fat_frac = in_fat_top * in_fat_bot
    rho_ab = rho_mus + (rho_fat - rho_mus) * fat_frac
    c_ab = c_mus + (c_fat - c_mus) * fat_frac

    rms2_unif = np.zeros(nx, dtype=np.float64)
    rms2_ab = np.zeros(nx, dtype=np.float64)
    run_fdtd_2d(
        np.full((nz, nx), rho_mus), np.full((nz, nx), c_mus), dx, dt, n_steps, src_fn,
        record_fn=lambda _n, _t, p: rms2_unif.__iadd__(p[z_foc_idx, :] ** 2),
    )
    run_fdtd_2d(
        rho_ab, c_ab, dx, dt, n_steps, src_fn,
        record_fn=lambda _n, _t, p: rms2_ab.__iadd__(p[z_foc_idx, :] ** 2),
    )

    prof_unif = np.sqrt(rms2_unif / n_steps)
    prof_ab = np.sqrt(rms2_ab / n_steps)
    fwhm_unif_mm = measure_fwhm(xs_mm, prof_unif, 0.5)
    fwhm_ab_mm = measure_fwhm(xs_mm, prof_ab, 0.5)
    peak_loss_db = 20.0 * math.log10(max(float(np.max(prof_ab)), 1e-12) / max(float(np.max(prof_unif)), 1e-12))

    # Measure thickness stats across active aperture
    bot_1d = z_fat_bot_mm[0, active_cols]
    thick_min = float(np.min(bot_1d - z_fat_top_mm))
    thick_max = float(np.max(bot_1d - z_fat_top_mm))

    return {
        "f0_mhz": f0_hz / 1e6,
        "dx_mm": round(dx * 1e3, 6),
        "pts_per_lambda_min": round((c_fat / f0_hz) / dx, 2),
        "cfl": cfl,
        "grid_shape": [nz, nx],
        "aperture_mm": 2.0 * ap_half_mm,
        "focus_depth_mm": z_foc_mm,
        "fat_thickness_min_mm": round(thick_min, 3),
        "fat_thickness_max_mm": round(thick_max, 3),
        "uniform_fwhm_mm": round(fwhm_unif_mm, 5),
        "aberrated_fwhm_mm": round(fwhm_ab_mm, 5),
        "broadening_ratio": round(fwhm_ab_mm / max(fwhm_unif_mm, 1e-9), 5),
        "focal_peak_pressure_loss_db": round(peak_loss_db, 4),
    }


def compute_tier_b_bone_shadow() -> dict[str, Any]:
    """
    2D FDTD simulation of a wide plane wave striking a 7 mm-thick, 14 mm-wide
    cortical bone slab (Z = 6.71 MRayl, c = 3515 m/s, alpha = 20 dB/cm/MHz)
    measuring clean shadow transmission drop behind bone and front-wall reflection.
    """
    m_mus = MEDIUM_TABLE["muscle"]
    m_bone = MEDIUM_TABLE["bone_cortex"]
    c_mus, rho_mus = m_mus["sound_speed_m_s"], m_mus["density_kg_m3"]
    c_bone, rho_bone = m_bone["sound_speed_m_s"], m_bone["density_kg_m3"]
    alpha_bone_db_cm_mhz = m_bone["atten_db_cm_mhz"]

    f0_hz = 2.5e6
    dx = 0.065e-3
    nx, nz = 360, 320
    xs_mm = (np.arange(nx) - 0.5 * (nx - 1)) * dx * 1e3
    zs_mm = np.arange(nz) * dx * 1e3
    X, Z = np.meshgrid(xs_mm, zs_mm)

    slab_w_mm = 15.0
    z_top_mm = 6.5
    z_bot_mm = 13.5  # 7.0 mm thick cortical bone slab
    slab = (np.abs(X) <= 0.5 * slab_w_mm) & (Z >= z_top_mm) & (Z <= z_bot_mm)

    rho_b = np.where(slab, rho_bone, rho_mus)
    c_b = np.where(slab, c_bone, c_mus)
    # Interior pressure damping matching alpha_Np_m: alpha_loss = 2 * c_bone * alpha_Np_m
    alpha_np_per_m = alpha_bone_db_cm_mhz * (f0_hz / 1e6) * 100.0 * DB_TO_NP
    alpha_loss = np.where(slab, 2.0 * c_bone * alpha_np_per_m, 0.0)

    cfl = 0.32
    dt_bone = cfl * dx / (c_bone * math.sqrt(2.0))
    t0 = 2.0 / f0_hz
    t_end = (18.5e-3 / c_mus) + 3.0 / f0_hz
    n_steps = int(math.ceil(t_end / dt_bone))
    t_arr = (np.arange(n_steps) + 0.5) * dt_bone
    pulse = ricker_or_gabor_pulse(t_arr, f0_hz, t0, n_cycles=2.0)

    src_mask = np.abs(xs_mm) <= 8.5
    win = np.zeros(nx, dtype=np.float64)
    win[src_mask] = tukey_window(int(np.sum(src_mask)), alpha=0.25)
    z_src = 26
    z_rx_refl = 56
    z_sh_lo = int(round(14.6 / (dx * 1e3)))
    z_sh_hi = int(round(16.6 / (dx * 1e3)))
    center_cols = np.abs(xs_mm) <= 2.5

    def src_fn(px: np.ndarray, pz: np.ndarray, _t_now: float, _dt: float) -> None:
        idx = int(round(_t_now / _dt - 0.5))
        if 0 <= idx < n_steps:
            val = 0.5 * pulse[idx] * win
            px[z_src, :] += val
            pz[z_src, :] += val

    # Reference homogeneous muscle run (same dt_bone for exact subtraction)
    e_ref = 0.0
    sig_inc = np.zeros(n_steps, dtype=np.float64)
    sig_inc_top = np.zeros(n_steps, dtype=np.float64)
    z_top_idx = int(round(z_top_mm / (dx * 1e3))) - 2

    def rec_ref(n: int, _t: float, p: np.ndarray) -> None:
        nonlocal e_ref
        sl = p[z_sh_lo:z_sh_hi, center_cols]
        e_ref += float(np.mean(sl * sl))
        sig_inc[n] = float(np.mean(p[z_rx_refl, center_cols]))
        sig_inc_top[n] = float(np.mean(p[z_top_idx, center_cols]))

    e_bone = 0.0
    sig_tot = np.zeros(n_steps, dtype=np.float64)

    def rec_bone(n: int, _t: float, p: np.ndarray) -> None:
        nonlocal e_bone
        sl = p[z_sh_lo:z_sh_hi, center_cols]
        e_bone += float(np.mean(sl * sl))
        sig_tot[n] = float(np.mean(p[z_rx_refl, center_cols]))

    run_fdtd_2d(np.full((nz, nx), rho_mus), np.full((nz, nx), c_mus), dx, dt_bone, n_steps, src_fn, record_fn=rec_ref)
    run_fdtd_2d(rho_b, c_b, dx, dt_bone, n_steps, src_fn, alpha_loss=alpha_loss, record_fn=rec_bone)

    rms_ref = math.sqrt(e_ref / n_steps)
    rms_bone = math.sqrt(e_bone / n_steps)
    shadow_drop_db = 20.0 * math.log10(max(rms_ref, 1e-18) / max(rms_bone, 1e-18))

    # Front-wall reflection amplitude ratio
    sig_refl = sig_tot - sig_inc
    rp_front = float(np.max(np.abs(hilbert(sig_refl))) / max(float(np.max(np.abs(hilbert(sig_inc_top)))), 1e-18))

    # Analytical one-way slab transmission drop: 2 interface intensity losses + bulk attenuation
    z1 = rho_mus * c_mus
    z2 = rho_bone * c_bone
    ti_both_db = -20.0 * math.log10((4.0 * z1 * z2) / ((z1 + z2) ** 2))
    bulk_atten_db = alpha_bone_db_cm_mhz * (f0_hz / 1e6) * ((z_bot_mm - z_top_mm) * 0.1)
    theo_one_way_drop_db = ti_both_db + bulk_atten_db

    return {
        "f0_mhz": f0_hz / 1e6,
        "dx_mm": round(dx * 1e3, 6),
        "pts_per_lambda_min": round((c_mus / f0_hz) / dx, 2),
        "cfl": cfl,
        "grid_shape": [nz, nx],
        "slab_width_mm": slab_w_mm,
        "slab_thickness_mm": z_bot_mm - z_top_mm,
        "bone_shadow_drop_db": round(shadow_drop_db, 4),
        "round_trip_shadow_equiv_db": round(2.0 * shadow_drop_db, 4),
        "analytical_one_way_drop_db": round(theo_one_way_drop_db, 4),
        "front_wall_rp_fdtd": round(rp_front, 5),
        "front_wall_rp_analytical_lossless": round(abs((z2 - z1) / (z2 + z1)), 5),
    }


def main() -> None:
    t_total0 = time.perf_counter()

    # Tier A
    t_a0 = time.perf_counter()
    print("[Tier A] Computing 3D Rayleigh-Sommerfeld PSF vs depth...")
    psf_vs_depth = compute_tier_a_psf_vs_depth()
    print("[Tier A] Computing Rayleigh vs K-distributed speckle & 1/3/5/7-angle compounding...")
    speckle, compounding = compute_tier_a_speckle_and_compounding()
    print("[Tier A] Computing anechoic cyst contrast, CNR & posterior enhancement...")
    cyst = compute_tier_a_cyst_and_enhancement()
    print("[Tier A] Computing attenuation slope, fc(z) downshift & pulse broadening...")
    attenuation = compute_tier_a_attenuation_and_downshift()
    print("[Tier A] Computing fibre-tilt specular/backscatter anisotropy...")
    anisotropy = compute_tier_a_anisotropy()
    tier_a_sec = time.perf_counter() - t_a0
    print(f"[Tier A] Done in {tier_a_sec:.2f} s")

    # Tier B
    t_b0 = time.perf_counter()
    print("[Tier B] Computing 2D FDTD planar Fresnel reflection/transmission...")
    fresnel = compute_tier_b_fresnel()
    print("[Tier B] Computing 2D FDTD multi-bounce reverberations...")
    reverberation = compute_tier_b_reverberation()
    print("[Tier B] Computing 2D FDTD curved cyst/vessel Snell edge shadow...")
    snell = compute_tier_b_snell_edge_shadow()
    print("[Tier B] Computing 2D FDTD subcutaneous fat phase aberration...")
    aberration = compute_tier_b_fat_aberration()
    print("[Tier B] Computing 2D FDTD cortical bone clean shadow drop...")
    bone_shadow = compute_tier_b_bone_shadow()
    tier_b_sec = time.perf_counter() - t_b0
    print(f"[Tier B] Done in {tier_b_sec:.2f} s")

    total_sec = time.perf_counter() - t_total0
    oracle = {
        "schema_version": "1.0.0",
        "generated_by": "scripts/reference_physics_solvers.py",
        "runtime_seconds": {
            "tier_a": round(tier_a_sec, 3),
            "tier_b": round(tier_b_sec, 3),
            "total": round(total_sec, 3),
        },
        "reference_media": MEDIUM_TABLE,
        "transducers": TRANSDUCERS,
        "tier_a_rayleigh_sommerfeld": {
            "description": "3D frequency-domain Rayleigh-Sommerfeld multi-element pulse-echo linear-systems solver (Field-II / MUST equivalent)",
            "psf_vs_depth": psf_vs_depth,
            "speckle": speckle,
            "spatial_compounding": compounding,
            "anechoic_cyst": cyst,
            "attenuation_and_downshift": attenuation,
            "anisotropy": anisotropy,
        },
        "tier_b_fdtd_2d": {
            "description": "2D coupled first-order Yee staggered-grid lossy linear acoustic FDTD solver with 12-cell Berenger split-field PML",
            "pml_cells": 12,
            "fresnel": fresnel,
            "reverberation": reverberation,
            "snell_edge_shadow": snell,
            "fat_aberration": aberration,
            "bone_shadow": bone_shadow,
        },
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(oracle, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size} bytes) in {total_sec:.2f} s total.")


if __name__ == "__main__":
    main()
