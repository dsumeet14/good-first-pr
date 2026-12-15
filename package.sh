#!/usr/bin/env bash
# Build oss-issue-scout.skill (a zip of the skill folder) for uploading to claude.ai.
set -euo pipefail
cd "$(dirname "$0")"
rm -f oss-issue-scout.skill
if command -v zip >/dev/null 2>&1; then
  (cd skills && zip -qr ../oss-issue-scout.skill oss-issue-scout -x "*/__pycache__/*" "*.pyc" ".DS_Store")
else
  # Windows Git Bash and other systems without `zip`
  python - <<'PY'
import os, zipfile
with zipfile.ZipFile("oss-issue-scout.skill", "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk("skills/oss-issue-scout"):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            if f.endswith(".pyc") or f == ".DS_Store":
                continue
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, "skills"))
PY
fi
echo "Created oss-issue-scout.skill"
