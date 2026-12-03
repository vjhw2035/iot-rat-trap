"""Build the team zip from the git-tracked files of this repo.

    py -3.12 team/make_team_packages.py [out_dir]     (default: ../handoff next to the repo)
Layout: RatTrap/{01..04 md, Nano/ (= camera/), ESP32/hub/ (= esp32/hub/)}; each board folder gets SETUP.md.
Only committed files go in (no photos, caches or local settings); EXCLUDE and everything outside BOARDS
(original hub code, nano_link example, work logs) stay in the repo only. Paths use "/" so the zip opens on Mac too.
"""
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO.parent / "handoff"
NAME = f"RatTrap_{date.today():%Y%m%d}.zip"
TOP = "RatTrap"
DOCS = ["team/01_NANO.md", "team/02_ESP32.md", "team/03_TODO.md", "team/04_NOTICE.md", "team/05_MODEL.md"]
BOARDS = {"camera/": ("Nano", "team/PACKAGE_NANO.md"), "esp32/hub/": ("ESP32/hub", "team/PACKAGE_ESP32.md")}
# Repo-only: work logs and personal/dev tools (Mac launcher, Spyder entry, unit tests, TF-based PC inference)
EXCLUDE = {"camera/HANDOFF.md", "camera/spyder_capture.py", "camera/run_ble_test.command", "camera/test_capture.py",
           "camera/pc_infer.py", "esp32/hub/CHANGES.md"}

tracked = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split("\n")
OUT.mkdir(exist_ok=True)
with zipfile.ZipFile(OUT / NAME, "w", zipfile.ZIP_DEFLATED) as z:
    for doc in DOCS:
        z.write(REPO / doc, f"{TOP}/{Path(doc).name}")
    for src, (dst, setup) in BOARDS.items():
        z.write(REPO / setup, f"{TOP}/{dst.split('/')[0]}/SETUP.md")
        for f in tracked:
            if f.startswith(src) and "/photos/" not in f and f not in EXCLUDE:
                z.write(REPO / f, f"{TOP}/{dst}/{f[len(src):]}")
with zipfile.ZipFile(OUT / NAME) as z:
    print(f"{OUT / NAME}: {len(z.namelist())} files, {(OUT / NAME).stat().st_size / 1e6:.1f} MB, corrupt: {z.testzip()}")
