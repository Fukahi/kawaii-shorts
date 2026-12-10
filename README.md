<div align="center">

<p><strong>日本語</strong> · <a href="./README.en.md">English</a></p>

# Kawaii Shorts

キャラクターの PSD と台本から、**声・字幕・演出つきの縦型ショート動画**（1080×1920・30fps）を書き出す Python のツールです。
GPU は使わず、CPU だけで動きます。

**書き出しを作り直して、7 倍以上速くなりました！** 50 秒の動画が、約 18 分 → 2 分半ほど（4 コアの CPU、見た目はほぼ同じ）。

<img src="./docs/media/demo.gif" alt="おしゃべり動画のデモ" width="300" />

<img src="./docs/media/stills.jpg" alt="書き出した動画のコマ" width="100%" />

</div>

コード: [MIT](./LICENSE) ／ キャラクター素材とデモ画像: [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md) ／ 声のモデル・フォント: [各自の条件](./THIRD_PARTY_NOTICES.md)

---

## できること

- **台本（JSON）から動画まで**: 声（Style-Bert-VITS2）→ 動き（表情・首・視線・まばたき・うなずき・セリフごとの演出）→ 音（BGM と効果音）→ 書き出し
- **ずっと動いているもの**: 呼吸、まばたき、視線の小さな跳び、髪・イヤリング・胸のばねの物理、声の大きさに合わせた口パク、顔の向きに合わせた立体的な変形
- **質感の後処理**: リムライト、影、白フチ、ブルーム、色の仕上げ、粒子（`--plain` で切れる）
- **速さ**: 作り直す前の 7 倍以上。4 コアの CPU で、50 秒ほどの動画を 2 分 10 秒〜3 分ほどで書き出す。1 秒ごとの区間をキャッシュするので、演出を 1 か所直したときは約 25 秒
- **サンプル**: キャラクター素材と、動画 5 本分の台本・設定（おしゃべり 2 本、自己紹介、8 秒ループ 2 本）
- **自分のキャラで作る**: 画像生成でパーツを描き分けて PSD にするスクリプトと、Claude Code に手順を読ませる [Skill](./.claude/skills/kawaii-shorts/SKILL.md)

BGM と効果音はスクリプトがその場で数式から合成しています（外部の音源は使っていません）。

## 動作環境

| | |
|---|---|
| 確認済み | Linux x86_64、Python 3.13（描画）と Python 3.11（声）、FFmpeg 6.1（libx264）、4 コア・メモリ 15GB |
| 未確認 | macOS（動く可能性はありますが、試していません） |
| 動かない | Windows（プロセスの fork を使うため）。WSL2 なら Linux と同じはずですが、未確認です |

描画はコア数のぶんプロセスを並べ、1 プロセスあたりメモリを約 550MB 使います（`--jobs N` で数を変えられます）。

## はじめかた

FFmpeg を入れておきます（Ubuntu なら `sudo apt install ffmpeg`）。

```bash
git clone https://github.com/Fukahi/kawaii-shorts
cd kawaii-shorts

# 描画・動き・音の環境
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 声の環境（Python 3.11）。torch は CPU 版を先に入れると軽い（PyPI 版は CUDA 同梱で数 GB）
python3.11 -m venv .venv-voice
.venv-voice/bin/pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
.venv-voice/bin/pip install -r requirements-voice.txt

# フォント（Zen Maru Gothic）と声のモデル（約 1.5GB）
.venv/bin/python scripts/get_fonts.py
.venv-voice/bin/python scripts/get_voice_model.py

# おしゃべり動画を 1 本（約 53 秒の「はやくなったよ」）
scripts/make_talk.sh examples/talk_hayai/script.json work/hayai out/hayai.mp4
```

`make_talk.sh` は、声 → Whisper での聞き直し → 動き → 音 → 書き出し を順に動かします。
初めて声を作るときは読みの解析に使う OpenJTalk の辞書（約 23MB）を、初めて聞き直すときは Whisper の small モデル（約 470MB）を、それぞれ自動でダウンロードします。
開発に使った 4 コアのマシンで、声は 13 行で約 50 秒（モデルの読み込みを含む）、聞き直しは約 30 秒、書き出しは 2 分半〜3 分ほどでした。
初めて書き出すときだけ、numba のコンパイルに 10〜15 秒ほど余分にかかります（結果は `scripts/__pycache__` に残ります）。新しい `WORK_DIR` では、PSD の読み込みにも数秒かかります。

## 台本の書き方

`examples/talk_hayai/script.json` をコピーして書き換えるのが早いです。

```json
{
 "title": "♡ はやくなったよ ♡",
 "end_title": "またすぐね♡",
 "lines": [
  {"text": "あ、おかえり。……待ってたよ。", "yomi": "あ、おかえり。まってたよ。", "expr": "soft", "fx": "bow",
   "voice": {"style": "るんるん", "intonation": 1.1, "length": 1.05}},
  {"text": "……ね、えらいでしょ？", "yomi": "ね、えらいでしょ？", "expr": "allure", "fx": "peek_wait", "pause": 1.25,
   "voice": {"style": "るんるん", "intonation": 1.15, "length": 1.05}}
 ]
}
```

