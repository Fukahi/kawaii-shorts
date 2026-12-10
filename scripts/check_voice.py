"""作った声を Whisper(faster-whisper の small)で聞き直し、台本と並べて表示する。声の環境で動かす。

usage: python scripts/check_voice.py SCRIPT.json VOICE_DIR
読み間違いがあれば、台本の yomi に読点を入れる・言い回しを変える・length を少し変えるなどして、
python scripts/tts.py SCRIPT.json MODELS_DIR VOICE_DIR 11,12 のように、その行だけ作り直す。
(笑い声「ふふっ」などは Whisper が書き起こさないことが多い。数字は算用数字で返ってくる)
"""
import json
import sys
from pathlib import Path

from faster_whisper import WhisperModel

script, vdir = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
model = WhisperModel("small", device="cpu", compute_type="int8")
for i, line in enumerate(script["lines"]):
    segs, _ = model.transcribe(str(vdir / f"line{i:02d}.wav"), language="ja", beam_size=5)
    print(f"{i:2d} 台本: {line['text']}\n   聞き: {''.join(s.text for s in segs)}", flush=True)
