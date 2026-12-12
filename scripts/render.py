"""PSD のパーツを動かして、縦型のショート動画(1080x1920・30fps)を描く。

usage:
  python render.py PSD WORK_DIR FONT_DIR OUT.mp4 [options]          # 動画を書き出す
  python render.py PSD WORK_DIR FONT_DIR OUT_DIR --stills 1.2,3.5   # 指定した秒の静止画だけ
WORK_DIR には timeline.json と audio/(mix.wav、voice_track.wav、spans.json)がある前提。

options:
  --eyes DIR      目のパーツ(eye_<part>_<L|R>.png)。瞬き・視線を細かく動かす
  --body PNG      体のパーツ(ニットの体)。胸の揺れが入る
  --plain         質感の後処理(光・影・粒子・色の仕上げ)なし
  --preview       確認用(後処理なし・15fps・半分の大きさ)
  --no-cache      区間のキャッシュを使わず全部描き直す
  --jobs N        同時に描くプロセスの数(既定: CPU のコア数)
"""
import hashlib
import json
import math
import multiprocessing as mp
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:   # glibc: mmap を使わず(M_MMAP_MAX=0)、返したメモリを OS に戻さない(M_TRIM_THRESHOLD=1GB)
    import ctypes
    _libc = ctypes.CDLL("libc.so.6")
    _libc.mallopt(-4, 0)
    _libc.mallopt(-1, 1 << 30)
except (OSError, AttributeError):
    pass

PSD_PATH, WORK, FONTS, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
STILLS = None
if "--stills" in sys.argv:
    STILLS = [float(x) for x in sys.argv[sys.argv.index("--stills") + 1].split(",")]
EYES = Path(sys.argv[sys.argv.index("--eyes") + 1]) if "--eyes" in sys.argv else None
BODY = Path(sys.argv[sys.argv.index("--body") + 1]) if "--body" in sys.argv else None
JOBS = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else (os.cpu_count() or 1)

TL = json.loads((WORK / "timeline.json").read_text(encoding="utf-8"))
SCENE = TL.get("scene", "intro")
LOOP = SCENE in ("loop", "allure")
ALLURE = SCENE in ("allure", "talk")
FPS = TL["fps"]
DUR = TL["duration"]
NF = int(round(DUR * FPS))
W, H = 1080, 1920
WS = 0.8            # パーツを保持する解像度(元キャンバス比)
S0 = 0.72           # zoom=1 のときのキャラ表示倍率
FOCUS = np.array([876.0, 880.0])     # カメラ注視点(キャンバス座標)
SCREEN_F = np.array([540.0, 318 + 880 * S0])
if LOOP:
    FOCUS = np.array([876.0, 820.0])
    SCREEN_F = np.array([540.0, 900.0])
if ALLURE:
    FOCUS = np.array([876.0, 1200.0])
    SCREEN_F = np.array([540.0, 1090.0])
if SCENE == "talk":   # 字幕で胸が隠れないよう、キャラを少し上に
    SCREEN_F = np.array([540.0, 1000.0])
NECK = np.array([876.0, 1090.0])     # 首の回転中心
PX, PY = 22.0, 14.0                  # 顔の向きによる視差の大きさ(キャンバスpx)
# 顔の立体的な向き(放物線ワープ): 中心x, 中心y, 半径x, 半径y, 強さの倍率。角度 1 あたり AXF/AYF px
AXF, AYF = 75.0, 40.0
WARP_FACE = (876.0, 720.0, 430.0, 500.0, 1.0)     # 顔・目・眉・口・眼鏡・頬
WARP_FRONT = (876.0, 600.0, 560.0, 620.0, 1.15)   # 前髪(顔より手前なので少し多め)
WARP_BACK = (876.0, 700.0, 620.0, 700.0, -0.3)    # 後ろ髪(逆向き)
WARP_BODY = (876.0, 1800.0, 800.0, 900.0)         # 体(胸の中心ほど動く)
BODY_LAG = 0.14                                    # 体が頭を追う遅れ(秒)

# ------------------------------------------------------------------ layers
def load_layers():
    """PSD の各レイヤーを、不透明な範囲 + 余白 40px で切り出して WS 倍にしたもの。WORK_DIR にキャッシュする
    (PSD の中身のハッシュも保存し、PSD が変わったら作り直す)"""
    cache = WORK / "layers_cache.npz"
    src = hashlib.sha256(Path(PSD_PATH).read_bytes()).hexdigest() + f":{WS}:mask"
    if cache.exists():
        z = np.load(cache, allow_pickle=True)
        if "src" in z.files and str(z["src"]) == src:
            return z["layers"].item()
    from psd_tools import PSDImage
    psd = PSDImage.open(PSD_PATH)
    layers = {}
    for l in psd.descendants():
        name = l.name.replace("\x00", "")
        canvas = Image.new("RGBA", psd.size, (0, 0, 0, 0))
        canvas.paste(l.topil().convert("RGBA"), (l.left, l.top))
        a = np.array(canvas)
        mi = l.mask.topil() if l.has_mask() and not l.mask.disabled else None
        if mi is not None:
            # レイヤーマスク(白いところだけ見せる)を不透明度に掛ける。マスクの外はマスクの背景の色
            m = Image.new("L", psd.size, int(l.mask.background_color))
            m.paste(mi.convert("L"), (l.mask.left, l.mask.top))
            a[:, :, 3] = (a[:, :, 3].astype(np.uint16) * np.asarray(m, np.uint16) // 255).astype(np.uint8)
            canvas = Image.fromarray(a, "RGBA")
        ys, xs = np.nonzero(a[:, :, 3] > 0)
        bb = np.array([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1])  # キャンバス座標
        m = 40
        x0, y0 = max(0, bb[0] - m), max(0, bb[1] - m)
        x1, y1 = min(psd.width, bb[2] + m), min(psd.height, bb[3] + m)
        crop = canvas.crop((x0, y0, x1, y1))
        cw, ch = int(round((x1 - x0) * WS)), int(round((y1 - y0) * WS))
        crop = crop.resize((cw, ch), Image.LANCZOS)
        f = np.asarray(crop).astype(np.float32) / 255.0
        f[:, :, :3] *= f[:, :, 3:4]          # premultiplied alpha
        layers[name] = {"img": f, "off": np.array([x0 * WS, y0 * WS]), "bbox": bb}
    np.savez(cache, layers=np.array(layers, dtype=object), src=np.array(src))
    return layers


L = load_layers()
ORDER = ["hair_back", "body_hoodie", "face_base", "blush",
         "eyes_open_R", "eyes_open_L", "eyes_closed_R", "eyes_closed_L",
         "brows_neutral_R", "brows_neutral_L", "brows_troubled_R", "brows_troubled_L",
         "mouth_smile", "mouth_a", "mouth_open_smile", "hair_front", "earrings", "glasses"]
assert all(k in L for k in ORDER), L.keys()


def make_layer(canvas):
    a = np.asarray(canvas)
    ys, xs = np.nonzero(a[:, :, 3] > 0)
    bb = np.array([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1])
    m = 40
    x0, y0 = max(0, bb[0] - m), max(0, bb[1] - m)
    x1, y1 = min(canvas.width, bb[2] + m), min(canvas.height, bb[3] + m)
    crop = canvas.crop((x0, y0, x1, y1))
    crop = crop.resize((int(round((x1 - x0) * WS)), int(round((y1 - y0) * WS))), Image.LANCZOS)
    f = np.asarray(crop).astype(np.float32) / 255.0
    f[:, :, :3] *= f[:, :, 3:4]
    return {"img": f, "off": np.array([x0 * WS, y0 * WS]), "bbox": bb}


# --- 顔の向きを大きく変えるための、分けたパーツ(v4 PSD)。全部そろっていれば、新しい動かし方を使う
#   そろっていない PSD(v2 など)は、前と同じ動かし方のまま
NEWP = all(k in L for k in ("hair_bangs", "hair_side_R", "hair_side_L", "ear_R", "ear_L", "nose", "earrings_ring", "earrings_drop",
                            "glasses_front", "glasses_temple_R", "glasses_temple_L"))
if NEWP:
    L["hair_front"] = L["hair_bangs"]
_cn = lambda n: ((L[n]["bbox"][0] + L[n]["bbox"][2]) / 2.0, (L[n]["bbox"][1] + L[n]["bbox"][3]) / 2.0)
NOSE_C = _cn("nose") if NEWP else None
# 眼鏡のつる: ちょうつがい側の x と、先(耳側)の x
TEMPLES = {"R": (float(L["glasses_temple_R"]["bbox"][2]), float(L["glasses_temple_R"]["bbox"][0])),
           "L": (float(L["glasses_temple_L"]["bbox"][0]), float(L["glasses_temple_L"]["bbox"][2]))} if NEWP else None
SPHERE = NEWP                       # 顔を放物線ではなく球の面で動かす(パーツの奥行きも球に合わせて小さく)
WARP_SIDE = (876.0, 720.0, 520.0, 560.0, 0.55)   # 横髪
WARP_EAR = (876.0, 720.0, 430.0, 500.0, 0.25)    # 耳・耳飾り
SIDE_D = 0.0                        # 横髪の奥行き(顔のふちとほぼ同じ)
NOSE_D = 0.45                       # 鼻の奥行き(目より少し手前)
NECKP = NEWP and "neck" in L and "neck_shadow" in L        # 顔と首が別のパーツ
NECK_FOLLOW = 0.3                   # 首の上の端が頭の動きを追う割合
# 顔の奥行き: 球(WARP_FACE)のまま、あごの角のあたりだけ奥行きを減らす(なめらかな式 1 つ)。
#   目・頬・鼻・口・あご先は球と同じ動き。あごの角は首に近いので、動きが小さい(首の上で顔がすべって見えない)
#   FP_JAW = 減らす割合, 減らしはじめる y, 減らしきる y, 横の幅(顔の真ん中からこの距離で半分)
FACEPROF = NECKP
FP_JAW = (0.55, 870.0, 1010.0, 100.0)
# 描画順の入れ替え: 横を向いたら、奥側の横髪を顔の後ろへ回す(|angX| が SWAP[0] から SWAP[1] のあいだで少しずつ)
#   顔の上にかぶった髪のふちが、輪郭のほうへ引いていく(SWAP_D は、髪が顔にかぶっている深さの上限。画面の画素)
SWAP = (0.3, 0.6) if NEWP else None
SWAP_D = 120.0
# 頭のてっぺん: 前髪・横髪・後ろ髪の上のほうを、同じ 1 つの球(頭蓋)で動かす。てっぺんは回転の軸なので動かない
#   (別々に動かすと、前髪と後ろ髪がずれて、下に隠れていた絵が出てくる)
HSKULL = (876.0, 650.0, 560.0, 523.0, 1.1) if NEWP else None
HB_PAR = 0.4                        # 前髪の毛先の手前ぶん(てっぺんでは 0、額から下で効く)
HB_MIX = (820.0, 1060.0)            # 後ろ髪: この y から下は首の後ろの動き(逆向き)へ
HS_MIX = (750.0, 1000.0)            # 横髪: この y から下は、毛先の揺れを含む横髪の動きへ
NSH_MIX = (1040.0, 1180.0)          # あごの下の影: 上は頭、下は首と一緒に動かす
# 体の向き: 胴体を 1 つの球(中心 x, 中心 y, 半径 x, 半径 y)に見立てて回す。胸の中心ほど動き、ふちは動かない
BODY_TURN = (876.0, 1800.0, 900.0, 800.0) if NEWP else None
AXB = 70.0 if BODY_TURN else 40.0                # 体の向き 1 あたり px(胸の中心)
BODY_FOLLOW = 0.6 if BODY_TURN else 0.45         # 体が頭の向きを追う割合
EAR_HIDE = (0.4, 0.6)               # 奥側の耳: |angX| がこのあいだで消えていく(頭の後ろへ回る。ふだんの話す角度では消さない)
# 顔の向きの大きさ(タイムラインの "turn")。新しいパーツでは 1.5 倍
TURN = float(TL.get("turn", 1.5 if NEWP else 1.0))

EYE_GEO = {}
if EYES is not None:
    for part in ("sclera", "iris", "highlight", "upper", "lower", "closed"):
        for side in ("R", "L"):
            L[f"eye_{part}_{side}"] = make_layer(Image.open(EYES / f"eye_{part}_{side}.png").convert("RGBA"))
    for side in ("R", "L"):
        sb = L[f"eye_sclera_{side}"]["bbox"]
        cb = L[f"eye_closed_{side}"]["bbox"]
        ub = L[f"eye_upper_{side}"]["bbox"]
        EYE_GEO[side] = dict(cx=(sb[0] + sb[2]) / 2, pivot=(cb[1] + cb[3]) / 2, ucy=(ub[1] + ub[3]) / 2,
                             rx=0.17 * (sb[2] - sb[0]), ry=0.16 * (sb[3] - sb[1]))


L["body"] = L["body_hoodie"]
BUST = None
if BODY is not None:
    L["body"] = make_layer(Image.open(BODY).convert("RGBA"))
    fb = L["neck"] if NECKP else L["face_base"]
    _y = (np.arange(fb["img"].shape[0]) + fb["off"][1]) / WS
    fb["img"] = fb["img"] * np.clip((1250 - _y) / 70, 0, 1)[:, None, None].astype(np.float32)
    # 胸の位置(キャンバス座標): 中心と楕円の半径
    BUST = [dict(cx=680.0, cy=1740.0, rx=235.0, ry=225.0, k=1.0),
            dict(cx=1085.0, cy=1740.0, rx=235.0, ry=225.0, k=0.93)]
BUST_ANCHOR = np.array([880.0, 1740.0])
# 左右のばね(画面の左, 右): 周波数Hz / 減衰比 / ゲイン、入力の遅れ秒、呼吸の遅れ秒
BUST_SIDES = [dict(fy=1.9, zy=0.18, gy=1.45, fx=1.6, zx=0.20, gx=2.0, delay=0.0, bdelay=0.12, side=-1),
              dict(fy=2.05, zy=0.20, gy=1.35, fx=1.7, zx=0.22, gx=1.9, delay=0.025, bdelay=0.17, side=1)]
CHILD = dict(f=3.4, z=0.14, g=0.25)       # 2 段目
MOUTH_GAIN = 120.0                         # 声の音量の変化 -> 縦の入力
HOP_LAND = 0.12
# 髪の束ごとのばね(後ろ髪 7 本, 前髪 7 本): x 位置, 1 段目/2 段目の周波数・減衰・ゲイン, そよ風
_rng = np.random.default_rng(7)
HAIR_BANDS = []
for _xs, _wind in ((np.linspace(380, 1370, 7), 2.6), (np.linspace(430, 1320, 7), 1.8)):
    HAIR_BANDS.append([dict(x=float(x_), f=_rng.uniform(1.1, 1.7), z=_rng.uniform(0.12, 0.2), g=_rng.uniform(0.8, 1.15),
                            f2=_rng.uniform(2.6, 3.3), z2=0.15, g2=_rng.uniform(0.3, 0.45),
                            k1=int(_rng.integers(1, 4)), k2=int(_rng.integers(3, 7)),
                            p1=_rng.uniform(0, 2 * math.pi), p2=_rng.uniform(0, 2 * math.pi), A=_wind)
                       for x_ in _xs])
_c = lambda n: ((L[n]["bbox"][0] + L[n]["bbox"][2]) / 2.0, (L[n]["bbox"][1] + L[n]["bbox"][3]) / 2.0)
BROW_C = {s_: _c(f"brows_neutral_{s_}") for s_ in ("R", "L")}
MOUTH_C = _c("mouth_smile")

# 頬の位置(チーク レイヤーの左右の重心)
_bl = L["blush"]
_a = _bl["img"][:, :, 3]
_ys, _xs = np.nonzero(_a > 0.05)
_mid = _xs.mean()
CHEEKS = []
for sel in (_xs < _mid, _xs >= _mid):
    CHEEKS.append(np.array([(_xs[sel] * _a[_ys[sel], _xs[sel]]).sum() / _a[_ys[sel], _xs[sel]].sum(),
                            (_ys[sel] * _a[_ys[sel], _xs[sel]]).sum() / _a[_ys[sel], _xs[sel]].sum()]) / WS
                  + _bl["off"] / WS)


# ------------------------------------------------------------------ matrices
def T(x, y):
    return np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], dtype=np.float64)


