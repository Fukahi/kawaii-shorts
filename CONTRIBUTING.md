# 参加のしかた / Contributing

不具合の報告や改善の提案を歓迎します。日本語でも英語でもかまいません。
Bug reports and suggestions are welcome, in Japanese or English.

## 報告する前に / Before you post

Issue やコメントを書く前に、次のことを確かめてください。

- API キー・トークン、個人の声の録音、ほかの人の絵は貼らないでください。Issue とコメントは、だれでも読めます。
- ログやスクリーンショットに、フォルダの場所（パスの中のユーザー名）やメールアドレスが写っていたら、消してから貼ってください。
- 声のモデルの使い方（規約）についての質問には、このリポジトリでは答えられません。[モデルカード](https://huggingface.co/litagin/sbv2_koharune_ami)と[あみたろの声素材工房の規約](https://amitaro.net/voice/voice_rule/)を見てください。
- セキュリティの問題は、公開の Issue には書かず、[SECURITY.md](./SECURITY.md) にある方法で知らせてください。

- Do not paste API keys, tokens, personal voice recordings or other people's artwork.
- Remove user names in paths and email addresses from logs and screenshots before posting.
- Questions about the voice model's terms belong to the [model card](https://huggingface.co/litagin/sbv2_koharune_ami) and [Amitaro's terms](https://amitaro.net/voice/voice_rule/); this repository cannot answer them.
- Report security issues as described in [SECURITY.md](./SECURITY.md), not in a public issue.

## プルリクエスト / Pull requests

- 1 つのプルリクエスト（PR）では、1 つのことだけを直してください。大きな変更は、先に Issue で相談してもらえると助かります。
- コードと文書は [MIT](./LICENSE) です。PR を送ると、その変更も MIT で公開することに同意したことになります。
- キャラクター素材（`assets/character/`）とデモ画像（`docs/media/`）は [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md) で、改変が認められていません。そのため、絵を描き直したり差し替えたりする PR は受け付けられません。自分のキャラクターは、自分のリポジトリで使ってください（[README の「自分のキャラで作る」](./README.md#自分のキャラで作る)）。
- 声の wav、動画、モデル、フォント、`work/`・`out/` はコミットしないでください。どれも `.gitignore` で外してあります。
- コミットに使うメールアドレスは、GitHub の noreply アドレス（`ID+ユーザー名@users.noreply.github.com`）をおすすめします。コミットに入れたメールアドレスはだれでも見られますが、noreply アドレスにしておけば、ふだんのアドレスが公開されずにすみます。

- Keep one change per pull request. For larger changes, please open an issue first.
- Code and documents are under the [MIT License](./LICENSE). By sending a pull request you agree to publish your change under MIT.
- The character assets (`assets/character/`) and demo images (`docs/media/`) are under [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md), so pull requests that redraw or replace them cannot be accepted. Use your own character in your own repository ([README](./README.en.md#using-your-own-character)).
- Do not commit voice wavs, videos, models, fonts, `work/` or `out/` (they are in `.gitignore`).
- We recommend your GitHub noreply address (`ID+username@users.noreply.github.com`) as the commit email, so that your personal address stays private.

## 動かして確かめる / Checking your change

声のモデルがなくても試せる、いちばん短い確かめ方です。8 秒のループ動画を 1 本書き出します。
`.venv` は、README の「はじめかた」のとおりに作っておいてください。
The shortest check, without the voice model (an 8-second loop):

```bash
.venv/bin/python scripts/get_fonts.py
mkdir -p work/loop && cp examples/loop/timeline.json work/loop/
.venv/bin/python scripts/loop_audio.py work/loop/audio
.venv/bin/python scripts/render.py assets/character/live2d_parts_v4.psd work/loop fonts out/loop.mp4 \
  --eyes assets/character/eye_parts
```

描画（`scripts/render.py`・`scripts/render_kernels.py`）を変えたときは、変える前と後で同じ動画を書き出して、見た目と書き出しの時間を比べてください。
If you change the renderer (`scripts/render.py`, `scripts/render_kernels.py`), render the same video before and after the change and compare how it looks and how long it takes.
