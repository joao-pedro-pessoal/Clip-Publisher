#!/usr/bin/env python3
"""Cria um episódio FALSO (vozes TTS abertas + caras desenhadas) só para testes.

Nunca é conteúdo do CdK. Os clipes daqui usam --test-media e `deliver` recusa-os.
"""
import argparse
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H, SR = 1920, 1080, 22050
LOOKS = {"A": ((224, 172, 138), (58, 36, 24), (40, 90, 120)),
         "B": ((198, 140, 105), (25, 20, 20), (130, 60, 50))}


def face(d, cx, cy, s, who, mouth):
    skin, hair, shirt = LOOKS[who]
    dark = tuple(int(c * .78) for c in skin)
    e = lambda x, y, rx, ry, f: d.ellipse([cx + (x - rx) * s, cy + (y - ry) * s, cx + (x + rx) * s, cy + (y + ry) * s], fill=f)
    e(0, 2.55, 1.7, 1.15, shirt)
    d.rectangle([cx - .35 * s, cy + .8 * s, cx + .35 * s, cy + 1.6 * s], fill=dark)
    e(0, -.22, .90, 1.12, hair)
    e(-.80, .05, .13, .24, dark); e(.80, .05, .13, .24, dark)
    e(0, .08, .78, 1.02, skin)
    e(0, -.95, .70, .32, hair)
    for x in (-.31, .31):
        e(x, -.10, .20, .13, dark); e(x, -.08, .16, .085, (245, 245, 240))
        e(x, -.08, .075, .08, (50, 35, 25)); e(x, -.08, .035, .04, (0, 0, 0))
        d.line([cx + (x - .2) * s, cy - .29 * s, cx + (x + .2) * s, cy - .31 * s], fill=hair, width=max(2, int(.07 * s)))
    d.polygon([(cx - .05 * s, cy - .02 * s), (cx + .05 * s, cy - .02 * s), (cx + .14 * s, cy + .30 * s), (cx - .14 * s, cy + .30 * s)], fill=dark)
    e(-.07, .30, .035, .025, (70, 40, 35)); e(.07, .30, .035, .025, (70, 40, 35))
    e(0, .56, .27, .05 + .09 * mouth, (165, 75, 75)); e(0, .56, .20, .015 + .07 * mouth, (70, 20, 25))


def frame(shot, talking, mouth):
    im = Image.new("RGB", (W, H), (62, 66, 74))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 800, W, H], fill=(92, 70, 52))
    for x in range(100, W, 300):
        d.rectangle([x, 90, x + 160, 330], fill=(78, 84, 96))
    people = [("A", 520, 520, 170), ("B", 1400, 520, 170)] if shot == "W" else [(shot, 900 if shot == "A" else 1020, 500, 270)]
    for who, cx, cy, s in people:
        face(d, cx, cy, s, who, mouth if who == talking else 0)
    return im.filter(ImageFilter.GaussianBlur(1.6))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--voices", type=Path, required=True, help="pasta com vits-piper-pt_PT-{tugao-medium,dii-high}")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--script", type=Path, default=Path(__file__).with_name("synthetic_script.txt"))
    a = p.parse_args()
    import sherpa_onnx
    voices = {}
    for who, name in (("A", "tugao-medium"), ("B", "dii-high")):
        base = a.voices / f"vits-piper-pt_PT-{name}"
        voices[who] = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(base / f"pt_PT-{name}.onnx"), tokens=str(base / "tokens.txt"),
                                                       data_dir=str(base / "espeak-ng-data")), num_threads=4)))
    a.out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    audio, truth, concat, t = [], [], [], 0.0
    for shot in "WAB":
        for who in "AB":
            for m in (0, 1):
                frame(shot, who, m).save(a.out / f"{shot}{who}{m}.png")
    for line in a.script.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        who, shot, text = line.split("|", 2)
        g = voices[who].generate(text, sid=0, speed=0.95)
        x = np.asarray(g.samples, dtype=np.float32)
        if g.sample_rate != SR:
            x = np.interp(np.arange(int(len(x) * SR / g.sample_rate)) * g.sample_rate / SR, np.arange(len(x)), x)
        x = np.concatenate([x * .5, np.zeros(int(SR * rng.uniform(.35, .8)))])
        dur = len(x) / SR
        truth.append({"start": round(t, 3), "end": round(t + dur, 3), "speaker": who, "shot": shot, "text": text})
        audio.append(x)
        for i in range(max(1, round(dur / .2))):
            concat.append(f"file '{shot}{who}{i % 2}.png'\nduration {dur / max(1, round(dur / .2)):.5f}")
        t += dur
    pcm = np.concatenate(audio) + rng.normal(0, .0015, sum(map(len, audio)))
    with wave.open(str(a.out / "audio.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes())
    (a.out / "frames.txt").write_text("ffconcat version 1.0\n" + "\n".join(concat) + "\n")
    (a.out / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    out = a.out / "synthetic-episode.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-i", str(a.out / "frames.txt"), "-i", str(a.out / "audio.wav"),
                    "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-metadata", "comment=SYNTHETIC TEST MEDIA", str(out)], check=True)
    print(out, f"{t:.1f}s")


if __name__ == "__main__":
    main()
