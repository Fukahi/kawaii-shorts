"""timeline.json に従って、セリフ・BGM(オルゴール風)・効果音を合成してミックスする。

usage: python intro_audio.py timeline.json voice_dir out_dir
出力: voice_track.wav (口パク解析用) / mix.wav
BGM と効果音はすべてこのスクリプト内で数式から合成しているオリジナル音源。
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

SR = 44100
tl_path, voice_dir, out_dir = map(Path, sys.argv[1:4])
out_dir.mkdir(parents=True, exist_ok=True)
tl = json.loads(tl_path.read_text(encoding="utf-8"))
DUR = tl["duration"]
N = int(DUR * SR)


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def add(buf, sig, t, gain=1.0):
    i = int(t * SR)
    if i >= len(buf):
        return
    n = min(len(sig), len(buf) - i)
    buf[i:i + n] += sig[:n] * gain


def env_ad(n, attack, tau):
    t = np.arange(n) / SR
    e = np.exp(-t / tau)
    a = int(attack * SR)
    if a > 0:
        e[:a] *= np.linspace(0, 1, a)
    return e


def musicbox(m, dur=1.6, vel=1.0):
    """オルゴール/チェレスタっぽい減衰音"""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = midi(m)
    s = np.zeros(n)
    for ratio, amp, tau in [(1, 1.0, 0.55), (2, 0.22, 0.25), (3, 0.06, 0.15), (5.4, 0.05, 0.05)]:
        if f * ratio < SR / 2.2:
            s += amp * np.sin(2 * np.pi * f * ratio * t + ratio) * np.exp(-t / tau)
    s *= env_ad(n, 0.002, 10.0)
    return s * vel


def pluck_bass(m, dur=0.9, vel=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = midi(m)
    s = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)
    return s * env_ad(n, 0.005, 0.32) * vel


def pad(notes, dur, vel=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for m in notes:
        f = midi(m)
        for det in (-0.12, 0.12):
            ff = f * 2 ** (det / 12)
            s += np.sin(2 * np.pi * ff * t) + 0.15 * np.sin(4 * np.pi * ff * t)
    a = int(0.35 * SR)
    r = int(0.45 * SR)
    e = np.ones(n)
    e[:a] = np.linspace(0, 1, a)
    e[-r:] *= np.linspace(1, 0, r)
    s *= e * (1 + 0.08 * np.sin(2 * np.pi * 4.5 * t))
    return s / len(notes) * vel


# ---------------- BGM ----------------
bgm = np.zeros(N + SR * 3)
BPM = 104
BEAT = 60 / BPM
BAR = BEAT * 4
C, Am, F, G, Dm = [60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62], [50, 53, 57]
bars = [[(C, 4)], [(Am, 4)], [(F, 4)], [(G, 4)], [(C, 4)], [(Am, 4)], [(Dm, 2), (G, 2)], [(C, 4)]]
lead = [
    [(76, 1), (74, .5), (72, .5), (67, 1), (72, 1)],
    [(72, 1.5), (71, .5), (69, 1), (76, 1)],
    [(77, 1), (76, .5), (74, .5), (72, 1), (69, 1)],
    [(71, 1), (72, .5), (74, .5), (67, 2)],
    [(76, 1), (79, .5), (76, .5), (74, 1), (72, 1)],
    [(72, 1), (76, 1), (81, 1), (79, 1)],
    [(77, 1), (76, 1), (74, 1), (71, 1)],
    [(84, 4)],
]
for bi, bar in enumerate(bars):
    t0 = bi * BAR
    beat = 0.0
    for chord, beats in bar:
        # pad
        add(bgm, pad([m + 12 for m in chord], beats * BEAT + 0.4), t0 + beat * BEAT, 0.10)
        # bass on each 2 beats
        for k in range(0, int(beats), 2):
            add(bgm, pluck_bass(chord[0] - 12), t0 + (beat + k) * BEAT, 0.35)
        # arpeggio (8分音符, オクターブ上)
        arp = [chord[0] + 12, chord[1] + 12, chord[2] + 12, chord[0] + 24]
        pat = [0, 1, 2, 3, 2, 1, 2, 3]
        for k in range(int(beats * 2)):
            if bi == len(bars) - 1 and k > 0:
                break
            add(bgm, musicbox(arp[pat[k % 8]], 1.2), t0 + (beat + k * 0.5) * BEAT, 0.16)
        beat += beats
    # lead
    beat = 0.0
    for m, d in lead[bi]:
        add(bgm, musicbox(m, 2.4 if bi == len(bars) - 1 else 1.6), t0 + beat * BEAT, 0.42)
        beat += d
bgm = bgm[:N]
# やわらかくするローパス + 軽いリバーブ(コムフィルタ)
bgm = sosfilt(butter(2, 6500, btype="low", fs=SR, output="sos"), bgm)
rev = np.zeros_like(bgm)
for d, g in [(0.083, 0.35), (0.127, 0.28), (0.191, 0.2), (0.263, 0.14)]:
    k = int(d * SR)
    rev[k:] += bgm[:-k] * g
bgm = bgm + rev * 0.6
fade_in = int(0.6 * SR)
bgm[:fade_in] *= np.linspace(0, 1, fade_in)
fo0 = int((DUR - 1.2) * SR)
bgm[fo0:] *= np.linspace(1, 0, N - fo0)

# ---------------- voice ----------------
voice = np.zeros(N)
spans = []
for i, line in enumerate(tl["lines"]):
    y, sr = sf.read(voice_dir / f"line{i:02d}.wav")
    if y.ndim > 1:
        y = y.mean(1)
    assert sr == SR, sr
    # 頭と末尾の無音を少し詰める
    nz = np.nonzero(np.abs(y) > 0.02)[0]
    y = y[max(0, nz[0] - int(0.03 * SR)): nz[-1] + int(0.08 * SR)]
    y = y / np.abs(y).max() * 0.85
    add(voice, y, line["start"])
    spans.append((line["start"], line["start"] + len(y) / SR))
    print(f"line{i}: {line['start']:.2f} - {spans[-1][1]:.2f}s")

# ---------------- SFX ----------------
sfx = np.zeros(N)


def sweep(f0, f1, dur, tau):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = np.geomspace(f0, f1, n)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * env_ad(n, 0.003, tau)


def kira(t):
    for k, m in enumerate([96, 100, 103, 108, 103, 108]):
        add(sfx, musicbox(m, 0.8), t + k * 0.045, 0.22)


for ev in tl["events"]:
    t, kind = ev["t"], ev["kind"]
    if kind == "notice":
        add(sfx, sweep(500, 1500, 0.09, 0.05), t, 0.45)
        add(sfx, sweep(900, 2000, 0.08, 0.04), t + 0.09, 0.35)
    elif kind == "notes":
        kira(t)
    elif kind == "hop":
        add(sfx, sweep(400, 1200, 0.14, 0.07), t, 0.35)
    elif kind == "hearts":
        add(sfx, sweep(600, 1700, 0.12, 0.06), t, 0.35)
        kira(t + 0.08)
    elif kind == "endcard":
        kira(t)
    elif kind == "shy":
        add(sfx, sweep(1400, 700, 0.18, 0.12), t, 0.15)

# ---------------- mix (BGM ducking) ----------------
duck = np.ones(N)
for a, b in spans:
    i0, i1 = int((a - 0.15) * SR), int((b + 0.25) * SR)
    duck[max(0, i0):i1] = 0.45
k = int(0.12 * SR)
duck = np.convolve(duck, np.ones(k) / k, mode="same")
mix = voice * 0.9 + bgm * 0.55 * duck + sfx * 0.6
mix = mix / max(1.0, np.abs(mix).max() / 0.95)
sf.write(out_dir / "voice_track.wav", voice.astype(np.float32), SR)
sf.write(out_dir / "bgm.wav", (bgm * 0.55).astype(np.float32), SR)
sf.write(out_dir / "mix.wav", mix.astype(np.float32), SR)
json.dump({"spans": spans}, open(out_dir / "spans.json", "w"))
print("peak", np.abs(mix).max())