| 項目 | 意味 |
|---|---|
| `title` / `end_title` | 最初に出るタイトル / 最後のエンドカードの文字 |
| `text` | 字幕。1 行 15 字までが目安。長いときは読点を入れると、そこで折り返す |
| `yomi` | 読み。声はこちらから作る（漢字の読み間違いを防ぐため、ひらがなで書く） |
| `expr` | 表情の型: `soft` / `talk` / `allure`（のぞき込み）/ `happy` / `curious`（首をかしげる）/ `surprised` / `pout`（じと目）/ `shy`（目をそらす・照れ線） |
| `voice` | 声: `style`（`Neutral` / `るんるん` / `ノーマル` / `よふかし` / `ささやきA（無声）` / `ささやきB（有声）`）、`intonation`（抑揚）、`length`（遅さ）、`pitch` |
| `pause` | セリフのあとの間（秒。なければ 0.6） |
| `fx` | セリフ固有の演出（なければ型の動きだけ）。下の表 |

| `fx` | 演出 |
|---|---|
| `bow` | 2 つめの句で小さくおじぎ |
| `show_outfit` | 最後の句で服を見下ろし、ひねって見せる |
| `peek_wait` | のぞき込んで待つ |
| `giggle_hearts` | 最初の句（「ふふっ」など）で笑って弾み、最後にハート |
| `ask_chin_up` | 最後にあごを上げて待つ |
| `recall` | 最初の句で思い出すように上を見て、戻る |
| `surprise` | 最後の句で目を見開いて跳ね、最後は笑う |
| `pout_turn` | じと目で振り向く |
| `mou_shrug` | 最初の句（「もう。」など）で肩をすくめ、照れ線 |
| `shy_return` | 目をそらしておき、最後の句で戻す |
| `lean_in` | さらに寄って首をかしげる |
| `yatta_wink` | 最初の句で跳ねて音符、最後にウインク |
| `outro` | 少し引いてうなずき、エンドカード（最後のセリフに付ける） |

「句」は、声の中の 0.14 秒以上の息つぎで区切れたかたまりです。

**声の読み間違い**: `make_talk.sh` は声を作ったあと Whisper で聞き直し、台本と並べて表示します。
違う行は、`yomi` に読点を入れる・言い回しを変える・`length` を少し変える、などして、その行だけ作り直します。

```bash
.venv-voice/bin/python scripts/tts.py SCRIPT.json models work/xxx/voice 11,12   # line11.wav と line12.wav だけ（0 から数える）
```

声の合成は毎回少しずつ変わるので、よい声が出たら `voice/` のファイルを残しておいてください（`make_talk.sh` は、声がそろっていれば作り直しません）。

**確認用の書き出し**: `scripts/make_talk.sh ... --preview`（後処理なし・15fps・半分の大きさ）や、`render.py ... --stills 5.5,12.0`（指定した秒の静止画）。

## ほかのサンプル

| フォルダ | 内容 |
|---|---|
| `examples/talk_yofukashi` | おしゃべり「よふかし雑談」（約 50 秒） |
| `examples/talk_hayai` | おしゃべり「はやくなったよ」（約 53 秒） |
| `examples/intro` | 自己紹介（約 17 秒） |
| `examples/loop` | 8 秒ループ「目が合うと、そらす」（声なし） |
| `examples/allure` | 8 秒ループ「ふふっ……見とれてた？」 |

自己紹介とループの `timeline.json` は、字幕と演出の時刻だけです。動きは `render.py` の中に、場面ごとに書いてあります。

```bash
P=assets/character/live2d_parts_v2.psd; E=assets/character/eye_parts; B=assets/character/body_knit.png

# 自己紹介
mkdir -p work/intro && cp examples/intro/timeline.json work/intro/
.venv-voice/bin/python scripts/tts.py examples/intro/script.json models work/intro/voice
.venv/bin/python scripts/intro_audio.py work/intro/timeline.json work/intro/voice work/intro/audio
.venv/bin/python scripts/render.py $P work/intro fonts out/intro.mp4

# ループ「目が合うと、そらす」
mkdir -p work/loop && cp examples/loop/timeline.json work/loop/
.venv/bin/python scripts/loop_audio.py work/loop/audio
.venv/bin/python scripts/render.py $P work/loop fonts out/loop.mp4 --eyes $E

# ループ「ふふっ……見とれてた？」
mkdir -p work/allure && cp examples/allure/timeline.json work/allure/
.venv-voice/bin/python scripts/tts.py examples/allure/script.json models work/allure/voice
.venv/bin/python scripts/allure_audio.py work/allure/timeline.json work/allure/voice/line00.wav work/allure/audio
.venv/bin/python scripts/render.py $P work/allure fonts out/allure.mp4 --eyes $E --body $B
```

## 書き出しのオプション（`scripts/render.py`）

