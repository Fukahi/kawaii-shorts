# パーツを描き分けて PSD にする

サンプルのキャラは、作者の設定画 2 枚をもとに、画像生成(Gemini の Nano Banana 3)でパーツを 1 つずつ描き分けて作った。
画像生成は透明な PNG も PSD も出せないので、**「そのパーツだけを、平らな単色の背景の上に描き直させる」→ 背景を抜く → キャンバスに位置を合わせる** という手順にする。
切り抜くのではなく描き直させるのが要点で、前髪に隠れた額・髪に隠れた耳や首のように、隠れている部分も描かせる(動かしたときに下地が見えても破綻しない)。

使ってよいのは、自分で描いた設定画か、使ってよいと確かめた絵だけ。

## API キー

- `scripts/parts/gen.py` はキーを**ファイル**から読み、`x-goog-api-key` ヘッダーで送る。キーの中身は表示しない
- ファイルは `secret/gemini_key` など `.gitignore` 済みの場所か、リポジトリの外に置き、`chmod 600` にする
- `Authorization: Bearer` で送ると別のモデルに切り替わることがあったので使わない

```bash
.venv/bin/python scripts/parts/gen.py secret/gemini_key OUT.png 3:4 2K PROMPT.txt REF1.png [REF2.png ...]
#   ASPECT 例: 21:9 / 3:4 / 1:1、SIZE 例: 1K / 2K / 4K
```

## 手順

1. **基準絵**: 設定画を参照に、正面・バストアップの 1 枚を描かせる。以後のパーツはすべてこの絵を参照にして描かせ、座標の基準にする。
   キャンバスはサンプルと同じ 1752x2336(3:4)にそろえ、顔・首・肩の位置もサンプル(`assets/character/` の PSD を重ねたもの)に近づけると、`render.py` の数値をほとんど変えずに済む
2. **パーツごとに描かせる**: 基準絵を参照に「このパーツだけ。ほかは平らな単色(#00FF00 の緑、緑を使うキャラならマゼンタ)」と頼む。プロンプトの書き方は `assets/prompts/eyes/` と `assets/prompts/outfit/` が例(枠・大きさ・位置を参照と同じに、パーツに背景色を使わない、ふちをぼかさない、隠れた部分も描く)
3. **背景を抜いて位置を合わせる**: `scripts/parts/eyeparts.py` の `key_green`(緑の度合いからアルファを決め、緑かぶりを除く)と `ecc`(OpenCV の ECC で参照に合わせる)が例。どのパーツも、キャンバスと同じ大きさの透明 PNG にして、正しい位置に置く
4. **表情の差分**: 閉じ目(`eyes_closed_*`)、困り眉(`brows_troubled_*`)、口 2 種(`mouth_a`、`mouth_open_smile`)も描かせる
5. **頬(`blush`)**: 描かせると背景色と混ざりやすい。頬の位置にやわらかいピンクの楕円のグラデーションをプログラムで描くほうが早い
6. **PSD にまとめる**: 18 枚を `<レイヤー名>.png` で 1 つのフォルダに置き、
   ```bash
   .venv/bin/python scripts/parts/build_psd.py my_parts/ my_character.psd
   ```
   `my_character_composite.jpg` で重なりを確かめる

### レイヤー(下から上の順)

| レイヤー | 中身 | 表示 |
|---|---|---|
| `hair_back` | 後ろ髪(頭の形に沿った 1 つのかたまり) | |
| `body_hoodie` | 首から下(服・肩) | |
| `face_base` | 顔の肌・耳・首(前髪に隠れる額も) | |
| `blush` | 頬の赤み(左右 2 つ) | |
| `eyes_open_R` / `eyes_open_L` | 開いた目(画面の右 / 左ではなく、キャラの右 / 左) | |
| `eyes_closed_R` / `eyes_closed_L` | 閉じ目 | 非表示 |
| `brows_neutral_R` / `brows_neutral_L` | ふつうの眉 | |
| `brows_troubled_R` / `brows_troubled_L` | 困り眉 | 非表示 |
| `mouth_smile` | 閉じた口(ほほえみ) | |
| `mouth_a` | 「あ」の口 | 非表示 |
| `mouth_open_smile` | 開いて笑う口 | 非表示 |
| `hair_front` | 前髪・横髪 | |
| `earrings` | イヤリング(なければ透明でなく、小さな点でもよいので何か描く) | |
| `glasses` | 眼鏡(なければ同上) | |

どのレイヤーも、不透明な画素が 1 つ以上ないと `render.py` が止まる。眼鏡やイヤリングがないキャラは、`render.py` から描く処理を外すか、目立たない小さな画素を置く。

## 目のパーツ(`--eyes`、あとから足す)

まばたき・視線を細かく動かすための 12 枚(`eye_{sclera,iris,highlight,upper,lower,closed}_{L,R}.png`)。
`scripts/parts/eyeparts.py` は、目のまわりを切り出した絵(`eyes_input.png`)を高精細に描き直させ(`p_master.txt`)、それを参照にパーツごとに緑背景で描かせた絵(`g_<part>.png`、`p_<part>.txt`)を抜いて、キャンバスに合わせる。
切り出す範囲 `CROP = (517, 607, 1217, 907)` と、読み込む目のレイヤーのファイル名は、サンプルのキャラのもの。自分のキャラでは書き換える。

## 体のパーツ(`--body`、あとから足す)

胸の揺れ・肩をすくめる動きのための、首から下の 1 枚。`scripts/parts/outfit_parts.py`(切り出し範囲 `(16, 960)-(1736, 2336)` はサンプルのもの)と `assets/prompts/outfit/`。
`scripts/parts/psd_v2.py`・`psd_v3.py` は、サンプルの PSD に目のパーツと体のパーツを足したときのスクリプト(PSD に入れておくと Cubism などでも使える)。`render.py` は `--eyes`・`--body` の PNG を直接読むので、PSD に入れなくても動く。
