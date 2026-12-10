"""緑背景で生成した体パーツを抜いて、元キャンバスの位置に合わせる。

usage: python outfit_parts.py OUTFIT_DIR PSD_LAYERS_DIR OUT_DIR
  OUTFIT_DIR に input_body.png(元合成の切り出し)、master2.png(衣装替え全体)、g_body.png(体だけ・緑背景)
  切り出し位置は元キャンバスの (16,960)-(1736,2336)
"""
import json, os, sys
import cv2
import numpy as np
from PIL import Image

O, LAY, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
CX0, CY0, CW, CH = 16, 960, 1720, 1376
CANVAS = (2336, 1752)


def load(p):
    return np.asarray(Image.open(p).convert("RGB"), np.float32) / 255


def key_green(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    e = g - np.maximum(r, b)
    a = np.clip((0.90 - e) / 0.80, 0, 1)
    G = np.array([0, 1, 0], np.float32)
    F = np.clip((rgb - (1 - a[..., None]) * G) / np.maximum(a[..., None], 1e-3), 0, 1)
    F[..., 1] = np.minimum(F[..., 1], np.maximum(F[..., 0], F[..., 2]))
    a[a < 0.06] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats((a > 0.3).astype(np.uint8), 8)
    keep = np.zeros(n, bool); keep[1:] = st[1:, cv2.CC_STAT_AREA] >= 400
    big = cv2.dilate(keep[lab].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return np.dstack([F, a * big])


inp = load(os.path.join(O, "input_body.png"))
m2 = load(os.path.join(O, "master2.png"))
GH, GW = m2.shape[:2]
s = CW / GW
m2s = cv2.resize(m2, (CW, CH), interpolation=cv2.INTER_AREA)
# 顔・髪(切り出し上部)で位置合わせ: 生成画像 -> 元の切り出し
gi = cv2.cvtColor(inp, cv2.COLOR_RGB2GRAY); gm = cv2.cvtColor(m2s, cv2.COLOR_RGB2GRAY)
mask = np.zeros((CH, CW), np.uint8); mask[0:200, 250:1500] = 1
w = np.eye(2, 3, dtype=np.float32)
try:
    cc, w = cv2.findTransformECC(gi, gm, w, cv2.MOTION_AFFINE,
                                 (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6), mask, 5)
except cv2.error:
    cc = None
move = float(np.abs(w[:, 2]).max())
use = cc is not None and cc >= 0.8 and move <= 6
print(json.dumps({"ecc": cc, "warp": w.tolist(), "used": use}))
if not use:
    w = np.eye(2, 3, dtype=np.float32)
# 生成画像の画素 -> キャンバス: 縮小 s、ECC(切り出し->生成縮小 の逆)、切り出し位置
Winv = cv2.invertAffineTransform(w)       # 生成縮小座標 -> 切り出し座標
A = np.vstack([Winv, [0, 0, 1]]) @ np.diag([s, s, 1])
A[0, 2] += CX0; A[1, 2] += CY0
body = key_green(load(os.path.join(O, "g_body.png")))
pm = body.copy(); pm[..., :3] *= pm[..., 3:4]
H, Wd = CANVAS
warped = cv2.warpAffine(pm, A[:2], (Wd, H), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=0)
a = warped[..., 3:4]
rgb = np.where(a > 1e-4, warped[..., :3] / np.maximum(a, 1e-4), 0)
out = np.dstack([np.clip(rgb, 0, 1), np.clip(a, 0, 1)])
Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA").save(os.path.join(OUT, "body_knit.png"))
# 確認用: 衣装替え後の全体もキャンバスへ
full = cv2.warpAffine(m2, A[:2], (Wd, H), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT, borderValue=(1, 1, 1))
Image.fromarray((full * 255).astype(np.uint8)).save(os.path.join(OUT, "_master2_canvas.png"))
ys, xs = np.nonzero(out[..., 3] > 0.5)
print("body bbox", xs.min(), ys.min(), xs.max(), ys.max())
