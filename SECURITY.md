# セキュリティ / Security

## 報告のしかた / Reporting

セキュリティの問題を見つけたら、公開の Issue には書かないでください。このリポジトリの **Security** タブにある **Report a vulnerability** から、非公開で知らせてください。
If you find a security issue, do not open a public issue. Report it privately from **Security → Report a vulnerability** in this repository.

直すのは `main` ブランチの最新の版だけです。
Only the latest version on the `main` branch is supported.

## 鍵やトークンを貼ってしまったら / If you posted a key or token

Issue やコメントに API キーやトークンを貼ってしまったときは、**先にその鍵を無効にしてから**知らせてください。コメントを消しても、通知メールやキャッシュに残ることがあるためです。
If you pasted an API key or token in an issue or a comment, **revoke the key first**, then tell us. Deleting the comment does not remove it from notification emails or caches.

## このツールが外とやりとりするもの / What this tool talks to

このツールが外とやりとりするものは、次のとおりです。

- 声のモデル・フォント・読みの辞書・音声認識のモデルは、初めて使うときにダウンロードします。ダウンロード元は、Hugging Face・Google Fonts・GitHub です。
- 動画を作るときは、外にデータを送りません。
- `scripts/parts/gen.py`（パーツ作り）だけは、Gemini の API に画像の生成を頼みます。API キーはファイルから読み、画面に表示することも、コミットすることもありません。

- The voice model, fonts, the reading dictionary and the speech-recognition model are downloaded on first use (Hugging Face, Google Fonts, GitHub).
- Rendering videos sends no data anywhere.
- Only `scripts/parts/gen.py` (making parts) calls the Gemini API to generate images. It reads the API key from a file and never prints or commits it.
