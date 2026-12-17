"""Shared path, tool, and provenance configuration for SonoBody v4.0 asset pipelines.

All scripts resolve paths relative to the repository root and honor environment
overrides so no machine-specific home paths or virtualenvs are hardcoded:
  - SONOBODY_BLEND_PATH
  - SONOBODY_CACHE_DIR
  - SONOBODY_PYTHON
  - SONOBODY_BLENDER
  - SONOBODY_GLTFPACK
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

PIPE_DIR: Path = Path(__file__).resolve().parent
ROOT: Path = PIPE_DIR.parent
CACHE_DIR: Path = Path(os.environ.get('SONOBODY_CACHE_DIR', str(ROOT / '.cache'))).expanduser().resolve()
MODELS_DIR: Path = ROOT / 'public' / 'models'
TESTS_ANATOMY_DIR: Path = ROOT / 'tests' / 'anatomy'
PROVENANCE_PATH: Path = PIPE_DIR / 'provenance.json'
MASTER_ID_MAP_PATH: Path = PIPE_DIR / 'master_id_map.json'
REVIEWED_CALIBRE_PATH: Path = PIPE_DIR / 'reviewed_calibre_profiles.json'
GRAPH_V4_PATH: Path = MODELS_DIR / 'anatomical_graph_v4.json'
NEUROVASCULAR_CURVES_PATH: Path = MODELS_DIR / 'neurovascular_curves_v5.json'
PRESETS_MANIFEST_PATH: Path = ROOT / 'src' / 'education' / 'presets_manifest.json'
POD_PRESETS_MANIFEST_PATH: Path = MODELS_DIR / 'presets_manifest.json'

# Minimal geometry survival radius floor ONLY for GLB display mesh triangles
# (prevents -vp 16 quantization / decimation collapse without altering physical radii).
MIN_MESH_R_MM = 0.28
MIN_MESH_R_M = MIN_MESH_R_MM * 0.001

STARTUP_BLEND_SHA256 = '9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd'
STARTUP_BLEND_SIZE = 306838281
Z_ANATOMY_ATTRIBUTION = 'Z-Anatomy (Startup.blend, CC-BY-SA-4.0 / GPLv3 source asset)'

# v5.1: All six pods share midline X=0.000 so asymmetric viscera/brain remain in true
# bilateral anatomical coordinates (no mirrored X sign-flip on left/right side switch).
POD_SPECS = {
    'head_face': {
        'stem': 'head_face_v1',
        'origin_blender': [0.000, 0.000, 1.565],
        'pod_world_offset': [0.000, 0.565, 0.000],
    },
    'neck_bp': {
        'stem': 'neck_bp_v1',
        'origin_blender': [0.000, 0.005, 1.410],
        'pod_world_offset': [0.000, 0.410, -0.005],
    },
    'thorax_abd': {
        'stem': 'thorax_abd_v1',
        'origin_blender': [0.000, -0.020, 1.150],
        'pod_world_offset': [0.000, 0.150, 0.020],
    },
    'spine_pain': {
        'stem': 'spine_pain_v1',
        'origin_blender': [0.000, 0.040, 0.960],
        'pod_world_offset': [0.000, -0.040, -0.040],
    },
    'hip': {
        'stem': 'hip_v2',
        'origin_blender': [0.000, 0.002, 0.865],
        'pod_world_offset': [0.000, -0.135, -0.002],
    },
    'lower_limb': {
        'stem': 'lower_limb_v1',
        'origin_blender': [0.000, 0.025, 0.380],
        'pod_world_offset': [0.000, -0.620, -0.025],
    },
    'upper_limb': {
        'stem': 'upper_limb_v1',
        'origin_blender': [0.000, 0.025, 0.960],
        'pod_world_offset': [0.000, -0.040, -0.025],
    },
}


def resolve_blend_path(must_exist: bool = False) -> Path:
    """Resolve Z-Anatomy Startup.blend without hardcoding user home directories."""
    env = os.environ.get('SONOBODY_BLEND_PATH')
    candidates = []
    if env:
        candidates.append(Path(env).expanduser())
    candidates.extend([
        CACHE_DIR / 'z_anatomy' / 'Z-Anatomy' / 'Startup.blend',
        ROOT / '.cache' / 'Z-Anatomy' / 'Startup.blend',
        ROOT.parent / 'hip-3d-sonoanatomy' / '.cache' / 'z_anatomy' / 'Z-Anatomy' / 'Startup.blend',
        ROOT.parent.parent / 'hip-3d-sonoanatomy' / '.cache' / 'z_anatomy' / 'Z-Anatomy' / 'Startup.blend',
        Path.home() / 'hip-3d-sonoanatomy' / '.cache' / 'z_anatomy' / 'Z-Anatomy' / 'Startup.blend',
    ])
    for cand in candidates:
        if cand.exists():
            return cand.resolve()
    if must_exist:
        raise FileNotFoundError(
            'Could not locate Z-Anatomy Startup.blend. Set SONOBODY_BLEND_PATH to its path.'
        )
    return candidates[0]


def resolve_gltfpack() -> Path:
    env = os.environ.get('SONOBODY_GLTFPACK')
    if env:
        return Path(env).expanduser().resolve()
    local = ROOT / 'node_modules' / '.bin' / 'gltfpack'
    return local


def resolve_blender() -> str:
    return os.environ.get('SONOBODY_BLENDER', 'blender')


def resolve_python() -> str:
    return os.environ.get('SONOBODY_PYTHON', sys.executable)


def pod_raw_glb_path(pod: str) -> Path:
    stem = POD_SPECS[pod]['stem']
    return CACHE_DIR / f'{stem}_raw.glb'


def pod_packed_glb_path(pod: str) -> Path:
    stem = POD_SPECS[pod]['stem']
    return MODELS_DIR / f'{stem}.glb'


def pod_manifest_path(pod: str) -> Path:
    stem = POD_SPECS[pod]['stem']
    return MODELS_DIR / f'{stem}_manifest.json'


def blender_to_three(pt, origin_blender) -> list[float]:
    dx = float(pt[0]) - float(origin_blender[0])
    dy = float(pt[1]) - float(origin_blender[1])
    dz = float(pt[2]) - float(origin_blender[2])
    return [dx, dz, -dy]


def origin_master_mm(pod: str) -> list[float]:
    orig = POD_SPECS[pod]['origin_blender']
    return [round(float(orig[0]) * 1000.0, 4), round(float(orig[1]) * 1000.0, 4), round(float(orig[2]) * 1000.0, 4)]


def master_mm_to_pod_local_m(pt_mm, pod: str) -> list[float]:
    orig = POD_SPECS[pod]['origin_blender']
    pt_m = [float(pt_mm[0]) * 0.001, float(pt_mm[1]) * 0.001, float(pt_mm[2]) * 0.001]
    return blender_to_three(pt_m, orig)


def pod_local_m_to_master_mm(pt_local, pod: str) -> list[float]:
    orig = POD_SPECS[pod]['origin_blender']
    bx = (float(pt_local[0]) + float(orig[0])) * 1000.0
    by = (-float(pt_local[2]) + float(orig[1])) * 1000.0
    bz = (float(pt_local[1]) + float(orig[2])) * 1000.0
    return [bx, by, bz]


BLEND_PATH: Optional[str] = str(resolve_blend_path(must_exist=False))
