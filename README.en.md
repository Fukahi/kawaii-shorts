<div align="center">

<p><a href="./README.md">日本語</a> · <strong>English</strong></p>

# Kawaii Shorts

A Python tool that turns a character PSD and a script into a **vertical short video with voice, subtitles and effects** (1080×1920, 30 fps).
It runs on the CPU only, no GPU needed.

**The renderer was rebuilt and is now more than 7× faster!** A 50-second video went from about 18 min to about 2.5 min (4-core CPU, nearly the same look).

<img src="./docs/media/demo.gif" alt="Demo of a talk video" width="300" />

<img src="./docs/media/stills.jpg" alt="Frames from rendered videos" width="100%" />

</div>

Code: [MIT](./LICENSE) / Character assets and demo images: [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md) / Voice model and fonts: [their own terms](./THIRD_PARTY_NOTICES.md)

The scripts, sample scripts and voice are Japanese. Comments in the code are in Japanese too.

---

## Features

- **From a JSON script to a video**: voice (Style-Bert-VITS2) → motion (expressions, head, gaze, blinks, nods, per-line effects) → audio (BGM and sound effects) → render
- **Always alive**: breathing, blinking, small gaze jumps, spring physics for hair, earrings and bust, lip sync from the voice volume, and a 3D-looking warp that follows the head direction
- **Big head turns**: the sample PSD also has split parts (bangs, side hair, ears, neck and more), so the head can turn far without showing gaps. The far side hair moves behind the face, the far ear hides behind the head, and the neck and body follow the head
- **Post-processing**: rim light, shadows, white outline, bloom, color grading, particles (turn off with `--plain`)
- **Speed**: more than 7× faster than before the rebuild. On a 4-core CPU, a video of about 50 seconds renders in about 2 min 10 s to 3 min (about 1.3× that with the v4 PSD and its split parts). Each 1-second segment is cached, so after moving one effect a re-render takes about 25 s
- **Samples**: the character assets and scripts/settings for 5 videos (2 talks, a self-introduction, two 8-second loops)
- **Your own character**: scripts that draw the parts with image generation and build the PSD, and a [Skill](./.claude/skills/kawaii-shorts/SKILL.md) that walks Claude Code through the steps

The BGM and sound effects are synthesized from formulas by the scripts (no external audio is used).

## Requirements

| | |
|---|---|
| Verified | Linux x86_64, Python 3.13 (render) and Python 3.11 (voice), FFmpeg 6.1 (libx264), 4 cores, 15 GB RAM |
| Not verified | macOS (it may work, but has not been tried) |
| Does not work | Windows (the renderer uses process `fork`). WSL2 should behave like Linux, but has not been tried |

The renderer runs one process per core, each using about 550 MB of memory (change the number with `--jobs N`).

It was also tried from scratch on another Linux machine, following this README, and rendered "hayaku natta yo" to the end: Ubuntu 24.04 with its own Python 3.12 for render / motion / audio, FFmpeg 8.1 and 7.8 GB RAM. The CPU showed 4 cores, but a quota limited it to about 1.5 cores. Python 3.11 for the voice was installed with uv, as described in "Getting started".

## Getting started

Install FFmpeg first (`sudo apt install ffmpeg` on Ubuntu).

```bash
git clone https://github.com/Fukahi/kawaii-shorts
cd kawaii-shorts

# Render / motion / audio environment
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Voice environment (Python 3.11). Installing the CPU build of torch first keeps it small
# (the PyPI build ships CUDA libraries and takes several GB)
python3.11 -m venv .venv-voice
.venv-voice/bin/pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
.venv-voice/bin/pip install -r requirements-voice.txt
# No python3.11 (e.g. Ubuntu 24.04)? Replace the python3.11 line with these three
# (uv installs Python 3.11 in your user folder; the system Python is not touched):
#   .venv/bin/pip install uv
#   .venv/bin/uv python install 3.11
#   $(.venv/bin/uv python find 3.11) -m venv .venv-voice

# Font (Zen Maru Gothic) and voice models (about 1.5 GB)
.venv/bin/python scripts/get_fonts.py
.venv-voice/bin/python scripts/get_voice_model.py

# Make one talk video (the ~53-second "hayaku natta yo")
scripts/make_talk.sh examples/talk_hayai/script.json work/hayai out/hayai.mp4
```

`make_talk.sh` runs voice → re-listening with Whisper → motion → audio → render in order.
The first voice run downloads the OpenJTalk dictionary (about 23 MB) used for readings, and the first re-listening downloads the Whisper small model (about 470 MB).
On the 4-core development machine, the voice for 13 lines took about 50 s (including model loading), re-listening about 30 s, and the render about 2.5 to 3 min.
The first render also spends 10–15 s compiling numba code (cached in `scripts/__pycache__`). A new `WORK_DIR` also takes a few seconds to read the PSD.

