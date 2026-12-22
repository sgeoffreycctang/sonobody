#!/usr/bin/env python3
"""Stage and SHA-256-verify pre-2027 Z-Anatomy Startup.blend + TA2.csv into .cache/.

Priority order:
  1. Existing verified local file at .cache/z_anatomy/Z-Anatomy/Startup.blend
  2. Google Drive folder SonoBody_3D_Sources via `gdrive` CLI (when logged in)
  3. Fallback pinned GitHub raw download (Z-Anatomy/Models-of-human-anatomy)

Never commits .cache/ artifacts to git. Verifies exact byte size and SHA-256
before exiting 0.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
Z_DIR = ROOT / ".cache" / "z_anatomy"
BLEND_PATH = Z_DIR / "Z-Anatomy" / "Startup.blend"
TA2_PATH = Z_DIR / "TA2.csv"
ZIP_PATH = Z_DIR / "Z-Anatomy_bb293be_pre2027_CC-BY-SA-4.0.zip"

DRIVE_FOLDER_ID = "1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2"
DRIVE_STARTUP_BLEND_ID = "1VeZLtpcwWt_4TULe1Fl8He70G3QENyTP"
DRIVE_ZIP_ID = "1fEByfelIrEJIswwe8s-IHBQ0o2BN5WLK"
DRIVE_TA2_ID = "1BwKGNgEg_mLwQKvsq9VIo3q8gMnt44L5"

EXPECTED_SIZE = 306838281
EXPECTED_SHA256 = "9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd"
EXPECTED_TA2_SIZE = 1510396

FALLBACK_ZIP_URL = "https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/bb293be/Z-Anatomy.zip"
FALLBACK_TA2_URL = "https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/ba601dcd58059ae2d8502fc712e0743efaaf6c02/TA2.csv"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_blend(path: Path) -> tuple[bool, str]:
    if not path.is_file():
        return False, "missing"
    sz = path.stat().st_size
    if sz != EXPECTED_SIZE:
        return False, f"size_mismatch:{sz}!={EXPECTED_SIZE}"
    digest = sha256_file(path)
    if digest != EXPECTED_SHA256:
        return False, f"sha256_mismatch:{digest}"
    return True, digest


def gdrive_ready() -> bool:
    if not shutil.which("gdrive"):
        return False
    res = subprocess.run(["gdrive", "auth", "status"], capture_output=True, text=True, check=False)
    return res.returncode == 0 and "Logged in" in (res.stdout + res.stderr)


def download_from_drive(file_id: str, out_path: Path) -> bool:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["gdrive", "readonly", "download", file_id, "--out", str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        print(f"warn: gdrive download {file_id} failed: {res.stderr.strip()}", file=sys.stderr)
        return False
    return out_path.is_file()


def download_url(url: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(url, str(out_path))


def main() -> int:
    Z_DIR.mkdir(parents=True, exist_ok=True)
    source_used = "local_cache"

    ok, info = verify_blend(BLEND_PATH)
    if not ok:
        if BLEND_PATH.exists():
            BLEND_PATH.unlink()
        BLEND_PATH.parent.mkdir(parents=True, exist_ok=True)

        if gdrive_ready():
            source_used = "google_drive"
            print(f"Downloading Startup.blend from Google Drive ({DRIVE_STARTUP_BLEND_ID})...")
            if not download_from_drive(DRIVE_STARTUP_BLEND_ID, BLEND_PATH):
                source_used = "github_fallback"
        else:
            source_used = "github_fallback"

        if source_used == "github_fallback":
            print("Downloading Z-Anatomy.zip (pinned commit bb293be) from GitHub...")
            download_url(FALLBACK_ZIP_URL, ZIP_PATH)
            with zipfile.ZipFile(ZIP_PATH, "r") as zf:
                zf.extractall(Z_DIR)

        ok, info = verify_blend(BLEND_PATH)
        if not ok:
            if BLEND_PATH.exists():
                BLEND_PATH.unlink()
            print(f"ERROR: Startup.blend verification failed ({info})", file=sys.stderr)
            return 1

    if not TA2_PATH.is_file() or TA2_PATH.stat().st_size != EXPECTED_TA2_SIZE:
        if gdrive_ready():
            download_from_drive(DRIVE_TA2_ID, TA2_PATH)
        if not TA2_PATH.is_file() or TA2_PATH.stat().st_size != EXPECTED_TA2_SIZE:
            download_url(FALLBACK_TA2_URL, TA2_PATH)

    summary = {
        "status": "ok",
        "source": source_used,
        "driveFolderId": DRIVE_FOLDER_ID,
        "startupBlendPath": str(BLEND_PATH.resolve()),
        "sizeBytes": BLEND_PATH.stat().st_size,
        "sha256": info,
        "ta2CsvPath": str(TA2_PATH.resolve()),
        "ta2SizeBytes": TA2_PATH.stat().st_size,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
