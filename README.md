<div align="center">

<p><strong>日本語</strong> · <a href="./README.en.md">English</a></p>

# Kawaii Shorts

キャラクターの PSD と台本から、**声・字幕・演出つきの縦型ショート動画**（1080×1920・30fps）を書き出す Python のツールです。
GPU は使わず、CPU だけで動きます。

**書き出しを作り直して、7 倍以上速くなりました！**
4 コアの CPU で 50 秒の動画を書き出すと、以前は約 18 分かかっていましたが、いまは 2 分半ほどで終わります。見た目はほぼ同じです。

<img src="./docs/media/demo.gif" alt="おしゃべり動画のデモ" width="300" />

<img src="./docs/media/stills.jpg" alt="書き出した動画のコマ" width="100%" />

</div>

台本には、セリフとその読み、表情、セリフごとの演出を書きます。
ツールはそこから声を合成し、PSD のレイヤーに分かれた髪・顔・体などのパーツを 1 コマずつ動かして重ね、字幕と音を付けて動画に書き出します。

ライセンスは、ものによって分かれています。
コードは [MIT](./LICENSE)、キャラクター素材とデモ画像は [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md) です。声のモデルとフォントには、それぞれの条件があります（[THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)）。

---

## できること

このツールでできることを、作る順に説明します。

まず、台本（JSON 形式のファイル）を 1 つ用意すれば、動画まで一通り作れます。
最初に、音声合成（文字から声を作ること）のソフトである Style-Bert-VITS2 で、セリフの声を作ります。
次に、その声に合わせてキャラクターの動きを決めます。動きには、表情、首の向き、視線、まばたき、うなずきと、セリフごとに付ける演出が入ります。
そのあと BGM と効果音を重ねて、最後に動画として書き出します。

キャラクターは、台本で指示していないあいだも止まらずに動いています。
呼吸をして、まばたきをして、視線がときどき小さく跳ぶように動きます。
髪・イヤリング・胸は、頭と体の動きをもとに、ばねの物理で揺らしています。
口は声の大きさに合わせて開きます。顔の向きが変わるときは、顔・前髪・後ろ髪・体をそれぞれ違う量でゆがめて、平らな絵が立体に見えるようにしています。

仕上げに、絵の質感を整える後処理をかけます。
キャラクターの輪郭を縁取る光（リムライト）、影、白いフチ、明るいところがにじむ光（ブルーム）、色の仕上げ、フィルムのような粒子の 6 つです。
この後処理は、`--plain` を付けると切れます。

書き出しの速さは、作り直す前の版の 7 倍以上です。4 コアの CPU で、50 秒ほどの動画を 2 分 10 秒〜3 分ほどで書き出せます。
また、書き出した結果を 1 秒ごとの区間に分けてキャッシュ（保存して使い回すこと）しています。そのため、演出を 1 か所だけ直したときは、変わった区間だけを描き直して、約 25 秒で終わります。

サンプルとして、キャラクター素材と、動画 5 本分の台本・設定が入っています。内訳は、おしゃべり 2 本、自己紹介 1 本、8 秒のループ動画 2 本です。

自分のキャラクターで作るための道具も入っています。
1 つは、画像生成でパーツを描き分けて PSD にまとめるスクリプトです。もう 1 つは、AI エージェントの Claude Code に手順を読ませるための [Skill](./.claude/skills/kawaii-shorts/SKILL.md) です。

なお、BGM と効果音は、スクリプトがその場で数式から合成しています。外部の音源は使っていません。

## 動作環境

開発のときに動くことを確かめた環境は、次のとおりです。
OS は Linux（x86_64）です。Python は、描画・動き・音の処理に 3.13 を、声の合成に 3.11 を使いました。FFmpeg は 6.1（libx264 入り）で、マシンは 4 コア・メモリ 15GB です。

macOS は、動く可能性はありますが、試していません。

Windows では動きません。描画のときに、プロセスを複製する fork という仕組みを使っているためです。
WSL2（Windows の上で Linux を動かす仕組み）なら Linux と同じように動くはずですが、こちらも確かめていません。

書き出しのときは、CPU のコアの数だけプロセスを同時に動かして、手分けして描きます。
プロセス 1 つあたりメモリを約 550MB 使うので、4 コアならおよそ 2.2GB になります。同時に動かすプロセスの数は、`--jobs N` で変えられます。

## はじめかた

ここでは、必要なものを入れて、サンプルのおしゃべり動画を 1 本書き出すまでを説明します。

まず、動画の書き出しに使う FFmpeg を入れておきます。Ubuntu なら `sudo apt install ffmpeg` で入ります。

次に、このリポジトリを取ってきます。

```bash
git clone https://github.com/Fukahi/kawaii-shorts
cd kawaii-shorts
```

