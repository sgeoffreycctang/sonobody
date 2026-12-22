# SonoBody Workspace Rules (Central Orchestrator Protocol)

These rules govern every Antigravity session working inside `sgeoffreycctang/sonobody` to prevent context bloat, protect `gh-pages`, and keep project state portable across new chat windows.

## 1. Branch Guard (Mandatory First Check)

- Always verify `git branch --show-current` before editing or running source-level commands.
- **Never edit source files on `gh-pages`** (it holds deployed build output only).
- If this repo booted single-branch on `gh-pages`, switch to `main`:
  ```bash
  git config remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*" && git fetch origin && git checkout -B main origin/main
  ```

## 2. Startup Read Budget (`< 15 KB`)

- On Turn 1, read **only** `AGENTS.md` and `PROJECT_LOG.md` for current state, subsystem map, invariants, and backlog.
- **Do NOT** read `CHANGELOG.md` (`59 KB`), `pipeline/*.json` / `*.csv` (`0.6–7.7 MB`), or full `>100 KB` monoliths into the main orchestrator context:
  - `src/phoneProbe.ts` (`174 KB`)
  - `src/main.ts` (`161 KB`)
  - `scripts/build_phone_companion.py` (`141 KB`)
  - `src/bodyScan.ts` (`132 KB`)
  - `src/usSim.ts` (`110 KB`)
- Use `rg -n` and targeted `80–150` line `view_file` slices for quick lookups.

## 3. Orchestrator Subagent Delegation

- Broad codebase surveys or multi-doc audits → `invoke_subagent(TypeName="research")`.
- Multi-file edits, monolith refactors, and staged Playwright / QA suites → `invoke_subagent(TypeName="self")` (or a scoped worker chat executing a brief under `docs/briefs/BRIEF_<slug>.md`).
- Require subagents/workers to return compact summaries (files changed, commands run, pass/fail counts, blockers) instead of full diffs or raw logs.

## 4. Hard Technical & Compliance Guards

1. **Honest capability labels:** WebXR `local` = `WebXR VIO 6-DoF`. Report `depthSensing: "unavailable"` unless a genuine `XRDepthInformation` frame is received. Never label VIO as `"ToF"`. Never fabricate clinical or real-device mm accuracy.
2. **User gestures:** Never auto-start camera, `DeviceOrientationEvent.requestPermission()`, or WebXR without an explicit tap.
3. **Licensing (`0` `CC-BY-NC`):** Exclude Z-Anatomy `Kidney*`, `Renal pelvis*`, and `Inner Ear`; preserve the 12 clean-room NLM VH Female renal meshes and keep `CC BY-SA 4.0` / `CC BY-SA 3.0` / `CC BY 4.0` / Apache-2.0 (MediaPipe) attributions intact.
4. **Non-regression:** Preserve `R01` frozen FNV-1a tissue tables (`mean_abs_diff = 0.0`), `0` non-skin mesh topology defects (`2,405` pod structures + `11` shell), `6/6` seams, `38` bilateral presets (`76/76`), `0` B-mode leak from 3D emphasis, and `33`-file offline SW + MediaPipe parity.
5. **VM test safety:** Run at most **one** Playwright Chromium instance at a time; keep commands `< 600 s`; kill stray `headless_shell` processes between stages; use `/home/antigravity/.venv-sp/bin/python` for geometry scripts and `python3` for Playwright; never stage `.cache/` or `tmp_*`.
6. **3D model architecture (`ARCH-3D` — `APPROVED 2026-12-22`) & iPad target (`ARCH-IPAD`):** Follow `docs/SONO_3D_MODEL_ARCHITECTURE.md` as the governing blueprint: 4 ultrasound-native primitives (`VOLUMETRIC_SOLID`, `ACOUSTIC_SHEET`, `ANALYTIC_TUBE_FIELD`, `LAYERED_ORGAN_OR_CARTILAGE`) + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy pipeline (`scripts/fetch_startup_blend.py` from Drive `SonoBody_3D_Sources`), prioritizing full-fidelity streamed binary GLB pods and a transport-agnostic `HostPlatformBridge` for the target **Native iPad App**.

## 5. End-of-Task State Sync & Available Skills

- Before concluding a milestone or committing, update `PROJECT_LOG.md` (status, decisions, next actions). Keep `PROJECT_LOG.md` under `250` lines (`~12 KB`); retain the 10 latest sessions and archive older ones into `docs/SESSION_ARCHIVE.md`.
- Always commit and push verified `main` changes to GitHub (`git push origin main`; never `--force`, and never touch `gh-pages` or cut release tags unless explicitly running `sonobody-release-deploy`) so fresh new-chat VMs automatically clone the latest `main`.
- Always include the updated Copy-Paste Continuation Prompt (from `PROJECT_LOG.md` §6, incorporating the active `ARCH-3D` Sono-First 3D Model Architecture reference and GitHub push rule) at the end of milestone/architectural responses so the user can seamlessly continue in another chat window.
- Activate on-demand workspace skills when needed:
  - `sonobody-orchestrator` — planning, briefs, delegation, log rollover.
  - `sonobody-qa-verify` — fresh-VM tool bootstrap, unit/mesh/seam checks, staged Playwright E2E.
  - `sonobody-release-deploy` — 4-step build, version bumps, tagging, `gh-pages` worktree deploy.
