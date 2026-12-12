"""台本と声から、長いおしゃべり動画の timeline.json(動きのキー・まばたき・視線の跳び・うなずき・演出)を作る。

usage: python talk_timeline.py script.json voice_dir timeline.json
声は audio と同じ規則で前後の無音を詰めた長さで並べる。
動きの考え方:
 - セリフごとに表情の「型」(soft / talk / allure / happy / curious / surprised / pout / shy)
 - 視線が先、首が後から追う。元気な型は首に少し行き過ぎ(back)、静かな型はゆっくり
 - 句(息つぎで区切れたかたまり)ごとに首の傾きを左右に振り直す
 - 声の強い音節で小さくうなずく(うなずきは描画側で足し算)
 - まばたきは句の切れ目と間(ま)に寄せる、視線は 1〜2 秒ごとに小さく跳ぶ
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

script_path, vdir, out_path = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
SC = json.loads(script_path.read_text(encoding="utf-8"))
LINES = SC["lines"]
rng = np.random.default_rng(11)


# ------------------------------------------------------------------ voice analysis
def load_trim(i):
    y, sr = sf.read(vdir / f"line{i:02d}.wav")
    if y.ndim > 1:
        y = y.mean(1)
    nz = np.nonzero(np.abs(y) > 0.02)[0]
    return y[max(0, nz[0] - int(0.03 * sr)): nz[-1] + int(0.08 * sr)], sr


def analyse(y, sr):
    hop = sr // 100
    n = len(y) // hop
    rms = np.array([np.sqrt(np.mean(y[k * hop:(k + 1) * hop] ** 2)) for k in range(n)])
    db = 20 * np.log10(rms + 1e-7)
    act = db > -32
    # 句: 0.14 秒以上の無音で区切る
    segs, k = [], 0
    while k < n:
        if act[k]:
            j = k
            while j < n and (act[j] or (j + 14 < n and act[j:j + 14].any())):
                j += 1
            if j - k >= 8:
                segs.append((k / 100, j / 100))
            k = j
        else:
            k += 1
    # 強い音節(うなずき用)
    env = np.convolve(rms, np.ones(3) / 3, mode="same")
    peaks, last, lo = [], -1.0, 1e9
    for k in range(1, n - 1):
        lo = min(lo, env[k])
        if env[k] >= env[k - 1] and env[k] >= env[k + 1] and env[k] > 0.35 * env.max() and lo < 0.75 * env[k]:
            if k / 100 - last >= 0.34:
                peaks.append((k / 100, float(env[k] / env.max())))
                last, lo = k / 100, 1e9
    return segs, peaks


VO = []
for i in range(len(LINES)):
    y, sr = load_trim(i)
    segs, peaks = analyse(y, sr)
    VO.append(dict(dur=len(y) / sr, segs=segs, peaks=peaks))

# ------------------------------------------------------------------ layout
starts, t = [], 1.35
for i, v in enumerate(VO):
    starts.append(round(t, 3))
    t += v["dur"] + LINES[i].get("pause", 0.6)          # セリフのあとの間(ま)
END_LINE = starts[-1] + VO[-1]["dur"]
DUR = round(END_LINE + 2.8, 2)

# ------------------------------------------------------------------ keys
BASE = dict(angX=0.0, angY=0.03, angZ=-2.0, gazeX=0.0, gazeY=0.08, eyeOpen=0.9, trouble=0.0, browY=0.0,
            blush=1.3, blushLines=0.0, zoom=1.08, bodyY=0.0, happy=0.0, squint=0.0, mouthIdle=0.0,
            bodyTwist=0.0, bodyX=0.0, bodyZ=0.0, shrug=0.0, winkL=0.0, winkR=0.0, mouthA=0.0)
PRESET = {
    "soft": dict(angZ=-3.0, eyeOpen=0.84, blush=1.35),
    "talk": dict(eyeOpen=0.95),
    "allure": dict(angX=0.05, angY=0.13, angZ=5.0, eyeOpen=0.74, zoom=1.15, bodyY=6.0, blush=1.7),
    "happy": dict(eyeOpen=0.95, blush=1.5),
    "curious": dict(angX=0.08, angY=-0.04, angZ=8.0, eyeOpen=1.0, browY=-7.0),
    "surprised": dict(eyeOpen=1.0, browY=-5.0),
    "pout": dict(angX=-0.16, angZ=-6.0, gazeX=0.35, eyeOpen=0.7, trouble=1.0, blush=1.9, browY=3.0, zoom=1.11),
    "shy": dict(angX=-0.2, angZ=-4.0, gazeX=-0.65, gazeY=0.35, eyeOpen=0.78, blush=2.2, blushLines=1.0, trouble=0.4),
}
LIVELY = {"talk", "happy", "curious", "surprised", "pout"}
# セリフ固有の演出(台本の "fx")が動かすので、句ごとの振り直しをしないチャンネル
FX_LOCK = {"recall": {"angX"}, "shy_return": {"angX"}, "lean_in": {"angZ"}, "outro": {"angZ"}}
# セリフ固有の構え(型に上書き)
FX_POSE = {"recall": dict(angX=-0.12, angY=-0.06, gazeX=-0.5, gazeY=-0.4), "yatta_wink": dict(zoom=1.1)}
K = {ch: [[0.0, v, "io"]] for ch, v in BASE.items()}


def cur(ch):
    return K[ch][-1][1]


def to(ch, t0, t1, v, ease="io"):
    """t0 まで今の値を保ち、t1 で v に着く"""
    last = K[ch][-1][0]
    t0 = max(t0, last)
    t1 = max(t1, t0 + 0.04)
    if t0 > last + 1e-3:
        K[ch].append([round(t0, 3), cur(ch), "io"])
    K[ch].append([round(t1, 3), float(v), ease])


def pulse(ch, t0, rise, hold, fall, v, back=None):
    """一時的に v へ行って戻る"""
    b = cur(ch) if back is None else back
    to(ch, t0, t0 + rise, v, "out")
    to(ch, t0 + rise + hold, t0 + rise + hold + fall, b, "io")


FX_NAMES = {"bow", "show_outfit", "peek_wait", "giggle_hearts", "ask_chin_up", "recall", "surprise",
            "pout_turn", "mou_shrug", "shy_return", "lean_in", "yatta_wink", "outro"}
HEAD = ("angX", "angY", "angZ")
GAZE = ("gazeX", "gazeY")


def pose(name, ts, extra=None, lead=0.3):
    p = dict(BASE)
    p.update(PRESET[name])
    if extra:
        p.update(extra)
    lively = name in LIVELY
    for ch in GAZE:                              # 視線が先
        to(ch, ts - lead - 0.08, ts - lead + 0.06, p[ch], "out")
    for ch in HEAD:                              # 首は後から(元気な型は少し行き過ぎ)
        to(ch, ts - lead + 0.02, ts + (0.12 if lively else 0.3), p[ch], "back" if lively and ch != "angY" else "io")
    for ch in ("eyeOpen", "trouble", "browY", "blush", "blushLines"):
        to(ch, ts - lead, ts + 0.05, p[ch], "io")
    for ch in ("zoom", "bodyY"):
        to(ch, ts - lead - 0.1, ts + 0.5, p[ch], "io")
    return p


HOPS, EVENTS, NODS = [], [], []


def hop(t0, a, d=0.26):
    HOPS.append([round(t0, 3), a, d])
    EVENTS.append(dict(t=round(t0, 3), kind="hop", land=d))


def ev(t0, kind):
    EVENTS.append(dict(t=round(t0, 3), kind=kind))


# ---- 始まり: よそ見 -> 気づく
for ch, v in dict(angX=-0.28, angY=0.08, angZ=-5.0, gazeX=-0.7, gazeY=0.3, eyeOpen=0.78, blush=1.2, zoom=1.06).items():
    K[ch][0][1] = v
T0 = starts[0]
tn = T0 - 0.5
ev(tn, "notice")
to("gazeX", tn, tn + 0.08, 0.0, "out"); to("gazeY", tn, tn + 0.08, 0.0, "out")
to("eyeOpen", tn, tn + 0.1, 1.06, "out"); to("browY", tn, tn + 0.1, -10, "out")
to("angX", tn + 0.03, tn + 0.38, 0.02, "back"); to("angZ", tn + 0.03, tn + 0.38, -1.0, "back")
to("angY", tn + 0.03, tn + 0.3, -0.05, "out")
to("zoom", tn, tn + 0.15, 1.09, "out")
hop(tn + 0.04, 14, 0.24)

# ---- セリフごと
for i, (ln, v, ts) in enumerate(zip(LINES, VO, starts)):
    te = ts + v["dur"]
    segs = [(ts + a, ts + b) for a, b in v["segs"]] or [(ts, te)]
    ex = ln["expr"]
    side = 1 if i % 2 == 0 else -1
    if i == 0:
        p = dict(BASE); p.update(PRESET["soft"])
        for ch in ("eyeOpen", "browY", "blush"):
            to(ch, ts + 0.25, ts + 0.6, p[ch])
        for ch in HEAD:
            to(ch, ts + 0.2, ts + 0.6, p[ch])
    else:
        extra = {"angZ": PRESET[ex].get("angZ", BASE["angZ"]) + (3.0 * side if ex == "talk" else 0.0)}
        extra.update(FX_POSE.get(ln.get("fx"), {}))
        p = pose(ex, ts, extra)
    # 句ごとに首を振り直す
    # 句ごとに体も左右に重心を移す(胸の横揺れのきっかけ)
    bx = 8.0 if ex in LIVELY else 5.0
    for k, (a, b) in enumerate(segs):
        sgn = 1 if k % 2 else -1
        to("bodyX", a - 0.08, a + 0.32, bx * sgn * side, "back")
    for k, (a, b) in enumerate(segs[1:], 1):
        sgn = 1 if k % 2 else -1
        for ch, d in (("angZ", 2.6), ("angX", 0.06)):
            if ch not in FX_LOCK.get(ln.get("fx"), ()):
                to(ch, a - 0.12, a + 0.25, p[ch] + d * sgn * side)
    # うなずき(強い音節)
    amp = 0.055 if ex in LIVELY else 0.032
    for k, (a, b) in enumerate(segs):
        NODS.append([round(a + 0.02, 3), round(amp * 1.3, 3), round(0.025 * side, 3), round(0.8 * side, 2)])
    for j, (pt, s) in enumerate(v["peaks"]):
        tp = ts + pt
        if any(abs(tp - (a + 0.02)) < 0.3 for a, _ in segs):
            continue
        NODS.append([round(tp - 0.04, 3), round(amp * (0.6 + 0.5 * s), 3), round(0.02 * (-1) ** j, 3), round(0.6 * (-1) ** j, 2)])
    ln["_p"] = p

    # ---- セリフ固有の演出(台本の "fx" で選ぶ。名前は下の各行のコメントのとおり)
    s0, s_last = segs[0], segs[-1]
    fx = ln.get("fx")
    if fx is not None and fx not in FX_NAMES:
        raise SystemExit(f"unknown fx {fx!r} (line {i}). choose from {sorted(FX_NAMES)}")
    if fx == "bow":  # 「こんばんは」で小さくおじぎ
        if len(segs) > 1:
            NODS.append([round(segs[1][0], 3), 0.14, 0.0, 0.0])
    elif fx == "show_outfit":  # 「ニット着てみたの」: 服を見下ろしてから、ひねって見せる
        a = s_last[0]
        to("gazeY", a - 0.1, a + 0.05, 0.55, "out"); to("gazeY", a + 0.5, a + 0.62, 0.06, "out")
        to("angY", a - 0.1, a + 0.25, 0.12); to("angY", a + 0.5, a + 0.8, p["angY"])
        for tt_, vv in ((a + 0.35, -0.6), (a + 0.8, 0.6), (te + 0.25, -0.25), (te + 0.55, 0.0)):
            to("bodyTwist", K["bodyTwist"][-1][0], tt_, vv, "io")
        pulse("shrug", te + 0.1, 0.18, 0.05, 0.2, 0.7)
    elif fx == "peek_wait":  # 「どう？似合ってる？」: のぞき込んで待つ、首をもう少しかしげる
        to("angZ", te + 0.35, te + 0.8, p["angZ"] + 3.5)
        to("angY", te + 0.35, te + 0.8, p["angY"] + 0.04)
    elif fx == "giggle_hearts":  # 「ふふっ」で笑って弾む、最後にハート
        a, b = s0
        pulse("squint", a - 0.05, 0.1, max(0.05, b - a - 0.1), 0.2, 0.0)
        to("happy", a - 0.05, a + 0.12, 0.9, "out"); to("happy", b - 0.05, b + 0.25, 0.0)
        hop(a + 0.02, 7, 0.16); hop(a + 0.2, 6, 0.16)
        for tt_, vv in ((b + 0.3, -0.5), (b + 0.65, 0.45), (b + 1.0, 0.0)):     # 笑いながら小さくひねる
            to("bodyTwist", K["bodyTwist"][-1][0], tt_, vv, "io")
        ev(te - 0.35, "hearts")
        to("mouthIdle", te, te + 0.02, 1.0, "step"); to("mouthIdle", te + 0.9, te + 0.92, 0.0, "step")
    elif fx == "ask_chin_up":  # 「どんな一日だった？」: 最後にあごを上げて待つ
        to("angY", te - 0.3, te + 0.1, -0.08)
        pulse("browY", te - 0.3, 0.15, 0.6, 0.4, -10.0)
    elif fx == "recall":  # 「わたしはね」で思い出すように上を見て、戻る
        a, b = s0
        to("gazeX", b, b + 0.1, 0.0, "out"); to("gazeY", b, b + 0.1, 0.06, "out")
        to("angX", b, b + 0.35, 0.04, "back"); to("angY", b, b + 0.3, 0.03)
        hop(s_last[0] + 0.1, 5, 0.18)
    elif fx == "surprise":  # 「びっくり」で目を見開いて跳ね、最後は笑う
        a = s_last[0]
        ev(a + 0.35, "notice")
        pulse("eyeOpen", a + 0.3, 0.08, 0.35, 0.3, 1.12)
        pulse("browY", a + 0.3, 0.08, 0.35, 0.3, -15.0)
        hop(a + 0.32, 11, 0.22)
        pulse("squint", te - 0.1, 0.15, 0.35, 0.3, 0.55)
        to("mouthIdle", te, te + 0.02, 1.0, "step"); to("mouthIdle", te + 0.7, te + 0.72, 0.0, "step")
    elif fx == "pout_turn":  # 「あ、いま笑ったでしょ」: じと目で振り向く
        to("zoom", te - 0.4, te + 0.1, 1.13)
        ev(ts - 0.1, "pout")
    elif fx == "mou_shrug":  # 「もう。」で肩をすくめ、照れ線
        a, b = s0
        pulse("shrug", a, 0.15, 0.08, 0.25, 1.0)
        to("blushLines", a, a + 0.3, 1.0, "out")
        for k_, tt_ in enumerate(np.arange(s_last[0] + 0.1, s_last[1] - 0.1, 0.32)[:4]):
            NODS.append([round(float(tt_), 3), 0.0, 0.05 * (-1) ** k_, 1.8 * (-1) ** k_])
        ev(a, "pout")
    elif fx == "shy_return":  # 「でもね」で目をそらし、「けっこう好きなんだ」で戻す
        a = s_last[0]
        to("gazeX", a - 0.15, a, 0.0, "out"); to("gazeY", a - 0.15, a, 0.06, "out")
        to("angX", a - 0.1, a + 0.4, -0.04); to("trouble", a - 0.1, a + 0.4, 0.0)
        to("eyeOpen", a - 0.1, a + 0.4, 0.84)
        ev(ts - 0.2, "shy")
    elif fx == "lean_in":  # 「付き合ってくれる？」: さらに寄って、ゆっくりまばたき
        to("zoom", ts, te, 1.19); to("bodyY", ts, te, 8.0)
        to("angZ", te - 0.4, te + 0.2, p["angZ"] + 3.0)
    elif fx == "yatta_wink":  # 「やった」で跳ねて笑う、「ね」でウインク
        a, b = s0
        hop(a - 0.02, 20, 0.3)
        for tt_, vv in ((b + 0.35, 0.6), (b + 0.75, -0.6), (b + 1.1, 0.25), (b + 1.4, 0.0)):
            to("bodyTwist", K["bodyTwist"][-1][0], tt_, vv, "io")
        ev(a + 0.05, "notes")
        to("happy", a - 0.05, a + 0.1, 0.9, "out"); to("happy", b + 0.05, b + 0.3, 0.0)
        w0 = te - 0.25
        pulse("winkL", w0, 0.1, 0.4, 0.17, 1.0)
        ev(w0 + 0.05, "winkheart")
    elif fx == "outro":  # 結び: 少し引いて、うなずいてエンドカード
        to("zoom", ts - 0.3, te, 1.05)
        NODS.append([round(te - 0.25, 3), 0.1, 0.0, 0.0])
        ev(te + 0.4, "endcard")
        to("mouthIdle", te + 0.3, te + 0.32, 1.0, "step")
        to("angZ", te + 0.2, te + 0.9, 4.0)

# 最後まで保つ
for ch in K:
    if K[ch][-1][0] < DUR:
        K[ch].append([DUR, cur(ch), "io"])

# ------------------------------------------------------------------ blinks / saccades
busy = []
for ch in ("winkL", "happy"):
    ks = K[ch]
    for (t0, v0, _), (t1, v1, _) in zip(ks, ks[1:]):
        if max(v0, v1) > 0.05:
            busy.append((t0 - 0.3, t1 + 0.3))
busy.append((T0 - 0.6, T0 + 0.4))
cand = []
for i, ts in enumerate(starts):
    if rng.random() < 0.7:
        cand.append(ts - 0.22)
    for a, b in VO[i]["segs"][1:]:
        if rng.random() < 0.35:
            cand.append(ts + a - 0.12)
    gap_end = starts[i + 1] if i + 1 < len(starts) else DUR
    te = ts + VO[i]["dur"]
    if gap_end - te > 1.0:
        cand.append(te + 0.45 * (gap_end - te))
cand += [0.55, DUR - 1.2]
cand = sorted(c for c in cand if 0.2 < c < DUR - 0.4 and not any(a <= c <= b for a, b in busy))
BL = []
for c in cand:
    if not BL or c - BL[-1] > 1.3:
        BL.append(c)
k = 0
while k < len(BL) - 1:            # 4.2 秒以上あかないように
    if BL[k + 1] - BL[k] > 4.2:
        m = (BL[k] + BL[k + 1]) / 2
        if not any(a <= m <= b for a, b in busy):
            BL.insert(k + 1, m)
            continue
    k += 1
BLINKS = [round(b, 3) for b in BL]

SACC = [[0.0, 0.0, 0.0]]
t = 0.9
while t < DUR - 0.8:
    SACC.append([round(t, 3), round(float(rng.uniform(-0.07, 0.07)), 3), round(float(rng.uniform(-0.045, 0.045)), 3)])
    t += float(rng.uniform(0.9, 2.1))
SACC.append([round(DUR - 0.5, 3), 0.0, 0.0])


# ------------------------------------------------------------------ subtitles
def wrap(s):
    """字幕の改行: 2 行(1 行 15 字まで)で収まれば句読点で 2 行、だめなら 13 字までで詰める"""
    if len(s) <= 14:
        return s
    cuts = [k + 1 for k, ch in enumerate(s) if ch in "、。？" and 0 < k + 1 < len(s)]
    best = min(cuts, key=lambda c: max(c, len(s) - c), default=None)
    if best is not None and max(best, len(s) - best) <= 15:
        return s[:best] + "\n" + s[best:].lstrip("　")
    chunks, cur_ = [], ""
    for ch in s:
        cur_ += ch
        if ch in "、。？":
            chunks.append(cur_); cur_ = ""
    if cur_:
        chunks.append(cur_)
    rows = [""]
    for c in chunks:
        if len(rows[-1]) + len(c) <= 13 or not rows[-1]:
            rows[-1] += c
        else:
            rows.append(c)
    return "\n".join(r.lstrip("　") for r in rows)


tl = dict(scene="talk", fps=30, duration=DUR,
          lines=[dict(start=ts, sub=wrap(l["text"]), expr=l["expr"], mouth="open_smile" if l["expr"] == "happy" else "a")
                 for l, ts in zip(LINES, starts)],
          events=sorted(EVENTS, key=lambda e: e["t"]),
          keys={ch: [[round(a, 3), round(b, 4), e] for a, b, e in v] for ch, v in K.items()},
          hops=sorted(HOPS), hop_land=0.22, blinks=BLINKS, saccades=SACC, nods=sorted(NODS),
          pill=SC.get("title", "♡ おしゃべり ♡"), end_title=SC.get("end_title", "またね♡"),
          credit="Voice: Style-Bert-VITS2 小春音アミ／あみたろの声素材工房 (https://amitaro.net/)")
if "turn" in SC:                     # 顔と体の向きの大きさ(なければ render.py が決める)
    tl["turn"] = float(SC["turn"])
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
print("duration", DUR, "lines", len(starts), "blinks", len(BLINKS), "nods", len(NODS), "hops", len(HOPS))
for l, ts, v in zip(LINES, starts, VO):
    print(f"{ts:6.2f}-{ts + v['dur']:6.2f} {l['expr']:9s} segs={len(v['segs'])} peaks={len(v['peaks'])} {l['text']}")
