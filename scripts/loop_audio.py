"""8秒ループ用の音(つなぎ目なし)。パッド＋オルゴール＋ドキドキ心音。すべて数式で合成。

usage: python loop_audio.py OUT_DIR
"""
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

SR, L = 44100, 8.0
N = int(SR * L)
out_dir = Path(sys.argv[1])
out_dir.mkdir(parents=True, exist_ok=True)
buf = np.zeros(N * 3)          # 3周ぶん作って真ん中の1周を使う -> つなぎ目が自然になる


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def add(sig, t, g):
    i = int(t * SR)
    n = min(len(sig), len(buf) - i)
    if n > 0 and i >= 0:
        buf[i:i + n] += sig[:n] * g


def env(n, att, tau):
    t = np.arange(n) / SR
    e = np.exp(-t / tau)
    a = int(att * SR)
    e[:a] *= np.linspace(0, 1, a)
    return e


def mbox(m, dur=2.0):
    n = int(dur * SR); t = np.arange(n) / SR; f = midi(m)
    s = sum(a * np.sin(2 * np.pi * f * r * t + r) * np.exp(-t / tau)
            for r, a, tau in [(1, 1, .7), (2, .2, .3), (3, .05, .15), (5.4, .04, .05)])
    return s * env(n, .002, 10)


def pad(notes, dur):
    n = int(dur * SR); t = np.arange(n) / SR
    s = sum(np.sin(2 * np.pi * midi(m) * d * t) for m in notes for d in (0.997, 1.003))
    e = np.minimum(1, np.minimum(t / 0.8, (dur - t) / 0.8)).clip(0, 1)
    return s * e / len(notes)


def thump(dur=0.35, f0=70):
    n = int(dur * SR); t = np.arange(n) / SR
    f = f0 * (1 + 0.6 * np.exp(-t / 0.02))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, .004, .07)


for k in range(3):
    o = k * L
    add(pad([53, 57, 60, 64], 4.4), o - 0.2, 0.06)      # Fmaj7
    add(pad([52, 55, 59, 62], 4.4), o + 3.8, 0.06)      # Em7
    for t, m in [(0.0, 76), (0.75, 72), (1.5, 69), (2.3, 79), (3.0, 77), (3.75, 76),
                 (4.5, 74), (5.25, 71), (6.0, 72), (6.75, 67), (7.5, 69)]:
        add(mbox(m), o + t, 0.10)
    for t, g in [(2.3, 0.55), (2.62, 0.45), (3.25, 0.3), (3.57, 0.25)]:   # ドキッ…ドキ
        add(thump(), o + t, g)
    add(np.sin(2 * np.pi * np.cumsum(np.geomspace(700, 1500, int(.08 * SR))) / SR) * env(int(.08 * SR), .003, .04),
        o + 1.95, 0.12)                                  # 気づいた瞬間の小さな音
y = buf[N:2 * N]
y = sosfilt(butter(2, 7000, btype="low", fs=SR, output="sos"), np.concatenate([buf[:N], y]))[N:]
y = y / np.abs(y).max() * 0.6
sf.write(out_dir / "mix.wav", y.astype(np.float32), SR)
print("ok", len(y) / SR, "s, peak", np.abs(y).max().round(3), "edge diff", abs(y[0] - y[-1]).round(4))
