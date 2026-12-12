#!/usr/bin/env bash
# おしゃべり動画を台本から 1 本作る: 声 → (聞き直し) → 動き → 音 → 書き出し
#
# usage: scripts/make_talk.sh SCRIPT.json WORK_DIR OUT.mp4 [render.py のオプション(--preview など)]
#   声は WORK_DIR/voice/ にセリフの数だけそろっていれば作り直さない(作り直すときは消す)。
#   環境変数: PY(描画の Python)、VOICE_PY(声の Python)、MODELS、FONTS で場所を変えられる。
#   自分のキャラ: PSD=my.psd EYES= BODY= scripts/make_talk.sh ...(EYES・BODY を空にすると --eyes・--body なし)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PY:-$ROOT/.venv/bin/python}
VOICE_PY=${VOICE_PY:-$ROOT/.venv-voice/bin/python}
MODELS=${MODELS:-$ROOT/models}
FONTS=${FONTS:-$ROOT/fonts}
CHAR=$ROOT/assets/character
PSD=${PSD:-$CHAR/live2d_parts_v4.psd}
EYES=${EYES-$CHAR/eye_parts}
BODY=${BODY-$CHAR/body_knit.png}
if [ $# -lt 3 ]; then
  sed -n '2,7p' "$0"; exit 1
fi
SCRIPT=$1; WORK=$2; OUT=$3; shift 3
mkdir -p "$WORK"

n=$("$PY" -c 'import json,sys; print(len(json.load(open(sys.argv[1], encoding="utf-8"))["lines"]))' "$SCRIPT")
# 声がまだ 1 つもないとき ls は失敗する。pipefail で止まらないように || true を付ける
have=$( { ls "$WORK"/voice/line*.wav 2>/dev/null || true; } | wc -l)
if [ "$have" -ne "$n" ]; then
  echo "== 声 ($n 行)"
  "$VOICE_PY" "$ROOT/scripts/tts.py" "$SCRIPT" "$MODELS" "$WORK/voice"
  if [ "${CHECK_VOICE:-1}" = "1" ]; then
    echo "== 聞き直し (Whisper)"
    "$VOICE_PY" "$ROOT/scripts/check_voice.py" "$SCRIPT" "$WORK/voice" || echo "(聞き直しは飛ばした)"
  fi
fi
echo "== 動き"
"$PY" "$ROOT/scripts/talk_timeline.py" "$SCRIPT" "$WORK/voice" "$WORK/timeline.json"
echo "== 音"
"$PY" "$ROOT/scripts/talk_audio.py" "$WORK/timeline.json" "$WORK/voice" "$WORK/audio"
echo "== 書き出し"
opts=()
[ -n "$EYES" ] && opts+=(--eyes "$EYES")
[ -n "$BODY" ] && opts+=(--body "$BODY")
"$PY" "$ROOT/scripts/render.py" "$PSD" "$WORK" "$FONTS" "$OUT" ${opts[@]+"${opts[@]}"} "$@"
