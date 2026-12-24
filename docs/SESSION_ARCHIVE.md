# SonoBody — Orchestrator Session Archive

> `PROJECT_LOG.md` keeps the **10 most recent** session entries (`< 250` lines / `~12 KB` startup budget).
> When rolling over older sessions from `PROJECT_LOG.md` §7, append them verbatim below in reverse chronological order (newest archived session at top).

### 2026-12-22 — Session 001: Central Orchestrator Bootstrap, Repo Cleanup & 3D Extraction Audit
- **Scope:** Audited `sonobody` (`main` @ `b774e2e`, `gh-pages` @ `4004d7b`, tags `v1.0.0`–`v5.4.0`), `pipeline/` extraction scripts, docs, GitHub metadata, and Google Drive (literature PDFs only).
- **Decisions & Findings:**
  1. Detached legacy `sgeoffreycctang/sonopelvis-v2` from project resources (`ORCH-2`) so `sonobody` is the single default workspace.
  2. Added `/home/antigravity/env-setup.sh` (`ORCH-1`) so every new chat VM auto-switches `sonobody` to `main`, symlinks rules/skills, and installs `node_modules` when absent.
  3. Completed `pipeline/` audit (`docs/EXTRACTION_PIPELINE_AUDIT.md`, `ARCH-3D`): identified 9 root-cause bottlenecks explaining missing structures and lost 3D detail (opt-in catalogs + 3 forks, `1,640→176` `bmesh` merges, tight tri caps up to `96%` drop, SDF/voxel remeshing + `fill*.py` blobs, sheet slab extrusion, `author*.py` overwrites, `cap=False` ROI box cuts, `vp=16` polish, missing `Startup.blend` + Blender in cloud VMs).
  4. User decision: hold `v5.5.0` feature releases and focus on **architecture (`ARCH-3D`)** first.
- **Changes Pushed to `main`:** `AGENTS.md`, `PROJECT_LOG.md`, `docs/EXTRACTION_PIPELINE_AUDIT.md`, `docs/SESSION_ARCHIVE.md`, `.agents/skills/{sonobody-orchestrator,sonobody-qa-verify,sonobody-release-deploy}/SKILL.md` (with `scikit-image`, `fast-simplification`, `embreex`, and headless Blender notes added to `sonobody-qa-verify`).
- **Next Actions:** Await user architectural instructions for `ARCH-3D` (full-fidelity Z-Anatomy extraction & 3D model architecture redesign) and optional `Startup.blend` staging (e.g., via Google Drive).
