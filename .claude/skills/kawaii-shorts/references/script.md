# 台本(script.json)と時間割(timeline.json)

## script.json

```json
{
 "title": "♡ はやくなったよ ♡",
 "end_title": "またすぐね♡",
 "lines": [
  {"text": "あ、おかえり。……待ってたよ。", "yomi": "あ、おかえり。まってたよ。", "expr": "soft", "fx": "bow",
   "voice": {"style": "るんるん", "intonation": 1.1, "length": 1.05}}
 ]
}
```

| 項目 | 意味 | なければ |
|---|---|---|
| `title` | 最初に出るタイトル(上の丸いラベル) | `♡ おしゃべり ♡` |
| `end_title` | 最後のエンドカードの文字 | `またね♡` |
| `turn` | 顔と体の向きの大きさの倍率(`timeline.json` の `turn` になる) | `render.py` が決める(下の表) |
| `lines[].text` | 字幕。1 行 15 字までが目安。読点で折り返す | (必須) |
| `lines[].yomi` | 読み。声はこちらから作る | `text` |
| `lines[].expr` | 表情の型(下の表) | (必須) |
| `lines[].fx` | セリフ固有の演出(下の表)。知らない名前はエラーで止まる | 型の動きだけ |
| `lines[].pause` | セリフのあとの間(秒) | 0.6 |
| `lines[].voice` | 声の設定(下の表) | |

### expr(表情の型)

| expr | 動き |
|---|---|
| `soft` | やわらかく話す |
| `talk` | ふつうに話す。うなずき多め |
| `allure` | のぞき込む(寄って、少し下から見る) |
| `happy` | 笑顔。目を細める |
| `curious` | 首をかしげる |
| `surprised` | 目を見開く |
| `pout` | じと目・ふくれ |
| `shy` | 目をそらす・照れ線 |

### fx(セリフ固有の演出)

句(声の中の 0.14 秒以上の息つぎで区切れたかたまり)の時刻に合わせて動く。

| fx | 演出 |
|---|---|
| `bow` | 2 つめの句で小さくおじぎ |
| `show_outfit` | 最後の句で服を見下ろし、ひねって見せる |
| `peek_wait` | のぞき込んで待つ |
| `giggle_hearts` | 最初の句(「ふふっ」など)で笑って弾み、最後にハート |
| `ask_chin_up` | 最後にあごを上げて待つ |
| `recall` | 最初の句で思い出すように上を見て、戻る |
| `surprise` | 最後の句で目を見開いて跳ね、最後は笑う |
| `pout_turn` | じと目で振り向く |
| `mou_shrug` | 最初の句(「もう。」など)で肩をすくめ、照れ線 |
| `shy_return` | 目をそらしておき、最後の句で戻す |
| `lean_in` | さらに寄って首をかしげる |
| `yatta_wink` | 最初の句で跳ねて音符、最後にウインク |
| `outro` | 少し引いてうなずき、エンドカード(最後のセリフに付ける) |

fx は `scripts/talk_timeline.py` の `FX_NAMES` と、その下の `if fx == ...` で作っている。新しい演出は、そこに足す。

### voice(声)

| 項目 | 意味 | 既定 |
|---|---|---|
| `style` | `Neutral` / `るんるん` / `ノーマル` / `よふかし` / `ささやきA（無声）` / `ささやきB（有声）` | `Neutral` |
| `style_weight` | スタイルの強さ | 1.0 |
| `intonation` | 抑揚(1.1〜1.25 で明るく) | 1.0 |
| `length` | 遅さ(1.05〜1.1 でゆっくり) | 1.0 |
| `pitch` | 高さ | 1.0 |
| `sdp_ratio` / `noise` / `noise_w` | 揺らぎ | 0.2 / 0.6 / 0.8 |

読み間違いの直し方: `yomi` に読点を入れる(「すぐ、」)、言い回しを変える、`length` を少し変える。合成は毎回少し変わるので、何度か作って Whisper の聞き直しで選ぶ。

## timeline.json(動きの時間割)

`talk_timeline.py` が script.json と声から作る。手で直すこともできる(直したら `talk_audio.py` と `render.py` だけ動かす。`make_talk.sh` を動かすと作り直されて手直しが消える)。

| 項目 | 形 | 意味 |
|---|---|---|
| `scene` | `"talk"` | 場面。`talk` のほか、`render.py` に動きが書き込んである専用の場面 `loop` / `allure`、なし(自己紹介)がある |
| `fps` / `duration` | 30 / 秒 | |
| `lines` | `[{start, sub, expr, mouth}]` | 字幕の出る時刻・字幕(`\n` で改行)・表情の型・口の形(`a` / `open_smile`) |
| `events` | `[{t, kind}]` | 演出: `notice`(気づき)、`hop`(跳ねる。`land` は着地の秒)、`hearts`、`winkheart`、`notes`(音符)、`shy`(照れ線)、`pout`、`endcard` |
| `keys` | `{チャンネル: [[秒, 値, 補間]]}` | 動きのキー。補間は前のキーからの `io` / `in` / `out` / `back`(行きすぎて戻る) / `step` |
| `hops` | `[[秒, 高さpx, 長さ秒]]` | 跳ねる動き(`hop_land` は着地の沈み込みの割合) |
| `blinks` | `[秒]` | まばたき |
| `saccades` | `[[秒, x, y]]` | 視線の小さな跳び |
| `nods` | `[[秒, angY, angX, angZ]]` | うなずき(1 回 0.38 秒) |
| `pill` / `end_title` / `credit` | 文字 | タイトル・エンドカード・クレジット |
| `turn` | 数 | 顔と体の向きの大きさの倍率。顔の左右・上下の向き(`keys`・うなずき・ゆらぎを足したあと)と体の向きに掛ける。なければ、分けたパーツ(v4 PSD)があるとき 1.5、ないとき(v2 など)1.0。2 まではくずれにくい。おしゃべりでは script.json の `turn` から作られる |

`keys` のチャンネル: `angX` / `angY` / `angZ`(顔の左右・上下・傾き)、`bodyX` / `bodyY` / `bodyZ` / `bodyTwist`(体)、`gazeX` / `gazeY`(視線)、`eyeOpen`、`squint`、`winkL` / `winkR`、`browY`、`trouble`(困り眉)、`happy`、`mouthA`、`mouthIdle`、`blush`、`blushLines`(照れ線)、`shrug`(肩)、`zoom`。

自己紹介(`examples/intro`)・ループ(`examples/loop`、`examples/allure`)の `timeline.json` は、字幕と演出の時刻だけを書き、動きは `render.py` の場面ごとの表(`elif not LOOP:` などのところ)にある。新しく作るなら、おしゃべりの形(`keys` あり)にするほうが楽。
