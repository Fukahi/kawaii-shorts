"""声のモデル(Style-Bert-VITS2 小春音アミ)と、日本語の BERT を Hugging Face から取ってくる。声の環境で動かす。

usage: python scripts/get_voice_model.py [MODELS_DIR]     # 既定: models/
  MODELS_DIR/koharune-ami/koharune-ami/ … 声のモデル(約 240MB)
  MODELS_DIR/deberta-jp/                 … BERT(約 1.3GB)
モデルの利用規約(クレジット必須・年齢制限のある用途は不可など)は
https://huggingface.co/litagin/sbv2_koharune_ami を必ず読むこと。
"""
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

out = Path(sys.argv[1] if len(sys.argv) > 1 else "models")
snapshot_download("litagin/sbv2_koharune_ami", local_dir=out / "koharune-ami")
snapshot_download("ku-nlp/deberta-v2-large-japanese-char-wwm", local_dir=out / "deberta-jp",
                  allow_patterns=["*.json", "*.txt", "model.safetensors"])     # pytorch_model.bin(同じ重み)は省く
print("done:", out.resolve())
