# Third-party notices

このリポジトリには、他者のコード・モデル・フォント・音源を**同梱していません**（ベンダリング・静的リンクなし）。
以下は、使う人が各自でインストール・ダウンロードするものと、その条件です。
This repository does **not** bundle third-party code, models, fonts or audio. The items below are installed or downloaded by each user and have their own terms.

## 声のモデル / Voice model（`scripts/get_voice_model.py` が取得）

| もの | 入手先 | 条件 |
|---|---|---|
| Style-Bert-VITS2 小春音アミ モデル | https://huggingface.co/litagin/sbv2_koharune_ami | [あみたろの声素材工房の規約](https://amitaro.net/voice/voice_rule/) と [ライブ配信音声・利用規約](https://amitaro.net/voice/livevoice/#index_id6) に従う（モデルカード参照） |
| ku-nlp/deberta-v2-large-japanese-char-wwm（声の合成に使う BERT） | https://huggingface.co/ku-nlp/deberta-v2-large-japanese-char-wwm | CC BY-SA 4.0 |
| faster-whisper small（声の聞き直し、`check_voice.py` が初回に自動で取得） | https://huggingface.co/Systran/faster-whisper-small | MIT |
| OpenJTalk の辞書 open_jtalk_dic_utf_8-1.11（読みの解析。声を初めて作るときに pyopenjtalk が自動で取得、約 23MB） | https://github.com/r9y9/open_jtalk/releases | 修正 BSD ライセンス（Open JTalk・NAIST Japanese Dictionary） |

声のモデルの規約の要点（全文は上のリンク先を必ず読むこと）:
- 生成した声を公開するときは、分かりやすい場所にクレジットを書く。動画の中だけでなく、**概要欄などにもテキストで**書く。
  ```
  Voice: Style-Bert-VITS2 小春音アミ／あみたろの声素材工房 (https://amitaro.net/)
  ```
- 年齢制限のある作品・用途には使えない。
- 生成した声を、あみたろさん本人や、ほかの人の声として扱わない（なりすまし・人をだます使い方は不可）。
- 新興宗教・政治・マルチ商法などに深く関係する用途、誹謗中傷には使えない。
- テレビ・ラジオなどの CM や放送、雑誌・書籍への収録、企業の製品・サービスに使うときは、あみたろの声素材工房への事後報告が必要（利用開始から 1 か月以内が目安）。YouTube・SNS・ウェブでの公開は連絡不要。
- このモデルは個人（litagin さん）が提供しているもので、あみたろの声素材工房の公式ではない。

## フォント / Fonts（`scripts/get_fonts.py` が取得）

| もの | 入手先 | 条件 |
|---|---|---|
| Zen Maru Gothic（字幕・タイトル） | Google Fonts（https://fonts.google.com/specimen/Zen+Maru+Gothic） | SIL Open Font License 1.1 |

## Python ライブラリ / Python packages（`requirements*.txt` で各自インストール）

| パッケージ | 使う場所 | ライセンス |
|---|---|---|
| numpy | 全体 | BSD-3-Clause ほか |
| numba / llvmlite | 描画の重い処理 | BSD-2-Clause / BSD-2-Clause・Apache-2.0 WITH LLVM-exception |
| opencv-python-headless | 描画 | Apache-2.0（wheel に FFmpeg などの LGPL のライブラリを含む） |
| pillow | 描画・文字 | MIT-CMU |
| psd-tools | PSD の読み書き | MIT |
| scipy | 音 | BSD-3-Clause |
| soundfile | 音 | BSD-3-Clause |
| style-bert-vits2 | 声（`tts.py`） | **AGPL-3.0** |
| torch | 声 | BSD-3-Clause ほか（PyPI 版を入れると、NVIDIA の CUDA ライブラリも NVIDIA のライセンスで入る。CPU 版なら入らない） |
| transformers / huggingface_hub | 声・モデルの取得 | Apache-2.0 |
| faster-whisper | 声の聞き直し（`check_voice.py`） | MIT |

上の表は直接使うものだけです。これらが依存するパッケージ（pyopenjtalk、ctranslate2、tokenizers など）にも、それぞれのライセンスがあります。
Only direct dependencies are listed; their own dependencies have their own licenses.

`scripts/tts.py` は AGPL-3.0 の style-bert-vits2 を import します。このリポジトリのコード自体は MIT ですが、style-bert-vits2 と組み合わせたものを配布したり、ネットワーク越しのサービスとして提供したりする場合は、AGPL-3.0 の条件に従ってください。
`scripts/tts.py` imports style-bert-vits2 (AGPL-3.0). The code in this repository is MIT, but if you distribute or provide a network service with a combination that includes style-bert-vits2, follow the AGPL-3.0.

## 外部のプログラム / External programs

| もの | 使う場所 | ライセンス |
|---|---|---|
| FFmpeg（libx264 で H.264 に書き出し、AAC で音声） | 動画の書き出し | LGPL / GPL（ビルドによる。libx264 は GPL） |

FFmpeg は各自インストールしたものをコマンドとして呼び出すだけで、同梱・リンクはしていません。

## 画像生成 / Image generation（任意、`scripts/parts/gen.py`）

自分のキャラのパーツを作るときだけ、Google の Gemini API（画像生成）を使います。使うには自分の API キーが必要で、利用は Google の規約に従います。キーはファイルで渡し、**リポジトリに入れないでください**（`.gitignore` に `secret/` と `*.key` を入れてあります）。

## 音楽・効果音 / Music and sound effects

BGM と効果音は `scripts/*_audio.py` がその場で数式から合成しています。外部の音源・サンプルは使っていません。
