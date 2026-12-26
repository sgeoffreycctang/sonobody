---
name: sonobody-release-deploy
description: >-
  Executes the ordered SonoBody build chain, version-bump checklist, clean
  asset manifest generation, reversible Git tagging on main, and non-force
  git-worktree deployment to gh-pages for sgeoffreycctang/sonobody.
---

# SonoBody Release & GitHub Pages Deploy Workflow

Use this skill only when explicitly cutting, packaging, or deploying a `sgeoffreycctang/sonobody` release.

## 1. Version-Bump Checklist (Before Final Commit)

Update `<X.Y.Z>` consistently across all runtime, packaging, and doc surfaces:

- `package.json` (`"version"`)
- `index.html` (`<title>` and `#verBadge` link/text)
- `src/main.ts` (app `version`, standalone `'-standalone'` badge, SW fallback strings)
- `src/phoneProbe.ts` (`hostVersion`)
- `public/sw.js` (`FALLBACK_VERSION`)
- `scripts/generate_asset_manifest.py` (fallback return string)
- `scripts/build_phone_companion.py` (`meta description`, `<title>`, `hostVersion`)
- `README.md`, `CHANGELOG.md`, and `PROJECT_LOG.md`

## 2. Ordered Build Chain

Run from a clean `main` working tree (commit version bumps first so `asset_manifest.json` records `"gitDirty": false`):

```bash
npm run build:companion
npm run build
npm run build:manifest
npm run build:standalone
```

Verify key artifact budgets:
- `public/sonobody_phone_probe.html` (~`374.6 KB` / `365.8 KiB`, Protocol v2 + onboarding bundled)
- `public/asset_manifest.json` (`31` files, `22` precached, `distBuilt: true`, `gitDirty: false`, all required core/model/mediapipe hashes present)
- `dist/sonobody.html` (`< 85.0 MB` SI budget; `v6.2.0` baseline `63.61 MB` SI / `60.662 MiB`)

## 3. Reversible Tag on `main`

Only push when the user confirms:

```bash
git status -sb
git tag -a v<X.Y.Z> -m "SonoBody v<X.Y.Z>"
git push origin main
git push origin v<X.Y.Z>
```

Never use `git push --force`. Record the rollback path (`git checkout <prev-tag>` or `git revert <commit>`) in `CHANGELOG.md` and `PROJECT_LOG.md`.

## 4. Deploy `dist/` to `gh-pages` via `git worktree`

```bash
git fetch origin gh-pages
git worktree add ../sonobody-gh-pages origin/gh-pages
rsync -av --delete --exclude='.git' dist/ ../sonobody-gh-pages/
git -C ../sonobody-gh-pages status -s
git -C ../sonobody-gh-pages add -A
git -C ../sonobody-gh-pages commit -m "deploy: SonoBody v<X.Y.Z>"
git -C ../sonobody-gh-pages push origin HEAD:gh-pages
git worktree remove ../sonobody-gh-pages
```

Confirm GitHub Pages serves the updated version and update `gh-pages` commit SHA in `PROJECT_LOG.md`.
