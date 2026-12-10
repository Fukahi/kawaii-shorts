"""字幕・タイトル用のフォント Zen Maru Gothic(SIL Open Font License 1.1)を Google Fonts から取ってくる。

usage: python scripts/get_fonts.py [FONT_DIR]     # 既定: fonts/
FONT_DIR に ZenMaru-500.ttf / ZenMaru-700.ttf / ZenMaru-900.ttf を置く(render.py はこの名前で読む)。
"""
import re
import sys
import urllib.request
from pathlib import Path

out = Path(sys.argv[1] if len(sys.argv) > 1 else "fonts")
out.mkdir(parents=True, exist_ok=True)
css_url = "https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700;900"
css = urllib.request.urlopen(css_url, timeout=60).read().decode()
# @font-face ごとに font-weight と url(...) を拾う(TrueType の URL が返る)
faces = re.findall(r"@font-face\s*{([^}]*)}", css)
got = {}
for f in faces:
    w = re.search(r"font-weight:\s*(\d+)", f)
    u = re.search(r"src:\s*url\(([^)]+)\)", f)
    if w and u and w.group(1) not in got:
        got[w.group(1)] = u.group(1)
for w in ("500", "700", "900"):
    if w not in got:
        sys.exit(f"weight {w} not found in {css_url}")
    dst = out / f"ZenMaru-{w}.ttf"
    dst.write_bytes(urllib.request.urlopen(got[w], timeout=120).read())
    print(dst, dst.stat().st_size, "bytes")
