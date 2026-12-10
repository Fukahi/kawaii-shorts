"""セリフ台本(JSON)を小春音アミ(Style-Bert-VITS2)で読み上げ、1行ずつwavにする。

usage: python tts.py script.json models_dir out_dir [ROWS]
  ROWS: 作り直す行の番号(0 から数える。例: 11,12 で line11.wav と line12.wav だけ)
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from style_bert_vits2.constants import Languages
from style_bert_vits2.nlp import bert_models
from style_bert_vits2.tts_model import TTSModel

script_path, models_dir, out_dir = map(Path, sys.argv[1:4])
out_dir.mkdir(parents=True, exist_ok=True)
script = json.loads(script_path.read_text(encoding="utf-8"))

bert = str(models_dir / "deberta-jp")
bert_models.load_model(Languages.JP, bert)
bert_models.load_tokenizer(Languages.JP, bert)

mdir = models_dir / "koharune-ami" / "koharune-ami"
model = TTSModel(
    model_path=mdir / "koharune-ami.safetensors",
    config_path=mdir / "config.json",
    style_vec_path=mdir / "style_vectors.npy",
    device="cpu",
)

only = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
for i, line in enumerate(script["lines"]):
    if only and str(i) not in only:
        continue
    v = line.get("voice", {})
    sr, audio = model.infer(
        text=line.get("yomi", line["text"]),
        language=Languages.JP,
        style=v.get("style", "Neutral"),
        style_weight=v.get("style_weight", 1.0),
        length=v.get("length", 1.0),
        pitch_scale=v.get("pitch", 1.0),
        intonation_scale=v.get("intonation", 1.0),
        sdp_ratio=v.get("sdp_ratio", 0.2),
        noise=v.get("noise", 0.6),
        noise_w=v.get("noise_w", 0.8),
    )
    audio = audio.astype(np.float32)
    if audio.dtype != np.float32 or np.abs(audio).max() > 1.5:
        audio = audio / 32768.0
    out = out_dir / f"line{i:02d}.wav"
    sf.write(out, audio, sr)
    print(f"{out.name}\t{len(audio)/sr:.2f}s\t{line['text']}", flush=True)
