"""「ふふっ……見とれてた？」8秒ループの音。ゆるいローファイ(120BPM・4小節)＋効果音＋声。

usage: python allure_audio.py TIMELINE.json VOICE.wav OUT_DIR
  OUT_DIR に mix.wav / voice_track.wav(口パク用) / spans.json を書く。つなぎ目なし。
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

tl = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
voice_path, out_dir = Path(sys.argv[2]), Path(sys.argv[3])
SR, LEN = 44100, tl["duration"]
N = int(SR * LEN)
rng = np.random.default_rng(7)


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
        self.b = np.zeros(N * 3)

    def add(self, sig, t, g=1.0):
        i = int(round(t * SR))
        n = min(len(sig), len(self.b) - i)
        if n > 0 and i >= 0:
            self.b[i:i + n] += sig[:n] * g


def ep(m, dur):  # エレピ風: 基音＋倍音＋アタックのチン、ゆるいトレモロ
    n = int(dur * SR); t = np.arange(n) / SR; f = midi(m)
    s = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.4)
    s += 0.15 * np.sin(2 * np.pi * f * 7 * t) * np.exp(-t / 0.02)
    s *= 1 + 0.18 * np.sin(2 * np.pi * 4.5 * t)
    e = env(n, 0.006, 1.6)
    e[-int(0.08 * SR):] *= np.linspace(1, 0, int(0.08 * SR))
    return s * e


def bass(m, dur):
    n = int(dur * SR); t = np.arange(n) / SR
    s = np.tanh(1.6 * np.sin(2 * np.pi * midi(m) * t))
    e = env(n, 0.01, 0.5)
    e[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))
    return s * e


def kick():
    n = int(0.3 * SR); t = np.arange(n) / SR
    f = 52 * (1 + 1.8 * np.exp(-t / 0.025))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.09)


def noise(dur, lo, hi, tau):
    n = int(dur * SR)
    x = rng.standard_normal(n)
    x = sosfilt(butter(2, [lo, hi], btype="band", fs=SR, output="sos"), x)
    return x * env(n, 0.001, tau)


def snap():
    return noise(0.18, 1200, 5000, 0.04) * 1.2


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


music, sfx, vo = Bus(), Bus(), Bus()
CH = [([53, 57, 60, 64, 67], 41), ([52, 55, 59, 62], 40), ([50, 53, 57, 60, 64], 38), ([55, 59, 62, 65, 69], 43)]
BEAT = 0.5
for k in range(3):
    o = k * LEN
    for bar, (notes, root) in enumerate(CH):
        b0 = o + bar * 4 * BEAT
        for j, m in enumerate(notes):          # 少しずらして弾く
            music.add(ep(m + 12, 2.1), b0 + 0.012 * j, 0.05)
        music.add(ep(notes[-1] + 24, 0.5), b0 + 2.5 * BEAT, 0.035)
        music.add(bass(root, 0.9), b0, 0.22)
        music.add(bass(root, 0.4), b0 + 1.5 * BEAT, 0.16)
        music.add(bass(root + 7, 0.5), b0 + 3 * BEAT, 0.14)
        music.add(kick(), b0, 0.5)
        music.add(kick(), b0 + 2.5 * BEAT, 0.3)
        for bt in (1, 3):
            music.add(snap(), b0 + bt * BEAT, 0.18)
        for h in range(8):
            music.add(hat(), b0 + h * BEAT / 2 + (0.06 if h % 2 else 0), 0.05 if h % 2 else 0.08)
    for ev in tl["events"]:
        t, kind = o + ev["t"], ev["kind"]
        if kind == "hop":
            sfx.add(sweep(380, 900, 0.12, 0.06), t, 0.25)
            sfx.add(sweep(320, 170, 0.12, 0.05), t + ev.get("land", 0.32), 0.35)
        elif kind == "tap":   # かかとを「トン」
            sfx.add(sweep(240, 150, 0.1, 0.04), t, 0.3)
        elif kind == "winkheart":
            for j, m in enumerate([93, 97, 100, 105]):
                sfx.add(mbox(m, 0.7), t + j * 0.04, 0.16)
        elif kind == "hearts":
            sfx.add(sweep(600, 1600, 0.12, 0.06), t, 0.25)
            for j, m in enumerate([96, 100, 103, 108, 103, 108]):
                sfx.add(mbox(m, 0.8), t + 0.08 + j * 0.045, 0.14)

# 声
y, sr = sf.read(voice_path)
if y.ndim > 1:
    y = y.mean(1)
assert sr == SR, sr
nz = np.nonzero(np.abs(y) > 0.02)[0]
y = y[max(0, nz[0] - int(0.03 * SR)): nz[-1] + int(0.08 * SR)]
y = y / np.abs(y).max() * 0.85
line = tl["lines"][0]
spans = [(line["start"], line["start"] + len(y) / SR)]
for k in range(3):
    vo.add(y, k * LEN + line["start"])
duck = np.ones(N * 3)
for k in range(3):
    a, b = spans[0]
    duck[int((k * LEN + a - 0.15) * SR):int((k * LEN + b + 0.25) * SR)] = 0.45
kk = int(0.12 * SR)
duck = np.convolve(duck, np.ones(kk) / kk, mode="same")
m = sosfilt(butter(2, 9000, btype="low", fs=SR, output="sos"), music.b)
mix = vo.b * 0.9 + m * 0.75 * duck + sfx.b * 0.6
mix = mix[N:2 * N]
mix = mix / max(1.0, np.abs(mix).max() / 0.95)
out_dir.mkdir(parents=True, exist_ok=True)
voice_track = np.zeros(N)
voice_track[int(line["start"] * SR):int(line["start"] * SR) + len(y)] = y
sf.write(out_dir / "mix.wav", mix.astype(np.float32), SR)
sf.write(out_dir / "voice_track.wav", voice_track.astype(np.float32), SR)
json.dump({"spans": spans}, open(out_dir / "spans.json", "w"))
print("ok", spans, "peak", np.abs(mix).max().round(3), "edge diff", abs(mix[0] - mix[-1]).round(4))
