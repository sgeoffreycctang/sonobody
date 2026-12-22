"""CI topology gate for built regional pods across all 6 regions (including hip and explicit skin envelope audit).

Verifies for every non-skin structure:
  - 0 duplicate XYZ vertices creating welded non-manifold pinches
  - 0 degenerate triangles, 0 open edges, 0 non-manifold edges (raw and welded)
  - positive enclosed volume
  - component count within bounds
  - thin-sheet wall thickness and extents for fasciae/pleura/capsules
  - -vp 16 quantization safety (0 collapses into open/non-manifold/degenerate triangles)
And audits `skin` explicitly as an open outer envelope (non-degenerate, non-empty).
"""
import argparse
import json
import os
import re
import sys
import numpy as np
import trimesh

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PIPE_DIR)
from config import POD_SPECS, pod_manifest_path, pod_raw_glb_path  # noqa: E402
from mesh_repair import open_sheet_topology_stats, welded_topology_stats  # noqa: E402
from process_neck_bp import keep_multi_for, mesh_topology_stats  # noqa: E402
from sheet_utils import mean_sheet_thickness  # noqa: E402

ALL_PODS = ('hip', 'head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'lower_limb', 'upper_limb')


def check_pod(pod: str) -> int:
    if pod not in POD_SPECS:
        raise ValueError(f'Unknown pod: {pod}')
    glb_path = str(pod_raw_glb_path(pod))
    man_path = str(pod_manifest_path(pod))
    manifest = json.load(open(man_path))
    meta_by_id = {s['id']: s for s in manifest['structures']}
    cat_by_id = {s['id']: s['category'] for s in manifest['structures']}
    sc = trimesh.load(glb_path, force='scene', process=False)

    all_lo = np.min([m.vertices.min(0) for m in sc.geometry.values() if len(m.vertices)], axis=0)
    all_hi = np.max([m.vertices.max(0) for m in sc.geometry.values() if len(m.vertices)], axis=0)
    step16 = max(float((all_hi - all_lo).max()), 1e-6) / 65535.0

    fails = []
    checked = 0
    sheet_checked = 0
    skin_status = 'MISSING'
    for sid, m in sorted(sc.geometry.items()):
        if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
            continue
        meta = meta_by_id.get(sid, {})
        cat = cat_by_id.get(sid, '')
        prim_type = meta.get('primitiveType', 'volumetric_solid')
        V = np.asarray(m.vertices, dtype=np.float64)
        F = np.asarray(m.faces, dtype=np.int64)

        if sid == 'skin' or cat == 'skin':
            dup_v, degen_f, op_w, nm_w, cc_w, _ = welded_topology_stats(V, F, count_comps=True)
            ext_mm = float(m.extents.max()) * 1000.0
            if len(F) < 500 or degen_f > 0 or ext_mm < 100.0:
                fails.append((sid, 'skin(outer_envelope)', len(F), f'degen={degen_f} ext={ext_mm:.1f}mm'))
                skin_status = f'FAIL(tris={len(F)}, degen={degen_f})'
            else:
                skin_status = f'outer_envelope(tris={len(F)}, open={op_w}, nm={nm_w}, comps={cc_w}, ext={ext_mm:.0f}mm)'
            continue

        if prim_type == 'acoustic_sheet':
            sheet_checked += 1
            bad = []
            dup_v, degen_f, op_w, nm_w, bad_bnd, cc_w = open_sheet_topology_stats(V, F, count_comps=True)
            if nm_w != 0:
                bad.append(f'nonman={nm_w}')
            if degen_f != 0:
                bad.append(f'degen={degen_f}')
            if dup_v != 0 and nm_w != 0:
                bad.append(f'dupV_pinch={dup_v}')
            if bad_bnd != 0:
                bad.append(f'bad_bnd_verts={bad_bnd}')
            th_mm = meta.get('sheetThicknessMm')
            if not isinstance(th_mm, (int, float)) or not (0.05 <= float(th_mm) <= 4.0):
                bad.append(f'sheetThicknessMm={th_mm}')

            # Check -vp 16 quantization preservation for open 2-manifold sheet
            Vq = np.round((V - all_lo) / step16)
            _, invq = np.unique(Vq, axis=0, return_inverse=True)
            fq = invq[F]
            q_degen = int(np.sum((fq[:, 0] == fq[:, 1]) | (fq[:, 1] == fq[:, 2]) | (fq[:, 2] == fq[:, 0])))
            qcross = np.cross(Vq[F[:, 1]] - Vq[F[:, 0]], Vq[F[:, 2]] - Vq[F[:, 0]])
            q_collinear = int(np.sum(np.sum(qcross * qcross, axis=1) < 0.25))
            if q_degen > 0 or q_collinear > 0:
                bad.append(f'vp16_degen={q_degen}_collinear={q_collinear}')
            else:
                eq = np.sort(np.vstack([fq[:, [0, 1]], fq[:, [1, 2]], fq[:, [2, 0]]]), axis=1)
                ueq, cq = np.unique(eq, axis=0, return_counts=True)
                if int((cq > 2).sum()) > 0:
                    bad.append(f'vp16_nm={(cq > 2).sum()}')
                elif int((cq == 1).sum()) > 0:
                    oeq = ueq[cq == 1]
                    degq = np.bincount(oeq.ravel(), minlength=int(invq.max()) + 1)
                    bad_q = int(np.sum(degq[degq > 0] != 2))
                    if bad_q > 0:
                        bad.append(f'vp16_bad_bnd={bad_q}')
            if bad:
                fails.append((sid, f'{cat}:sheet', len(F), ', '.join(bad)))
            continue

        checked += 1
        op, nm, cc, vol = mesh_topology_stats(m)
        dup_v, degen_f, op_w, nm_w, cc_w, vol_w = welded_topology_stats(V, F, count_comps=True)
        allow_multi = keep_multi_for(sid, cat)
        bad = []
        if op != 0 or op_w != 0:
            bad.append(f'open={max(op, op_w)}')
        if nm != 0 or nm_w != 0:
            bad.append(f'nonman={max(nm, nm_w)}')
        if degen_f != 0:
            bad.append(f'degen={degen_f}')
        if dup_v != 0 and nm_w != 0:
            bad.append(f'dupV_pinch={dup_v}')
        if vol <= 0 or vol_w <= 0:
            bad.append(f'vol={min(vol, vol_w):.2e}')
        if not allow_multi and max(cc, cc_w) != 1:
            bad.append(f'comps={max(cc, cc_w)}')
        elif allow_multi and max(cc, cc_w) > 96:
            bad.append(f'comps={max(cc, cc_w)}>96')

        # Check -vp 16 quantization preservation
        Vq = np.round((V - all_lo) / step16)
        _, invq = np.unique(Vq, axis=0, return_inverse=True)
        fq = invq[F]
        q_degen = int(np.sum((fq[:, 0] == fq[:, 1]) | (fq[:, 1] == fq[:, 2]) | (fq[:, 2] == fq[:, 0])))
        qcross = np.cross(Vq[F[:, 1]] - Vq[F[:, 0]], Vq[F[:, 2]] - Vq[F[:, 0]])
        q_collinear = int(np.sum(np.sum(qcross * qcross, axis=1) < 0.25))
        if q_degen > 0 or q_collinear > 0:
            bad.append(f'vp16_degen={q_degen}_collinear={q_collinear}')
        else:
            eq = np.sort(np.vstack([fq[:, [0, 1]], fq[:, [1, 2]], fq[:, [2, 0]]]), axis=1)
            vq_view = np.ascontiguousarray(eq).view(np.dtype((np.void, eq.dtype.itemsize * 2)))
            _, cq = np.unique(vq_view, return_counts=True)
            if int((cq == 1).sum()) > 0 or int((cq > 2).sum()) > 0:
                bad.append(f'vp16_op={(cq == 1).sum()}_nm={(cq > 2).sum()}')

        if cat in ('fascia', 'pleura', 'meninges') or (cat == 'capsule' and sid != 'thecal_sac'):
            sid_base = re.sub(r'_(r|l)$', '', sid)
            th = mean_sheet_thickness(m)
            max_ext = float(m.extents.max())
            if sid_base == 'it_tract':
                max_th = 0.00480
            elif sid_base in ('linea_alba', 'post_si_lig', 'inteross_si_lig'):
                max_th = 0.00300
            elif sid_base in ('iliopect_arch', 'pericardium', 'perirenal_fascia', 'endopelvic_fascia', 'peritoneum', 'peritoneum_pelvic'):
                max_th = 0.00350
            elif sid_base in ('cranial_dura', 'falx_cerebri', 'tentorium_cerebelli', 'cervical_spinal_dura', 'epicranial_aponeurosis', 'galea_aponeurotica', 'pericranium', 'loose_areolar_scalp'):
                max_th = 0.00420
            elif cat == 'capsule':
                max_th = 0.00350
            else:
                max_th = 0.00220
            if th < 0.00025 or th > max_th:
                bad.append(f'thick={th*1000:.2f}mm')
            min_ext = 0.018 if sid_base == 'tmj_capsule' else (
                0.010 if any(k in sid_base for k in ('carpal', 'tarsal', 'hand_', 'foot_', 'wrist_', 'elbow_', 'ankle_', 'retinaculum', 'pubic_', 'mcp', 'pip', 'dip', 'mtp', 'ip_'))
                else 0.025
            )
            if max_ext < min_ext:
                bad.append(f'ext={max_ext*1000:.1f}mm<{min_ext*1000:.0f}mm')

        if bad:
            fails.append((sid, cat, len(F), ', '.join(bad)))

    if fails:
        print(f'[check_topology] FAIL {pod} ({len(fails)}/{checked + sheet_checked} structures failed) | skin={skin_status}:')
        for sid, cat, ntri, reason in fails:
            print(f'  {sid:24s} ({cat:18s}) tris={ntri:6d} -> {reason}')
        return 1
    sheet_note = f' + {sheet_checked} open 2-manifold sheets' if sheet_checked else ''
    print(f'[check_topology] PASS {pod} ({checked} closed solid non-skin meshes{sheet_note} + {skin_status})')
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pods', nargs='*')
    ap.add_argument('--all', action='store_true')
    args = ap.parse_args()
    pods = list(ALL_PODS) if args.all else args.pods
    if not pods:
        ap.error('Provide pod names or --all')
    rc = 0
    for pod in pods:
        rc |= check_pod(pod)
    sys.exit(rc)


if __name__ == '__main__':
    main()
