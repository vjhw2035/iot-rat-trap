"""Build the two team zips (Nano camera / ESP32 hub) from the git-tracked files of this repo.

    py -3.12 team/make_team_packages.py [out_dir]     (default: ../handoff next to the repo)
Only committed files go in (no photos, caches or local settings). Paths use "/" so the zips open on Mac too.
"""
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO.parent / "handoff"
STAMP = date.today().strftime("%Y%m%d")
PACKAGES = {
    f"RatTrap_Nano_{STAMP}.zip": ("Nano_camera", "team/PACKAGE_NANO.md",
                                  ["team/01_NANO.md", "team/03_TODO.md", "team/04_NOTICE.md"], "camera/"),
    f"RatTrap_ESP32_{STAMP}.zip": ("ESP32_hub", "team/PACKAGE_ESP32.md",
                                   ["team/02_ESP32.md", "team/03_TODO.md", "team/04_NOTICE.md"], "esp32/"),
}

tracked = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split("\n")
OUT.mkdir(exist_ok=True)
for name, (top, readme, docs, folder) in PACKAGES.items():
    files = [f for f in tracked if f.startswith(folder) and "/photos/" not in f]
    with zipfile.ZipFile(OUT / name, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(REPO / readme, f"{top}/README.md")
        for doc in docs:
            z.write(REPO / doc, f"{top}/{Path(doc).name}")
        for f in files:
            z.write(REPO / f, f"{top}/{f}")
    with zipfile.ZipFile(OUT / name) as z:
        bad = z.testzip()
        print(f"{OUT / name}: {len(z.namelist())} files, {(OUT / name).stat().st_size / 1e6:.1f} MB, corrupt: {bad}")
