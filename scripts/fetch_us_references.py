#!/usr/bin/env python3
"""Stage and SHA-256-verify user-supplied clinical ultrasound reference scans.

Downloads missing or mismatched files from Google Drive folder
`SonoBody_US_Reference` (ID: 1XhRPi8mfLFab1dZjbFzMm9vaYx4UULVf) into
`.cache/us_reference/`. Never commits or bundles `.cache/us_reference/`.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF_DIR = ROOT / ".cache" / "us_reference"
DRIVE_FOLDER_ID = "1XhRPi8mfLFab1dZjbFzMm9vaYx4UULVf"
DRIVE_FOLDER_NAME = "SonoBody_US_Reference"

EXPECTED_FILES: dict[str, dict[str, object]] = {
    "isb_1.png": {
        "drive_id": "12CEqEQvpefGWINfke6xsWuUxdqTrPI6Z",
        "size_bytes": 346152,
        "sha256": "7b7b54d51780e620abf7a1d79b965b9008e293c6a1e6242cbeaf2327197819e9",
    },
    "isb_2.png": {
        "drive_id": "19UnaNtubA9fXV0J6Y4s1dufYKNhWIkyX",
        "size_bytes": 176173,
        "sha256": "320684bc2e4f19c66ad17e30304cd83e180b06435b9b5991fb3d1d924714bba3",
    },
    "isb_3.png": {
        "drive_id": "1yJlIidfM-qvrhtkAieySGOn5vfumQL_G",
        "size_bytes": 483731,
        "sha256": "75e8ad83c35d84bde4a6f64c8dc053b8142a2bca2e3117600669b33800c1f934",
    },
    "scb_1.png": {
        "drive_id": "1_CAxPdDuiDOHtE028rQSY2dqW6Y-J0Sn",
        "size_bytes": 727080,
        "sha256": "11fe04ff9a68f2ae7f28078c41ba7c4c8f254bf8733febf1f3a368215ea991dc",
    },
    "ijv_cca_1.png": {
        "drive_id": "1peb_gqmNTnbBeysmi14M8gFiiDiHhdD9",
        "size_bytes": 191682,
        "sha256": "87a7f6dcad3aac4525f55bc702598a4df74e688c384142c1449619534962b149",
    },
    "peng_conv_1.png": {
        "drive_id": "16f7VuF-8iqIhgotfTW7f_v_QZQ3xVXSE",
        "size_bytes": 465832,
        "sha256": "02d0c5f889a22d4305c309b59eba6c205f1c24b1441540c889d6ffc3eb42a33d",
    },
    "peng_conv_2.png": {
        "drive_id": "1oJiPIU3qXQk6yb5H5uRRW8Ivbqpb5BzI",
        "size_bytes": 118354,
        "sha256": "fa1685f4c4fe26e7595b09153ae1a2c167b6d0307e12e68f24383c1a0b0add68",
    },
    "peng_lin_1.png": {
        "drive_id": "1Te7nvWbl4clJFtXz-35RaRANLMc_W1YP",
        "size_bytes": 219134,
        "sha256": "203765399887146ce0fbd1467ab3190c5c5241c8f39d59d1656692d172d975e6",
    },
    "ficb_lin_1.png": {
        "drive_id": "1uQFOjJucqHeNU1igRiXC6spMsxOtp43Z",
        "size_bytes": 256289,
        "sha256": "31f2ec282f9de66023efaca778cb144c46a2043a8b8f71c50ea5a955ac1792aa",
    },
    "manifest.json": {
        "drive_id": "1qgqnGlQ9KHPf4l_AS1kld62qK4oDEeZZ",
        "size_bytes": 3350,
        "sha256": "40e56ef84346bbf383aa8615c8fb94d7482f619ae9c34d811edee4261ec5a039",
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_file(path: Path, expected_size: int, expected_sha256: str) -> tuple[bool, str]:
    if not path.is_file():
        return False, "missing"
    sz = path.stat().st_size
    if sz != expected_size:
        return False, f"size_mismatch:{sz}!={expected_size}"
    digest = sha256_file(path)
    if digest != expected_sha256:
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
        print(f"warn: gdrive download {file_id} -> {out_path.name} failed: {res.stderr.strip()}", file=sys.stderr)
        return False
    return out_path.is_file()


def main() -> int:
    REF_DIR.mkdir(parents=True, exist_ok=True)
    verified = []
    downloaded = []
    failed = []
    drive_checked = False
    can_drive = False

    for name, spec in EXPECTED_FILES.items():
        path = REF_DIR / name
        exp_size = int(spec["size_bytes"])
        exp_sha = str(spec["sha256"])
        drive_id = str(spec["drive_id"])

        ok, info = verify_file(path, exp_size, exp_sha)
        if not ok:
            if not drive_checked:
                can_drive = gdrive_ready()
                drive_checked = True
            if not can_drive:
                failed.append({"file": name, "reason": f"{info}; gdrive_unavailable"})
                continue
            if path.exists():
                path.unlink()
            print(f"Downloading {name} from Google Drive ({drive_id})...")
            if not download_from_drive(drive_id, path):
                failed.append({"file": name, "reason": "drive_download_failed"})
                continue
            ok, info = verify_file(path, exp_size, exp_sha)
            if not ok:
                failed.append({"file": name, "reason": f"post_download_{info}"})
                continue
            downloaded.append(name)
        verified.append({"file": name, "size_bytes": exp_size, "sha256": info, "drive_id": drive_id})

    summary = {
        "status": "ok" if not failed else "error",
        "driveFolderName": DRIVE_FOLDER_NAME,
        "driveFolderId": DRIVE_FOLDER_ID,
        "refDir": str(REF_DIR.resolve()),
        "verifiedCount": len(verified),
        "downloadedCount": len(downloaded),
        "downloaded": downloaded,
        "failed": failed,
    }
    print(json.dumps(summary, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
