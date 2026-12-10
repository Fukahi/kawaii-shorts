"""緑背景で生成した目パーツを透明化し、元キャンバス(1752x2336)座標に位置合わせして保存する。

usage: python eyeparts.py EYES_DIR PSD_LAYERS_DIR OUT_DIR
  EYES_DIR: eyes_input.png(元の切り抜き), master.png(高精細版), g_<part>.png(緑背景パーツ)
"""
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

E, LAYERS, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
CROP = (517, 607, 1217, 907)          # eyes_input の元キャンバス範囲
CW, CH = 1752, 2336
PARTS = ["sclera", "iris", "highlight", "upper", "lower", "closed"]


def load(p):
    return np.asarray(Image.open(p).convert("RGB")).astype(np.float32) / 255


def key_green(rgb):
    """緑の度合い e=g-max(r,b) からアルファを決め、背景色を逆算して除く"""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    e = g - np.maximum(r, b)
    a = np.clip((0.90 - e) / (0.90 - 0.10), 0, 1)
    G = np.array([0, 1, 0], np.float32)
    F = (rgb - (1 - a[..., None]) * G) / np.maximum(a[..., None], 1e-3)
    F = np.clip(F, 0, 1)
    F[..., 1] = np.minimum(F[..., 1], np.maximum(F[..., 0], F[..., 2]))  # 緑かぶり除去
    a[a < 0.06] = 0
    # 小さなゴミを除去
    n, lab, st, _ = cv2.connectedComponentsWithStats((a > 0.3).astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, cv2.CC_STAT_AREA] >= 40
    big = keep[lab]
    big = cv2.dilate(big.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    a = a * big
    return np.dstack([F, a])


def ecc(template, image, mask, warp=None, mode=cv2.MOTION_AFFINE):
    """image を template に合わせる 2x3 行列(image 座標 -> template 座標)を返す"""
    w = np.eye(2, 3, dtype=np.float32) if warp is None else warp.astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6)
    cc, w = cv2.findTransformECC(template, image, w, mode, crit, mask, 5)
    # findTransformECC の w は template 座標 -> image 座標
    return cc, w


def to3(m):
    return np.vstack([m, [0, 0, 1]])


def gray(rgba, bg=0.5):
    c = rgba[..., :3] * rgba[..., 3:4] + bg * (1 - rgba[..., 3:4])
    return cv2.cvtColor(c.astype(np.float32), cv2.COLOR_RGB2GRAY)


inp = load(os.path.join(E, "eyes_input.png"))          # 1400x600 = 元キャンバス 2倍
master = load(os.path.join(E, "master.png"))
MH, MW = master.shape[:2]
WH, WW = inp.shape[:2]
# --- 1) master -> input(作業解像度) のずれ
m_small = cv2.resize(master, (WW, WH), interpolation=cv2.INTER_AREA)
eye_alpha = np.zeros((CH, CW), np.float32)
for f in ("04_eyes_open_R.png", "05_eyes_open_L.png"):
    eye_alpha = np.maximum(eye_alpha, np.asarray(Image.open(os.path.join(LAYERS, f)))[..., 3] / 255.0)
ea = eye_alpha[CROP[1]:CROP[3], CROP[0]:CROP[2]]
ea = cv2.resize(ea, (WW, WH))
mask = (cv2.dilate((ea > 0.1).astype(np.uint8), np.ones((41, 41), np.uint8)) * 255).astype(np.uint8)
cc, w = ecc(cv2.cvtColor(inp, cv2.COLOR_RGB2GRAY), cv2.cvtColor(m_small, cv2.COLOR_RGB2GRAY), mask)
# input(作業) 座標 -> master_small 座標 = w。 master 画素 -> canvas は:
#   master px --(1/sx)--> master_small --(w^-1)--> input work --(1/2)--> crop --(+CROP0)--> canvas
S_m2s = np.diag([WW / MW, WH / MH, 1.0])
W_in2ms = to3(w)
A_master2canvas = np.array([[0.5, 0, CROP[0]], [0, 0.5, CROP[1]], [0, 0, 1]]) @ np.linalg.inv(W_in2ms) @ S_m2s
report = {"master_ecc": float(cc), "master_warp": np.round(w, 4).tolist()}
print("master ECC", round(cc, 4), np.round(w, 3).tolist())

