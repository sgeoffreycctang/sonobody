#!/usr/bin/env python3
"""Workstation helper for downloading TCIA Healthy-Total-Body-CTs Subject 003 (CC BY 4.0).

Cloud VM egress IPs are frequently blocked or throttled by TCIA / NBIA endpoints.
Run this script from a workstation (or non-blocked network) to download Subject 003
from The Cancer Imaging Archive `Healthy-Total-Body-CTs` collection via the NBIA
REST API v4 (or fallback manifest / TCIA Data Retriever guidance).

License: Creative Commons Attribution 4.0 International (CC BY 4.0).
Citation: Check https://www.cancerimagingarchive.net/collection/healthy-total-body-cts/
for the exact current citation block before publication.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

COLLECTION = "Healthy-Total-Body-CTs"
SUBJECT_ID = "003"
NBIA_BASE = "https://services.cancerimagingarchive.net/nbia-api/services/v1"
TCIA_PORTAL_URL = "https://www.cancerimagingarchive.net/collection/healthy-total-body-cts/"
LICENSE = "CC BY 4.0"


def nbia_get_json(endpoint: str, params: dict[str, str], timeout: int = 30) -> list[dict]:
    qs = urllib.parse.urlencode(params)
    url = f"{NBIA_BASE}/{endpoint}?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "SonoBody-TCIA-Helper/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw) if raw.strip() else []


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_subject_series(patient_id_hint: str) -> list[dict]:
    """Query NBIA for series matching Healthy-Total-Body-CTs Subject 003."""
    patients = nbia_get_json("getPatient", {"Collection": COLLECTION})
    matched_ids = [
        p["PatientId"]
        for p in patients
        if patient_id_hint in str(p.get("PatientId", ""))
    ]
    if not matched_ids:
        # Try exact fallback patterns common on TCIA
        candidates = [patient_id_hint, f"sub-{patient_id_hint}", f"Subject_{patient_id_hint}", f"CT_{patient_id_hint}"]
        matched_ids = [p["PatientId"] for p in patients if p.get("PatientId") in candidates]
    series_out: list[dict] = []
    for pid in sorted(set(matched_ids)):
        series = nbia_get_json("getSeries", {"Collection": COLLECTION, "PatientID": pid})
        series_out.extend(series)
    return series_out


def download_series_zip(series_uid: str, out_zip: Path, timeout: int = 600) -> int:
    qs = urllib.parse.urlencode({"SeriesInstanceUID": series_uid})
    url = f"{NBIA_BASE}/getImage?{qs}"
    req = urllib.request.Request(url, headers={"User-Agent": "SonoBody-TCIA-Helper/1.0"})
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp, out_zip.open("wb") as f:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description="Download TCIA Healthy-Total-Body-CTs Subject 003 (CC BY 4.0).")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(".cache/tcia_healthy_total_body_ct_003"),
        help="Output directory for DICOM series ZIPs and provenance manifest.",
    )
    parser.add_argument("--patient-hint", default=SUBJECT_ID, help="Substring matching Subject 003 PatientID.")
    parser.add_argument("--list-only", action="store_true", help="List matching series without downloading ZIPs.")
    args = parser.parse_args()

    print(f"Collection: {COLLECTION} | Subject hint: {args.patient_hint} | License: {LICENSE}")
    print(f"Portal: {TCIA_PORTAL_URL}")

    try:
        series = resolve_subject_series(args.patient_hint)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(
            f"\nERROR: Unable to reach TCIA NBIA API from this network ({exc}).\n"
            "This is expected inside some cloud VMs. On a workstation:\n"
            f"  1. Visit {TCIA_PORTAL_URL}\n"
            "  2. Download the `.tcia` manifest for Subject 003 (CT + TotalSegmentator/segmentations if included).\n"
            "  3. Open with NBIA Data Retriever, or re-run this script on your workstation:\n"
            "       python3 scripts/fetch_tcia_female_ct_003.py --out-dir ./tcia_female_003\n"
            "  4. Verify SHA-256 digests and upload archive to Drive `SonoBody_3D_Sources/Female_3D_Sources`.",
            file=sys.stderr,
        )
        return 2

    if not series:
        print(f"No series found matching PatientID containing '{args.patient_hint}'.", file=sys.stderr)
        return 1

    print(f"Found {len(series)} series:")
    manifest_items = []
    for s in series:
        uid = s.get("SeriesInstanceUID", "")
        pid = s.get("PatientID", "")
        mod = s.get("Modality", "")
        desc = s.get("SeriesDescription", "")
        cnt = s.get("ImageCount", 0)
        print(f"  [{mod}] {pid} | images={cnt} | {desc} | UID={uid}")
        if args.list_only:
            manifest_items.append({"patient_id": pid, "modality": mod, "description": desc, "image_count": cnt, "series_uid": uid})
            continue
        out_zip = args.out_dir / f"{pid}_{mod}_{uid[-8:]}.zip"
        size_b = download_series_zip(uid, out_zip)
        sha = sha256_file(out_zip)
        print(f"    -> saved {out_zip} ({size_b:,} B, sha256={sha[:16]}...)")
        manifest_items.append({
            "patient_id": pid,
            "modality": mod,
            "description": desc,
            "image_count": cnt,
            "series_uid": uid,
            "zip_file": out_zip.name,
            "size_bytes": size_b,
            "sha256": sha,
            "license": LICENSE,
        })

    args.out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out_dir / "TCIA_SUBJECT_003_MANIFEST.json"
    manifest_path.write_text(json.dumps({
        "collection": COLLECTION,
        "portal_url": TCIA_PORTAL_URL,
        "license": LICENSE,
        "subject_hint": args.patient_hint,
        "list_only": args.list_only,
        "series": manifest_items,
    }, indent=2) + "\n")
    print(f"Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