def Sc(sx, sy=None):
    sy = sx if sy is None else sy
    return np.array([[sx, 0, 0], [0, sy, 0], [0, 0, 1]], dtype=np.float64)


def R(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


def about(M, cx, cy):
    return T(cx, cy) @ M @ T(-cx, -cy)


def crop_to_canvas(layer):
    o = layer["off"]
    return np.array([[1 / WS, 0, o[0] / WS], [0, 1 / WS, o[1] / WS], [0, 0, 1]])


def apply(M, x, y):
    return M[0, 0] * x + M[0, 1] * y + M[0, 2], M[1, 0] * x + M[1, 1] * y + M[1, 2]

# 重い部分は numba(scripts/render_kernels.py)。コンパイル結果は scripts/__pycache__ に残る
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_kernels import (_add_up2, _bg_init, _bloom_dh, _char_alpha, _char_bbox, _ear_over, _finish,  # noqa: E402
                             _gm_body, _gm_hair, _gm_head, _gm_neck, _gm_neck2, _grade, _hair_over, _lens_over,
                             _over_into, _over_mask, _post_char, _remap_over, _shade_atop)

_NO_SH = np.zeros((1, 1), np.float32)
_NO_C3 = np.zeros((1, 1, 3), np.float32)
_COL_SHADOW = np.array([150, 120, 200], np.float32) / 255


# ------------------------------------------------------------------ drawing
def over(dst, x0, y0, src):
    """premultiplied src を dst[y0:, x0:] に重ねる(はみ出しはクリップ)"""
    h, w = src.shape[:2]
    X0, Y0 = max(0, x0), max(0, y0)
    X1, Y1 = min(dst.shape[1], x0 + w), min(dst.shape[0], y0 + h)
    if X1 <= X0 or Y1 <= Y0:
        return
    s = src[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]
    d = dst[Y0:Y1, X0:X1]
    d *= 1 - s[:, :, 3:4]
    d += s


def draw_affine(dst, img, M, alpha=1.0, pad=2):
    """img(premult RGBA) の画素座標 -> dst 座標 への 3x3 行列 M で描く"""
    if alpha <= 0.002:
        return
    h, w = img.shape[:2]
    xs, ys = apply(M, np.array([0, w, 0, w]), np.array([0, 0, h, h]))
    x0, y0 = int(math.floor(xs.min())) - pad, int(math.floor(ys.min())) - pad
    x1, y1 = int(math.ceil(xs.max())) + pad, int(math.ceil(ys.max())) + pad
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(dst.shape[1], x1), min(dst.shape[0], y1)
    if x1 <= x0 or y1 <= y0:
        return
    M2 = T(-x0, -y0) @ M
    out = cv2.warpAffine(img, M2[:2], (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    _over_into(dst, y0, x0, out, np.float32(alpha))


GRID = 4
STRIP = 48


def _up(a, w, h):
    return cv2.warpAffine(a, np.float32([[GRID, 0, 0], [0, GRID, 0]]), (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def draw_remap(dst, layer, Mview, inv_fn, roi, alpha=1.0, shade_fn=None, coarse=True, org=(0, 0), ret=False):
    """出力座標 -> (Mview^-1) -> 変形後キャンバス座標 -> inv_fn -> 元キャンバス座標 で描く
    coarse: 逆写像を GRID px おきに計算して線形補間。org: dst の左上が画面のどこか"""
    x0, y0, x1, y1 = roi
    x0, y0, x1, y1 = max(org[0], x0), max(org[1], y0), min(org[0] + dst.shape[1], x1), min(org[1] + dst.shape[0], y1)
    if x1 <= x0 or y1 <= y0:
        return
    w, h = x1 - x0, y1 - y0
    nb = getattr(inv_fn, "nb", None) if coarse else None
    if nb is not None and (shade_fn is None or getattr(inv_fn, "nb_shade", False)):
        mx = np.empty(((h - 2) // GRID + 2, (w - 2) // GRID + 2), np.float32)
        my = np.empty_like(mx)
        shg = np.empty_like(mx) if shade_fn is not None else _NO_SH
        nb(mx, my, shg, shade_fn is not None, float(x0), float(y0), np.linalg.inv(Mview), layer["off"])
        _remap_over(dst, y0 - org[1], x0 - org[0], h, w, mx, my, layer["img"], shg, shade_fn is not None,
                    np.float32(alpha), _layer_sat(layer), _SAT_B)
        return
    st = GRID if coarse else 1
    gx, gy = np.meshgrid(x0 + st * np.arange((w - 2) // st + 2, dtype=np.float64),
                         y0 + st * np.arange((h - 2) // st + 2, dtype=np.float64))
    Vi = np.linalg.inv(Mview)
    cx, cy = apply(Vi, gx, gy)
    sx, sy = inv_fn(cx, cy)
    o = layer["off"]
    mx = (sx * WS - o[0]).astype(np.float32)
    my = (sy * WS - o[1]).astype(np.float32)
    if coarse:
        shg = shade_fn(sx, sy).astype(np.float32) if shade_fn is not None else _NO_SH
        _remap_over(dst, y0 - org[1], x0 - org[0], h, w, mx, my, layer["img"], shg, shade_fn is not None,
                    np.float32(alpha), _layer_sat(layer), _SAT_B)
        return
    out = cv2.remap(layer["img"], mx, my, interpolation=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    if shade_fn is not None:
        sh = shade_fn(sx, sy).astype(np.float32)
        if coarse:
            sh = _up(sh, w, h)
        out[:, :, :3] *= sh[:, :, None]
    if alpha != 1.0:
        out *= alpha
    d = dst[y0 - org[1]:y1 - org[1], x0 - org[0]:x1 - org[0]]
    d *= 1 - out[:, :, 3:4]
    d += out


_SAT_B = 8


def _layer_sat(layer):
    """不透明な画素がある 8px 角のブロックの累積和(_remap_over が、描いても何も変わらないマスを飛ばす判定に使う)"""
    img = layer["img"]
    if layer.get("_sat_id") != id(img):
        a = img[:, :, 3] > 0
        h, w = a.shape
        B = _SAT_B
        pad = np.zeros((-(-h // B) * B, -(-w // B) * B), bool)
        pad[:h, :w] = a
        occ = pad.reshape(pad.shape[0] // B, B, pad.shape[1] // B, B).any(axis=(1, 3))
        sat = np.zeros((occ.shape[0] + 1, occ.shape[1] + 1), np.int64)
        sat[1:, 1:] = occ.cumsum(0).cumsum(1)
        layer["_sat"], layer["_sat_id"] = sat, id(img)
    return layer["_sat"]


def layer_roi(layer, M, grow=40):
    bb = layer["bbox"]
    xs, ys = apply(M, np.array([bb[0], bb[2], bb[0], bb[2]], float), np.array([bb[1], bb[1], bb[3], bb[3]], float))
    return (int(xs.min()) - grow, int(ys.min()) - grow, int(xs.max()) + grow, int(ys.max()) + grow)


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def warp_fwd(x, y, wp):
    cx, cy, rx, ry, ax, ay = wp[:6]
    if len(wp) > 9 and wp[6] > 1.5:
        z = fp_z(x, y, wp)[0]
        return x + ax * z, y + ay * z
    u, v = (x - cx) / rx, (y - cy) / ry
    if len(wp) > 6 and wp[6] > 0.5:
        z = np.sqrt(np.clip(1 - u * u - v * v, 0, None))
        return x + ax * z, y + ay * z
    f = np.clip(1 - u * u - v * v, 0, None) ** 2
    return x + ax * f, y + ay * f


def fp_z(x, y, wp):
    """顔の奥行き: 球 zs = sqrt(1 - u^2 - v^2) に、あごの角で小さくなる係数 m = 1 - c s(y) t(dx) を掛ける。
    s = smoothstep(y0, y1, y)、t = dx^2 / (dx^2 + w^2)。顔の真ん中の縦の線(dx = 0)では球のまま。
    wp = cx, cy, rx, ry, ax, ay, 2, c, y0, y1, w。返り値: z, dz/dx, dz/dy"""
    cx, cy, rx, ry = wp[0], wp[1], wp[2], wp[3]
    c, y0, y1, w = wp[7], wp[8], wp[9], wp[10]
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    dx = x - cx
    u, v = dx / rx, (y - cy) / ry
    r2 = 1 - u * u - v * v
    pos = r2 > 1e-4
    zs = np.sqrt(np.where(pos, r2, 1.0))
    k = np.clip((y - y0) / (y1 - y0), 0, 1)
    sm = k * k * (3 - 2 * k)
    dsm = 6 * k * (1 - k) / (y1 - y0)
    den = dx * dx + w * w
    tt = dx * dx / den
    dtt = 2 * dx * w * w / (den * den)
    m = 1 - c * sm * tt
    z = np.where(pos, zs * m, 0.0)
    zx = np.where(pos, -u / (rx * zs) * m - zs * c * sm * dtt, 0.0)
    zy = np.where(pos, -v / (ry * zs) * m - zs * c * dsm * tt, 0.0)
    return z, zx, zy


def fp_inv(x, y, wp):
    """顔の奥行きの面の逆。球の逆(式で解ける)からはじめて、ニュートン法 5 回。kernels の _winv と同じ"""
    ax, ay = wp[4], wp[5]
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    sx, sy = sphere_inv(x, y, wp)
    for _ in range(5):
        z, zx, zy = fp_z(sx, sy, wp)
        fx, fy = sx + ax * z - x, sy + ay * z - y
        a11, a12, a21, a22 = 1 + ax * zx, ax * zy, ay * zx, 1 + ay * zy
        det = np.maximum(a11 * a22 - a12 * a21, 0.2)
        sx, sy = sx - (a22 * fx - a12 * fy) / det, sy - (-a21 * fx + a11 * fy) / det
    return sx, sy


def sphere_inv(x, y, wp):
    """球の面: (u', v') = (u, v) + (a, b) z, z = sqrt(1 - u^2 - v^2) を z の 2 次式で解く(手前の解)。面の外はそのまま"""
    cx, cy, rx, ry, ax, ay = wp[:6]
    a, b = ax / rx, ay / ry
    up, vp = (x - cx) / rx, (y - cy) / ry
    A = 1 + a * a + b * b
    B = a * up + b * vp
    C = up * up + vp * vp - 1
    D = B * B - A * C
    z = np.where(D >= 0, (B + np.sqrt(np.clip(D, 0, None))) / A, 0.0)
    z = np.clip(z, 0, None)
    return cx + rx * (up - a * z), cy + ry * (vp - b * z)


def warp_inv(x, y, wp):
    """warp_fwd の逆(固定点反復)。ずれの勾配が 0.12 程度なので 4 回で十分"""
    cx, cy, rx, ry, ax, ay = wp[:6]
    if abs(ax) + abs(ay) < 1e-4:
        return x, y
    if len(wp) > 9 and wp[6] > 1.5:
        return fp_inv(x, y, wp)
    if len(wp) > 6 and wp[6] > 0.5:
        return sphere_inv(x, y, wp)
    sx, sy = x, y
    for _ in range(4):
        u, v = (sx - cx) / rx, (sy - cy) / ry
        f = np.clip(1 - u * u - v * v, 0, None) ** 2
        sx, sy = x - ax * f, y - ay * f
    return sx, sy


def warp_aff(wp, x, y, h=2.0):
    """点 (x, y) のまわりでワープを近似したアフィン(小さいパーツ用)"""
    x0, y0 = warp_fwd(x, y, wp)
    xa, ya = warp_fwd(x + h, y, wp)
    xb, yb = warp_fwd(x, y + h, wp)
    a, b, c, d = (xa - x0) / h, (xb - x0) / h, (ya - y0) / h, (yb - y0) / h
    return np.array([[a, b, x0 - a * x - b * y], [c, d, y0 - c * x - d * y], [0, 0, 1]], dtype=np.float64)


# ------------------------------------------------------------------ sprites
def pil_to_pm(im):
    f = np.asarray(im.convert("RGBA")).astype(np.float32) / 255
    f[:, :, :3] *= f[:, :, 3:4]
    return f


def font(w, size):
    return ImageFont.truetype(str(FONTS / f"ZenMaru-{w}.ttf"), size)


def heart_poly(cx, cy, s, n=120):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s, cy - y * s))
    return pts


def make_heart(color=(255, 126, 176), size=200):
    k = 2
    im = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = size * k / 2
    d.polygon(heart_poly(c, c + 6 * k, 5.6 * k), fill=(255, 255, 255, 255))
    d.polygon(heart_poly(c, c + 6 * k, 4.6 * k), fill=color + (255,))
    d.ellipse([c - 52 * k, c - 44 * k, c - 26 * k, c - 24 * k], fill=(255, 255, 255, 200))
    return pil_to_pm(im.resize((size, size), Image.LANCZOS))


def make_star(size=160, color=(255, 250, 220)):
    k = 2
    im = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = size * k / 2
    pts = []
    for i in range(16):
        ang = math.pi / 8 * i
        r = (size * k * 0.46) if i % 4 == 0 else (size * k * 0.11 if i % 2 == 0 else size * k * 0.07)
        pts.append((c + r * math.sin(ang), c - r * math.cos(ang)))
    d.polygon(pts, fill=color + (255,))
    glow = im.filter(ImageFilter.GaussianBlur(10 * k))
    out = Image.alpha_composite(glow, im)
    return pil_to_pm(out.resize((size, size), Image.LANCZOS))


def make_glyph(ch, size, fill, stroke=10, stroke_fill=(255, 255, 255), weight=900):
    f = font(weight, size)
    bb = f.getbbox(ch, stroke_width=stroke)
    w, h = bb[2] - bb[0] + 20, bb[3] - bb[1] + 20
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10 - bb[0], 10 - bb[1]), ch, font=f, fill=fill + (255,),
                            stroke_width=stroke, stroke_fill=stroke_fill + (255,))
    return pil_to_pm(im)


def make_exclaim():
    k = 2
    S = 300
    im = Image.new("RGBA", (S * k, S * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font(900, 170 * k)
    d.text((S * k * 0.5, S * k * 0.55), "！", font=f, fill=(255, 104, 160, 255), anchor="mm",
           stroke_width=12 * k, stroke_fill=(255, 255, 255, 255))
    for ang in (-60, -20, 20):  # びっくり線
        a = math.radians(ang - 90)
        r0, r1 = 105 * k, 140 * k
        cx, cy = S * k * 0.5, S * k * 0.52
        p0 = (cx + r0 * math.cos(a) + 70 * k, cy + r0 * math.sin(a))
        p1 = (cx + r1 * math.cos(a) + 70 * k, cy + r1 * math.sin(a))
        d.line([p0, p1], fill=(255, 255, 255, 255), width=20 * k)
        d.line([p0, p1], fill=(255, 104, 160, 255), width=10 * k)
    return pil_to_pm(im.resize((S, S), Image.LANCZOS))


def make_blush_lines():
    """照れの斜線(キャンバス解像度×WS)"""
    k = 3
    w, h = int(150 * WS), int(70 * WS)
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i in range(3):
        x = (30 + i * 38) * WS * k
        d.line([(x + 14 * WS * k, 12 * WS * k), (x - 8 * WS * k, 58 * WS * k)],
               fill=(232, 92, 128, 230), width=int(7 * WS * k))
    return pil_to_pm(im.resize((w, h), Image.LANCZOS))


def make_textbox(text, size=58):
    f = font(900, size)
    lines = text.split("\n")
    pad_x, pad_y, gap = 56, 30, 14
    bbs = [f.getbbox(t) for t in lines]
    tw = max(b[2] - b[0] for b in bbs)
    lh = size + 8
    bw, bh = tw + pad_x * 2, lh * len(lines) + gap * (len(lines) - 1) + pad_y * 2
    k = 2
    im = Image.new("RGBA", ((bw + 40) * k, (bh + 40) * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # 影
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([20 * k, 28 * k, (20 + bw) * k, (28 + bh) * k], radius=44 * k,
                                         fill=(120, 90, 170, 90))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(8 * k)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([20 * k, 20 * k, (20 + bw) * k, (20 + bh) * k], radius=44 * k,
                        fill=(255, 255, 255, 240), outline=(196, 168, 240, 255), width=6 * k)
    fk = font(900, size * k)
    y = (20 + pad_y) * k
    for t in lines:
        d.text(((20 + bw / 2) * k, y + lh * k / 2), t, font=fk, fill=(92, 70, 140, 255), anchor="mm")
        y += (lh + gap) * k
    # 左上のハート飾り
    d.polygon(heart_poly(26 * k, 26 * k, 1.5 * k), fill=(255, 126, 176, 255))
    return pil_to_pm(im.resize((bw + 40, bh + 40), Image.LANCZOS))


def make_label(text, size, fill, stroke, stroke_fill, weight=900):
    f = font(weight, size)
    bb = f.getbbox(text, stroke_width=stroke)
    im = Image.new("RGBA", (bb[2] - bb[0] + 30, bb[3] - bb[1] + 30), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((15 - bb[0], 15 - bb[1]), text, font=f, fill=fill,
                            stroke_width=stroke, stroke_fill=stroke_fill)
    return pil_to_pm(im)


def make_pill(text):
    f = font(900, 40)
    bb = f.getbbox(text)
    w, h = bb[2] - bb[0] + 70, 74
    k = 2
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=h * k // 2, fill=(160, 132, 230, 235))
    d.text((w * k / 2, h * k / 2 + 2 * k), text, font=font(900, 40 * k), fill=(255, 255, 255, 255), anchor="mm")
    return pil_to_pm(im.resize((w, h), Image.LANCZOS))


SPR = {
    "heart": make_heart(),
    "heart2": make_heart((255, 170, 205)),
    "heart3": make_heart((190, 160, 255)),
    "star": make_star(),
    "note": make_glyph("♪", 120, (150, 124, 240)),
    "note2": make_glyph("♫", 120, (255, 120, 170)),
    "exclaim": make_exclaim(),
    "blush_lines": make_blush_lines(),
    "pill": make_pill(TL.get("pill", "♡ じこしょうかい ♡")),
    "credit": make_label(TL["credit"], 22, (255, 255, 255, 235), 3, (70, 55, 110, 200), weight=700) if TL.get("credit") else None,
    "doki": make_label("ドキッ", 86, (255, 104, 160, 255), 12, (255, 255, 255, 255)),
    "end_title": make_label(TL.get("end_title", "よろしくね♡"), 120, (255, 112, 168, 255), 14, (255, 255, 255, 255)),
}
SUBS = [make_textbox(l["sub"]) for l in TL["lines"]]


def spr_M(img, x, y, scale=1.0, rot=0.0):
    h, w = img.shape[:2]
    return T(x, y) @ R(rot) @ Sc(scale) @ T(-w / 2, -h / 2)


# ------------------------------------------------------------------ background
def make_bg():
    y = np.linspace(0, 1, H)[:, None, None]
    top = np.array([236, 226, 255]) / 255
    bot = np.array([255, 226, 240]) / 255
    g = top * (1 - y) + bot * y
    g = np.broadcast_to(g, (H, W, 3)).astype(np.float32).copy()
    # 水玉(周期 sx=120, sy=240 で千鳥)
    PH, PW = H + 240, W + 120
    dots = Image.new("L", (PW * 2, PH * 2), 0)
    d = ImageDraw.Draw(dots)
    r = 20 * 2
    for j in range(-1, PH // 120 + 2):
        for i in range(-1, PW // 120 + 2):
            cx = (i * 120 + (60 if j % 2 else 0)) * 2
            cy = (j * 120) * 2
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    dots = np.asarray(dots.resize((PW, PH), Image.LANCZOS)).astype(np.float32) / 255
    return g, dots


BG, DOTS = make_bg()
PREVIEW = "--preview" in sys.argv          # 確認用: 後処理なし・15fps・半分の大きさ
RICH = "--plain" not in sys.argv and not PREVIEW


def make_lens():
    """眼鏡のフレームの左右それぞれに楕円を当てはめ、その内側をレンズとみなす(フレームが途切れていても大丈夫)"""
    g = L["glasses"]
    fa = (g["img"][:, :, 3] > 0.25).astype(np.uint8)
    ys, xs = np.nonzero(fa)
    mid = (xs.min() + xs.max()) / 2
    m = np.zeros(fa.shape, np.uint8)
    cs = []
    for sel in (xs < mid - 0.09 * (xs.max() - xs.min()), xs > mid + 0.09 * (xs.max() - xs.min())):
        P = np.stack([xs[sel], ys[sel]], 1).astype(np.float32)
        for _ in range(3):
            (cx, cy), (ax1, ax2), ang = cv2.fitEllipse(P)
            c_, s_ = np.cos(np.radians(ang)), np.sin(np.radians(ang))
            u = (P[:, 0] - cx) * c_ + (P[:, 1] - cy) * s_
            v = -(P[:, 0] - cx) * s_ + (P[:, 1] - cy) * c_
            r = np.sqrt((u / (ax1 / 2)) ** 2 + (v / (ax2 / 2)) ** 2)
            P = P[np.abs(r - 1) < 0.1]
        cv2.ellipse(m, ((cx, cy), (ax1 * 0.95, ax2 * 0.95), ang), 1, -1)
        cs.append(np.array([cx + g["off"][0], cy + g["off"][1]]) / WS)
    m = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.5)
    return m, cs


LENS, LENS_C = make_lens()


def hl_point(side):
    """瞳のハイライトでいちばん明るいかたまりの中心(キャンバス座標)"""
    if f"eye_highlight_{side}" not in L:
        return None
    h_ = L[f"eye_highlight_{side}"]
    a_ = cv2.GaussianBlur(h_["img"][:, :, 3] * h_["img"][:, :, :3].mean(2), (0, 0), 4)
    _, _, _, (x_, y_) = cv2.minMaxLoc(a_)
    return ((x_ + h_["off"][0]) / WS, (y_ + h_["off"][1]) / WS)


HL_PT = {s_: hl_point(s_) for s_ in ("R", "L")}


def make_bokeh(color, r=128):
    yy, xx = np.mgrid[-r - 4:r + 4, -r - 4:r + 4]
    d = np.sqrt(xx ** 2 + yy ** 2) / r
    a = np.clip((1 - d) / 0.06, 0, 1) * (0.75 + 0.25 * np.clip((d - 0.75) / 0.25, 0, 1))   # ふちが少し明るい
    a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), 2.0)
    im = np.zeros(a.shape + (4,), np.float32)
    im[:, :, :3] = np.array(color, np.float32) / 255 * a[:, :, None]
    im[:, :, 3] = a
    return im


BOKEH_SPR = [make_bokeh(c) for c in ((255, 196, 228), (214, 196, 255), (255, 244, 250), (255, 214, 200))]
BOKEH_SOFT = [cv2.GaussianBlur(b, (0, 0), 10) for b in BOKEH_SPR]
_br = np.random.default_rng(23)
BOKEH_BACK = [dict(x=_br.uniform(0, W), y=_br.uniform(0, H), r=_br.uniform(26, 80), k=int(_br.integers(0, 4)),
                   a=_br.uniform(0.22, 0.42), sp=_br.uniform(6, 14), ph=_br.uniform(0, 6.28), f=int(_br.integers(1, 3)))
              for _ in range(16)]
BOKEH_FRONT = [dict(x=x_, y=_br.uniform(200, H - 200), r=_br.uniform(110, 190), k=int(_br.integers(0, 4)),
                    a=_br.uniform(0.1, 0.17), sp=_br.uniform(8, 16), ph=_br.uniform(0, 6.28), f=1)
               for x_ in (40, 120, 960, 1050, 70)]
_yy, _xx = np.mgrid[0:H, 0:W].astype(np.float32)
VIG = (((_xx - W / 2) / (W * 0.62)) ** 2 + ((_yy - H * 0.47) / (H * 0.6)) ** 2).astype(np.float32)
VIG = np.clip(VIG, 0, 1.6) ** 1.6
LEAK = np.exp(-(((_xx - W * 0.95) / 420) ** 2 + ((_yy - H * 0.06) / 520) ** 2)).astype(np.float32)
del _yy, _xx
BG1M = ((1 - BG) * 0.38).astype(np.float32)
BG_ROW, BG1M_ROW = np.ascontiguousarray(BG[:, 0]), np.ascontiguousarray(BG1M[:, 0])   # 縦のグラデーションなので行ごとの値
assert (BG == BG_ROW[:, None]).all() and (BG1M == BG1M_ROW[:, None]).all()
K9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
K13 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))


def bokeh_pos(b, t, cam, par_k):
    if LOOP:
        y = b["y"] - 40 * math.sin(2 * math.pi * b["f"] * t / DUR + b["ph"])
    else:
        y = (b["y"] - b["sp"] * t) % (H + 400) - 200
    x = b["x"] + 18 * math.sin(2 * math.pi * t / (DUR if LOOP else 9.0) + b["ph"])
    return x + par_k * cam[0], y + par_k * cam[1]


def draw_bokeh(fr, lst, sprs, t, cam, par_k):
    for b in lst:
        x, y = bokeh_pos(b, t, cam, par_k)
        s_ = sprs[b["k"]]
        draw_affine(fr, s_, T(x, y) @ Sc(b["r"] / 128) @ T(-s_.shape[1] / 2, -s_.shape[0] / 2), b["a"])


def half_blur(img, sigma):
    h, w = img.shape[:2]
    sm = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    sm = cv2.GaussianBlur(sm, (0, 0), sigma / 2)
    return cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)
rng = np.random.default_rng(7)
BG_PARTS = []
for i in range(18):
    BG_PARTS.append(dict(kind=rng.choice(["star", "heart2", "heart3", "star"]),
                         x=rng.uniform(40, W - 40), y0=rng.uniform(0, H), sp=rng.uniform(18, 45),
                         sc=rng.uniform(0.12, 0.28), ph=rng.uniform(0, 6.28), tw=rng.uniform(1.2, 2.6)))


# ------------------------------------------------------------------ keyframes
def ease(kind, u):
    if kind == "in":
        return u * u
    if kind == "io":
        return u * u * (3 - 2 * u)
    if kind == "out":
        return 1 - (1 - u) ** 3
    if kind == "back":
        c1 = 1.9
        c3 = c1 + 1
        return 1 + c3 * (u - 1) ** 3 + c1 * (u - 1) ** 2
    if kind == "step":
        return 1.0 if u >= 1 else 0.0
    return u


def kf(t, keys):
    """keys: [(time, value, ease)], ease は前のキーからこのキーへの補間"""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0, *_), (t1, v1, *e) in zip(keys, keys[1:]):
        if t <= t1:
            u = (t - t0) / max(1e-6, t1 - t0)
            return v0 + (v1 - v0) * ease(e[0] if e else "io", u)
    return keys[-1][1]


LS = [l["start"] for l in TL["lines"]]
_sp = WORK / "audio" / "spans.json"
SPANS = json.loads(_sp.read_text())["spans"] if _sp.exists() else []
EV = {e["kind"]: e["t"] for e in TL.get("events", [])}
END = DUR
NEVER = 1e9

if "keys" in TL:
    K = {k_: [tuple(x) for x in v_] for k_, v_ in TL["keys"].items()}
    HOPS = [tuple(h) for h in TL.get("hops", [])]
    HOP_LAND = TL.get("hop_land", 0.2)
    BLINKS = TL.get("blinks", [])
    IDLE = dict(z=4.0, x=8 / 3, br=4.0, wave=1.0)
elif not LOOP:
    K = {
        "angX": [(0, -0.55), (EV["notice"], -0.55), (EV["notice"] + 0.28, 0.05, "back"), (1.5, 0.0),
                 (3.2, 0.0), (3.5, 0.22), (4.9, 0.22), (5.4, -0.05), (9.05, -0.05), (9.55, 0.7),
                 (11.45, 0.7), (11.78, 0.0, "back"), (END, 0.0)],
        "angY": [(0, 0.4), (EV["notice"], 0.4), (EV["notice"] + 0.25, -0.25, "back"), (1.6, -0.05),
                 (3.2, -0.05), (3.5, 0.12), (5.2, 0.12), (5.5, 0.0), (9.05, 0.0), (9.55, 0.5),
                 (11.45, 0.5), (11.78, -0.15, "back"), (12.2, 0.0), (END, 0.0)],
        "angZ": [(0, -3), (EV["notice"], -3), (EV["notice"] + 0.3, 0, "back"), (3.2, 0), (3.55, 6, "back"),
                 (5.0, 6), (5.5, -2), (9.05, -2), (9.55, -5), (11.45, -5), (11.82, 4, "back"),
                 (13.9, 4), (14.4, 7), (END, 7)],
        # 視線: 首より少し先に動く
        "gazeX": [(0, -0.5), (EV["notice"] - 0.02, -0.5), (EV["notice"] + 0.08, 0.0, "out"), (9.0, 0.0),
                  (9.12, 0.8, "out"), (11.45, 0.8), (11.55, 0.0, "out"), (END, 0.0)],
        "gazeY": [(0, 0.45), (EV["notice"] - 0.02, 0.45), (EV["notice"] + 0.08, 0.0, "out"), (9.0, 0.0),
                  (9.12, 0.3, "out"), (11.45, 0.3), (11.55, 0.0, "out"), (END, 0.0)],
        "happy": [(0, 0), (3.2, 0), (3.32, 1, "out"), (5.15, 1), (5.3, 0, "out"),
                  (11.68, 0), (11.8, 1, "out"), (13.75, 1), (13.9, 0, "out"), (END, 0)],
        "trouble": [(0, 0), (9.0, 0), (9.35, 1), (11.5, 1), (11.72, 0), (END, 0)],
        "browY": [(0, 0), (EV["notice"] - 0.02, 0), (EV["notice"] + 0.1, -16, "out"), (2.6, -16), (3.0, 0), (END, 0)],
        "eyeOpen": [(0, 0.9), (EV["notice"] - 0.02, 0.9), (EV["notice"] + 0.1, 1.08, "out"), (2.6, 1.08), (3.0, 1),
                    (9.05, 1), (9.5, 0.84), (11.5, 0.84), (11.75, 1), (END, 1)],
        "blush": [(0, 1.0), (3.2, 1.0), (3.5, 1.5), (5.3, 1.5), (5.7, 1.0), (9.0, 1.0), (9.5, 2.3),
                  (11.55, 2.3), (11.95, 1.5), (END, 1.5)],
        "blushLines": [(0, 0), (9.1, 0), (9.45, 1, "out"), (11.55, 1), (11.85, 0), (END, 0)],
        "zoom": [(0, 1.0), (EV["notice"] - 0.05, 1.0), (EV["notice"] + 0.12, 1.05, "out"), (1.6, 1.03),
                 (9.05, 1.03), (9.65, 1.16), (11.5, 1.16), (11.82, 1.0, "back"), (13.8, 1.0), (END, 1.05)],
        "mouthIdle": [(0, 0), (3.22, 0, "step"), (3.25, 1, "step"), (5.15, 1, "step"), (5.2, 0, "step"),
                      (11.68, 0, "step"), (11.72, 1, "step"), (END, 1, "step")],
        "mouthA": [(0, 0), (END, 0)],
    }
    HOPS = [(EV["notice"] + 0.02, 22, 0.28), (3.32, 16, 0.3), (EV["hop"] + 0.02, 34, 0.36), (EV["hearts"], 14, 0.26)]
    BLINKS = [0.55, 2.75, 6.1, 7.55, 10.0, 10.38, 14.7, 16.3]
    IDLE = dict(z=4.1, x=5.3, br=3.3, wave=1.0)
elif ALLURE:
    # 「ふふっ……見とれてた？」8秒ループ
    K = {
        "angX": [(0, 0.0), (0.7, 0.0), (1.05, 0.42, "out"), (1.5, 0.38), (1.85, 0.0), (2.4, 0.0),
                 (2.62, -0.26, "out"), (3.15, -0.2), (3.5, -0.06), (4.6, -0.06), (4.95, 0.14), (5.4, 0.04),
                 (8.0, 0.0)],
        "squint": [(0, 0.0), (3.28, 0.0), (3.38, 0.6, "out"), (3.58, 0.6), (3.85, 0.0), (8.0, 0.0)],
        "angY": [(0, 0.05), (1.75, 0.05), (2.0, -0.1, "out"), (2.4, 0.0), (3.3, 0.0), (3.8, 0.12), (4.6, 0.12),
                 (4.9, -0.05, "out"), (5.6, 0.05), (8.0, 0.05)],
        "angZ": [(0, -3), (0.7, -3), (1.15, 2), (1.5, 2), (1.8, -2), (2.4, -2), (2.75, 6, "out"), (3.1, 6),
                 (3.4, 4), (4.5, 4), (4.9, -5), (5.3, -5), (6.2, -1), (7.3, -3), (8.0, -3)],
        "bodyX": [(0, 0.0), (5.3, 0.0), (5.62, -11), (5.7, -11), (6.05, 11), (6.13, 11),
                  (6.45, -4), (6.53, -4), (6.85, 0.0), (8.0, 0.0)],
        "bodyTwist": [(0, 0.0), (5.3, 0.0), (5.62, -1), (5.7, -1), (6.05, 1), (6.13, 1),
                      (6.45, -0.4), (6.53, -0.4), (6.85, 0.0), (8.0, 0.0)],
        "bodyZ": [(0, 0.0), (2.45, 0.0), (2.75, 0.8), (3.1, 0.8), (3.5, 0.0), (8.0, 0.0)],
        "bodyY": [(0, 0.0), (1.62, 0.0), (1.78, 9, "out"), (1.86, 0.0, "in"), (3.8, 0.0), (4.6, 8, "back"),
                  (5.2, 8), (5.6, 0.0), (6.7, 0.0), (6.78, -6, "out"), (6.88, 0.0, "in"), (8.0, 0.0)],
        "shrug": [(0, 0.0), (4.85, 0.0), (5.07, 1.0, "out"), (5.22, 0.0, "in"), (8.0, 0.0)],
        "gazeX": [(0, 0.0), (0.7, 0.0), (0.82, 0.85, "out"), (1.45, 0.85), (1.57, 0.0, "out"), (8.0, 0.0)],
        "gazeY": [(0, 0.1), (0.7, 0.1), (0.82, 0.35, "out"), (1.45, 0.35), (1.57, 0.1, "out"), (8.0, 0.1)],
        "eyeOpen": [(0, 0.8), (0.7, 0.8), (0.85, 0.72), (1.5, 0.72), (1.7, 0.84), (2.4, 0.88), (3.3, 0.8),
                    (4.6, 0.74), (4.85, 0.95, "out"), (5.4, 0.86), (7.4, 0.8), (8.0, 0.8)],
        "winkL": [(0, 0), (2.45, 0), (2.55, 1, "in"), (2.95, 1), (3.12, 0, "out"), (8.0, 0)],
        "winkR": [(0, 0), (8.0, 0)],
        "trouble": [(0, 0.35), (2.4, 0.35), (2.55, 0.0), (3.3, 0.0), (3.6, 0.45), (4.6, 0.45), (4.8, 0.0),
                    (6.6, 0.0), (7.4, 0.35), (8.0, 0.35)],
        "browY": [(0, 0), (8.0, 0)],
        "blush": [(0, 1.3), (2.4, 1.3), (2.7, 1.8), (5.5, 1.8), (7.5, 1.3), (8.0, 1.3)],
        "blushLines": [(0, 0), (8.0, 0)],
        "zoom": [(0, 1.08), (3.2, 1.08), (4.6, 1.15), (4.85, 1.12, "out"), (6.8, 1.1), (8.0, 1.08)],
        "happy": [(0, 0), (8.0, 0)],
        "mouthIdle": [(0, 0), (2.45, 0, "step"), (2.5, 1, "step"), (3.1, 1, "step"), (3.15, 0, "step"),
                      (5.25, 0, "step"), (5.3, 1, "step"), (6.7, 1, "step"), (6.75, 0, "step"), (8.0, 0, "step")],
        "mouthA": [(0, 0), (8.0, 0)],
    }
    HOPS = [(1.8, 22, 0.32), (3.32, 4.5, 0.14), (3.47, 4, 0.14), (3.62, 3, 0.14)]
    HOP_LAND = 0.25
    BLINKS = [1.62, 5.2, 7.45]
    IDLE = dict(z=4.0, x=8 / 3, br=4.0, wave=1.0)
else:
    # 「目が合うと、そらす」8秒ループ(最初と最後が同じ状態)
    K = {
        "angX": [(0, 0.0), (1.95, 0.0), (2.3, 0.06, "out"), (4.0, 0.06), (4.45, -0.55), (5.95, -0.55),
                 (6.2, -0.42), (6.55, -0.42), (6.7, -0.55, "out"), (7.2, -0.55), (7.9, 0.0), (8.0, 0.0)],
        "angY": [(0, 0.35), (1.95, 0.35), (2.3, -0.05, "out"), (4.0, -0.05), (4.45, 0.12), (7.2, 0.12),
                 (7.9, 0.35), (8.0, 0.35)],
        "angZ": [(0, -2), (1.95, -2), (2.35, 2, "back"), (4.0, 3), (4.45, -4), (7.2, -4), (7.9, -2), (8.0, -2)],
        "gazeX": [(0, 0), (3.95, 0), (4.07, -0.9, "out"), (5.85, -0.9), (5.98, 0.45, "out"), (6.5, 0.45),
                  (6.6, -0.9, "out"), (7.25, -0.9), (7.8, 0), (8.0, 0)],
        "gazeY": [(0, 0.75), (1.78, 0.75), (1.9, -0.05, "out"), (3.95, -0.05), (4.07, 0.25, "out"), (5.85, 0.25),
                  (5.98, 0.0, "out"), (6.5, 0.0), (6.6, 0.3, "out"), (7.25, 0.3), (7.8, 0.75), (8.0, 0.75)],
        "eyeOpen": [(0, 0.8), (1.78, 0.8), (1.9, 1.07, "out"), (2.7, 1.0), (3.95, 1.0), (4.1, 0.86), (7.3, 0.86),
                    (7.8, 0.8), (8.0, 0.8)],
        "trouble": [(0, 0), (3.9, 0), (4.2, 1), (7.2, 1), (7.8, 0), (8.0, 0)],
        "browY": [(0, 0), (1.8, 0), (1.95, -12, "out"), (2.8, -4), (3.9, -4), (4.2, 0), (8.0, 0)],
        "blush": [(0, 1.0), (2.3, 1.0), (3.2, 2.2), (7.0, 2.2), (7.9, 1.0), (8.0, 1.0)],
        "blushLines": [(0, 0), (2.9, 0), (3.3, 1, "out"), (7.0, 1), (7.7, 0), (8.0, 0)],
        "zoom": [(0, 1.55), (1.95, 1.55), (2.3, 1.6, "out"), (3.9, 1.62), (4.5, 1.58), (8.0, 1.55)],
        "happy": [(0, 0), (8.0, 0)],
        "mouthIdle": [(0, 0), (8.0, 0)],
        "mouthA": [(0, 0), (1.9, 0), (2.0, 0.45, "out"), (2.6, 0.0), (8.0, 0)],
    }
    HOPS = [(1.95, 8, 0.25)]
    BLINKS = [0.9, 3.15, 4.55, 7.05]
    IDLE = dict(z=4.0, x=8 / 3, br=4.0, wave=1.0)


LIFE_P = DUR if LOOP else 8.0      # ゆらぎの周期(ループの長さで割り切れる周波数だけ使う)
# (振幅, [(周波数の倍数, 位相)]): angZ(度), angX, angY
LIFE = [(0.9, [(1, 0.3), (3, 1.7), (5, 4.1)]),
        (0.045, [(2, 1.1), (3, 2.9), (7, 0.4)]),
        (0.04, [(1, 2.2), (4, 0.7), (6, 5.0)])]
# 視線の小さな跳び: (時刻, gazeX, gazeY)
SACC = [(0.25, 0.06, -0.04), (2.05, -0.07, 0.03), (3.95, 0.05, 0.05), (4.75, -0.05, -0.02),
        (6.3, 0.07, 0.02), (7.35, 0.0, 0.0)] if LOOP else []
if "saccades" in TL:
    SACC = [tuple(s_) for s_ in TL["saccades"]]
NODS = [tuple(n_) for n_ in TL.get("nods", [])]


def nod_sum(t):
    """うなずき(angY, angX, angZ の足し算)。1 回 0.38 秒"""
    y = x = z = 0.0
    for t0, ay, ax, az in NODS:
        u = (t - t0) / 0.38
        if 0 <= u < 1:
            b = math.sin(math.pi * u) ** 1.5
            y += ay * b; x += ax * b; z += az * b
    return y, x, z


def ev_last(t, kind, default=None):
    """t までに起きた kind の演出のうち最後の時刻"""
    best = NEVER if default is None else default
    for e in TL.get("events", []):
        if e["kind"] == kind and e["t"] <= t + 1e-9 and (best == NEVER or e["t"] > best):
            best = e["t"]
    return best


def life(t, ch):
    amp, comps = LIFE[ch]
    return amp * sum(math.sin(2 * math.pi * k * t / LIFE_P + ph) / (1 + 0.5 * i)
                     for i, (k, ph) in enumerate(comps)) / 1.6


def saccade(t):
    if not SACC:
        return 0.0, 0.0
    tt = t % LIFE_P if LOOP else t
    i = len(SACC) - 1
    ti = SACC[i][0] - LIFE_P
    for j, s_ in enumerate(SACC):
        if s_[0] <= tt:
            i, ti = j, s_[0]
    prev, cur = SACC[i - 1], SACC[i]
    u = ease("out", min(1.0, (tt - ti) / 0.06))
    return prev[1] + (cur[1] - prev[1]) * u, prev[2] + (cur[2] - prev[2]) * u


def body_wp(p):
    if BODY_TURN is not None:
        return (*BODY_TURN, AXB * p["bodyAng"], 0.0, 1.0)
    return (*WARP_BODY, AXB * p["bodyAng"], 0.0)


def hop_y(t):
    y = 0.0
    for t0, a, d in HOPS:
        u = (t - t0) / d
        if 0 <= u <= 1:
            y -= a * math.sin(math.pi * u)
        elif 1 < u < 1.6:  # 着地の小さな沈み込み
            y += a * HOP_LAND * math.sin(math.pi * (u - 1) / 0.6)
    return y


def blink(t):
    e = 1.0
    for b in BLINKS:
        u = t - b
        if 0 <= u < 0.07:
            v = 1 - ease("in", u / 0.07)
        elif 0.07 <= u < 0.11:
            v = 0.0
        elif 0.11 <= u < 0.27:
            v = ease("out", (u - 0.11) / 0.16)
        else:
            continue
        e = min(e, v)
    return e


# ------------------------------------------------------------------ lip sync
def lipsync():
    if not (WORK / "audio" / "voice_track.wav").exists():
        return np.zeros(NF), np.zeros(NF)
    y, sr = sf.read(WORK / "audio" / "voice_track.wav")
    hop = sr // FPS
    o = np.zeros(NF)
    for i in range(NF):
        seg = y[i * hop: i * hop + hop]
        if len(seg) == 0:
            continue
        db = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-7)
        o[i] = np.clip((db + 40) / 22, 0, 1)
    sm = np.zeros(NF)
    for i in range(1, NF):
        a = 0.75 if o[i] > sm[i - 1] else 0.45
        sm[i] = sm[i - 1] + (o[i] - sm[i - 1]) * a
    slow = np.zeros(NF)
    for i in range(1, NF):
        slow[i] = slow[i - 1] + (sm[i] - slow[i - 1]) * 0.12
    return sm ** 0.85, slow


MOUTH, MOUTH_SLOW = lipsync()


def line_at(t):
    for i, (a, b) in enumerate(SPANS):
        if a - 0.05 <= t <= b + 0.12:
            return i
    return None


# ------------------------------------------------------------------ params & physics
def base_params(t, fi):
    p = {k: kf(t, v) for k, v in K.items()}
    p["angZ"] += 1.2 * math.sin(2 * math.pi * t / IDLE["z"]) + life(t, 0)
    p["angX"] += 0.05 * math.sin(2 * math.pi * t / IDLE["x"]) + life(t, 1)
    p["angY"] += life(t, 2)
    ny, nx, nz = nod_sum(t)
    p["angY"] += 1.5 * ny
    p["angX"] += nx
    p["angZ"] += nz
    p["nodY"] = 110 * ny
    p["bodyY"] = p.get("bodyY", 0.0) + 45 * ny
    _gx, _gy = saccade(t)
    p["gazeX"] += _gx
    p["gazeY"] += _gy
    li = line_at(t)
    talk = 0.0
    if li is not None and TL["lines"][li]["expr"] in ("talk", "surprised"):
        talk = 1.0
    if li is not None:
        p["angX"] += 0.07 * talk * math.sin(2 * math.pi * (t - LS[li]) / 2.3)
    p["angY"] += 0.16 * MOUTH_SLOW[min(fi, NF - 1)]
    p["breath"] = math.sin(2 * math.pi * t / IDLE["br"])
    p["hop"] = hop_y(t)
    p["blink"] = blink(t)
    for k_ in ("bodyX", "bodyZ", "bodyY", "bodyTwist", "shrug", "winkL", "winkR", "squint"):
        p.setdefault(k_, 0.0)
    p["angX"] += 0.2 * p["bodyTwist"]
    # 体は頭の向きを少し遅れて追う
    tl = (t - BODY_LAG) % DUR if LOOP else max(0.0, t - BODY_LAG)
    p["bodyAng"] = (BODY_FOLLOW * (kf(tl, K["angX"]) + 0.05 * math.sin(2 * math.pi * tl / IDLE["x"]) + life(tl, 1))
                    + 0.35 * p["bodyTwist"])
    # 顔と体の向きの大きさ(タイムラインの "turn")
    p["angX"] *= TURN
    p["angY"] *= TURN
    p["bodyAng"] *= TURN
    # カメラの漂い(画面px)とズームの呼吸
    p["camX"] = 5.0 * math.sin(2 * math.pi * t / LIFE_P + 0.6) + 2.0 * math.sin(2 * math.pi * 3 * t / LIFE_P + 1.9)
    p["camY"] = 3.5 * math.sin(2 * math.pi * 2 * t / LIFE_P + 2.4)
    p["zoom"] *= 1 + 0.006 * math.sin(2 * math.pi * 2 * t / LIFE_P)
    if ALLURE:
        p["bodyX"] += 5.0 * math.sin(2 * math.pi * t / 4.0)
        p["bodyZ"] += 0.7 * math.sin(2 * math.pi * t / 8.0)
    return p


def sway_matrix(p):
    return T(p["bodyX"], p["bodyY"]) @ about(R(p["bodyZ"]), 876, 2336)


def head_ref(p):
    th = math.radians(p["angZ"])
    xr = (NECK[1] - 700) * math.sin(th) + p["angX"] * 8 + 0.5 * AXF * p["angX"] + p["bodyX"] + (2336 - 700) * math.sin(math.radians(p["bodyZ"]))
    yr = p["hop"] - 5 * p["breath"] + p["bodyY"] + p.get("nodY", 0.0)
    return xr, yr


def bust_ref(p):
    a = 2336 - BUST_ANCHOR[1]
    return (p["bodyX"] + a * math.sin(math.radians(p["bodyZ"])) + 14 * p["bodyTwist"] + 0.87 * AXB * p["bodyAng"],
            p["hop"] - a * 0.004 * p["breath"] + p["bodyY"] - 4 * p["shrug"])


def simulate():
    sub = 4
    dt = 1 / (FPS * sub)
    reps = 3 if LOOP else 1
    n = NF * sub * reps + 2
    xs, ys, ths = np.zeros(n), np.zeros(n), np.zeros(n)
    bxs, bys = np.zeros(n), np.zeros(n)
    for i in range(n):
        t = i * dt
        if LOOP:
            t = t % DUR
        p = base_params(t, min(int(t * FPS), NF - 1))
        xs[i], ys[i] = head_ref(p)
        bxs[i], bys[i] = bust_ref(p)
        ths[i] = math.radians(p["angZ"])
    ax = np.gradient(np.gradient(xs, dt), dt)
    ay = np.gradient(np.gradient(ys, dt), dt)
    bax = np.gradient(np.gradient(bxs, dt), dt)
    bay = np.gradient(np.gradient(bys, dt), dt)
    # 声: 音量の変化を縦の入力に
    tt = (np.arange(n) * dt) % DUR if LOOP else np.arange(n) * dt
    hb = []
    for grp in HAIR_BANDS:
        for c_ in grp:
            wind = c_["A"] * (np.sin(2 * np.pi * c_["k1"] * tt / LIFE_P + c_["p1"])
                              + 0.5 * np.sin(2 * np.pi * c_["k2"] * tt / LIFE_P + c_["p2"]))
            hb.append(dict(c=c_, wind=wind, x=0.0, v=0.0, x2=0.0, v2=0.0, pv=0.0,
                           w=2 * math.pi * c_["f"], w2=2 * math.pi * c_["f2"]))
    ms = np.interp(tt, np.arange(NF) / FPS, MOUTH)
    bay = bay + MOUTH_GAIN * np.gradient(ms, dt)
    bst = [dict(x=0.0, vx=0.0, y=0.0, vy=0.0, cx=0.0, cvx=0.0, cy=0.0, cvy=0.0, pvx=0.0, pvy=0.0) for _ in BUST_SIDES]
    wc, zc, gc = 2 * math.pi * CHILD["f"], CHILD["z"], CHILD["g"]
    out = []
    hx = hv = vy = vv = ph = pv = 0.0
    wh, zh = 2 * math.pi * 1.4, 0.2
    wv, zv = 2 * math.pi * 2.0, 0.25
    we, ze = 2 * math.pi * 1.1, 0.12
    Le = 120.0
    for i in range(n):
        hv += (-wh * wh * hx - 2 * zh * wh * hv - ax[i]) * dt
        hx += hv * dt
        vv += (-wv * wv * vy - 2 * zv * wv * vv - ay[i]) * dt
        vy += vv * dt
        pv += (-we * we * ph - 2 * ze * we * pv - ax[i] / Le) * dt
        ph += pv * dt
        rec = []
        for cfg, s_ in zip(BUST_SIDES, bst):
            j = max(0, i - int(round(cfg["delay"] / dt)))
            wx_, wy_ = 2 * math.pi * cfg["fx"], 2 * math.pi * cfg["fy"]
            zy_ = cfg["zy"] * (1.2 if s_["vy"] > 0 else 0.9)          # 下向きは強く、上向きは弱く減衰
            s_["vx"] += (-wx_ * wx_ * s_["x"] * (1 + (s_["x"] / 20) ** 2) - 2 * cfg["zx"] * wx_ * s_["vx"] - cfg["gx"] * bax[j]) * dt
            s_["x"] += s_["vx"] * dt
            s_["vy"] += (-wy_ * wy_ * s_["y"] * (1 + (s_["y"] / 30) ** 2) - 2 * zy_ * wy_ * s_["vy"] - cfg["gy"] * bay[j]) * dt
            s_["y"] += s_["vy"] * dt
            for k_, v_, lim in (("x", "vx", 30.0), ("y", "vy", 45.0)):   # 硬化ばねが暴れないよう内部も制限
                if abs(s_[k_]) > lim:
                    s_[k_] = math.copysign(lim, s_[k_]); s_[v_] *= 0.5
            a1x, a1y = (s_["vx"] - s_["pvx"]) / dt, (s_["vy"] - s_["pvy"]) / dt
            s_["pvx"], s_["pvy"] = s_["vx"], s_["vy"]
            s_["cvx"] += (-wc * wc * s_["cx"] - 2 * zc * wc * s_["cvx"] - gc * a1x) * dt
            s_["cx"] += s_["cvx"] * dt
            s_["cvy"] += (-wc * wc * s_["cy"] - 2 * zc * wc * s_["cvy"] - gc * a1y) * dt
            s_["cy"] += s_["cvy"] * dt
            Ly = 28.0 if s_["y"] > 0 else 34.0
            rec += [20 * math.tanh(s_["x"] / 20), Ly * math.tanh(s_["y"] / Ly), s_["vy"],
                    12 * math.tanh(s_["cx"] / 12), 12 * math.tanh(s_["cy"] / 12)]
        hrec = []
        for h_ in hb:
            c_ = h_["c"]
            h_["v"] += (-h_["w"] ** 2 * (h_["x"] - h_["wind"][i]) - 2 * c_["z"] * h_["w"] * h_["v"] - c_["g"] * ax[i]) * dt
            h_["x"] += h_["v"] * dt
            a1 = (h_["v"] - h_["pv"]) / dt
            h_["pv"] = h_["v"]
            h_["v2"] += (-h_["w2"] ** 2 * h_["x2"] - 2 * c_["z2"] * h_["w2"] * h_["v2"] - c_["g2"] * a1) * dt
            h_["x2"] += h_["v2"] * dt
            hrec += [40 * math.tanh(h_["x"] / 40), 16 * math.tanh(h_["x2"] / 16)]
        if i % sub == 0:
            out.append((float(np.clip(hx, -45, 45)), float(np.clip(vy, -25, 25)),
                        float(np.clip(ph, -0.45, 0.45) - ths[i] * 0.85), *[float(v_) for v_ in rec],
                        *[float(v_) for v_ in hrec]))
    return out[-NF:] if LOOP else out[:NF]


# ------------------------------------------------------------------ frame
def head_matrix(p):
    d_breath = -1236 * 0.004 * p["breath"]
    dxn = warp_fwd(NECK[0], NECK[1], body_wp(p))[0] - NECK[0]
    return (T(NECK[0] + p["angX"] * 8 + dxn, NECK[1] + d_breath + p.get("nodY", 0.0)) @ R(p["angZ"])
            @ T(-NECK[0], -NECK[1]))


def body_matrix(p):
    sy = 1 + 0.004 * p["breath"]
    return about(Sc(1, sy), 876, 2336)


def view_matrix(p):
    z = p["zoom"]
    return (T(SCREEN_F[0] + p.get("camX", 0.0), SCREEN_F[1] + p.get("camY", 0.0) + p["hop"] * S0 * z)
            @ Sc(S0 * z) @ T(-FOCUS[0], -FOCUS[1]))




def _D(old, new):
    return new if SPHERE else old


def par(p, depth):
    return T(p["angX"] * depth * PX, p["angY"] * depth * PY)


def render_char(p, phys):
    buf = np.zeros((H, W, 4), np.float32)
    V = view_matrix(p) @ sway_matrix(p)
    Hm = head_matrix(p)
    B = body_matrix(p)
    sway_x, sway_y, ear_phi = phys[:3]
    bphys = [phys[3:8], phys[8:13]]
    hb_phys = phys[13:]
    t = p["t"]
    axh, ayh = AXF * p["angX"], AYF * p["angY"]

    def wp_of(c_):
        return (c_[0], c_[1], c_[2], c_[3], c_[4] * axh, c_[4] * ayh) + ((1.0,) if SPHERE else ())

    WF, WFR, WBK = wp_of(WARP_FACE), wp_of(WARP_FRONT), wp_of(WARP_BACK)
    if FACEPROF:
        WF = WARP_FACE[:4] + (WARP_FACE[4] * axh, WARP_FACE[4] * ayh, 2.0) + FP_JAW
    WSD, WER = wp_of(WARP_SIDE), wp_of(WARP_EAR)
    WBD = body_wp(p)
    Hi = np.linalg.inv(Hm)

    def head_inv(depth, wp):
        d = par(p, depth)

        def f(cx, cy):
            x_, y_ = warp_inv(*apply(Hi, cx, cy), wp)
            return x_ - d[0, 2], y_ - d[1, 2]
        wpa, d0, d1 = np.array(wp, np.float64), float(d[0, 2]), float(d[1, 2])
        f.nb = lambda mx, my, shg, use_sh, x0, y0, Vi, o: _gm_head(
            mx, my, x0, y0, float(GRID), Vi, Hi, wpa, d0, d1, float(WS), float(o[0]), float(o[1]))
        return f

    def wloc(wp, depth, x, y):
        d = par(p, depth)
        return warp_aff(wp, x + d[0, 2], y + d[1, 2]) @ d

    def rigid(name, F, alpha=1.0):
        lay = L[name]
        draw_affine(buf, lay["img"], V @ F @ crop_to_canvas(lay), alpha)

    # --- hair_back
    def hair_inv(depth, root, tip, k, wp, bands, st):
        hin = head_inv(depth, wp)
        sg = (bands[1]["x"] - bands[0]["x"]) * 0.65

        def f(cx, cy):
            sx, sy = hin(cx, cy)
            n1 = np.zeros_like(sx); n2 = np.zeros_like(sx); den = np.zeros_like(sx)
            for j, b_ in enumerate(bands):          # 束ごとの揺れをなめらかにつなぐ
                g_ = np.exp(-0.5 * ((sx - b_["x"]) / sg) ** 2) + 1e-6
                n1 += g_ * st[2 * j]; n2 += g_ * st[2 * j + 1]; den += g_
            s1, s2 = n1 / den, n2 / den
            w = np.clip((sy - root) / (tip - root), 0, 1)
            wave = 2.0 * np.sin(2 * math.pi * t * IDLE["wave"] + sy / 90.0 + sx / 160.0)
            return (sx - k * (s1 * w ** 1.5 + s2 * w ** 3) - wave * w ** 1.6,
                    sy - sway_y * k * 0.6 * w ** 1.6)
        d = par(p, depth)
        wpa, bxa, sta = np.array(wp, np.float64), np.array([b_["x"] for b_ in bands], np.float64), np.asarray(st, np.float64)
        ph = 2 * math.pi * t * IDLE["wave"]
        dx_ = (bxa[-1] - bxa[0]) / (len(bxa) - 1)
        uni = bool(np.allclose(np.diff(bxa), dx_, rtol=0, atol=1e-9))     # 束が等間隔なら exp をまとめられる
        dlt = dx_ / sg
        C = np.exp(-0.5 * dlt * dlt * (2 * np.arange(len(bxa) - 1) + 1))
        f.nb = lambda mx, my, shg, use_sh, x0, y0, Vi, o: _gm_hair(
            mx, my, x0, y0, float(GRID), Vi, Hi, wpa, float(d[0, 2]), float(d[1, 2]), float(WS), float(o[0]), float(o[1]),
            bxa, sta, float(sg), float(root), float(tip), float(k), ph, float(sway_y), uni, float(dlt), C)
        return f

    def ramp_inv(base, depth, ya, yb):
        """base(奥行き 0 で計算した逆写像)に、y で ya→yb と増える平行移動(奥行き depth ぶん)を足す"""
        d = par(p, depth)
        dx, dy = float(d[0, 2]), float(d[1, 2])

        def f(cx, cy):
            sx, sy = base(cx, cy)
            r = smoothstep(ya, yb, sy)
            return sx - dx * r, sy - dy * r
        if hasattr(base, "nb"):
            def nb(mx, my, shg, use_sh, x0, y0, Vi, o):
                base.nb(mx, my, shg, use_sh, x0, y0, Vi, o)
                r = smoothstep(ya, yb, (my + o[1]) / WS)
                mx -= (dx * WS * r).astype(np.float32)
                my -= (dy * WS * r).astype(np.float32)
            f.nb = nb
        return f

    def mix_inv(a_, b_, ya, yb):
        """y が ya より上は a_、yb より下は b_ の逆写像。そのあいだはなめらかにつなぐ"""
        def f(cx, cy):
            ax_, ay_ = a_(cx, cy)
            bx_, by_ = b_(cx, cy)
            w = smoothstep(ya, yb, ay_)
            return ax_ * (1 - w) + bx_ * w, ay_ * (1 - w) + by_ * w
        if hasattr(a_, "nb") and hasattr(b_, "nb"):
            def nb(mx, my, shg, use_sh, x0, y0, Vi, o):
                a_.nb(mx, my, shg, use_sh, x0, y0, Vi, o)
                mx2, my2 = np.empty_like(mx), np.empty_like(my)
                b_.nb(mx2, my2, shg, use_sh, x0, y0, Vi, o)
                w = smoothstep(ya, yb, (my + o[1]) / WS).astype(np.float32)
                mx[...] = mx * (1 - w) + mx2 * w
                my[...] = my * (1 - w) + my2 * w
            f.nb = nb
        return f

    side_old = hair_inv(SIDE_D, 330, 1130, 0.6, WSD, HAIR_BANDS[1], hb_phys[14:28]) if NEWP else None
    if HSKULL is not None:
        # 前髪・横髪・後ろ髪の上のほうは、同じ頭蓋の球で動かす(ずれないので、下に隠れた絵が出てこない)
        WSK = wp_of(HSKULL)

        def skull_hair(root, tip, k, bands, st):
            return ramp_inv(hair_inv(0.0, root, tip, k, WSK, bands, st), HB_PAR, 250, 650)
        front_inv = skull_hair(330, 1130, 0.6, HAIR_BANDS[1], hb_phys[14:28])
        back_inv = mix_inv(skull_hair(380, 1130, 1.0, HAIR_BANDS[0], hb_phys[:14]),
                           hair_inv(0.0, 380, 1130, 1.0, WBK, HAIR_BANDS[0], hb_phys[:14]), *HB_MIX)
        side_inv = mix_inv(skull_hair(330, 1130, 0.6, HAIR_BANDS[1], hb_phys[14:28]), side_old, *HS_MIX) if NEWP else None
    else:
        front_inv = hair_inv(1.0, 330, 1130, 0.6, WFR, HAIR_BANDS[1], hb_phys[14:28])
        back_inv = hair_inv(-0.8, 380, 1130, 1.0, WBK, HAIR_BANDS[0], hb_phys[:14])
        side_inv = side_old
    lay = L["hair_back"]
    draw_remap(buf, lay, V, back_inv, layer_roi(lay, V @ Hm @ par(p, -0.8), 70))
    # --- body
    if BUST is None and BODY_TURN is not None:
        # 体のパーツなし(PSD のパーカー): 胴体の球だけで向きを変える(胸の揺れはなし)
        Bi0_ = np.linalg.inv(B)

        def body_inv0(cx, cy):
            return warp_inv(*apply(Bi0_, cx, cy), WBD)
        wbd0_ = np.array(WBD, np.float64)
        body_inv0.nb = lambda mx, my, shg, use_sh, x0, y0, Vi, o: _gm_head(
            mx, my, x0, y0, float(GRID), Vi, Bi0_, wbd0_, 0.0, 0.0, float(WS), float(o[0]), float(o[1]))
        lay = L["body"]
        draw_remap(buf, lay, V, body_inv0, layer_roi(lay, V @ B, 60))
    elif BUST is None:
        rigid("body", B)
    else:
        Bi_ = np.linalg.inv(B)

        tw = p["bodyTwist"]
        states = []
        for bb_, cfg, (tx, ty, vy_, c2x, c2y) in zip(BUST, BUST_SIDES, bphys):
            sd = cfg["side"]
            brk = math.sin(2 * math.pi * (t - cfg["bdelay"]) / IDLE["br"])
            rot = -0.18 * tx + sd * 0.06 * ty                      # 横に振れると傾き、沈むと外へ開く
            tx = tx + sd * 0.12 * ty + 14 * tw
            ty = ty - 3.0 * brk - tx * tx / 260                    # 呼吸で持ち上がる、横に振れると弧
            e = 0.07 * math.tanh((0.0022 * ty + 0.00012 * vy_) / 0.07) - 0.012 * brk
            states.append(dict(px=bb_["cx"], py=bb_["cy"] - 0.75 * bb_["ry"], tx=tx, ty=ty, rot=rot, e=e,
                               scx=(1 - 0.5 * e) * (1 + sd * 0.05 * tw), scy=1 + e, c2x=c2x, c2y=c2y,
                               cx=bb_["cx"], cy=bb_["cy"], side=sd))

        def bust_w(st, sx, sy):
            dx = sx - st["cx"]; dy = sy - (st["cy"] + 35)
            rx = np.where(dx * st["side"] > 0, 275.0, 225.0)
            ry = np.where(dy < 0, 300.0, 205.0)
            r = np.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
            return (1 - smoothstep(0.15, 1.0, r)) * smoothstep(1400, 1520, sy)

        def body_inv(cx, cy):
            sx, sy = warp_inv(*apply(Bi_, cx, cy), WBD)
            ox = np.zeros_like(sx); oy = np.zeros_like(sy); ws = np.zeros_like(sx)
            ox2 = np.zeros_like(sx); oy2 = np.zeros_like(sy)
            for st in states:
                u, v = sx - st["px"] - st["tx"], sy - st["py"] - st["ty"]
                c, s = math.cos(-math.radians(st["rot"])), math.sin(-math.radians(st["rot"]))
                u, v = c * u - s * v, s * u + c * v
                u, v = u / st["scx"], v / st["scy"]
                w = bust_w(st, sx, sy)
                ox += w * (st["px"] + u - sx); oy += w * (st["py"] + v - sy); ws += w
                r2 = np.sqrt(((sx - st["cx"]) / 160) ** 2 + ((sy - st["cy"] - 60) / 140) ** 2)
                w2 = (1 - smoothstep(0.1, 1.0, r2)) * smoothstep(1400, 1520, sy)
                ox2 -= w2 * st["c2x"]; oy2 -= w2 * st["c2y"]
            nrm = np.maximum(1.0, ws)
            sh = p["shrug"] + 0.11 * (p["breath"] + 1)   # 肩すくめ + 呼吸で肩が上下
            if sh > 1e-3:   # 肩すくめ: 両肩を持ち上げる
                g = (np.exp(-((sx - 360) ** 2 + (sy - 1330) ** 2) / (2 * 160 ** 2))
                     + np.exp(-((sx - 1400) ** 2 + (sy - 1330) ** 2) / (2 * 160 ** 2)))
                oy2 += 12 * sh * g
            return sx + ox / nrm + ox2, sy + oy / nrm + oy2

        def body_shade(sx, sy):
            m = np.ones_like(sx)
            for st in states:
                gt = np.exp(-(((sx - st["cx"]) / 90) ** 2 + ((sy - st["cy"] + 70) / 90) ** 2) / 2)
                gb = np.exp(-(((sx - st["cx"]) / 150) ** 2 + ((sy - st["cy"] - 125) / 45) ** 2) / 2)
                m += -0.8 * st["e"] * gt + 1.2 * st["e"] * gb
            return m

        S_ = np.array([[s_["px"], s_["py"], s_["tx"], s_["ty"], math.cos(-math.radians(s_["rot"])),
                        math.sin(-math.radians(s_["rot"])), s_["scx"], s_["scy"], s_["c2x"], s_["c2y"], s_["cx"], s_["cy"],
                        s_["side"], s_["e"]] for s_ in states], np.float64)
        shr_ = float(p["shrug"] + 0.11 * (p["breath"] + 1))
        wbd_ = np.array(WBD, np.float64)
        body_inv.nb = lambda mx, my, shg, use_sh, x0, y0, Vi, o: _gm_body(
            mx, my, shg, use_sh, x0, y0, float(GRID), Vi, Bi_, wbd_, S_, shr_, float(WS), float(o[0]), float(o[1]))
        body_inv.nb_shade = True        # 胸の陰影(body_shade)も一緒に計算する

        lay = L["body"]
        draw_remap(buf, lay, V, body_inv, layer_roi(lay, V @ B, 30), shade_fn=body_shade)
    # --- face base (首の付け根で頭の動きを弱める)
    Bi = np.linalg.inv(B)

    def neck_inv(cx, cy):
        hx_, hy_ = warp_inv(*apply(Hi, cx, cy), WF)
        bx_, by_ = warp_inv(*apply(Bi, cx, cy), WBD)
        w = 1 - smoothstep(1060, 1190, by_)
        return w * hx_ + (1 - w) * bx_, w * hy_ + (1 - w) * by_
    _wf, _wbd = np.array(WF, np.float64), np.array(WBD, np.float64)
    neck_inv.nb = lambda mx, my, shg, use_sh, x0, y0, Vi, o: _gm_neck(
        mx, my, x0, y0, float(GRID), Vi, Hi, _wf, Bi, _wbd, float(WS), float(o[0]), float(o[1]))

    # 奥側の耳: 頭の後ろへ回るので、横を向くほど消す
    ear_far = "L" if p["angX"] > 0 else "R"
    ear_fade = 1.0 - float(smoothstep(EAR_HIDE[0], EAR_HIDE[1], abs(p["angX"]))) if EAR_HIDE else 1.0
    if NEWP:
        for side in ("R", "L"):
            lay = L[f"ear_{side}"]
            draw_remap(buf, lay, V, head_inv(-0.2, WER), layer_roi(lay, V @ Hm @ par(p, -0.2), 50),
                       alpha=ear_fade if side == ear_far else 1.0)
        lay = L["earrings_ring"]            # 耳についたピアスは耳と一緒に(髪や顔が耳を隠したら一緒に隠れる)
        draw_remap(buf, lay, V, head_inv(-0.2, WER), layer_roi(lay, V @ Hm @ par(p, -0.2), 50),
                   alpha=ear_fade if ear_far == "L" else 1.0)
    # 奥側の横髪(顔の後ろに回すぶん)。顔より先に描くので、顔のふちが髪の手前に出る
    far_side, far_w = None, 0.0
    if NEWP and SWAP is not None:
        far_side = "L" if p["angX"] > 0 else "R"
        far_w = float(smoothstep(SWAP[0], SWAP[1], abs(p["angX"])))
        if far_w > 0.001:
            lay = L[f"hair_side_{far_side}"]
            draw_remap(buf, lay, V, side_inv, layer_roi(lay, V @ Hm @ par(p, SIDE_D), 70))
    if NECKP:
        # 首: 下の端は体、上の端は頭の動きを NECK_FOLLOW だけ追う(あごは首の上をすべる)
        def neck_inv2(cx, cy):
            hx_, hy_ = warp_inv(*apply(Hi, cx, cy), WF)
            bx_, by_ = warp_inv(*apply(Bi, cx, cy), WBD)
            w = NECK_FOLLOW * (1 - smoothstep(1000, 1200, by_))
            return w * hx_ + (1 - w) * bx_, w * hy_ + (1 - w) * by_
        _wfa, _wba, _nk = np.array(WF, np.float64), np.array(WBD, np.float64), {}

        def _neck_nb(mx, my, shg, use_sh, x0, y0, Vi, o):
            # 首・首のふちの線・影の形・影は同じ範囲に描くので、元の座標は 1 回だけ計算して使い回す
            key = (mx.shape, x0, y0, Vi.tobytes())
            if key not in _nk:
                ax_, ay_ = np.empty(mx.shape, np.float64), np.empty(mx.shape, np.float64)
                _gm_neck2(ax_, ay_, x0, y0, float(GRID), Vi, Hi, _wfa, Bi, _wba, float(NECK_FOLLOW), 1000.0, 1200.0,
                          float(WS), 0.0, 0.0)
                _nk[key] = (ax_, ay_)
            ax_, ay_ = _nk[key]
            mx[...] = (ax_ - o[0]).astype(np.float32)
            my[...] = (ay_ - o[1]).astype(np.float32)
        neck_inv2.nb = _neck_nb
        lay = L["neck"]
        r1, r2 = layer_roi(lay, V @ Hm, 60), layer_roi(lay, V @ B, 60)
        nx0, ny0 = max(0, min(r1[0], r2[0])), max(0, min(r1[1], r2[1]))
        nx1, ny1 = min(W, max(r1[2], r2[2])), min(H, max(r1[3], r2[3]))
        if nx1 > nx0 and ny1 > ny0:
            nb_ = np.zeros((ny1 - ny0, nx1 - nx0, 4), np.float32)
            draw_remap(nb_, lay, V, neck_inv2, (nx0, ny0, nx1, ny1), org=(nx0, ny0))
            # あごの下の影: 頭と一緒に動かして、首の形で切り抜く
            #   影は首の肌の上にだけ乗せる(source-atop: 下の不透明度は変えない)。肩へつながる所は neck_clip の外
            sb_ = np.zeros_like(nb_)
            #   影の下の端は首と一緒に動かす(その下の首の肌に描かれた影とつながる)
            sh_inv = mix_inv(head_inv(0.0, WF), neck_inv2, *NSH_MIX) if NSH_MIX else head_inv(0.0, WF)
            draw_remap(sb_, L["neck_shadow"], V, sh_inv, (nx0, ny0, nx1, ny1), org=(nx0, ny0))
            m_ = np.ones_like(nb_[:, :, 3:4])
            if "neck_clip" in L:
                cb_ = np.zeros_like(nb_)
                draw_remap(cb_, L["neck_clip"], V, neck_inv2, (nx0, ny0, nx1, ny1), org=(nx0, ny0))
                m_ = cb_[:, :, 3:4]
            _shade_atop(nb_, sb_, np.ascontiguousarray(m_))
            if "neck_line" in L:                   # 首のふちの線は影より上(影が動いても線は消えない)
                draw_remap(nb_, L["neck_line"], V, neck_inv2, (nx0, ny0, nx1, ny1), org=(nx0, ny0))
            _over_into(buf, ny0, nx0, nb_, np.float32(1.0))
        lay = L["face_base"]
        fx0, fy0, fx1, fy1 = layer_roi(lay, V @ Hm, 50)
        fx0, fy0, fx1, fy1 = max(0, fx0), max(0, fy0), min(W, fx1), min(H, fy1)
        fbuf = np.zeros((max(1, fy1 - fy0), max(1, fx1 - fx0), 4), np.float32)
        draw_remap(fbuf, lay, V, head_inv(0.0, WF), (fx0, fy0, fx1, fy1), org=(fx0, fy0))
        _over_into(buf, fy0, fx0, fbuf, np.float32(1.0))
        face_clip = (fx0, fy0, fx1, fy1, np.ascontiguousarray(fbuf[:, :, 3:4]))   # 頬の赤みを顔の形で切り抜く
    else:
        lay = L["face_base"]
        draw_remap(buf, lay, V, neck_inv, layer_roi(lay, V @ Hm, 50))
        face_clip = None

    def on_face(draw):
        """draw(dst, org) で描いたものを、顔の土台の形で切り抜いて重ねる(クリッピングマスク)"""
        if face_clip is None:
            draw(buf, (0, 0))
            return
        cx0, cy0, cx1, cy1, cm = face_clip
        tmp = np.zeros((cy1 - cy0, cx1 - cx0, 4), np.float32)
        draw(tmp, (cx0, cy0))
        _over_mask(buf, cy0, cx0, tmp, cm)
    # --- blush
    b = p["blush"]
    Fb = Hm @ par(p, _D(0.5, 0.15))
    lay = L["blush"]
    binv = head_inv(_D(0.5, 0.15), WF)
    broi = layer_roi(lay, V @ Fb, 50)

    def _blush(dst, org):
        draw_remap(dst, lay, V, binv, broi, alpha=min(b, 1.0), org=org)
        if b > 1:
            draw_remap(dst, lay, V, binv, broi, alpha=min(b - 1, 1.0), org=org)
        if p["blushLines"] > 0.01:
            bl = SPR["blush_lines"]
            for c in CHEEKS:
                M = V @ Hm @ wloc(WF, _D(0.5, 0.15), c[0], c[1]) @ T(c[0] + (-12 if c[0] < 876 else 12), c[1] + 42) @ Sc(1 / WS) @ T(-bl.shape[1] / 2, -bl.shape[0] / 2)
                draw_affine(dst, bl, T(-org[0], -org[1]) @ M, p["blushLines"])
    on_face(_blush)
    # --- eyes
    happy = p["happy"]
    e = (p["eyeOpen"] * p["blink"] * (1 - 0.6 * p["squint"])
         * (1 - 0.75 * float(smoothstep(0.0, 0.7, happy))))          # 笑い目はまず細めてから
    Fe = Hm @ par(p, _D(0.6, 0.15))
    if EYES is None:
        open_a = float(smoothstep(0.12, 0.4, e)) * (1 - happy)
        for side in ("R", "L"):
            lay = L[f"eyes_open_{side}"]
            bb = lay["bbox"]
            rigid(f"eyes_open_{side}", Fe @ about(Sc(1, max(e, 0.15)), (bb[0] + bb[2]) / 2, bb[1] + 0.62 * (bb[3] - bb[1])), open_a)
            rigid(f"eyes_closed_{side}", Fe, 1 - open_a)
    else:
        a_eye = 1 - float(smoothstep(0.45, 0.85, happy))
        e0 = e
        for side in ("R", "L"):
            Fe = Hm @ wloc(WF, _D(0.6, 0.15), EYE_GEO[side]["cx"], EYE_GEO[side]["pivot"])
            e = e0 * (1 - p["wink" + side]) * (1 - 0.22 * p["wink" + ("L" if side == "R" else "R")])
            lid = float(smoothstep(0.06, 0.28, e))
            g = EYE_GEO[side]
            if a_eye > 0.002:
                sq = Fe @ about(Sc(1, max(e, 0.03)), g["cx"], g["pivot"])         # 白目: 下まぶたへ向けてつぶす
                gz = Fe @ T(p["gazeX"] * g["rx"], p["gazeY"] * g["ry"])             # 虹彩: 視線
                gzh = Fe @ T(p["gazeX"] * g["rx"] * 0.85, p["gazeY"] * g["ry"] * 0.85)
                up = Fe @ T(0, (1 - e) * (g["pivot"] - g["ucy"])) @ about(Sc(1, 0.55 + 0.45 * min(e, 1.0)), g["cx"], g["ucy"])
                x0, y0, x1, y1 = layer_roi(L[f"eye_sclera_{side}"], V @ Fe, 40)
                x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
                if x1 > x0 and y1 > y0:
                    To = T(-x0, -y0)
                    sb = np.zeros((y1 - y0, x1 - x0, 4), np.float32)
                    ib = np.zeros_like(sb)
                    lay = L[f"eye_sclera_{side}"]
                    draw_affine(sb, lay["img"], To @ V @ sq @ crop_to_canvas(lay))
                    for nm, M_ in (("iris", gz), ("highlight", gzh)):
                        lay = L[f"eye_{nm}_{side}"]
                        draw_affine(ib, lay["img"], To @ V @ M_ @ crop_to_canvas(lay))
                    ib *= sb[:, :, 3:4]                                                 # 白目の形で切り抜く
                    d = buf[y0:y1, x0:x1]
                    for b_ in (sb, ib):
                        d *= 1 - b_[:, :, 3:4] * a_eye
                        d += b_ * a_eye
                if RICH:
                    p.setdefault("_hl", {})[side] = (V @ gzh, HL_PT[side], lid * a_eye)
                rigid(f"eye_lower_{side}", Fe, lid * a_eye)
                rigid(f"eye_upper_{side}", up, lid * a_eye)
                rigid(f"eye_closed_{side}", Fe, (1 - lid) * a_eye)
            rigid(f"eyes_closed_{side}", Fe, 1 - a_eye)                                  # にっこり閉じ目
    # --- brows
    tr = p["trouble"]
    Fbr = {s_: Hm @ wloc(WF, _D(0.7, 0.25), *BROW_C[s_]) @ T(0, p["browY"] + 4 * happy - 5 * p["squint"]) for s_ in ("R", "L")}
    for side in ("R", "L"):
        rigid(f"brows_neutral_{side}", Fbr[side], 1 - tr)
        rigid(f"brows_troubled_{side}", Fbr[side], tr)
    # --- mouth
    Fm = Hm @ wloc(WF, _D(0.5, 0.15), *MOUTH_C)
    li = line_at(t)
    o = float(MOUTH[min(p["fi"], NF - 1)])
    if li is not None and o > 0.1:
        mode = TL["lines"][li]["mouth"]
        amt = o
    elif p.get("mouthA", 0) > 0.08:
        mode, amt = "a", p["mouthA"]
    elif p["mouthIdle"] > 0.5:
        mode, amt = "open_smile", 0.42
    else:
        mode, amt = "smile", 0
    if mode == "smile":
        rigid("mouth_smile", Fm)
    elif mode == "a":
        bb = L["mouth_a"]["bbox"]
        sc = Sc(0.85 + 0.15 * amt, 0.3 + 0.7 * amt)
        rigid("mouth_a", Fm @ about(sc, (bb[0] + bb[2]) / 2, bb[1] + 4))
    else:
        bb = L["mouth_open_smile"]["bbox"]
        sc = Sc(0.9 + 0.1 * amt, 0.5 + 0.5 * amt)
        rigid("mouth_open_smile", Fm @ about(sc, (bb[0] + bb[2]) / 2, bb[1] + 4))
    def draw_hair(lay, inv, depth, alpha=1.0, wipe=None):
        if RICH:
            _r = layer_roi(lay, V @ Hm @ par(p, depth), 70)
            hx0, hy0, hx1, hy1 = max(0, _r[0] - 44), max(0, _r[1] - 44), min(W, _r[2] + 44), min(H, _r[3] + 44)
            if hx1 <= hx0 or hy1 <= hy0:
                return
            hb_ = np.zeros((hy1 - hy0, hx1 - hx0, 4), np.float32)
            draw_remap(hb_, lay, V, inv, _r, org=(hx0, hy0))
            if wipe is not None:
                hb_ *= wipe(hx0, hy0, hx1, hy1)[:, :, None]
            elif alpha < 1.0:
                hb_ *= alpha
            ha_ = np.ascontiguousarray(hb_[:, :, 3])
            _hair_over(buf, hy0, hx0, hb_, cv2.GaussianBlur(ha_, (0, 0), 6.0))
        else:
            draw_remap(buf, lay, V, inv, layer_roi(lay, V @ Hm @ par(p, depth), 70), alpha=alpha)

    if NEWP:
        # 鼻(目より少し手前)
        rigid("nose", Hm @ wloc(WF, NOSE_D, *NOSE_C))
        # 眼鏡のつる: ちょうつがいは眼鏡と同じ奥行き、先は耳と同じ奥行き。そのあいだはなめらかに
        gd, td = _D(1.3, 0.6), -0.2
        for side in ("R", "L"):
            hx, tx = TEMPLES[side]

            def tinv(cx, cy, hx=hx, tx=tx):
                wx, wy = warp_inv(*apply(Hi, cx, cy), WF)
                dep = np.full_like(wx, gd)
                for _ in range(3):
                    sx_ = wx - p["angX"] * dep * PX
                    dep = gd + (td - gd) * np.clip((sx_ - hx) / (tx - hx), 0, 1)
                return wx - p["angX"] * dep * PX, wy - p["angY"] * dep * PY
            lay = L[f"glasses_temple_{side}"]
            draw_remap(buf, lay, V, tinv, layer_roi(lay, V @ Hm @ par(p, gd), 50))
        # 横髪(顔のふちとほぼ同じ奥行き。前髪と同じ揺れ)
        for side in ("R", "L"):
            a_ = 1.0 - far_w if side == far_side else 1.0      # 奥側は顔の後ろへ回したぶんだけ薄く
            wp_ = None
            if side == far_side and RICH and 0.001 < far_w < 0.999:
                # 顔の上にかぶった髪を、顔の奥(輪郭から遠い所)から消していく。髪のふちが輪郭のほうへ引いていく
                def wp_(x0_, y0_, x1_, y1_):
                    fa_ = np.zeros((y1_ - y0_, x1_ - x0_, 4), np.float32)
                    draw_remap(fa_, L["face_base"], V, head_inv(0.0, WF) if NECKP else neck_inv, (x0_, y0_, x1_, y1_), org=(x0_, y0_))
                    fa_ = np.ascontiguousarray(fa_[:, :, 3])
                    d_ = cv2.distanceTransform((fa_ > 0.5).astype(np.uint8), cv2.DIST_L2, 5)
                    th = (1.0 - far_w) * SWAP_D
                    return 1.0 - fa_ * smoothstep(th - 1.5, th + 1.5, d_)
                a_ = 1.0
            if a_ > 0.001:
                draw_hair(L[f"hair_side_{side}"], side_inv, SIDE_D, a_, wp_)
    # --- hair front
    lay = L["hair_front"]
    if RICH:
        _r = layer_roi(lay, V @ Hm @ par(p, 1.0), 70)
        hx0, hy0, hx1, hy1 = max(0, _r[0] - 44), max(0, _r[1] - 44), min(W, _r[2] + 44), min(H, _r[3] + 44)
        hb_ = np.zeros((hy1 - hy0, hx1 - hx0, 4), np.float32)
        draw_remap(hb_, lay, V, front_inv, _r, org=(hx0, hy0))
        ha_ = np.ascontiguousarray(hb_[:, :, 3])
        _hair_over(buf, hy0, hx0, hb_, cv2.GaussianBlur(ha_, (0, 0), 6.0))
    else:
        draw_remap(buf, lay, V, front_inv,
                   layer_roi(lay, V @ Hm @ par(p, 1.0), 70))
    for side in ("R", "L"):
        rigid(f"brows_neutral_{side}", Fbr[side], (1 - tr) * 0.42)
        rigid(f"brows_troubled_{side}", Fbr[side], tr * 0.42)
    # --- earrings (下のぶら下がり部分だけ振り子)
    WEJ = WER if NEWP else WF
    ein = head_inv(-0.2, WEJ)
    E = (1158.0, 878.0)

    def ear_inv(cx, cy):
        sx, sy = ein(cx, cy)
        w = smoothstep(870, 892, sy)
        a = -ear_phi * w
        ca, sa = np.cos(a), np.sin(a)
        dx, dy = sx - E[0], sy - E[1]
        return E[0] + ca * dx - sa * dy, E[1] + sa * dx + ca * dy

    lay = L["earrings_drop"] if NEWP else L["earrings"]
    x0, y0, x1, y1 = layer_roi(lay, V @ Hm, 60)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    ea_ = ear_fade if (NEWP and ear_far == "L") else 1.0      # ぶら下がりのイヤリングは画面の右の耳
    if x1 > x0 and y1 > y0 and ea_ > 0.002:
        de = par(p, -0.2)
        if ea_ >= 0.999:
            _ear_over(buf, x0, y0, x1 - x0, y1 - y0, np.linalg.inv(V), Hi, np.array(WEJ, np.float64), float(de[0, 2]),
                      float(de[1, 2]), E[0], E[1], float(ear_phi), lay["img"], float(lay["off"][0]), float(lay["off"][1]),
                      float(WS))
        else:
            et_ = np.zeros((y1 - y0, x1 - x0, 4), np.float32)
            _ear_over(et_, 0, 0, x1 - x0, y1 - y0, np.linalg.inv(V) @ T(x0, y0), Hi, np.array(WEJ, np.float64),
                      float(de[0, 2]), float(de[1, 2]), E[0], E[1], float(ear_phi), lay["img"], float(lay["off"][0]),
                      float(lay["off"][1]), float(WS))
            et_ *= ea_
            d3 = buf[y0:y1, x0:x1]
            d3 *= 1 - et_[:, :, 3:4]
            d3 += et_
    # --- glasses
    lay = L["glasses_front"] if NEWP else L["glasses"]
    draw_remap(buf, lay, V, head_inv(_D(1.3, 0.6), WF), layer_roi(lay, V @ Hm @ par(p, _D(1.3, 0.6)), 50))
    if RICH and LENS_C:
        x0, y0, x1, y1 = layer_roi(lay, V @ Hm @ par(p, _D(1.3, 0.6)), 30)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 > x0 and y1 > y0:
            w_, h_ = x1 - x0, y1 - y0
            gx, gy = np.meshgrid(x0 + GRID * np.arange((w_ - 2) // GRID + 2, dtype=np.float64),
                                 y0 + GRID * np.arange((h_ - 2) // GRID + 2, dtype=np.float64))
            sx, sy = head_inv(_D(1.3, 0.6), WF)(*apply(np.linalg.inv(V), gx, gy))
            o = lay["off"]
            c0 = min(LENS_C, key=lambda c: c[0])
            c1 = max(LENS_C, key=lambda c: c[0])
            kd = -85 * p["angX"] + 30 * p["angY"] + 10 * math.sin(0.7 * t)
            _lens_over(buf, x0, y0, w_, h_, np.ascontiguousarray(sx, np.float64), np.ascontiguousarray(sy, np.float64),
                       LENS, float(o[0]), float(o[1]), float(WS), float(c0[0]), float(c0[1]), float(c1[0]),
                       float(c1[1]), float(kd))
    return buf, V, Hm


def compose(fi, phys):
    t = fi / FPS
    p = base_params(t, fi)
    p["t"], p["fi"] = t, fi
    char, V, Hm = render_char(p, phys)

    # 背景
    oy = int(t * (30 if LOOP else 22)) % 240
    ox = int(t * (15 if LOOP else 14)) % 120
    fr = np.empty((H, W, 3), np.float32)
    _bg_init(fr, BG1M_ROW, DOTS, oy, ox, BG_ROW)
    for bp in BG_PARTS:
        if LOOP:
            k_ = 1 + int(bp["tw"] * 1.5) % 3
            y = bp["y0"] + 14 * math.sin(2 * math.pi * t / 8 + bp["ph"])
            x = bp["x"] + 18 * math.sin(2 * math.pi * t / 4 + bp["ph"])
            tw = 0.45 + 0.35 * math.sin(2 * math.pi * k_ * t / 8 + bp["ph"])
        else:
            y = (bp["y0"] - t * bp["sp"]) % (H + 200) - 100
            x = bp["x"] + 18 * math.sin(t * 0.8 + bp["ph"])
            tw = 0.45 + 0.35 * math.sin(t * bp["tw"] + bp["ph"])
        draw_affine(fr, SPR[bp["kind"]], spr_M(SPR[bp["kind"]], x, y, bp["sc"], 15 * math.sin(t + bp["ph"])), tw)

    cam = (p.get("camX", 0.0), p.get("camY", 0.0))
    if RICH:
        draw_bokeh(fr, BOKEH_BACK, BOKEH_SPR, t, cam, 0.4)
        fr = cv2.GaussianBlur(fr, (0, 0), 2.2)
        # リムライト(右上から): 光の方向にずらした形の外側にあたる輪郭だけ光る
        pass
    # キャラのある範囲(8 の倍数に丸め、影のぼかしの分だけ広げる)。以降のキャラまわりの処理はこの中だけ
    _y0, _y1, _x0, _x1 = _char_bbox(char)
    _ys, _xs = ((0, 8), (0, 8)) if _y0 < 0 else ((_y0, _y1), (_x0, _x1))
    cx0, cx1 = max(0, (_xs[0] - 80) // 8 * 8), min(W, (_xs[-1] + 88) // 8 * 8)
    cy0, cy1 = max(0, (_ys[0] - 80) // 8 * 8), min(H, (_ys[-1] + 88) // 8 * 8)
    cw, ch = cx1 - cx0, cy1 - cy0
    A = np.empty((ch, cw), np.float32)
    Aq = np.empty((ch, cw), np.uint16)        # 白フチの最小・最大は 65535 倍の整数で(float より倍速い)
    _char_alpha(char, cy0, cx0, A, Aq)
    A0 = cv2.GaussianBlur(A, (0, 0), 3.0) if RICH else _NO_SH
    # キャラの影(1/4 に縮めてぼかす)と白フチ(ステッカー風)
    sh = cv2.resize(A, (cw // 4, ch // 4), interpolation=cv2.INTER_AREA)
    sh = cv2.GaussianBlur(sh, (0, 0), 3.5)
    sh = cv2.warpAffine(sh, np.float32([[1, 0, 0], [0, 1, 4]]), (cw // 4, ch // 4))
    sh = cv2.resize(sh, (cw, ch), interpolation=cv2.INTER_LINEAR)
    ol = cv2.dilate(cv2.morphologyEx(Aq, cv2.MORPH_OPEN, K9), K13)
    ol = cv2.GaussianBlur(ol.astype(np.float32), (0, 0), 1.2)
    crh = np.empty((ch // 2, cw // 2, 3), np.float32) if RICH else _NO_C3
    _post_char(fr, cy0, cx0, char, A, A0, sh, ol, _COL_SHADOW, RICH, crh)
    if RICH:   # ブルーム: 明るい細部を半分の大きさでぼかして足す
        dh = np.empty_like(crh)
        _bloom_dh(char, cy0, cx0, A, A0, cv2.GaussianBlur(crh, (0, 0), 3.5), dh)
        bl = cv2.addWeighted(cv2.GaussianBlur(dh, (0, 0), 5.0), 0.4, cv2.GaussianBlur(dh, (0, 0), 1.5), 0.25, 0)
        _add_up2(fr, cy0, cx0, bl)

    # ---- エフェクト
    hv = V @ Hm
    # びっくり「！」
    tn = t - ev_last(t, "notice", NEVER)
    if 0 <= tn < 1.5:
        s = 1.15 * ease("back", min(1, tn / 0.2)) if tn < 0.2 else 1.15 - 0.15 * min(1, (tn - 0.2) / 0.2)
        a = 1.0 if tn < 1.2 else 1 - (tn - 1.2) / 0.3
        x, y = apply(hv, 1300.0, 330.0)
        draw_affine(fr, SPR["exclaim"], spr_M(SPR["exclaim"], x, y, s * 0.95, 8 * math.sin(tn * 18) * max(0, 1 - tn * 2)), a)
    # 音符
    tn = t - ev_last(t, "notes", NEVER)
    for k, (dx, kind, delay) in enumerate([(-300, "note", 0.0), (330, "note2", 0.18), (-250, "note2", 0.4), (280, "note", 0.55)]):
        u = (tn - delay) / 1.7
        if 0 <= u < 1:
            x0, y0 = apply(hv, 876.0 + dx, 520.0)
            x = x0 + 25 * math.sin(u * 7 + k)
            y = y0 - 230 * ease("out", u)
            a = min(1, u * 6) * (1 - max(0, (u - 0.7) / 0.3))
            draw_affine(fr, SPR[kind], spr_M(SPR[kind], x, y, 0.75 * ease("back", min(1, u * 4)), 12 * math.sin(u * 9)), a)
    # ハートがはじける
    tn = t - ev_last(t, "hearts", NEVER)
    if 0 <= tn < 1.6:
        cx, cy = apply(hv, 876.0, 760.0)
        r2 = np.random.default_rng(3)
        for k in range(16):
            ang = 2 * math.pi * k / 16 + r2.uniform(-0.2, 0.2)
            sp = r2.uniform(330, 520)
            dist = 230 + sp * ease("out", min(1, tn / 1.1))
            x = cx + math.cos(ang) * dist
            y = cy + math.sin(ang) * dist * (0.5 if (ALLURE and math.sin(ang) > 0) else 1.1) - 60 * tn
            sc = r2.uniform(0.28, 0.5) * ease("back", min(1, tn / 0.25))
            a = min(1, tn / 0.12) * (1 - max(0, (tn - 0.9) / 0.7))
            kind = ["heart", "heart2", "heart3"][k % 3]
            draw_affine(fr, SPR[kind], spr_M(SPR[kind], x, y, sc, math.degrees(ang) * 0.15), a)
        if tn < 0.7:  # 中心のキラッ
            s = 1.2 * math.sin(math.pi * tn / 0.7)
            draw_affine(fr, SPR["star"], spr_M(SPR["star"], cx + 250, cy - 230, s, tn * 90), 1)
            draw_affine(fr, SPR["star"], spr_M(SPR["star"], cx - 260, cy - 120, s * 0.7, -tn * 90), 1)
    # エンドカードでふわふわ上がるハート
    tn = t - ev_last(t, "endcard", NEVER)
    if tn > 0:
        r3 = np.random.default_rng(11)
        for k in range(10):
            st = k * 0.3
            u = (tn - st) / 2.8
            if 0 <= u < 1:
                x = r3.uniform(80, W - 80) + 30 * math.sin(u * 6 + k)
                y = H - 250 - 900 * u
                kind = ["heart", "heart2", "heart3"][k % 3]
                draw_affine(fr, SPR[kind], spr_M(SPR[kind], x, y, r3.uniform(0.25, 0.42), 10 * math.sin(u * 5)),
                            min(1, u * 5) * (1 - max(0, (u - 0.75) / 0.25)))
            else:
                r3.uniform(); r3.uniform()

    # ウインクからハートがぽんっ
    tn = t - ev_last(t, "winkheart", NEVER)
    if 0 <= tn < 1.0 and EYE_GEO:
        g = EYE_GEO["L"]
        x0, y0 = apply(hv, g["cx"] + 60, g["pivot"] - 20)
        u = tn / 1.0
        x = x0 + 150 * ease("out", u)
        y = y0 - 170 * ease("out", u) + 12 * math.sin(u * 8)
        a = min(1, tn / 0.08) * (1 - max(0, (u - 0.65) / 0.35))
        draw_affine(fr, SPR["heart"], spr_M(SPR["heart"], x, y, 0.42 * ease("back", min(1, tn / 0.22)), 14 * math.sin(u * 6)), a)
        if tn < 0.5:
            s = 0.8 * math.sin(math.pi * tn / 0.5)
            draw_affine(fr, SPR["star"], spr_M(SPR["star"], x0 + 30, y0 - 10, s, tn * 120), 1)
    # ドキッ
    tn = t - ev_last(t, "doki", NEVER)
    if 0 <= tn < 1.1:
        pulse = 1 + 0.12 * (math.exp(-((tn - 0.05) / 0.06) ** 2) + math.exp(-((tn - 0.37) / 0.06) ** 2))
        s = ease("back", min(1, tn / 0.18)) * pulse
        a = 1.0 if tn < 0.85 else 1 - (tn - 0.85) / 0.25
        x, y = apply(hv, 1170.0, 335.0)
        dk = SPR["doki"]
        draw_affine(fr, dk, spr_M(dk, x, y, s * 0.9, -8), a)
    if RICH and "_hl" in p:
        for k_, (side, (M_, c_, vis)) in enumerate(sorted(p["_hl"].items())):
            ph_ = (t + 1.45 * k_) % 2.9
            if ph_ < 0.5 and vis > 0.5:
                s_ = math.sin(math.pi * ph_ / 0.5)
                x, y = apply(M_, c_[0], c_[1])
                draw_affine(fr, SPR["star"], spr_M(SPR["star"], x, y, 0.17 * s_, 50 * ph_), 0.95 * s_ * vis)
    if RICH:
        draw_bokeh(fr, BOKEH_FRONT, BOKEH_SOFT, t, cam, 1.6)
        _grade(fr, VIG, LEAK, np.float32(0.11 + 0.04 * math.sin(2 * math.pi * t / (DUR if LOOP else 7.0))))
    # ---- テキスト類
    # 上のラベル
    pill = SPR["pill"]
    pa = 0.0 if LOOP else min(1, max(0, (t - 0.2) / 0.3)) * (1 - min(1, max(0, (t - ev_last(t, "endcard", NEVER)) / 0.25))) * (
        (1 - min(1, max(0, (t - 4.5) / 0.4))) if SCENE == "talk" else 1)
    draw_affine(fr, pill, spr_M(pill, W / 2, 150 + 4 * math.sin(t * 2.4), 1.0), pa)
    # エンドタイトル
    tn = t - ev_last(t, "endcard", NEVER)
    if tn > 0:
        s = ease("back", min(1, tn / 0.35))
        et = SPR["end_title"]
        draw_affine(fr, et, spr_M(et, W / 2, (1730 if SCENE == "talk" else 200) + 8 * math.sin(t * 3), s, 3 * math.sin(t * 2.2)), min(1, tn / 0.15))
    # 字幕
    for i, (a, b) in enumerate(SPANS):
        t_in = LS[i] - 0.08
        t_out = (LS[i + 1] - 0.2) if i + 1 < len(LS) else min(END, b + 1.2)
        if i + 1 < len(LS):
            t_out = min(t_out, b + 0.9)
        else:
            t_out = min(t_out, ev_first("endcard", t_out - 0.15) + 0.15)
        if t_in <= t < t_out:
            u = (t - t_in) / 0.22
            s = 0.82 + 0.18 * ease("back", min(1, u))
            al = min(1, u * 2) * (1 - max(0, (t - (t_out - 0.15)) / 0.15))
            sub = SUBS[i]
            draw_affine(fr, sub, spr_M(sub, W / 2, (1858 - sub.shape[0] / 2) if SCENE == "talk" else 1650, s), al)
    # クレジット
    cr = SPR["credit"]
    if cr is not None:
        draw_affine(fr, cr, spr_M(cr, W / 2, H - 36, 1.0), 1.0)

    gr = _NO_SH
    if RICH:   # フィルムの粒子(2px)
        gr = np.random.default_rng(1000 + fi).standard_normal((H // 2, W // 2)).astype(np.float32)
        gr *= 0.011
        gr = cv2.resize(gr, (W, H), interpolation=cv2.INTER_LINEAR)
    # フェードイン/アウト(白から)
    f = 0.0 if LOOP else max(0, 1 - t / 0.4) + max(0, (t - (END - 0.5)) / 0.5)
    out = np.empty((H, W, 3), np.uint8)
    _finish(fr, gr, RICH, np.float32(f), out)
    return out


PHYS = None


def ev_first(kind, default):
    ts = [e["t"] for e in TL.get("events", []) if e["kind"] == kind] if TL else []
    return min(ts) if ts else default


def work(fi):
    return compose(fi, PHYS[fi])


SEG = 30          # 区間の長さ(コマ)。短いほど最後にコアが余る時間が減る(30 で、60 より容量 +4%)
STEP = 2 if PREVIEW else 1
SEGDIR = WORK / "segs" / ("preview" if PREVIEW else ("rich" if RICH else "plain"))


def _init_worker():
    cv2.setNumThreads(1)


def _q(v, nd):
    """署名用に丸める(物理は 0.01px。丸めないと、直した時刻より後ろが小さな揺れの差で全部描き直しになる)"""
    if isinstance(v, (float, np.floating)):
        return round(float(v), nd)
    if isinstance(v, (int, np.integer, str, bool)) or v is None:
        return v
    if isinstance(v, np.ndarray):
        return [_q(x, nd) for x in v.ravel().tolist()]
    if isinstance(v, (list, tuple)):
        return [_q(x, nd) for x in v]
    if isinstance(v, dict):
        return {k: _q(v[k], nd) for k in sorted(v)}
    return repr(v)


def _files_sig():
    """描画スクリプトと素材(PSD・層のキャッシュ・目・体・フォント)。中身が変わったら全区間を描き直す"""
    h = hashlib.sha256(Path(__file__).read_bytes())
    h.update((Path(__file__).resolve().parent / "render_kernels.py").read_bytes())
    paths = [Path(PSD_PATH), WORK / "layers_cache.npz", Path(FONTS)]
    if EYES:
        paths.append(EYES)
    if BODY:
        paths.append(BODY)
    for p0 in paths:
        for f in ([p0] if p0.is_file() else sorted(x for x in p0.rglob("*") if x.is_file()) if p0.exists() else []):
            st = f.stat()
            h.update(f"{f.name if f == p0 else f.relative_to(p0)}:{st.st_size}:{st.st_mtime_ns}\n".encode())
    flags = [a for i, a in enumerate(sys.argv[5:], 5)
             if a not in ("--jobs", "--no-cache") and sys.argv[i - 1] != "--jobs"]   # --jobs と --no-cache は絵に関係しない
    h.update(json.dumps([flags, SCENE, FPS, DUR, W, H, SEG, STEP, TL.get("pill"), TL.get("end_title"),
                         TL.get("credit"), TL.get("turn")], ensure_ascii=False).encode())
    return h.hexdigest()


def seg_sig(base, fl):
    """区間の署名: その区間の各コマの動きの値・物理・口、その時刻のセリフ、近くの演出、見えうる字幕"""
    t0, t1 = fl[0] / FPS, fl[-1] / FPS
    rows = []
    for fi in fl:
        t = fi / FPS
        li = line_at(t)
        rows.append([fi, _q(base_params(t, fi), 5), _q(PHYS[fi], 2), _q(MOUTH[min(fi, NF - 1)], 4),
                     li, TL["lines"][li] if li is not None else None])
    evs = [e for e in TL.get("events", []) if e["t"] <= t1 + 0.05 and (e["t"] >= t0 - 4.0 or e["kind"] == "endcard")]
    subs = []
    for i, (a, b) in enumerate(SPANS):
        nxt = LS[i + 1] if i + 1 < len(LS) else END
        if LS[i] - 0.2 <= t1 and max(b + 1.3, nxt) >= t0:
            subs.append([i, LS[i], a, b, nxt, END, TL["lines"][i]["sub"]])
    h = hashlib.sha256(base.encode())
    h.update(json.dumps([rows, evs, subs, ev_first("endcard", None)], ensure_ascii=False, sort_keys=True).encode())
    return h.hexdigest()


def render_seg(job):
    k, fl = job
    out = SEGDIR / f"seg_{k:04d}.mp4"
    tmp = SEGDIR / f"seg_{k:04d}.part.mp4"
    vf = ["-vf", "scale=540:-2"] if PREVIEW else []
    # veryfast から動きの探索を軽く(subme=1, me=dia)。faster crf21 と比べ 1 コマ 0.098 → 0.047 秒、SSIM はほぼ同じ
    enc = ["-preset", "ultrafast", "-crf", "23"] if PREVIEW else ["-preset", "veryfast", "-crf", "20", "-x264-params",
                                                                  "subme=1:me=dia"]
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS // STEP),
         "-i", "-", *vf, "-c:v", "libx264", *enc, "-threads", "1", "-pix_fmt", "yuv420p", "-f", "mp4", str(tmp)],
        stdin=subprocess.PIPE)
    for fi in fl:
        ff.stdin.write(compose(fi, PHYS[fi]).tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: segment {k}")
    tmp.replace(out)
    return k



if __name__ == "__main__":
    import time as _time
    _t0 = _time.perf_counter()
    PHYS = simulate()
    _ph = np.array(PHYS)
    print("phys range", _ph.min(0).round(2), _ph.max(0).round(2), "mouth max", MOUTH.max().round(2))
    if STILLS:
        OUT.mkdir(parents=True, exist_ok=True)
        for s in STILLS:
            fi = min(NF - 1, int(round(s * FPS)))
            Image.fromarray(compose(fi, PHYS[fi])).save(OUT / f"still_{s:05.2f}.png")
            print("still", s)
        sys.exit(0)
    SEGDIR.mkdir(parents=True, exist_ok=True)
    af = "anull" if (LOOP or SCENE == "talk") else "loudnorm=I=-15:TP=-1.5:LRA=11"
    mix = WORK / "audio" / "mix.wav"
    aud, asf = SEGDIR / "audio.m4a", SEGDIR / "audio.sig"
    _st = mix.stat()
    a_sig = f"{_st.st_size}:{_st.st_mtime_ns}:{af}"
    aproc = None
    if "--no-cache" in sys.argv or not aud.exists() or not asf.exists() or asf.read_text() != a_sig:
        asf.unlink(missing_ok=True)
        aproc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-i", str(mix), "-af", af, "-ar", "48000", "-c:a", "aac",
                                  "-b:a", "192k", "-f", "mp4", str(SEGDIR / "audio.part.m4a")])
    frames = list(range(0, NF, STEP))
    n_ = SEG // STEP
    segs = [frames[i:i + n_] for i in range(0, len(frames), n_)]
    base = _files_sig()
    sigs = [seg_sig(base, fl) for fl in segs]
    todo = []
    for k, (fl, sg) in enumerate(zip(segs, sigs)):
        sgf = SEGDIR / f"seg_{k:04d}.sig"
        if "--no-cache" in sys.argv or not (SEGDIR / f"seg_{k:04d}.mp4").exists() or not sgf.exists() \
                or sgf.read_text() != sg:
            todo.append((k, fl))
    print(f"segments {len(segs)}, to render {len(todo)} ({sum(len(f) for _, f in todo)} frames), cached {len(segs) - len(todo)}",
          flush=True)
    if todo:
        for _lay in L.values():
            _layer_sat(_lay)
        with mp.get_context("fork").Pool(JOBS, initializer=_init_worker) as pool:
            for i, k in enumerate(pool.imap_unordered(render_seg, todo)):
                (SEGDIR / f"seg_{k:04d}.sig").write_text(sigs[k])
                print(f"segment {k} done ({i + 1}/{len(todo)})", flush=True)
    lst = SEGDIR / "list.txt"
    lst.write_text("".join(f"file 'seg_{k:04d}.mp4'\n" for k in range(len(segs))))
    if aproc is not None:
        if aproc.wait() != 0:
            raise RuntimeError("ffmpeg failed: audio")
        (SEGDIR / "audio.part.m4a").replace(aud)
        asf.write_text(a_sig)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(aud),
                    "-map", "0:v", "-map", "1:a", "-c", "copy", "-shortest", "-movflags", "+faststart", str(OUT)], check=True)
    print(f"done {OUT} ({_time.perf_counter() - _t0:.1f}s)")