# --- 2) 各パーツ -> master のずれ(パーツが見えている範囲だけで比較)、canvas へ
mg = gray(np.dstack([master, np.ones((MH, MW, 1), np.float32)]))
SCALE = 0.5  # 比較は半分の解像度で
mg_s = cv2.resize(mg, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
canvas_parts = {}
for p in PARTS:
    rgba = key_green(load(os.path.join(E, f"g_{p}.png")))
    if p in ("closed", "lower", "upper"):
        # 線画パーツ: 黄〜緑寄りの色を、同じ明るさの紫グレーに置き換える
        F = rgba[..., :3]
        L = F.mean(-1)
        yel = (F[..., 1] > F[..., 2] + 0.01) & (rgba[..., 3] > 0)
        F[yel] = np.clip(np.stack([L * 1.0 + 0.02, L * 0.85, L * 1.15], -1)[yel], 0, 1)
    Image.fromarray((rgba * 255).astype(np.uint8)).save(os.path.join(OUT, f"hires_{p}.png"))
    if p in ("closed",):
        Wp = np.eye(3)  # 閉じ目は元絵に対応物がないので master と同座標とみなす
        pcc = None
    else:
        pg = cv2.resize(gray(rgba), None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
        am = cv2.resize(rgba[..., 3], None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
        if p == "sclera":   # 白目は虹彩に隠れる所を比較から外す
            m_ = ((am > 0.5) & (mg_s > 0.75)).astype(np.uint8)
        else:
            m_ = (am > 0.3).astype(np.uint8)
        m_ = (cv2.dilate(m_, np.ones((9, 9), np.uint8)) * 255).astype(np.uint8)
        try:
            pcc, wp = ecc(pg, mg_s, m_, mode=cv2.MOTION_AFFINE)
            # wp: part_s 座標 -> master_s 座標
            Wp = np.linalg.inv(np.diag([SCALE, SCALE, 1])) @ to3(wp) @ np.diag([SCALE, SCALE, 1])
            # Wp: part 画素 -> master 画素。ずれが小さく一致度が高いときだけ採用
            mv = np.hypot(*(A_master2canvas[:2, :2] @ (Wp[:2, 2] + (Wp[:2, :2] - np.eye(2)) @ [MW / 2, MH / 2])))
            if pcc < 0.8 or mv > 3:
                print(p, f"ECC rejected (cc={pcc:.3f}, move={mv:.1f}px) -> identity")
                Wp = np.eye(3)
        except cv2.error as ex:
            print(p, "ECC failed", ex)
            Wp, pcc = np.eye(3), None
    A = A_master2canvas @ Wp     # part 画素 -> canvas
    sx = float(np.hypot(A[0, 0], A[1, 0]))
    # 縮小前に面積平均でぼかしてから、2倍キャンバスへワープ -> 面積平均で1倍へ
    pre = 2 * sx
    small = cv2.resize(rgba * np.dstack([np.ones_like(rgba[..., :3]), np.ones_like(rgba[..., :1])]),
                       None, fx=pre, fy=pre, interpolation=cv2.INTER_AREA)
    pm = small.copy()
    pm[..., :3] *= pm[..., 3:4]  # premultiply
    A2 = np.diag([2, 2, 1.0]) @ A @ np.diag([1 / pre, 1 / pre, 1])
    big = cv2.warpAffine(pm, A2[:2], (CW * 2, CH * 2), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    can = cv2.resize(big, (CW, CH), interpolation=cv2.INTER_AREA)
    a = can[..., 3:4]
    rgb = np.where(a > 1e-4, can[..., :3] / np.maximum(a, 1e-4), 0)
    out = np.dstack([np.clip(rgb, 0, 1), np.clip(a, 0, 1)])
    canvas_parts[p] = out
    shift = A[:2, 2] - (A_master2canvas @ np.eye(3))[:2, 2]
    report[p] = {"ecc": None if pcc is None else round(float(pcc), 4),
                 "scale_vs_master": round(float(np.hypot(Wp[0, 0], Wp[1, 0])), 4),
                 "shift_canvas_px": np.round(shift, 2).tolist()}
    print(p, report[p])
    # 左右(キャラの R=画面左, L=画面右)に分けて全キャンバスPNGで保存
    mid = 867
    for side, sl in (("R", slice(0, mid)), ("L", slice(mid, CW))):
        o = np.zeros_like(out)
        o[:, sl] = out[:, sl]
        Image.fromarray((o * 255 + 0.5).astype(np.uint8)).save(os.path.join(OUT, f"eye_{p}_{side}.png"))
json.dump(report, open(os.path.join(OUT, "align_report.json"), "w"), indent=1)

# --- 3) 品質チェック: 重ね直して元の目と比べる
face = np.asarray(Image.open(os.path.join(LAYERS, "02_face_base.png"))).astype(np.float32) / 255


def over(dst, src):
    a = src[..., 3:4]
    dst[..., :3] = src[..., :3] * a + dst[..., :3] * (1 - a)
    dst[..., 3:4] = a + dst[..., 3:4] * (1 - a)


stack = face.copy()
sc = canvas_parts["sclera"]
over(stack, sc)
iris = canvas_parts["iris"].copy()
iris[..., 3] *= sc[..., 3]
over(stack, iris)
hl = canvas_parts["highlight"].copy()
hl[..., 3] *= sc[..., 3]
over(stack, hl)
over(stack, canvas_parts["lower"])
over(stack, canvas_parts["upper"])
orig = face.copy()
for f in ("04_eyes_open_R.png", "05_eyes_open_L.png"):
    over(orig, np.asarray(Image.open(os.path.join(LAYERS, f))).astype(np.float32) / 255)
closed = face.copy()
over(closed, canvas_parts["closed"])
x0, y0, x1, y1 = 560, 640, 1180, 860
tiles = [orig, stack, closed]
row = np.concatenate([t[y0:y1, x0:x1, :3] for t in tiles], 0)
big = cv2.resize(row, None, fx=2, fy=2, interpolation=cv2.INTER_LANCZOS4)
Image.fromarray((np.clip(big, 0, 1) * 255).astype(np.uint8)).save(os.path.join(OUT, "qc_recomposite.png"))
d = np.abs(stack[y0:y1, x0:x1, :3] - orig[y0:y1, x0:x1, :3]).mean()
print("mean abs diff (eye region)", round(float(d), 4))
