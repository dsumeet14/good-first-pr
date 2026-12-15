"""Render the README hero images, the social preview and the touch icon (maintainer tool, stdlib only).

  python tools/render_previews.py            # needs Chrome, Chromium or Edge
  CHROME=/path/to/chrome python tools/render_previews.py

Sources are plain HTML files in tools/previews/. Add ?theme=dark to see the dark hero in a browser.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "tools" / "previews"
SHOTS = [  # output, page, query, width, height, scale
    ("docs/hero.png", "hero.html", "theme=light", 1200, 640, 2),
    ("docs/hero-dark.png", "hero.html", "theme=dark", 1200, 640, 2),
    ("docs/social-preview.png", "social.html", "", 1280, 640, 1),
    ("docs/apple-touch-icon.png", "icon.html", "", 180, 180, 1),
]
CANDIDATES = [
    os.environ.get("CHROME"), "google-chrome", "chromium", "chrome", "msedge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def browser():
    for c in CANDIDATES:
        path = c and (shutil.which(c) or (c if os.path.exists(c) else None))
        if path:
            return path
    sys.exit("Chrome, Chromium or Edge not found. Set CHROME to its path.")


def main():
    chrome = browser()
    for out, page, query, w, h, scale in SHOTS:
        profile = tempfile.mkdtemp(prefix="previews-")
        url = (PAGES / page).as_uri() + ("?" + query if query else "")
        subprocess.run([chrome, "--headless=new", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
                        f"--user-data-dir={profile}", f"--force-device-scale-factor={scale}",
                        f"--window-size={w},{h}", "--virtual-time-budget=6000",
                        f"--screenshot={ROOT / out}", url],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        shutil.rmtree(profile, ignore_errors=True)
        print(out, f"{w * scale}x{h * scale}", f"{(ROOT / out).stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