このツールは、Python の環境を 2 つ使います。
1 つは描画・動き・音を作るための環境（`.venv`）で、もう 1 つは声を作るための環境（`.venv-voice`、Python 3.11）です。
まず、1 つめの環境を作ります。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

続いて、声の環境を作ります。
ここでは、`requirements-voice.txt` より先に、CPU 版の torch を入れてください。PyPI から普通に入れると、NVIDIA の GPU を使うための CUDA が同梱された版になり、数 GB の大きさになります。CPU 版を先に入れておけば、そのぶん軽くすみます。

```bash
python3.11 -m venv .venv-voice
.venv-voice/bin/pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
.venv-voice/bin/pip install -r requirements-voice.txt
```

それから、動画の中の文字に使うフォント（Zen Maru Gothic）と、声のモデル（約 1.5GB）をダウンロードします。

```bash
.venv/bin/python scripts/get_fonts.py
.venv-voice/bin/python scripts/get_voice_model.py
```

これで準備ができました。サンプルの台本から、約 53 秒のおしゃべり動画「はやくなったよ」を書き出してみます。
`make_talk.sh` に渡すのは、台本のファイル、作業用のフォルダ、書き出す動画の名前の 3 つです。

```bash
scripts/make_talk.sh examples/talk_hayai/script.json work/hayai out/hayai.mp4
```

`make_talk.sh` は、次の 5 つの処理を順に動かします。
声を作る、作った声を Whisper（音声を文字に起こすモデル）で聞き直す、動きを決める、BGM と効果音を重ねる、動画として書き出す、の 5 つです。

初めて動かすときは、途中で 2 つのファイルを自動でダウンロードします。
声を初めて作るときには、読みの解析に使う OpenJTalk の辞書（約 23MB）を、声を初めて聞き直すときには、Whisper の small モデル（約 470MB）をダウンロードします。

開発に使った 4 コアのマシンでは、台本 13 行ぶんの声を作るのに約 50 秒（モデルの読み込みを含む）、聞き直しに約 30 秒、書き出しに 2 分半〜3 分ほどかかりました。

初めて書き出すときだけは、numba（Python の関数を機械語にコンパイルして速くするライブラリ）のコンパイルのために、さらに 10〜15 秒ほどかかります。コンパイルの結果は `scripts/__pycache__` に残ります。
また、新しい `WORK_DIR`（作業用のフォルダ。上の例では `work/hayai`）で書き出すときは、PSD の読み込みにも数秒かかります。PSD から取り出したパーツは作業用のフォルダごとにキャッシュされるので、新しいフォルダには、まだそのキャッシュがないためです。

## 台本の書き方

台本は JSON 形式のファイルです。
一から書くより、`examples/talk_hayai/script.json` をコピーして書き換えるほうが早いです。中身は次のような形をしています。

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

最初に `title` と `end_title` があり、`lines` の中にセリフを 1 つずつ並べます。
それぞれの項目の意味は、次の表のとおりです。

| 項目 | 意味 |
|---|---|
| `title` / `end_title` | 最初に出るタイトル / 最後のエンドカードに出る文字 |
| `text` | 字幕。1 行 15 字までが目安です。長いときは読点を入れると、そこで折り返します |
| `yomi` | 読み。声は `text` ではなくこちらから作ります。漢字の読み間違いを防ぐため、ひらがなで書きます |
| `expr` | 表情の型: `soft` / `talk` / `allure`（のぞき込み）/ `happy` / `curious`（首をかしげる）/ `surprised` / `pout`（じと目）/ `shy`（目をそらす・照れ線） |
| `voice` | 声の調子: `style`（話し方の種類。`Neutral` / `るんるん` / `ノーマル` / `よふかし` / `ささやきA（無声）` / `ささやきB（有声）`）、`intonation`（抑揚）、`length`（話す遅さ。大きいほどゆっくり）、`pitch`（声の高さ） |
| `pause` | セリフのあとに空ける間（秒）。書かなければ 0.6 秒 |
| `fx` | そのセリフだけに付ける演出。書かなければ、表情の型の動きだけになります。選べる演出は下の表のとおりです |

`text` は字幕に出す文字で、`yomi` は声に読ませる文字です。そのため、同じセリフでも、この 2 つは別々に書きます。

`fx` で選べる演出は、次の表のとおりです。
表の中の「句」は、1 つのセリフの声を、0.14 秒以上の息つぎで区切ったときの、ひとかたまりのことです。たとえば「2 つめの句」は、そのセリフの中で 2 番目に話すかたまりを指します。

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

### 声の読み間違いを直す

声は台本の `yomi` から作りますが、それでも読み間違えることがあります。
そこで `make_talk.sh` は、声を作ったあとに Whisper で聞き直し、聞き取った文と台本を並べて表示します。

