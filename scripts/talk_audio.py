"""長いおしゃべり動画の音: ゆるいローファイ(84BPM)＋効果音＋声。すべてこのスクリプトで合成したオリジナル音。

usage: python talk_audio.py TIMELINE.json VOICE_DIR OUT_DIR
  OUT_DIR に mix.wav / voice_track.wav(口パク用) / spans.json を書く。
  照れ(shy)のセリフから続く甘めのセリフのあいだはドラムを抜く。
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

tl = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
vdir, out_dir = Path(sys.argv[2]), Path(sys.argv[3])
SR, LEN = 44100, tl["duration"]
N = int(SR * LEN)
rng = np.random.default_rng(5)


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def env(n, att, tau):
    t = np.arange(n) / SR
    e = np.exp(-t / tau)
    a = max(1, int(att * SR))
    e[:a] *= np.linspace(0, 1, a)
    return e


class Bus:
    def __init__(self):
        self.b = np.zeros(N + SR * 4)

    def add(self, sig, t, g=1.0):
        i = int(round(t * SR))
        n = min(len(sig), len(self.b) - i)
        if n > 0 and i >= 0:
            self.b[i:i + n] += sig[:n] * g


def ep(m, dur):
    n = int(dur * SR); t = np.arange(n) / SR; f = midi(m)
    s = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.4)
    s += 0.15 * np.sin(2 * np.pi * f * 7 * t) * np.exp(-t / 0.02)
    s *= 1 + 0.18 * np.sin(2 * np.pi * 4.5 * t)
    e = env(n, 0.006, 1.8)
    e[-int(0.08 * SR):] *= np.linspace(1, 0, int(0.08 * SR))
    return s * e


def bass(m, dur):
    n = int(dur * SR); t = np.arange(n) / SR
    s = np.tanh(1.6 * np.sin(2 * np.pi * midi(m) * t))
    e = env(n, 0.01, 0.6)
    e[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))
    return s * e


def kick():
    n = int(0.3 * SR); t = np.arange(n) / SR
    f = 50 * (1 + 1.8 * np.exp(-t / 0.025))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.1)


def noise(dur, lo, hi, tau):
    n = int(dur * SR)
    x = rng.standard_normal(n)
    x = sosfilt(butter(2, [lo, hi], btype="band", fs=SR, output="sos"), x)
    return x * env(n, 0.001, tau)


def snap():
    return noise(0.2, 1100, 4500, 0.05) * 1.2


def hat():
    return noise(0.06, 6000, 12000, 0.012)


def mbox(m, dur=1.0):
    n = int(dur * SR); t = np.arange(n) / SR; f = midi(m)
    s = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t / tau) for r, a, tau in [(1, 1, .5), (2, .2, .2), (5.4, .05, .05)])
    return s * env(n, .002, 10)


def sweep(f0, f1, dur, tau):
    n = int(dur * SR)
    f = np.geomspace(f0, f1, n)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.003, tau)


# ---------------- 声
lines = tl["lines"]
vo = Bus()
spans = []
for i, ln in enumerate(lines):
    y, sr = sf.read(vdir / f"line{i:02d}.wav")
    if y.ndim > 1:
        y = y.mean(1)
    assert sr == SR, sr
    nz = np.nonzero(np.abs(y) > 0.02)[0]
    y = y[max(0, nz[0] - int(0.03 * SR)): nz[-1] + int(0.08 * SR)]
    y = y / np.abs(y).max() * 0.85
    vo.add(y, ln["start"])
    spans.append((ln["start"], ln["start"] + len(y) / SR))

# ドラムを抜くところ: 照れのセリフ〜続く甘いセリフ
calm = []
for i, ln in enumerate(lines):
    if ln["expr"] == "shy":
        j = i
        while j + 1 < len(lines) and lines[j + 1]["expr"] in ("shy", "allure"):
            j += 1
        calm.append((ln["start"] - 0.6, spans[j][1] + 1.0))

# ---------------- 音楽
music = Bus()
BEAT = 60 / 84
BAR = 4 * BEAT
PROG = [  # (和音, ベースの音)
    ([53, 57, 60, 64, 67], 41), ([52, 55, 59, 62], 40), ([50, 53, 57, 60, 64], 38), ([55, 59, 62, 65, 69], 43),
    ([50, 53, 57, 60, 64], 38), ([55, 59, 62, 65, 69], 43), ([48, 52, 55, 59, 62], 36), ([45, 48, 52, 55, 59], 33),
]
MOTIF = [(0, 76), (0.75, 74), (1.5, 72), (2.5, 69)]
nbar = int(np.ceil(LEN / BAR)) + 1
for bi in range(nbar):
    b0 = bi * BAR
    notes, root = PROG[bi % len(PROG)]
    last = b0 + BAR > LEN - 1.5
    quiet = any(a <= b0 + 0.1 < b for a, b in calm) or bi < 2 or last
    for j, m in enumerate(notes):
        music.add(ep(m + 12, BAR + 0.3), b0 + 0.014 * j, 0.05)
    music.add(ep(notes[-1] + 24, 0.6), b0 + 2.5 * BEAT, 0.03)
    music.add(bass(root, 1.2), b0, 0.2)
    if not last:
        music.add(bass(root, 0.5), b0 + 1.5 * BEAT, 0.13)
        music.add(bass(root + 7, 0.6), b0 + 3 * BEAT, 0.12)
    if not quiet:
        music.add(kick(), b0, 0.5)
        music.add(kick(), b0 + 2.5 * BEAT, 0.3)
        for bt in (1, 3):
            music.add(snap(), b0 + bt * BEAT, 0.16)
        for h in range(8):
            music.add(hat(), b0 + h * BEAT / 2 + (0.07 if h % 2 else 0), 0.04 if h % 2 else 0.07)
    elif bi >= 2 and not last:
        for h in range(4):
            music.add(hat(), b0 + h * BEAT, 0.025)
    if bi % 4 == 1 or (quiet and bi % 2 == 1):   # ときどきオルゴールの短いフレーズ
        for dt_, m in MOTIF:
            music.add(mbox(m + (0 if bi % 8 < 4 else -2), 1.4), b0 + dt_ * BEAT, 0.07)
# レコードのちりちり
crackle = np.zeros(len(music.b))
for t_ in rng.uniform(0, LEN, int(LEN * 9)):
    i = int(t_ * SR)
    crackle[i:i + 40] += rng.uniform(-1, 1) * np.exp(-np.arange(40) / 8)[:len(crackle[i:i + 40])]
# (ちりちりは声のノイズに聞こえるので入れない)

# ---------------- 効果音
sfx = Bus()


def kira(t, g=0.14):
    for j, m in enumerate([96, 100, 103, 108, 103, 108]):
        sfx.add(mbox(m, 0.8), t + j * 0.045, g)


for e in tl["events"]:
    t, kind = e["t"], e["kind"]
    if kind == "notice":
        sfx.add(sweep(500, 1500, 0.09, 0.05), t, 0.3)
        sfx.add(sweep(900, 2000, 0.08, 0.04), t + 0.09, 0.22)
    elif kind == "hop":
        sfx.add(sweep(380, 900, 0.12, 0.06), t, 0.2)
        sfx.add(sweep(320, 170, 0.12, 0.05), t + e.get("land", 0.26), 0.25)
    elif kind == "hearts":
        sfx.add(sweep(600, 1600, 0.12, 0.06), t, 0.22)
        kira(t + 0.08)
    elif kind == "winkheart":
        for j, m in enumerate([93, 97, 100, 105]):
            sfx.add(mbox(m, 0.7), t + j * 0.04, 0.15)
    elif kind == "notes":
        kira(t, 0.12)
    elif kind == "endcard":
        kira(t, 0.16)
        for j, m in enumerate([84, 88, 91, 96]):
            sfx.add(mbox(m, 2.0), t + 0.35 + j * 0.12, 0.1)
    elif kind == "shy":
        sfx.add(sweep(1400, 700, 0.18, 0.12), t, 0.1)
    elif kind == "pout":
        sfx.add(sweep(520, 300, 0.11, 0.05), t, 0.2)

# ---------------- ミックス
duck = np.ones(len(music.b))
for a, b in spans:
    duck[int((a - 0.15) * SR):int((b + 0.25) * SR)] = 0.5
kk = int(0.15 * SR)
duck = np.convolve(duck, np.ones(kk) / kk, mode="same")
m = sosfilt(butter(2, 8000, btype="low", fs=SR, output="sos"), music.b)
mix = (vo.b * 0.9 + m * 0.7 * duck + sfx.b * 0.6)[:N]
fi, fo = int(0.5 * SR), int(1.6 * SR)
mix[:fi] *= np.linspace(0, 1, fi)
mix[-fo:] *= np.linspace(1, 0, fo)
# 声の部分の平均を -16dBFS にそろえ、0.9 を超える山だけやわらかく抑える
vm = np.concatenate([mix[int(a * SR):int(b * SR)] for a, b in spans])
mix = mix * 10 ** ((-16 - 20 * np.log10(np.sqrt(np.mean(vm ** 2)) + 1e-9)) / 20)
over_ = np.abs(mix) > 0.9
mix[over_] = np.sign(mix[over_]) * (0.9 + 0.08 * np.tanh((np.abs(mix[over_]) - 0.9) / 0.08))
out_dir.mkdir(parents=True, exist_ok=True)
sf.write(out_dir / "mix.wav", mix.astype(np.float32), SR)
sf.write(out_dir / "voice_track.wav", vo.b[:N].astype(np.float32), SR)
json.dump({"spans": spans}, open(out_dir / "spans.json", "w"))
print("ok", len(spans), "lines, calm", [(round(a, 2), round(b, 2)) for a, b in calm], "peak", round(float(np.abs(mix).max()), 3))
