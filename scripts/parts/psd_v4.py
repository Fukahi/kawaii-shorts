"""v2 PSD に、顔の向きを大きく変えるための分けたパーツを足した v4 PSD を作る。

PARTS_DIR には、キャンバスと同じ大きさ(1752x2336)の PNG を、レイヤーの名前で置く。
- v2 と同じ名前の PNG(face_base、hair_back、眉、口など)は、そのレイヤーの絵を置き換える
- 新しい名前の PNG(neck、ear_R、hair_side_L など)は、下の ORDER の位置に足す
分けたあとの元のレイヤー(hair_front、earrings、glasses)は、非表示で残す。
(v3 は、オフショルニットの体を足した PSD です。psd_v3.py を見てください)

usage: python psd_v4.py SRC_v2.psd PARTS_DIR OUT.psd
"""
import sys
from pathlib import Path

from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

src, parts, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
psd = PSDImage.open(src)


def name_of(l):
    return l.name.replace("\x00", "")


def index_of(name):
    for i, l in enumerate(psd):
        if name_of(l) == name:
            return i
    raise KeyError(name)


def layer_from(png, name):
    im = Image.open(png).convert("RGBA")
    if im.size != psd.size:
        raise SystemExit(f"{png}: 大きさが {im.size} です。キャンバスと同じ {psd.size} にしてください")
    bb = im.getbbox()
    return PixelLayer.frompil(im.crop(bb), psd, name, bb[1], bb[0])


# 新しいレイヤーを、どのレイヤーのすぐ上に置くか(下から上の順)。clip=True は直下のレイヤーにクリッピング
ORDER = [
    ("neck", "body_hoodie", False, True),
    ("neck_shadow", "neck", True, True),
    ("neck_line", "neck_shadow", False, True),
    ("neck_clip", "neck_line", False, False),        # 影を首のどこまで乗せるかの形(描かない)
    ("ear_R", "neck_clip", False, True),
    ("ear_L", "ear_R", False, True),
    ("earrings_ring", "ear_L", False, True),
    ("nose", "mouth_open_smile", False, True),
    ("glasses_temple_R", "nose", False, True),
    ("glasses_temple_L", "glasses_temple_R", False, True),
    ("hair_side_R", "glasses_temple_L", False, True),
    ("hair_side_L", "hair_side_R", False, True),
    ("hair_bangs", "hair_side_L", False, True),
    ("earrings_drop", "hair_front", False, True),
    ("glasses_front", "earrings", False, True),
]
new_names = {n for n, *_ in ORDER}
pngs = {p.stem: p for p in sorted(parts.glob("*.png"))}
missing = new_names - set(pngs)
if missing:
    raise SystemExit(f"{parts} に足りない PNG: {sorted(missing)}")

# 1. 同じ名前のレイヤーの絵を置き換える(表示・クリッピングはそのまま)
for name, png in pngs.items():
    if name in new_names:
        continue
    i = index_of(name)
    old = psd[i]
    lay = layer_from(png, name)
    lay.visible, lay.clipping = old.visible, old.clipping
    psd.insert(i + 1, lay)
    psd.remove(old)

# 2. 新しいレイヤーを足す
for name, after, clip, visible in ORDER:
    lay = layer_from(pngs[name], name)
    lay.clipping, lay.visible = clip, visible
    psd.insert(index_of(after) + 1, lay)

# 3. 分けたあとの元のレイヤーは非表示(render.py は新しいレイヤーがあればそちらを使う)
for name in ("hair_front", "earrings", "glasses"):
    psd[index_of(name)].visible = False

psd.save(out)
print(out, [name_of(l) for l in psd])
