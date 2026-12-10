"""透明 PNG のパーツを、render.py が読む名前と順番で PSD にまとめる。

usage: python build_psd.py PARTS_DIR OUT.psd
  PARTS_DIR に <レイヤー名>.png を置く。どれもキャンバスと同じ大きさ(サンプルは 1752x2336)で、
  パーツはキャンバス上の正しい位置に描いておく。
  表情の差分(閉じ目・困り眉・口の 2 種)は非表示で入れる。
  できた PSD と、全部を重ねた確認用の OUT_composite.jpg を書き出す。
  完全に透明な画素の色は 0 にして入れる(見た目は変わらない)。
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

# render.py の ORDER と同じ(下 -> 上)
ORDER = ["hair_back", "body_hoodie", "face_base", "blush",
         "eyes_open_R", "eyes_open_L", "eyes_closed_R", "eyes_closed_L",
         "brows_neutral_R", "brows_neutral_L", "brows_troubled_R", "brows_troubled_L",
         "mouth_smile", "mouth_a", "mouth_open_smile", "hair_front", "earrings", "glasses"]
HIDDEN = {"eyes_closed_R", "eyes_closed_L", "brows_troubled_R", "brows_troubled_L", "mouth_a", "mouth_open_smile"}

parts, out = Path(sys.argv[1]), Path(sys.argv[2])
missing = [n for n in ORDER if not (parts / f"{n}.png").exists()]
if missing:
    sys.exit(f"足りないパーツ: {', '.join(missing)}")


def load(path):
    """透明な画素(アルファ 0)の色は 0 にする。緑背景の名残などが PSD に隠れて残らないように"""
    a = np.array(Image.open(path).convert("RGBA"))
    a[a[..., 3] == 0, :3] = 0
    return Image.fromarray(a, "RGBA")


ims = {n: load(parts / f"{n}.png") for n in ORDER}
size = ims[ORDER[0]].size
for n, im in ims.items():
    if im.size != size:
        sys.exit(f"{n}.png の大きさ {im.size} が {ORDER[0]}.png {size} と違う")
    if im.getbbox() is None or im.getchannel("A").getbbox() is None:
        sys.exit(f"{n}.png が空(不透明な画素がない)")

psd = PSDImage.new("RGBA", size)
for n in ORDER:
    im = ims[n]
    bb = im.getchannel("A").getbbox()
    lay = PixelLayer.frompil(im.crop(bb), psd, n, bb[1], bb[0])
    lay.visible = n not in HIDDEN
    psd.append(lay)
psd.save(out)

chk = PSDImage.open(out)
names = [l.name.replace("\x00", "") for l in chk]
assert names == ORDER, names
print(f"{out}: {chk.width}x{chk.height}, {len(names)} layers")
for l in chk:
    print(f"  {l.name.replace(chr(0), ''):18s} {'visible' if l.visible else 'hidden ':7s} {l.bbox}")
chk.composite(force=True).convert("RGB").save(out.with_name(out.stem + "_composite.jpg"), quality=92)
