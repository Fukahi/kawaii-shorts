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
2. **パーツごとに描かせる**: 基準絵を参照に「このパーツだけ。ほかは平らな単色(#00FF00 の緑、緑を使うキャラならマゼンタ)」と頼む。プロンプトの書き方は `assets/prompts/eyes/`・`assets/prompts/outfit/`・`assets/prompts/turn/` が例(枠・大きさ・位置を参照と同じに、パーツに背景色を使わない、ふちをぼかさない、隠れた部分も描く)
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
| `face_base` | 顔の肌・耳・首(前髪に隠れる額も)。分けたパーツ(下)では、耳と首を除いた顔だけ | |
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

## 顔の向きを大きく変えるためのパーツ(v4、あとから足す)

18 枚のままだと、顔を大きく横に向けたとき、前髪に隠れていた額や、横髪の下の肌が出てくる。前髪・横髪・耳・首などを分けて足すと、`render.py` が新しい動かし方(球の面、頭蓋の球、描画順の入れ替え、首と体の向き)に切り替わる。全部そろっていなければ前の動かし方のまま。

| レイヤー | 中身 | 作り方(サンプル) |
|---|---|---|
| `hair_bangs` | 前髪だけ(横髪を除く)。`hair_front` のかわりに使う | 画像生成 `assets/prompts/turn/p_bangs.txt` |
| `hair_side_R` / `hair_side_L` | 横髪(こめかみから毛先まで、前髪に隠れた上のほうも) | 画像生成 `p_sides.txt` → 顔の真ん中の x で左右に分ける |
| `ear_R` / `ear_L` | 耳(髪に隠れた所も描く。耳飾りなし) | 画像生成 `p_ears.txt` → 左右に分ける |
| `face_base` | 顔だけ(耳なし、生え際から上の肌なし) | 画像生成 `p_face.txt` → あごの線で顔と首を切り分ける |
| `hair_back` | 後ろ髪(顔・耳・首で隠れていた穴を、髪の裏側の色で埋めたもの) | 画像生成 `p_hair_back.txt` |
| `neck` / `neck_shadow` / `neck_line` / `neck_clip` | 首の肌 / あごの下の影 / 首のふちの線 / 影を乗せる首の形 | もとの `face_base` の首の部分から切り分け、影と線の色・不透明度を逆算する |
| `nose` | 鼻 | もとの顔の絵から、肌の色との差だけを抜き出す |
| `earrings_ring` / `earrings_drop` | 耳についたピアス / ぶら下がる耳飾り | `earrings` を高さで分ける |
| `glasses_front` / `glasses_temple_R` / `glasses_temple_L` | 眼鏡の前の枠 / つる(ちょうつがいより外) | `glasses` を x で分ける |

あわせて、線のレイヤー(眉・閉じ目・口・耳飾り・眼鏡)は、背景を抜いたときに残ったマゼンタを、色と不透明度の両方から取り除き直した(v4 の同じ名前のレイヤー)。

まとめるときは、キャンバスと同じ大きさの PNG をレイヤーの名前で 1 つのフォルダに置き、
```bash
.venv/bin/python scripts/parts/psd_v4.py assets/character/live2d_parts_v2.psd my_turn_parts/ my_character_v4.psd
```
同じ名前の PNG(`face_base`・`hair_back`・眉・口など)はそのレイヤーの絵を置き換え、新しい名前は決まった位置に足す。分けたあとの元のレイヤー(`hair_front`・`earrings`・`glasses`)は非表示で残る(`render.py` がまだ使うので消さない)。
`psd_tools` で足したレイヤーは、透明な所をレイヤーマスクとして持つ。`render.py` はレイヤーマスクを読んで不透明度に掛ける。

分けたパーツで動かしたときの数値は [character.md](character.md) の「顔の向きを大きく変える」。
