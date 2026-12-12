---
name: kawaii-shorts
description: Kawaii Shorts で縦型ショート動画(1080x1920)を作る手順。台本(script.json)を書いて声・動き・音・書き出しまで通すとき、セリフ・表情・演出(expr / fx)・声の読み間違いを直すとき、書き出しの確認や速さで困ったとき、顔の向きの大きさや動き方を Live2D の言葉(描画順・ワープデフォーマ・クリッピングマスクなど)で頼まれたとき、自分のキャラクターのパーツを画像生成して PSD にし、render.py の数値を合わせるときに使う。
---

# Kawaii Shorts

キャラクターの PSD と台本から、声・字幕・演出つきの縦型ショート動画を書き出すリポジトリ。
全体の流れとしくみは `README.md` と `docs/HOW_IT_WORKS.md` にある。

## 守ること

- **API キー**(画像生成の Gemini など)は、ファイルで受け取ってパスだけを使う。中身を表示しない・ログやコマンドラインに出さない・リポジトリに入れない。置き場所は `secret/`(`.gitignore` 済み)かリポジトリの外。チャットに貼られたら、使い終わったら無効にするよう伝える
- **声のモデル(小春音アミ)の規約**: 年齢制限のある内容に使わない(台本は全年齢向けに)。生成した声を、あみたろさん本人やほかの人の声として扱わない。宗教・政治・マルチ商法に深く関わる用途と誹謗中傷に使わない。動画を公開するときは、概要欄などにテキストでクレジットを書くよう伝える:
  `Voice: Style-Bert-VITS2 小春音アミ／あみたろの声素材工房 (https://amitaro.net/)`
- **サンプルのキャラ**(`assets/character/`)は CC BY-NC-ND 4.0 と追加の許可(`ASSETS_LICENSE.md`)。書き出した動画はクレジット付きで非営利なら公開できる。商用と、描き直した絵の配布はできない
- **ほかの人の絵・キャラ**をパーツの元にしない。自分で描いたものか、使ってよいと確かめたものだけ
- 声の wav・生成物・モデルはコミットしない(`.gitignore` 済み)。テストで作った個人の声も同じ

## はじめに確かめること

```bash
ls .venv/bin/python .venv-voice/bin/python   # 描画の環境 / 声の環境
ls models/deberta-jp models/koharune-ami     # 声のモデル(scripts/get_voice_model.py)
ls fonts                                     # ZenMaru-500/700/900.ttf(scripts/get_fonts.py)
ffmpeg -version | head -1
```

足りなければ README の「はじめかた」のとおりに入れる。

## 台本からおしゃべり動画を作る

1. `examples/talk_hayai/script.json` をコピーして書き換える。書き方は [references/script.md](references/script.md)
   - 字幕(`text`)は 1 行 15 字までが目安。長いときは読点で折り返す
   - 声は `yomi`(ひらがな)から作る。漢字は読み間違えやすい
   - 最後のセリフに `"fx": "outro"` を付けるとエンドカードになる
2. 声から書き出しまでを通す:
   ```bash
   scripts/make_talk.sh my/script.json work/my out/my.mp4 --preview   # 確認用(後処理なし・15fps・半分の大きさ)
   ```
   声は `work/my/voice/` にセリフの数だけそろっていれば作り直さない。
3. Whisper の聞き直し(「台本」と「聞き」が並ぶ)で、読み間違いがないか見る。違う行は `yomi` に読点を入れる・言い回しを変える・`length` を 0.05 ずつ変える、などして、その行だけ作り直す:
   ```bash
   .venv-voice/bin/python scripts/tts.py my/script.json models work/my/voice 11,12   # line11 と line12(0 から数える)
   ```
   声は合成のたびに少し変わる。よい声が出たら `voice/` を残す。
4. 見た目を確かめる: `.venv/bin/python scripts/render.py assets/character/live2d_parts_v4.psd work/my fonts out/stills --stills 3.0,12.5 --eyes ... --body ...` で静止画を出して見る(人に見せるときも静止画が早い)
5. 本番: `scripts/make_talk.sh my/script.json work/my out/my.mp4`(4 コアで 50 秒ほどの動画が 2〜3 分)

直したあとは、もう一度 `make_talk.sh` を動かせばよい。動き・音・書き出しは作り直されるが、書き出しは変わった区間(1 秒単位)だけ描き直す。

### 困ったとき

- 書き出しを 2 本同時に動かさない(合計は速くならない)。メモリは 1 プロセス約 550MB
- 全部描き直したいときは `--no-cache`、またはキャッシュ `WORK_DIR/segs/` を消す
- 初回だけ numba のコンパイルで 10〜15 秒余分にかかる
- 自己紹介・ループのように時間割(`timeline.json`)を手で書くときは [references/script.md](references/script.md) の後半
- 顔の向きが小さい・大きいときは、script.json(手で書いた時間割なら timeline.json)に `"turn": 2` のように書く。なしは 1.5。2 まではくずれにくい
- 「描画順を入れ替えて」「クリッピングして」のように Live2D の言葉で頼まれたら、[references/live2d_terms.md](references/live2d_terms.md) で、このツールのどこに当たるかを見る

## 自分のキャラクターで作る

`render.py` はサンプルのキャラの PSD に合わせて作ってある。いちばん手間が少ないのは、**サンプルと同じキャンバス(1752x2336)・同じ構図(正面のバストアップ、顔と体の位置をそろえる)で描く**こと。そうすれば数値の多くはそのまま使え、少しの調整で済む。

1. パーツを描き分ける(画像生成): [references/parts.md](references/parts.md)
2. `scripts/parts/build_psd.py` で、決まった名前と順番の PSD にまとめる。顔の向きを大きく変えたいときは、前髪・横髪・耳・首などを分けたパーツも足す(`scripts/parts/psd_v4.py`。なくても動く)
3. 数値を合わせる: [references/character.md](references/character.md)。首・髪・耳・胸などの位置
4. まず `--eyes` も `--body` もなしで、静止画(`--stills`)と `--preview` で確かめる。目のパーツ・体のパーツは、そのあとで足す
   ```bash
   PSD=my_character.psd EYES= BODY= scripts/make_talk.sh my/script.json work/my out/my.mp4 --preview
   ```
   (`make_talk.sh` は、`PSD`・`EYES`・`BODY` がなければサンプルのキャラを使う。空にするとそのパーツなし)

声は小春音アミのまま使える(上の規約を守る)。別の声のモデルにするときは `scripts/tts.py` と `scripts/get_voice_model.py` を書き換え、そのモデルの規約とクレジットを確かめて `THIRD_PARTY_NOTICES.md` に足す。`talk_timeline.py` の最後にある `credit` も合わせる。
