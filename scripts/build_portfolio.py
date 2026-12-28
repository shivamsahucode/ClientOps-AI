"""Copy only public portfolio assets into an empty directory."""

import sys
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "frontend/node_modules/@fontsource-variable/inter"
FILES = {
    name: ROOT / "portfolio" / name
    for name in ("index.html", "style.css", "mark.svg", "app.js", "repair.js", "ms-LICENSE.txt")
}
FILES.update({name: ROOT / "clientops/launch" / name for name in ("setup.webm", "review.webm")})
FILES.update(
    {
        "inter.woff2": FONT / "files/inter-latin-wght-normal.woff2",
        "Inter-LICENSE.txt": FONT / "LICENSE",
    }
)

if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".tools/pages35"
    dest.mkdir(parents=True, exist_ok=True)
    if any(dest.iterdir()):
        raise SystemExit("Choose an empty output directory to prevent publishing stale files.")
    for name, path in FILES.items():
        copyfile(path, dest / name)
    (dest / ".nojekyll").touch()
    print("Static portfolio ready", dest)
