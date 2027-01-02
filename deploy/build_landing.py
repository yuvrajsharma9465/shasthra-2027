"""Build the static homepage with the same globe as Django. No credentials or data."""

import sys
from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"


def encoded(asset):
    return b64encode((STATIC / asset).read_bytes()).decode("ascii")


def build():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    portal = (STATIC / "portal.js").read_text(encoding="utf-8")
    css = (STATIC / "console.css").read_text(encoding="utf-8")
    values = {
        "portal": "https://shasthra-2027-y6cl.onrender.com",
        "license": (STATIC / "vendor/manrope-LICENSE.txt").read_text(encoding="utf-8"),
        "font": encoded("vendor/manrope.woff2"),
        "icon": encoded("brand/favicon-32.png"),
        "logo": encoded("brand/shasthra.webp"),
        "globe": (ROOT / "templates/globe.html").read_text(encoding="utf-8"),
        "draw": js[js.index("function drawOn(") : js.index("// Keep both bands")],
        "animation": portal[portal.index('  const globe = document.getElementById("globe");') :],
        "controls": css[: css.index("/* Event console */")],
    }
    page = Path(__file__).with_name("landing.html").read_text(encoding="utf-8")
    for name, content in values.items():
        page = page.replace("{{" + name + "}}", content)
    if "{{" in page:
        raise ValueError("Unresolved homepage placeholder")
    return page


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python deploy/build_landing.py path/to/index.html")
    Path(sys.argv[1]).write_text(build(), encoding="utf-8")
