#!/usr/bin/env bash
# Copy the backend into a clone of your Hugging Face Space, ready to commit and push.
#
#   git clone https://huggingface.co/spaces/<you>/<space> ../study-space
#   scripts/prepare-study-space.sh ../study-space
#   cd ../study-space && git add -A && git commit -m "Update study backend" && git push
#
# Re-run it after every pull of this repo to update the Space. It never copies .env, .venv, caches or your
# local library (backend/.study), and it refuses to run on a folder that isn't a git clone.
set -euo pipefail

dest="${1:?usage: scripts/prepare-study-space.sh <path to your Space clone>}"
root="$(cd "$(dirname "$0")/.." && pwd)"

[ -d "$dest/.git" ] || { echo "error: $dest is not a git clone of your Space" >&2; exit 1; }
case "$(cd "$dest" && pwd)" in "$root"|"$root"/*) echo "error: the Space clone must live outside this repo" >&2; exit 1;; esac

# Replace only what this script owns, so files you added to the Space yourself are kept.
rm -rf "$dest/app" "$dest/data"
cp -r "$root/backend/app" "$root/backend/data" "$dest/"
cp "$root/backend/pyproject.toml" "$root/backend/Dockerfile" "$root/backend/.dockerignore" "$dest/"
find "$dest/app" "$dest/data" -name "__pycache__" -type d -prune -exec rm -rf {} +

cat > "$dest/README.md" <<'MD'
---
title: Study
emoji: 📚
colorFrom: gray
colorTo: blue
sdk: docker
app_port: 8000
pinned: false
---

Backend for a private study library (DualSight Agent). Everything except `/api/study/status` and
`/api/study/login` needs the owner's password. Documents are stored in a private dataset, not in this Space.
MD

echo "Space prepared in $dest:"
(cd "$dest" && git status --short | head -20)
echo
echo "Next: cd \"$dest\" && git add -A && git commit -m \"Update study backend\" && git push"