並べた結果が台本と違う行があれば、その行だけを作り直します。
直し方には、`yomi` に読点を入れる、言い回しを変える、`length` を少し変える、などがあります。
作り直すときは、次のように `tts.py` の最後に行の番号をコンマで区切って書きます。行の番号は 0 から数えるので、`11,12` と書くと、12 行目と 13 行目（`line11.wav` と `line12.wav`）だけを作り直します。

```bash
.venv-voice/bin/python scripts/tts.py SCRIPT.json models work/xxx/voice 11,12   # line11.wav と line12.wav だけ（0 から数える）
```

声の合成は、同じ台本でも毎回少しずつ変わります。よい声が出たら、`voice/` のファイルを残しておいてください。
`make_talk.sh` は、声のファイルがそろっていれば作り直さないので、残しておいた声がそのまま使われます。

### 確認用に軽く書き出す

仕上がりを確かめたいだけのときは、軽い書き出しを使えます。
`scripts/make_talk.sh ... --preview` は、後処理をかけずに、15fps・半分の大きさで書き出します。
`render.py ... --stills 5.5,12.0` は、指定した秒（この例では 5.5 秒と 12.0 秒）の静止画だけを書き出します。

## ほかのサンプル

「はやくなったよ」のほかにも、サンプルが入っています。5 本の場所と内容は、次のとおりです。

| フォルダ | 内容 |
|---|---|
| `examples/talk_yofukashi` | おしゃべり「よふかし雑談」（約 50 秒） |
| `examples/talk_hayai` | おしゃべり「はやくなったよ」（約 53 秒） |
| `examples/intro` | 自己紹介（約 17 秒） |
| `examples/loop` | 8 秒ループ「目が合うと、そらす」（声なし） |
| `examples/allure` | 8 秒ループ「ふふっ……見とれてた？」 |

おしゃべりの 2 本は、上で説明した `make_talk.sh` で作れます。

一方、自己紹介とループ 2 本の `timeline.json` には、字幕と演出の時刻しか書いてありません。動きそのものは、`render.py` の中に場面ごとに書いてあります。
この 3 本は、次のコマンドで 1 本ずつ作ります。
最初の行では、何度も使う素材の場所を、`P`（PSD）、`E`（目のパーツ）、`B`（体のパーツ）という短い名前に入れています。
ループ「目が合うと、そらす」は声のない動画なので、声を作る手順がありません。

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

動画の書き出しは、どの動画でも `scripts/render.py` が行います。`make_talk.sh` も、最後の段階でこのスクリプトを動かしています。
直接動かすときの使い方と、付けられるオプションは次のとおりです。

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

`WORK_DIR` には、動きを書いた `timeline.json` と、音のファイルを入れた `audio/` フォルダを置きます。
`audio/` に入れるのは `mix.wav`・`voice_track.wav`・`spans.json` の 3 つです。`mix.wav` は声と BGM と効果音を重ねた音で、`voice_track.wav` と `spans.json` は、口パクに使う声だけの音と、声のある区間です。
`make_talk.sh` を使うときは、これらは途中の処理で作られます。

書き出した区間は、`WORK_DIR/segs/` にキャッシュされます。
次に書き出すときは、変わった区間だけを描き直し、ほかの区間は前に書き出したものを使います。

## 速さ（開発に使ったマシンでの実測）

ここに載せた時間は、開発に使ったマシンで実際に測ったものです。
マシンは 4 コア（x86_64、AVX-512 あり）・メモリ 15GB・GPU なしです。AVX-512 は、たくさんの数をまとめて計算できる CPU の命令です。
共有のクラウドのマシンなので、同じものを描いても、日や回によって 1〜2 割ほど時間が違います。

次の表では、作り直す前の版といまの版で、同じ動画を書き出す時間を比べています。
「作り直す前」は、同じ見た目を numpy と OpenCV だけで描いていた版です。その時間には、描いたあとに配布用の設定で書き出し直す時間も含めています。
表の中の「区間」は、書き出しを 1 秒（30 コマ）ずつに分けた単位のことです。

| | 作り直す前 | いま |
|---|---|---|
| おしゃべり 50 秒（1506 コマ）を全部描く | 約 18 分 | 130〜150 秒（**7.4〜8.5 倍**） |
| おしゃべり 53 秒（1599 コマ）を全部描く | 約 22 分 | 151〜172 秒（**7.7〜8.8 倍**） |
| 何も変えずにもう一度 | 同じだけかかる | 6 秒 |
| 演出を 1 か所ずらした | 同じだけかかる | 24 秒（51 区間のうち 6 区間だけ描き直す） |

全部を描き直す場合でも、いまの版は作り直す前の 7 倍以上の速さです。
さらに、一度書き出したあとは、何も変えなければ 6 秒、演出を 1 か所ずらしただけなら、変わった 6 区間だけを描き直して 24 秒で終わります。作り直す前の版では、どちらの場合も最初と同じだけ時間がかかっていました。