The first run also includes the downloads. On the other machine above (about 1.5 usable cores), following this README from scratch took about 17 min to set up (about 11 min of it downloading the voice models) and about 14.5 min for the first video (voice about 3 min, re-listening about 4 min, render about 7 min).

The voice model download can stop halfway on some networks. Run the same command again: on the other machine, the first try stopped halfway and the second one finished. Progress is shown only when a file finishes, so it may look stuck for a few minutes while the large BERT model (about 1.3 GB) downloads.

## Writing a script

Copy `examples/talk_hayai/script.json` and edit it.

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

| Field | Meaning |
|---|---|
| `title` / `end_title` | Title shown at the start / text on the end card |
| `turn` | Optional, next to `title`: how far the head and body turn (default 1.5; up to about 2 still looks clean) |
| `text` | Subtitle. Aim for up to 15 characters per row; a comma (、) is a line-break point |
| `yomi` | Reading. The voice is made from this (write it in hiragana to avoid misread kanji) |
| `expr` | Expression type: `soft` / `talk` / `allure` (leans in) / `happy` / `curious` (tilts head) / `surprised` / `pout` / `shy` (looks away, blush lines) |
| `voice` | `style` (`Neutral` / `るんるん` / `ノーマル` / `よふかし` / `ささやきA（無声）` / `ささやきB（有声）`), `intonation`, `length` (slowness), `pitch` |
| `pause` | Pause after the line in seconds (default 0.6) |
| `fx` | A line-specific effect (otherwise only the expression's motion). See below |

| `fx` | Effect |
|---|---|
| `bow` | A small bow on the 2nd phrase |
| `show_outfit` | Looks down at the outfit and turns to show it on the last phrase |
| `peek_wait` | Leans in and waits |
| `giggle_hearts` | Laughs and bounces on the 1st phrase (e.g. "ふふっ"), hearts at the end |
| `ask_chin_up` | Raises the chin and waits at the end |
| `recall` | Looks up as if remembering on the 1st phrase, then back |
| `surprise` | Eyes wide and a hop on the last phrase, then a smile |
| `pout_turn` | Turns with a pout |
| `mou_shrug` | Shrugs on the 1st phrase (e.g. "もう。"), blush lines |
| `shy_return` | Looks away, comes back on the last phrase |
| `lean_in` | Leans in further and tilts the head |
| `yatta_wink` | Hops with music notes on the 1st phrase, winks at the end |
| `outro` | Steps back, nods, end card (put it on the last line) |

A "phrase" is a chunk of the voice separated by a breath of 0.14 s or longer.

**Misread words**: after making the voice, `make_talk.sh` transcribes it with Whisper and prints it next to the script.
For a line that is wrong, add a comma to `yomi`, change the wording or change `length` a little, and remake only that line.

```bash
.venv-voice/bin/python scripts/tts.py SCRIPT.json models work/xxx/voice 11,12   # only line11.wav and line12.wav (counted from 0)
```

The voice changes a little on every synthesis, so keep the files in `voice/` once you get a good take (`make_talk.sh` does not remake the voice when all lines are there).

**Quick checks**: `scripts/make_talk.sh ... --preview` (no post-processing, 15 fps, half size) or `render.py ... --stills 5.5,12.0` (stills at those seconds).

## Other samples

| Folder | Content |
|---|---|
| `examples/talk_yofukashi` | Talk "yofukashi zatsudan" (late-night chat, ~50 s) |
| `examples/talk_hayai` | Talk "hayaku natta yo" (~53 s) |
| `examples/intro` | Self-introduction (~17 s) |
| `examples/loop` | 8-second loop "me ga au to, sorasu" (looks away when eyes meet; no voice) |
| `examples/allure` | 8-second loop "fufu… mitoreteta?" |

For the self-introduction and the loops, `timeline.json` holds only the subtitle and effect times; their motion is built into `render.py` for each scene.

```bash
P=assets/character/live2d_parts_v4.psd; E=assets/character/eye_parts; B=assets/character/body_knit.png

# Self-introduction
mkdir -p work/intro && cp examples/intro/timeline.json work/intro/
.venv-voice/bin/python scripts/tts.py examples/intro/script.json models work/intro/voice
.venv/bin/python scripts/intro_audio.py work/intro/timeline.json work/intro/voice work/intro/audio
.venv/bin/python scripts/render.py $P work/intro fonts out/intro.mp4

# Loop "me ga au to, sorasu"
mkdir -p work/loop && cp examples/loop/timeline.json work/loop/
.venv/bin/python scripts/loop_audio.py work/loop/audio
.venv/bin/python scripts/render.py $P work/loop fonts out/loop.mp4 --eyes $E

# Loop "fufu… mitoreteta?"
mkdir -p work/allure && cp examples/allure/timeline.json work/allure/
.venv-voice/bin/python scripts/tts.py examples/allure/script.json models work/allure/voice
.venv/bin/python scripts/allure_audio.py work/allure/timeline.json work/allure/voice/line00.wav work/allure/audio
.venv/bin/python scripts/render.py $P work/allure fonts out/allure.mp4 --eyes $E --body $B
```

## Render options (`scripts/render.py`)

```
python scripts/render.py PSD WORK_DIR FONT_DIR OUT.mp4 [options]
  --eyes DIR        eye parts; finer blinks and gaze
  --body PNG        body part (knit body); adds bust physics
  --plain           no post-processing
  --preview         quick check (no post-processing, 15 fps, half size)
  --stills 1.2,3.5  only stills at those seconds (OUT is an output folder)
  --no-cache        ignore the segment cache and render everything
  --jobs N          number of render processes (default: CPU cores)
```

`WORK_DIR` must contain `timeline.json` and `audio/` (`mix.wav`, `voice_track.wav`, `spans.json`).
Rendered segments are cached in `WORK_DIR/segs/`; next time only the segments that changed are rendered.

## Speed (measured on the development machine)

4 cores (x86_64, with AVX-512), 15 GB RAM, no GPU. It is a shared cloud machine, so the same render varies by 10–20% between days and runs.

| | Before the rebuild | Now |
|---|---|---|
| Full render of a 50-second talk (1506 frames) | about 18 min | 130–150 s (**7.4–8.5×**) |
| Full render of a 53-second talk (1599 frames) | about 22 min | 151–172 s (**7.7–8.8×**) |
| Again, with nothing changed | the same full time | 6 s |
| After moving one effect | the same full time | 24 s (6 of 51 segments re-rendered) |

"Now" in this table was measured with the v2 PSD, which has no split parts. The v4 PSD (split parts for big head turns) draws 15 more layers: on the same day and machine, the 53-second video took 131 s with v2 and 170 s with v4, about 1.3×.

"Before the rebuild" is the version that drew the same look with numpy and OpenCV only (including the time to re-encode for distribution after drawing).

Render time is roughly proportional to the number of frames and roughly inversely proportional to the number of cores. On the machine with about 1.5 usable cores, the 53-second video took 425 s to render, about 2.5–2.8 times the 151–172 s above, close to the ratio of cores (4 ÷ 1.5 ≈ 2.7). How it was made fast is in [docs/HOW_IT_WORKS.md](./docs/HOW_IT_WORKS.md) (Japanese).

## Using your own character

`render.py` is built around the sample character's PSD.
The layer names and order, the canvas size (1752×2336), and the positions of the neck, hair, bust, earrings and so on are numbers in the code.
To use your own character:

1. Draw the parts and build a PSD (`scripts/parts/` and `assets/prompts/`; image generation needs a Gemini API key)
2. Use the same layer names as the sample
3. Adjust the character-specific numbers in `render.py`

The split parts for big head turns (bangs, side hair, ears, neck and so on) are optional. `render.py` uses the new motion only when the PSD has all of them; otherwise it renders with the same motion as before.

`make_talk.sh` takes other parts like `PSD=my.psd EYES= BODY= scripts/make_talk.sh ...` (an empty value means no such part).
The steps and the list of numbers are in the [Skill](./.claude/skills/kawaii-shorts/SKILL.md) (Japanese).
Open this repository in Claude Code and ask "I want to make a talk video with my own character"; it follows the Skill (other AI agents can read the same files).

**Pass API keys in a file and never commit them.** `scripts/parts/gen.py` reads the key from a file. `secret/` and `*.key` are in `.gitignore`.

## Credits and rules

**Credit is required when you publish a video with the voice.** It is added at the bottom of the video automatically, but the voice model's terms also ask for it **as text, e.g. in the description**.

```
Voice: Style-Bert-VITS2 小春音アミ／あみたろの声素材工房 (https://amitaro.net/)
```

Key points of the voice model's terms (read the full [model card](https://huggingface.co/litagin/sbv2_koharune_ami), [Amitaro's terms](https://amitaro.net/voice/voice_rule/) and [live-voice terms](https://amitaro.net/voice/livevoice/#index_id6)):
- Not for age-restricted works or uses
- Do not present the generated voice as Amitaro's own voice or as any other person's voice
- Not for uses deeply tied to new religions, politics or multi-level marketing, or for defamation
- TV/radio commercials or broadcasts, magazines/books and companies' products or services need a report to Amitaro afterwards (publishing on YouTube or social media needs no report)

The sample character is an original character and an adult.
Videos rendered with this character may be published non-commercially with attribution ([CC BY-NC-ND 4.0 plus an additional permission](./ASSETS_LICENSE.md); no commercial use and no distribution of redrawn artwork).

## Contributing

Bug reports and suggestions are welcome as issues, in Japanese or English. See [CONTRIBUTING.md](./CONTRIBUTING.md), and [SECURITY.md](./SECURITY.md) for security issues.

## License

- Code, sample scripts and documents: [MIT](./LICENSE)
- Character assets (`assets/character/`) and demo images (`docs/media/`): [CC BY-NC-ND 4.0](./ASSETS_LICENSE.md)
- Voice model, fonts and libraries: not bundled. Their terms are in [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)
