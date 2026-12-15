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
GRAPH_V4_PATH: Path = MODELS_DIR / 'anatomical_graph_v4.json'
PRESETS_MANIFEST_PATH: Path = ROOT / 'src' / 'education' / 'presets_manifest.json'

STARTUP_BLEND_SHA256 = '9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd'
STARTUP_BLEND_SIZE = 306838281
Z_ANATOMY_ATTRIBUTION = 'Z-Anatomy (Startup.blend, CC-BY-SA-4.0 / GPLv3 source asset)'

POD_SPECS = {
    'head_face': {
        'stem': 'head_face_v1',
        'origin_blender': [-0.015, 0.000, 1.565],
        'pod_world_offset': [-0.015, 0.565, 0.000],
    },
    'neck_bp': {
        'stem': 'neck_bp_v1',
        'origin_blender': [-0.085, 0.005, 1.410],
        'pod_world_offset': [-0.085, 0.410, -0.005],
    },
    'thorax_abd': {
        'stem': 'thorax_abd_v1',
        'origin_blender': [-0.065, -0.020, 1.150],
        'pod_world_offset': [-0.065, 0.150, 0.020],
    },
    'spine_pain': {
        'stem': 'spine_pain_v1',
        'origin_blender': [0.000, 0.040, 0.960],
        'pod_world_offset': [0.000, -0.040, -0.040],
    },
    'hip': {
        'stem': 'hip_v2',
        'origin_blender': [-0.082, 0.002, 0.865],
        'pod_world_offset': [-0.082, -0.135, -0.002],
    },
    'lower_limb': {
        'stem': 'lower_limb_v1',
        'origin_blender': [-0.078, 0.025, 0.380],
        'pod_world_offset': [-0.078, -0.620, -0.025],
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


BLEND_PATH: Optional[str] = str(resolve_blend_path(must_exist=False))