```
python scripts/render.py PSD WORK_DIR FONT_DIR OUT.mp4 [options]
  --eyes DIR      目のパーツ。瞬き・視線を細かく動かす
  --body PNG      体のパーツ（ニットの体）。胸の揺れが入る
  --plain         質感の後処理なし
  --preview       確認用（後処理なし・15fps・半分の大きさ）
  --stills 1.2,3.5  指定した秒の静止画だけ（OUT は出力フォルダ）
  --no-cache      区間のキャッシュを使わず全部描き直す
  --jobs N        同時に描くプロセスの数（既定: CPU のコア数）
```

`WORK_DIR` には `timeline.json` と `audio/`（`mix.wav`・`voice_track.wav`・`spans.json`）を置きます。
書き出した区間は `WORK_DIR/segs/` にキャッシュされ、次からは変わった区間だけ描き直します。

## 速さ（開発に使ったマシンでの実測）

4 コア（x86_64、AVX-512 あり）・メモリ 15GB・GPU なし。共有のクラウドのマシンなので、同じものを描いても日や回によって 1〜2 割ほど違います。

| | 作り直す前 | いま |
|---|---|---|
| おしゃべり 50 秒（1506 コマ）を全部描く | 約 18 分 | 130〜150 秒（**7.4〜8.5 倍**） |
| おしゃべり 53 秒（1599 コマ）を全部描く | 約 22 分 | 151〜172 秒（**7.7〜8.8 倍**） |
| 何も変えずにもう一度 | 同じだけかかる | 6 秒 |
| 演出を 1 か所ずらした | 同じだけかかる | 24 秒（51 区間のうち 6 区間だけ描き直す） |

「作り直す前」は、同じ見た目を numpy と OpenCV だけで描いていた版です（描いたあとに配布用の設定で書き出し直す時間を含む）。

書き出しにかかる時間は、ほぼコマ数に比例し、コア数にほぼ反比例します。速くした方法は [docs/HOW_IT_WORKS.md](./docs/HOW_IT_WORKS.md) にあります。

## 自分のキャラで作る

`render.py` は、サンプルのキャラの PSD に合わせて作ってあります。
レイヤーの名前と並び、キャンバスの大きさ（1752×2336）、首・髪・胸・イヤリングなどの位置が、コードの中の数値で決まっています。
自分のキャラで作るときは:

1. パーツを描き分けて PSD にする（`scripts/parts/` と `assets/prompts/`。画像生成に Gemini API のキーが必要）
2. PSD のレイヤー名をサンプルにそろえる
3. `render.py` のキャラごとの数値を、自分のキャラに合わせる

`make_talk.sh` は `PSD=自分の.psd EYES= BODY= scripts/make_talk.sh ...` のように、PSD・目・体のパーツを差し替えられます（空にするとそのパーツなし）。
手順と数値の一覧は [Skill](./.claude/skills/kawaii-shorts/SKILL.md) にまとめてあります。
このリポジトリを Claude Code で開いて「自分のキャラでおしゃべり動画を作りたい」と頼むと、Skill に沿って進めます（ほかの AI エージェントにも同じファイルを読ませられます）。

**API キーはファイルで渡し、リポジトリに入れないでください。** `scripts/parts/gen.py` はキーをファイルから読みます。`secret/` と `*.key` は `.gitignore` に入っています。

## クレジットと決まりごと

**声を使った動画を公開するときは、クレジットが必須です。** 動画の下部には自動で入りますが、声のモデルの規約により、**概要欄などにもテキストで**書いてください。

```
Voice: Style-Bert-VITS2 小春音アミ／あみたろの声素材工房 (https://amitaro.net/)
```

声のモデルの規約の要点（全文は [モデルカード](https://huggingface.co/litagin/sbv2_koharune_ami)、[あみたろの声素材工房の規約](https://amitaro.net/voice/voice_rule/)、[ライブ配信音声・利用規約](https://amitaro.net/voice/livevoice/#index_id6)）:
- 年齢制限のある作品・用途には使えません
- 生成した声を、あみたろさん本人や、ほかの人の声として扱えません
- 新興宗教・政治・マルチ商法などに深く関係する用途、誹謗中傷には使えません
- テレビ・ラジオなどの CM や放送、雑誌・書籍、企業の製品・サービスに使うときは、あみたろの声素材工房への事後報告が必要です（YouTube や SNS での公開は連絡不要）

サンプルのキャラクターは、成人の設定のオリジナルキャラクターです。
このキャラクターで書き出した動画は、クレジットを付ければ非営利で公開できます（[CC BY-NC-ND 4.0 と追加の許可](./ASSETS_LICENSE.md)。商用利用と、描き直した絵の配布はできません）。

## 参加のしかた

不具合の報告や提案は Issue へどうぞ（日本語でも英語でも）。くわしくは [CONTRIBUTING.md](./CONTRIBUTING.md)、セキュリティの問題は [SECURITY.md](./SECURITY.md) を見てください。

## ライセンス

- コード・台本のサンプル・文書: [MIT](./LICENSE)
- キャラクター素材（`assets/character/`）とデモ画像（`docs/media/`）: [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md)
- 声のモデル・フォント・ライブラリ: 同梱していません。それぞれの条件は [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)
