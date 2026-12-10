# キャラクター素材のライセンス / Assets License

このリポジトリは、**コード**と**キャラクター素材**でライセンスが分かれています。
This repository uses separate licenses for **code** and **character assets**.

## 1. コード・文書 / Code and text — MIT

`scripts/`、`examples/`、`assets/prompts/`、`.claude/`、`.github/`、各種 `*.md`・設定ファイルは [MIT License](./LICENSE) です。
Everything except the files listed in section 2 is under the [MIT License](./LICENSE).

## 2. キャラクター素材・紹介用の画像 / Character artwork and showcase media — CC BY-NC-ND 4.0

次のファイルは MIT の対象外で、**[クリエイティブ・コモンズ 表示 - 非営利 - 改変禁止 4.0 国際 (CC BY-NC-ND 4.0)](https://creativecommons.org/licenses/by-nc-nd/4.0/deed.ja)** です。
The following files are excluded from the MIT License and are licensed under **[CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/)**.

- `assets/character/**`（PSD、目のパーツ、ニットの体 / PSD, eye parts, knit body）
- `docs/media/**`（README の動画・画像 / demo animation and images in the README）

**できること / Allowed**
- 個人での学習・研究・試用（このリポジトリで動画を書き出して試す）
  Personal learning, research and trying out this tool (rendering videos locally).
- 素材ファイルを改変せずに、クレジットを付けて非営利で再配布すること
  Non-commercial redistribution of the unmodified files, with attribution.

**追加の許可 / Additional permission**

CC BY-NC-ND 4.0 では、改変したもの（動かした絵など）は共有できません。
これに加えて作者は、**このツールでこのキャラクターを書き出した動画・静止画を、クレジットを付けて非営利で公開すること**を許可します。
台本・声・字幕・演出・ツールによる動きと後処理は、自由に変えてかまいません。絵そのもの（パーツ）を描き直したり差し替えたりした場合は、この許可の対象外です。

CC BY-NC-ND 4.0 does not allow sharing adapted material (such as the artwork animated).
In addition, the author permits **publishing videos and stills of this character rendered with this tool, non-commercially and with attribution**.
You may freely change the script, voice, subtitles, effects and the tool's motion and post-processing. This permission does not cover output whose artwork (the parts) has been redrawn or replaced.

**できないこと（書面の許可がない場合）/ Not allowed without written permission**
- 商用利用（商品・有料サービス・広告・収益化した動画など）
  Commercial use (products, paid services, ads, monetized videos, etc.).
- 絵を改変したものの配布（パーツの描き直し・差し替えた PSD の配布など）
  Distributing modified artwork (redrawn parts, modified PSDs, etc.).

書き出した動画の声には、声のモデルの規約も別にかかります（[THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)）。
自分のキャラクターで作った動画は、このキャラクター素材の条件を受けません（コードは MIT です）。
Videos with the voice are also subject to the voice model's terms (see [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)).
Videos made with your own character are not affected by this asset license (the code is MIT).

クレジット表記の例 / Attribution example:
```
Character: Kawaii Shorts (https://github.com/Fukahi/kawaii-shorts) CC BY-NC-ND 4.0
```

## 3. 素材の出どころ / Provenance

- オリジナルキャラクターです。作者の設定画をもとに、Google の画像生成モデル（Gemini / Nano Banana 3）でパーツを描き分け、PSD にまとめました。
  An original character. Parts were generated with Google's image model (Gemini / Nano Banana 3) from the author's own character sheets and assembled into a PSD.
- 他者の Live2D モデル（`.moc3` など）、他者の PSD・イラストは含みません。
  No third-party Live2D models (`.moc3` etc.), PSDs or illustrations are included.

## 4. 声・フォントなど / Voice, fonts and other third-party items

声のモデル・フォント・ライブラリはこのリポジトリに含まれず、それぞれの条件があります。[THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) を見てください。
The voice model, fonts and libraries are not bundled and have their own terms. See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).
