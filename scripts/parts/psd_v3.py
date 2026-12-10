"""v2 PSD に、オフショルニットの体パーツと、それに合わせて首の下をなじませた顔レイヤーを足す。
元の body_hoodie と face_base は非表示で残す。

usage: python psd_v3.py SRC_v2.psd BODY_KNIT.png OUT.psd
"""
import sys

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

src, body, out = sys.argv[1:4]
psd = PSDImage.open(src)


def find(name):
    for i, l in enumerate(psd):
        if l.name.replace("\x00", "") == name:
            return i, l
    raise KeyError(name)


# 顔: 首の下 (y 1180-1250) をなめらかに消す
i_f, face = find("face_base")
fc = Image.new("RGBA", psd.size, (0, 0, 0, 0))
fc.paste(face.topil().convert("RGBA"), (face.left, face.top))
a = np.asarray(fc).astype(np.float32)
y = np.arange(a.shape[0])[:, None]
a[..., 3] *= np.clip((1250 - y) / 70, 0, 1)
fc = Image.fromarray(a.astype(np.uint8), "RGBA")
bb = fc.getbbox()
psd.insert(i_f + 1, PixelLayer.frompil(fc.crop(bb), psd, "face_base_knit", bb[1], bb[0]))
face.visible = False

i_b, hood = find("body_hoodie")
bim = Image.open(body).convert("RGBA")
bb = bim.getbbox()
psd.insert(i_b + 1, PixelLayer.frompil(bim.crop(bb), psd, "body_knit", bb[1], bb[0]))
hood.visible = False
psd.save(out)
chk = PSDImage.open(out)
print(len(list(chk)), "layers:", [(l.name.replace("\x00", ""), l.visible) for l in chk][:6])
chk.composite(force=True).convert("RGB").save(out.replace(".psd", "_composite.jpg"), quality=92)