書き出しにかかる時間は、コマ数にほぼ比例し、コア数にほぼ反比例します。たとえば動画の長さが 2 倍になれば、かかる時間もほぼ 2 倍になります。
速くするためにしたことは、[docs/HOW_IT_WORKS.md](./docs/HOW_IT_WORKS.md) で説明しています。

## 自分のキャラで作る

`render.py` は、サンプルのキャラクターの PSD に合わせて作ってあります。
レイヤーの名前と並び順、キャンバスの大きさ（1752×2336）、首・髪・胸・イヤリングなどの位置は、どれもコードの中に数値で書かれています。
そのため、自分のキャラクターで作るときは、次の 3 つの作業が必要です。

1. パーツを描き分けて、PSD にまとめます。`scripts/parts/` のスクリプトと `assets/prompts/` を使います。パーツは画像生成で描くので、Gemini API のキーが必要です。
2. PSD のレイヤーの名前を、サンプルの PSD と同じ名前にそろえます。
3. `render.py` の中にある、キャラクターごとの数値を、自分のキャラクターに合わせて書き換えます。

`make_talk.sh` で使う PSD・目のパーツ・体のパーツは、コマンドの前に書く変数で差し替えられます。
たとえば `PSD=自分の.psd EYES= BODY= scripts/make_talk.sh ...` のように書きます。この例の `EYES=` と `BODY=` のように値を空にすると、そのパーツは使わずに書き出します。

手順の細かいところと、合わせる数値の一覧は、[Skill](./.claude/skills/kawaii-shorts/SKILL.md) にまとめてあります。
このリポジトリを Claude Code で開いて「自分のキャラでおしゃべり動画を作りたい」と頼むと、Claude Code が Skill の手順に沿って作業を進めます。
同じファイルは、ほかの AI エージェントに読ませることもできます。

**API キーはファイルで渡し、リポジトリに入れないでください。**
`scripts/parts/gen.py` は、キーをファイルから読みます。`secret/` フォルダと、`*.key`（名前が `.key` で終わるファイル）は `.gitignore` に入れてあり、Git の管理から外れています。キーのファイルをこのどちらかに当てはまる場所や名前にしておくと、うっかりコミットするのを防げます。

## クレジットと決まりごと

**声を使った動画を公開するときは、クレジットが必須です。**
動画の下のほうにはクレジットが自動で入ります。ただし、声のモデルの規約により、それとは別に**概要欄などにもテキストで**書いてください。書く文は次のとおりです。

```
Voice: Style-Bert-VITS2 小春音アミ／あみたろの声素材工房 (https://amitaro.net/)
```

声のモデルの規約の要点は、次のとおりです。全文は、[モデルカード](https://huggingface.co/litagin/sbv2_koharune_ami)、[あみたろの声素材工房の規約](https://amitaro.net/voice/voice_rule/)、[ライブ配信音声・利用規約](https://amitaro.net/voice/livevoice/#index_id6) にあります。

- 年齢制限のある作品・用途には使えません
- 生成した声を、あみたろさん本人や、ほかの人の声として扱えません
- 新興宗教・政治・マルチ商法などに深く関係する用途、誹謗中傷には使えません
- テレビ・ラジオなどの CM や放送、雑誌・書籍、企業の製品・サービスに使うときは、あみたろの声素材工房への事後報告が必要です（YouTube や SNS での公開は連絡不要）

サンプルのキャラクターは、成人の設定のオリジナルキャラクターです。

このキャラクターの素材は、CC BY-NC-ND 4.0 というライセンスで公開しています。クレジットを表示すること（BY）、営利目的で使わないこと（NC）、改変しないこと（ND）を条件に使えるライセンスです。
CC BY-NC-ND 4.0 だけでは、絵を動かした動画のような改変したものは共有できません。そこで作者が追加の許可を出していて、このツールで書き出した動画は、クレジットを付ければ非営利で公開できます。
ただし、商用利用と、描き直した絵の配布はできません。くわしくは [ASSETS_LICENSE.md](./ASSETS_LICENSE.md) を見てください。

## 参加のしかた

不具合の報告や改善の提案は、Issue に書いてください。日本語でも英語でもかまいません。
書くときの注意は [CONTRIBUTING.md](./CONTRIBUTING.md) に、セキュリティの問題を見つけたときの知らせ方は [SECURITY.md](./SECURITY.md) にまとめてあります。

## ライセンス

このリポジトリは、ものによってライセンスが分かれています。

- コード・台本のサンプル・文書: [MIT](./LICENSE)
- キャラクター素材（`assets/character/`）とデモ画像（`docs/media/`）: [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md)
- 声のモデル・フォント・ライブラリ: このリポジトリには入っていません。それぞれの条件は [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) にあります
