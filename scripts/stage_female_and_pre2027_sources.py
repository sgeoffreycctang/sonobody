#!/usr/bin/env python3
"""Drive-first staging & SHA-256 verifier for Pre-2027 Z-Anatomy & Female 3D sources.

Downloads and verifies:
  - `Pre2027_ZAnatomy_Dec2026` (Drive folder 1ep_ihBJP7xarwjkE2e42LSxogvB_IZs3)
    -> `.cache/z_anatomy_pre2027_dec2026/`
  - `Female_3D_Sources` (Drive folder 1J3MD0QYBdRRLJ6yEI0LYZS2aAfuTCjzE)
    -> `.cache/female_3d_sources/`

Parent Drive folder: `SonoBody_3D_Sources` (1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2).
Never commits `.cache/` artifacts to git.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache"

PARENT_DRIVE_FOLDER_ID = "1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2"

GROUPS: dict[str, dict[str, object]] = {
    "pre2027": {
        "folder_name": "Pre2027_ZAnatomy_Dec2026",
        "drive_folder_id": "1ep_ihBJP7xarwjkE2e42LSxogvB_IZs3",
        "local_dir": CACHE_DIR / "z_anatomy_pre2027_dec2026",
        "files": {
            "Z-Anatomy.zip": {
                "drive_id": "1gBhcVFBbUUqc6F3lv9o5ybfJGtoLoI-6",
                "size_bytes": 86734957,
                "sha256": "e029688545627bd0214b269e1063143abb580aad72b2c2445d6d8a9a0d9da736",
                "fallback_url": "https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/9a4ec0a/Z-Anatomy.zip",
            },
            "Z-Biomechanics.7z": {
                "drive_id": "1bXLiWkH9JLlQjrXMpfncu7BbY3JlOXMc",
                "size_bytes": 21644942,
                "sha256": "0a74b2fa3c47db925b06241fa38c89b0811e58a78ee28ec440cd460e279cf22b",
                "fallback_url": "https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/9a4ec0a/Z-Biomechanics.7z",
            },
            "TA2.csv": {
                "drive_id": "1onZMINqmP1VHfIs165h5ooYzSs11zjFD",
                "size_bytes": 1510396,
                "sha256": "0f9092a328b27dcd15d696d9f9a4087deb229a1aad21b75876657622de835974",
                "fallback_url": "https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/eac6a02/TA2.csv",
            },
            "Z-Anatomy_Blender-addons_main_pre2027.tar.gz": {
                "drive_id": "1mh16M02qm_huDmLXp1Jp4TQEUGV3cBP-",
                "size_bytes": 5039973,
                "sha256": "0462384f9e455d9fd4c8045ac8a4c44a2270d91a839f7e75bcaa7dc58c440fe3",
                "fallback_url": "https://codeload.github.com/Z-Anatomy/Blender-addons/tar.gz/refs/heads/main",
            },
            "Z_LICENSE_pre2027_snapshot.txt": {
                "drive_id": "1sOxRyYPAnqWyUcthYnoJ7jNpSbfDsXH1",
                "size_bytes": 2767,
                "sha256": "f461410aaaa55bff70435154eb474eec0d39484aa84d9f8a533e7820296138e8",
                "fallback_url": "https://docs.google.com/document/d/1peWW_7IiVgTTAwcI_auv38YSJ6qGWRuTMxzzhkRpXIk/export?format=txt",
            },
            "License_eac6a02.txt": {
                "drive_id": "1ofG8iU_WrmSt84gJMm2BMUtrwlDdqpUn",
                "size_bytes": 463,
                "sha256": "5f69a4cd7087f9f254eea2ba65240f21b2d99d1abf46939608f916980ef1a1fe",
                "fallback_url": "https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/eac6a02/License.txt",
            },
            "PRE2027_PROVENANCE_LOCK.json": {
                "drive_id": "1-ucTMmfPSC9mCwBfQnlfrBOk4wPf79xj",
                "size_bytes": None,
                "sha256": None,
                "fallback_url": None,
            },
        },
    },
    "female": {
        "folder_name": "Female_3D_Sources",
        "drive_folder_id": "1J3MD0QYBdRRLJ6yEI0LYZS2aAfuTCjzE",
        "local_dir": CACHE_DIR / "female_3d_sources",
        "files": {
            "3d-vh-f-united.glb": {
                "drive_id": "1YF72bFQd7EnNAFNDk1YYWFrVD4_fDilN",
                "size_bytes": 212018848,
                "sha256": "2414d039747bc5895344b39bba9a8c0316a1d35a737dfebe1b3dadf8c3839a60",
                "fallback_url": "https://cdn.humanatlas.io/digital-objects/ref-organ/united-female/v1.7/assets/3d-vh-f-united.glb",
            },
            "hra_v2_2_female_41_organs_and_crosswalks.tar.gz": {
                "drive_id": "1VPCPwZGoYp6FnRzuKSL43Ggnz1vVOtGH",
                "size_bytes": 100408115,
                "sha256": "52a26e65dec581f50171ab685c5b5fc21e5b6de28b441945e1b6d419a9068c3a",
                "fallback_url": None,
            },
            "hra_v2_2_graph.json": {
                "drive_id": "1dDYuOf6_xCiMuPmoXMjYR8W-UJcIWKag",
                "size_bytes": 18043,
                "sha256": "770c8205aa5e58a3202369a1350cc9fa292fc8d2aad8122ac1579da787712087",
                "fallback_url": "https://cdn.humanatlas.io/digital-objects/collection/hra/v2.2/graph.json",
            },
            "isa_BP3D_4.0_obj_99.zip": {
                "drive_id": "15UZnR5tvJglTah3BsUkiHclaEpzmkRVZ",
                "size_bytes": 142717267,
                "sha256": "ac7d9ab0b3d75b4c75445f0f39e3782f309bbb321d2191f449773107ae504793",
                "fallback_url": "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/isa_BP3D_4.0_obj_99.zip",
            },
            "partof_BP3D_4.0_obj_99.zip": {
                "drive_id": "1iMFtoUx8R9aQGEEQIFDUKbCwCKmwABCA",
                "size_bytes": 64785437,
                "sha256": "1fba9424c85fafa28ccebf939fd4a6b36cce216f51ae5936f790b0419cccee11",
                "fallback_url": "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/partof_BP3D_4.0_obj_99.zip",
            },
            "bodyparts3d_lic.html": {
                "drive_id": "1E2JLijskSaznqIiA9hZm0rzk3fLdZiSt",
                "size_bytes": 14694,
                "sha256": "923c86aebc1fa1d32b1b88eaca14c2c570f6b4cf7583b09c446ce27bf9edab05",
                "fallback_url": "https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html",
            },
            "female_skin_envelopes.tar.gz": {
                "drive_id": "1zhIzo741eGD__hVr-gAEai3lt8s9-aD8",
                "size_bytes": 10106308,
                "sha256": "5c452c37b4182b6782c1d913e60d6ef6f7def1a4fadc4e37207e0d01a65e6ec8",
                "fallback_url": None,
            },
            "FEMALE_3D_PROVENANCE_MANIFEST.json": {
                "drive_id": "18wEPD0e7hgvebSaxrWIP1n-65tA0ajib",
                "size_bytes": None,
                "sha256": None,
                "fallback_url": None,
            },
        },
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def gdrive_ready() -> bool:
    if not shutil.which("gdrive"):
        return False
    res = subprocess.run(["gdrive", "auth", "status"], capture_output=True, text=True, check=False)
    return res.returncode == 0 and "Logged in" in (res.stdout + res.stderr)


def verify_file(path: Path, exp_size: int | None, exp_sha: str | None) -> tuple[bool, str]:
    if not path.is_file() or path.stat().st_size == 0:
        return False, "missing"
    if exp_size is not None and path.stat().st_size != exp_size:
        return False, f"size_mismatch:{path.stat().st_size}!={exp_size}"
    digest = sha256_file(path)
    if exp_sha is not None and digest != exp_sha:
        return False, f"sha256_mismatch:{digest}"
    return True, digest


def download_from_drive(file_id: str, out_path: Path) -> bool:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["gdrive", "readonly", "download", file_id, "--out", str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and out_path.is_file()


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage & verify Pre-2027 Z-Anatomy and Female 3D sources.")
    parser.add_argument("--group", choices=("all", "pre2027", "female"), default="all")
    parser.add_argument("--extract", action="store_true", help="Extract HRA organs and skin envelope tarballs.")
    args = parser.parse_args()

    selected = list(GROUPS.keys()) if args.group == "all" else [args.group]
    can_drive: bool | None = None
    verified = []
    downloaded = []
    failed = []

    for gkey in selected:
        gcfg = GROUPS[gkey]
        local_dir = Path(gcfg["local_dir"])  # type: ignore[arg-type]
        local_dir.mkdir(parents=True, exist_ok=True)
        files: dict[str, dict[str, object]] = gcfg["files"]  # type: ignore[assignment]
        for name, spec in files.items():
            path = local_dir / name
            exp_size = spec["size_bytes"]
            exp_sha = spec["sha256"]
            drive_id = str(spec["drive_id"])
            fb_url = spec["fallback_url"]

            ok, info = verify_file(
                path,
                int(exp_size) if exp_size is not None else None,
                str(exp_sha) if exp_sha is not None else None,
            )
            if not ok:
                if can_drive is None:
                    can_drive = gdrive_ready()
                if path.exists():
                    path.unlink()
                source_used = None
                if can_drive and download_from_drive(drive_id, path):
                    source_used = "google_drive"
                elif fb_url:
                    urllib.request.urlretrieve(str(fb_url), str(path))
                    source_used = "url_fallback"
                ok, info = verify_file(
                    path,
                    int(exp_size) if exp_size is not None else None,
                    str(exp_sha) if exp_sha is not None else None,
                )
                if not ok:
                    failed.append({"group": gkey, "file": name, "reason": info})
                    continue
                downloaded.append({"group": gkey, "file": name, "source": source_used})
            verified.append({"group": gkey, "file": name, "sha256": info, "size_bytes": path.stat().st_size})

        if args.extract and gkey == "female" and not failed:
            for tname in ("hra_v2_2_female_41_organs_and_crosswalks.tar.gz", "female_skin_envelopes.tar.gz"):
                tp = local_dir / tname
                if tp.is_file():
                    with tarfile.open(tp, "r:gz") as tf:
                        tf.extractall(local_dir, filter="data")

    summary = {
        "status": "ok" if not failed else "error",
        "parentDriveFolderId": PARENT_DRIVE_FOLDER_ID,
        "groups": selected,
        "verifiedCount": len(verified),
        "downloadedCount": len(downloaded),
        "downloaded": downloaded,
        "failed": failed,
    }
    print(json.dumps(summary, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
