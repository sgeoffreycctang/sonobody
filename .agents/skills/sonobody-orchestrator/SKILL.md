---
name: sonobody-orchestrator
description: >-
  Guides Central Orchestrator sessions in sgeoffreycctang/sonobody to manage
  project architecture, stay within a lean context budget, write phased task
  briefs, delegate work to subagents or scoped worker chats, enforce project
  invariants, and maintain PROJECT_LOG.md across chats.
---

# SonoBody Central Orchestrator Workflow

Use this skill when acting as the Central Orchestrator for `sonobody` across feature planning, multi-file reviews, task handoffs, and session rollover.

## Steps

1. **Confirm branch and load lean state:**
   - Ensure `/home/antigravity/sgeoffreycctang/sonobody` is on `main` (never `gh-pages`):
     ```bash
     git -C /home/antigravity/sgeoffreycctang/sonobody branch --show-current
     ```
   - Read `AGENTS.md` and `PROJECT_LOG.md` only. Consult deeper docs (`docs/*.md`, `CHANGELOG.md`) selectively via `rg -n` or a `research` subagent.

2. **Author phased implementation briefs for large tasks:**
   - For multi-phase or monolith-touching work (`phoneProbe.ts`, `main.ts`, `build_phone_companion.py`, `bodyScan.ts`, `usSim.ts`), write a concise scoped brief under `docs/briefs/BRIEF_<slug>.md` (modeled on `docs/V5_4_TRACKING_COMPANION_BRIEF.md`) defining:
     - Objective & definition of done
     - Exact files in scope (and out-of-scope files)
     - Non-regression invariants & required verification commands
     - Suggested commit sequence & rollback path

3. **Delegate to keep orchestrator context small:**
   - Broad code/doc lookups → `invoke_subagent(TypeName="research")`
   - Code edits + unit/Playwright runs → `invoke_subagent(TypeName="self")` (using default `workspace: inherit`), OR hand the user **Prompt B** from `PROJECT_LOG.md` pointing to `docs/briefs/BRIEF_<slug>.md` for an isolated worker chat.
   - Instruct workers to return a concise summary (changed files, commands + pass/fail counts, open risks), never full raw logs or large diffs.

4. **Verify against invariants before marking complete:**
   - Check the worker report against `PROJECT_LOG.md` §2 (honest VIO/depth disclosure, user-gesture rule, `0` `CC-BY-NC`, `R01` / topology / seam / preset / SW parity).
   - Trigger `sonobody-qa-verify` for independent checks if anything is ambiguous, and `sonobody-release-deploy` only when shipping a release.

5. **Sync `PROJECT_LOG.md`, push verified `main`, and rotate chats:**
   - Append a concise entry under `PROJECT_LOG.md` §7 (date, session number, scope, files changed, verification summary, decisions, next actions) and update §1 / §4 if versions, endpoints, or backlog changed.
   - If `PROJECT_LOG.md` exceeds `250` lines or `10` session entries, move oldest sessions verbatim into `docs/SESSION_ARCHIVE.md`.
   - Commit and push verified `main` changes to GitHub (`git push origin main`; never `--force`, and never touch `gh-pages` or cut release tags unless explicitly running `sonobody-release-deploy`) so fresh new-chat VMs automatically clone the latest `main`.
   - Recommend starting a fresh chat using **Prompt A** from `PROJECT_LOG.md` whenever context gets long or a milestone closes.
