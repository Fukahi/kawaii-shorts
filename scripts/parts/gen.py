"""Gemini 画像生成 (Nano Banana 3) の最小クライアント。

usage: python gen.py KEY_FILE OUT.png ASPECT SIZE PROMPT_FILE REF1.png [REF2.png ...]
  ASPECT 例: 21:9 / 3:4 / 1:1、SIZE 例: 1K / 2K / 4K
キーはファイルから読み、x-goog-api-key ヘッダーで送る(画面やファイルには出さない)。
"""
import base64
import json
import sys
import time
import urllib.request

key_file, out, aspect, size, prompt_file, *refs = sys.argv[1:]
MODEL = "gemini-nano-banana-3"
key = open(key_file).read().strip()
prompt = open(prompt_file, encoding="utf-8").read()

parts = []
for r in refs:
    mime = "image/png" if r.endswith(".png") else "image/jpeg" if r.endswith((".jpg", ".jpeg")) else "image/webp"
    parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(open(r, "rb").read()).decode()}})
parts.append({"text": prompt})
body = {
    "contents": [{"role": "user", "parts": parts}],
    "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect, "imageSize": size}},
}
req = urllib.request.Request(
    f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
    data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
t0 = time.time()
for attempt in range(3):
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.load(r)
        break
    except urllib.error.HTTPError as e:
        msg = e.read().decode()[:500]
        print("HTTP", e.code, msg, file=sys.stderr)
        if e.code in (429, 500, 503) and attempt < 2:
            time.sleep(10 * (attempt + 1))
            continue
        sys.exit(1)
ok = False
for c in d.get("candidates", []):
    for p in c.get("content", {}).get("parts", []):
        if "inlineData" in p:
            open(out, "wb").write(base64.b64decode(p["inlineData"]["data"]))
            ok = True
            break
        if "text" in p:
            print("text:", p["text"][:300])
    if ok:
        break
print(json.dumps({"out": out if ok else None, "model": d.get("modelVersion"), "sec": round(time.time() - t0, 1),
                  "usage": d.get("usageMetadata", {}).get("totalTokenCount"),
                  "finish": [c.get("finishReason") for c in d.get("candidates", [])]}, ensure_ascii=False))
sys.exit(0 if ok else 2)
