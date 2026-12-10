"""元の PSD に、生成した目パーツ(白目/虹彩/ハイライト/下まつ毛/上まつ毛/閉じ目)を足した v2 PSD を作る。
虹彩とハイライトは、それぞれの白目にクリッピングする。

usage: python psd_v2.py SRC.psd EYE_PARTS_DIR OUT.psd
"""
import sys

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

src, eyes, out = sys.argv[1:4]
psd = PSDImage.open(src)
names = [l.name.replace("\x00", "") for l in psd]
idx = max(names.index("eyes_open_R"), names.index("eyes_open_L")) + 1
# 重ね順(下->上)。clip=True は直下の白目にクリッピング
plan = [("sclera", "R", True, False), ("iris", "R", True, True), ("highlight", "R", True, True),
        ("sclera", "L", True, False), ("iris", "L", True, True), ("highlight", "L", True, True),
        ("lower", "R", True, False), ("lower", "L", True, False),
        ("upper", "R", True, False), ("upper", "L", True, False),
        ("closed", "R", False, False), ("closed", "L", False, False)]
for i, (part, side, visible, clip) in enumerate(plan):
    im = Image.open(f"{eyes}/eye_{part}_{side}.png").convert("RGBA")
    bb = im.getbbox()
    lay = PixelLayer.frompil(im.crop(bb), psd, f"eye_{part}_{side}", bb[1], bb[0])
    lay.visible = visible
    lay.clipping = clip
    psd.insert(idx + i, lay)
for l in psd:
    if l.name.replace("\x00", "") in ("eyes_open_R", "eyes_open_L"):
        l.visible = False
psd.save(out)
chk = PSDImage.open(out)
print(len(list(chk)), "layers")
for l in chk:
    n = l.name.replace("\x00", "")
    if n.startswith("eye"):
        print(f"  {n:20s} {'visible' if l.visible else 'hidden ':7s} clip={l.clipping}")
chk.composite(force=True).convert("RGB").save(out.replace(".psd", "_composite.jpg"), quality=92)
