"""Do intervalo escolhido ao MP4 vertical.

O Podcli corta e reenquadra cada plano (segue a cara, ou split screen com duas
pessoas). Aqui junta-se tudo com o áudio contínuo do original e legendas nas
zonas livres da interface do TikTok/Reels.
"""
import functools
import json
import os
import re
import subprocess
from fractions import Fraction
from pathlib import Path

W, H = 1080, 1920


def run(cmd, **kw):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if done.returncode:
        raise RuntimeError(f"{Path(str(cmd[0])).name} falhou: {(done.stderr or done.stdout)[-600:]}")
    return done


def probe(path):
    data = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]).stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video" and not s["disposition"].get("attached_pic")), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {"video": video, "audio": audio, "duration": float(data["format"].get("duration", 0)),
            "fps": Fraction(video["avg_frame_rate"]) if video and video["avg_frame_rate"] != "0/0" else Fraction(25)}


def count_people(faces):
    """Caras de tamanho comparável: uma foto na parede não é um interlocutor."""
    if faces is None or not len(faces):
        return 0
    widths = sorted((float(f[2]) for f in faces), reverse=True)
    return sum(w * 3 >= widths[0] for w in widths)


def plan_parts(video, start, end, fps, detector_model, every=0.4):
    """Divide o clipe onde a realização muda entre uma e várias pessoas.

    Conta caras ao longo do tempo em vez de procurar "mudanças de cena": num
    estúdio com o mesmo cenário, o corte entre planos quase não mexe na imagem.
    """
    import cv2
    import numpy as np
    capture, detector = cv2.VideoCapture(str(video)), None
    capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start - 0.5) * 1000)
    samples, changes, previous, due = [], [], None, start
    while True:
        ok, image = capture.read()
        at = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000  # só depois de read() é o tempo deste frame
        if not ok or at >= end:
            break
        if at < start - 0.001:
            continue
        small = cv2.resize(image, (96, 54)).astype(np.int16)
        changes.append((at, 0.0 if previous is None else float(np.abs(small - previous).mean())))
        previous = small
        if at >= due:
            due = at + every
            scale = min(1.0, 960 / image.shape[1])
            image = cv2.resize(image, None, fx=scale, fy=scale)
            if detector is None:
                detector = cv2.FaceDetectorYN.create(str(detector_model), "", (image.shape[1], image.shape[0]), 0.6)
            faces = detector.detect(image)[1]
            hi, wi = image.shape[:2]
            found = sorted(((float(f[2]) / wi, (float(f[0]) + float(f[2]) / 2) / wi, (float(f[1]) + float(f[3]) / 2) / hi, float(f[3]) / hi)
                            for f in (faces if faces is not None else ())), reverse=True)
            samples.append((at, count_people(faces), found[0][1] if found else None, found))
    capture.release()
    if not samples:
        raise RuntimeError("não foi possível ler a imagem do intervalo")
    parts = merge_shots(shots_from_samples(samples, changes, start, end, 0.5 / float(fps)))
    for part in parts:
        if part["people"] >= 2:
            part["seats"] = find_seats([s[3] for s in samples if part["start"] <= s[0] < part["end"]])
    return parts


def find_seats(faces_per_sample):
    """As duas pessoas à mesa num plano geral: (x, y, altura da cara), da esquerda para a direita.

    Estátuas, caveiras e quadros também passam por caras; as pessoas são as maiores.
    """
    seats = ([], [])
    for faces in faces_per_sample:
        if len(faces) < 2 or abs(faces[0][1] - faces[1][1]) < 0.15 or faces[1][0] * 2 < faces[0][0]:
            continue
        for seat, face in zip(seats, sorted(faces[:2], key=lambda f: f[1])):
            seat.append(face)
    if len(seats[0]) < max(1, len(faces_per_sample) / 2):
        return None
    middle = lambda values: sorted(values)[len(values) // 2]
    return [tuple(middle([f[i] for f in seat]) for i in (1, 2, 3)) for seat in seats]


def split_part(video, part, fps, out):
    """Split screen fixo a partir do plano geral, cada pessoa na sua metade."""
    size = probe(video)["video"]
    width, height = int(size["width"]), int(size["height"])
    half, seam, boxes = H // 2, 10, []
    for x, y, face in part["seats"]:
        # Aproximar sem ampliar demais: a cara fica com cerca de um terço da metade.
        crop_h = min(height, max(face * height * 3, height * 0.42))
        crop_w = min(width, crop_h * W / half)
        left = min(max(0, x * width - crop_w / 2), width - crop_w)
        top = min(max(0, y * height - crop_h * 0.42), height - crop_h)
        boxes.append(f"crop={int(crop_w) // 2 * 2}:{int(crop_h) // 2 * 2}:{int(left)}:{int(top)},scale={W}:{half}:flags=lanczos,setsar=1")
    run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", part["start"], "-t", part["end"] - part["start"], "-i", video, "-an",
         "-filter_complex", f"[0:v]fps={fps},split[a][b];[a]{boxes[0]}[a1];[b]{boxes[1]}[b1];[a1][b1]vstack,"
         f"drawbox=0:{half - seam // 2}:{W}:{seam}:0x0B0B0D:fill,format=yuv420p[v]",
         "-map", "[v]", "-c:v", "libx264", "-preset", "fast", "-crf", "12", out])
    return {"output_path": str(out), "layout_used": "split"}


def shots_from_samples(samples, changes, start, end, half_frame):
    """Um plano novo começa no frame que mais mudou entre duas contagens diferentes."""
    counts = [s[1] for s in samples]
    usual = sorted(c for _, c in changes)[len(changes) // 2]
    # Uma falha isolada do detetor não é uma mudança de plano.
    smooth = [sorted(counts[max(0, i - 1):i + 2])[1] if 0 < i < len(counts) - 1 else c for i, c in enumerate(counts)]
    shots = [{"start": start, "end": end, "people": smooth[0]}]
    for i in range(1, len(smooth)):
        window = [c for c in changes if samples[i - 1][0] < c[0] <= samples[i][0]]
        at, size = max(window, key=lambda c: c[1])
        same = min(smooth[i], 2) == min(smooth[i - 1], 2)
        # Corte entre dois planos fechados: a cara salta de sítio e a imagem muda de repente.
        x0, x1 = samples[i - 1][2], samples[i][2]
        jump = (counts[i] == counts[i - 1] == 1 and abs(x1 - x0) > 0.03 and size > max(3.0, 6 * usual))
        if same and not jump:
            shots[-1]["people"] = max(shots[-1]["people"], smooth[i])
            continue
        cut = at - half_frame
        shots[-1]["end"] = cut
        shots.append({"start": cut, "end": end, "people": smooth[i], "jump": jump})
    return shots


def trim_edges(video, start, end, first_word, last_word, fps):
    """Se a realização muda na margem antes da primeira palavra (ou depois da última), corta aí.

    Sem isto, o clipe abria ou fechava com um flash do plano vizinho.
    """
    import cv2
    import numpy as np

    def cuts(lo, hi):
        capture, previous, changes = cv2.VideoCapture(str(video)), None, []
        capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, lo - 0.3) * 1000)
        while True:
            ok, image = capture.read()
            at = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if not ok or at > hi + 0.3:
                break
            small = cv2.resize(image, (96, 54)).astype(np.int16)
            if previous is not None:
                changes.append((at, float(np.abs(small - previous).mean())))
            previous = small
        capture.release()
        usual = sorted(c for _, c in changes)[len(changes) // 2] if changes else 0
        return [at - 0.5 / float(fps) for at, c in changes if c > max(3.0, 6 * usual) and lo < at <= hi]

    opening, closing = cuts(start, first_word + 0.04), cuts(last_word, end)
    return (max(opening) if opening else start), (min(closing) if closing else end)


def framed_share(path, detector_model, every=0.5):
    """Parte do vídeo final em que se vê uma cara inteira dentro da imagem."""
    import cv2
    capture, detector, good, total, due = cv2.VideoCapture(str(path)), None, 0, 0, 0.0
    while True:
        ok, image = capture.read()
        if not ok:
            break
        at = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if at < due:
            continue
        due = at + every
        image = cv2.resize(image, (W // 2, H // 2))
        if detector is None:
            detector = cv2.FaceDetectorYN.create(str(detector_model), "", (W // 2, H // 2), 0.6)
        faces = detector.detect(image)[1]
        total += 1
        good += any(0.15 <= (f[0] + f[2] / 2) / (W // 2) <= 0.85 for f in (faces if faces is not None else ()))
    capture.release()
    return good / max(1, total)


def merge_shots(shots, min_part=0.4):
    # Absorver um plano com outro número de pessoas desvia o seguimento do clipe inteiro: só falhas mínimas.
    parts = []
    for shot in shots:
        same = parts and not shot.get("jump") and min(parts[-1]["people"], 2) == min(shot["people"], 2)
        if parts and (same or shot["end"] - shot["start"] < min_part or parts[-1]["end"] - parts[-1]["start"] < min_part):
            if not same and parts[-1]["end"] - parts[-1]["start"] < shot["end"] - shot["start"]:
                parts[-1]["people"] = shot["people"]
            else:
                parts[-1]["people"] = max(parts[-1]["people"], shot["people"]) if same else parts[-1]["people"]
            parts[-1]["end"] = shot["end"]
        else:
            parts.append(dict(shot))
    return parts


def podcli_clip(cache, video, start, end, out_dir, title):
    """Pede um corte vertical ao Podcli. Ambiente mínimo: sem tokens nem chaves."""
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    env |= {"PODCLI_HOME": str(cache / "podcli-home"), "PODCLI_DATA": str(cache / "podcli-data"),
            "PODCLI_ENV_FILE": os.devnull, "PODCLI_NO_UPDATE": "1", "PODCLI_SHOW": "-", "PYTHONUTF8": "1"}
    request = {"task_id": title, "task_type": "create_clip", "params": {
        "video_path": str(video), "start_second": start, "end_second": end, "format": "vertical",
        "crop_strategy": "face", "clean_fillers": False, "trim_opening": False, "preserve_timing": True,
        "transcript_words": [], "title": title, "output_dir": str(out_dir)}}
    done = subprocess.run([str(cache / "venv/bin/python"), str(cache / "podcli/backend/main.py")],
                          input=json.dumps(request) + "\n", capture_output=True, text=True, env=env, cwd=out_dir)
    for line in reversed(done.stdout.splitlines()):
        try:
            reply = json.loads(line)
        except ValueError:
            continue
        if isinstance(reply, dict) and reply.get("status") == "success":
            return reply["data"]
        if isinstance(reply, dict) and reply.get("status") == "error":
            raise RuntimeError(f"Podcli: {reply['error'][:600]}")
    raise RuntimeError(f"Podcli não respondeu (código {done.returncode}): {done.stderr[-600:]}")


@functools.lru_cache
def font(name, size):
    """Letra à escala do libass, que mede o tamanho pela altura total e não pelo eme."""
    from PIL import ImageFont
    path = run(["fc-match", "-f", "%{file}", f"{name}:bold"]).stdout
    return ImageFont.truetype(path, size * size / sum(ImageFont.truetype(path, size).getmetrics()))


def wrap(words, measure, width):
    lines = [[]]
    for word in words:
        if lines[-1] and measure(" ".join([w["word"] for w in lines[-1]] + [word["word"]])) > width:
            lines.append([])
        lines[-1].append(word)
    return lines


def caption_events(words, cuts, measure, width, max_lines=2, max_words=99):
    """Grupos curtos que fecham na pontuação, em pausas e nas mudanças de plano."""
    groups, current = [], []
    for word in words:
        if current:
            crosses = any((current[0]["start"] + current[0]["end"]) / 2 < c <= (word["start"] + word["end"]) / 2 for c in cuts)
            if (crosses or len(current) >= max_words or word["start"] - current[-1]["end"] > 0.7 or current[-1]["word"][-1] in ".?!…"
                    or len(wrap(current + [word], measure, width)) > max_lines):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    events = []
    for i, group in enumerate(groups):
        end = group[-1]["end"] + 0.25
        if i + 1 < len(groups):
            following = groups[i + 1][0]["start"]
            end = following if following - group[-1]["end"] < 0.5 else min(end, following)
        # Uma palavra dita sobre o corte pertence só ao plano onde está a maior parte dela.
        middle = lambda w: (w["start"] + w["end"]) / 2
        start = max([group[0]["start"]] + [c for c in cuts if c <= middle(group[0])])
        end = min([end] + [c for c in cuts if middle(group[-1]) < c])
        lines = wrap(group, measure, width)
        events.append({"start": start, "end": max(end, start + 0.1), "lines": [" ".join(w["word"] for w in line) for line in lines],
                       "words": [[(w["word"], w["start"]) for w in line] for line in lines]})
    return events


def timestamp(seconds):
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def clean(text):
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def spoken_frames(event, cfg):
    """Uma legenda por palavra dita, com essa palavra a cor. Vírgulas e pontos finais não se mostram."""
    if not cfg.get("highlight_color") or not event.get("words"):
        return [(event["start"], event["end"], r"\N".join(clean(l) for l in event["lines"]))]
    show = lambda t: re.sub(r"[.,;:]+$", "", clean(t).upper() if cfg.get("uppercase") else clean(t))
    starts = [at for line in event["words"] for _, at in line]
    frames = []
    for i in range(len(starts)):
        begin = event["start"] if i == 0 else max(event["start"], starts[i])
        end = event["end"] if i + 1 == len(starts) else min(event["end"], max(event["start"], starts[i + 1]))
        if end - begin < 0.01:
            continue
        n, lines = 0, []
        for line in event["words"]:
            row = []
            for word, _ in line:
                row.append(f"{{\\c{cfg['highlight_color']}}}{show(word)}{{\\r}}" if n == i else show(word))
                n += 1
            lines.append(" ".join(row))
        frames.append((begin, end, r"\N".join(lines)))
    return frames


def title_lines(title, measure, width):
    """Parte o título em linhas equilibradas, sem uma palavra sozinha no fim."""
    words = [{"word": w} for w in title.split()]
    best = wrap(words, measure, width)
    for narrower in range(int(width), int(width * 0.4), -max(1, int(width) // 100)):
        lines = wrap(words, measure, narrower)
        if len(lines) > len(best) or any(measure(" ".join(w["word"] for w in l)) > narrower for l in lines):
            break
        best = lines
    return [" ".join(w["word"] for w in line) for line in best]


def write_ass(path, events, parts, cfg, title=None, title_cfg=None):
    def style(name, alignment, margin):
        return (f"Style: {name},{cfg['font']},{cfg['font_size']},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,"
                f"100,100,0,0,1,5,1,{alignment},{cfg['side_margin']},{cfg['side_margin']},{margin},1")
    rows = []
    for e in events:
        middle = (e["start"] + e["end"]) / 2
        part = next((p for p in parts if p["from"] <= middle < p["to"]), parts[-1])
        # Em split as legendas ficam na costura; em baixo tapariam a segunda cara.
        name = "Costura" if part["layout"] == "split" else "Baixo"
        rows += [f"Dialogue: 0,{timestamp(a)},{timestamp(b)},{name},,0,0,0,,{text}" for a, b, text in spoken_frames(e, cfg)]
    styles = [style("Baixo", 2, cfg["bottom_margin"]), style("Costura", 5, 0)]
    if title:
        styles.append(f"Style: Titulo,{title_cfg['font']},{title_cfg['font_size']},{title_cfg['color']},{title_cfg['color']},{title_cfg['box_color']},"
                      f"{title_cfg['box_color']},-1,0,0,0,100,100,0,0,3,16,0,8,{title_cfg['side_margin']},{title_cfg['side_margin']},{title_cfg['top_margin']},1")
        lines = title_lines(title, font(title_cfg["font"], title_cfg["font_size"]).getlength, W - 2 * title_cfg["side_margin"])
        # No split o título taparia a cara de cima.
        rows += [f"Dialogue: 1,{timestamp(p['from'])},{timestamp(p['to'])},Titulo,,0,0,0,," + r"\N".join(map(clean, lines))
                 for p in parts if p["layout"] != "split"]
    path.write_text("\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        *styles, "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *rows, ""]), encoding="utf-8")


def measure_loudness(cmd_input, target):
    log = run(["ffmpeg", "-nostdin", "-hide_banner", *cmd_input, "-vn", "-af",
               f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"]).stderr
    return json.loads(log[log.rindex("{"):log.rindex("}") + 1])


def render(video, clip, words, out, cache, work, cfg, test_media=False, title=None):
    """Escreve `out` e devolve como foi enquadrado."""
    work.mkdir(parents=True, exist_ok=True)
    source = probe(video)
    fps, start, end = source["fps"], clip["start_seconds"], clip["end_seconds"]
    model = cache / "podcli/backend/models/face_detection_yunet_2023mar.onnx"
    parts = plan_parts(video, start, end, fps, model)
    done_frames = 0
    for i, part in enumerate(parts):
        if part.get("seats"):
            result = split_part(video, part, fps, work / f"part{i:02d}.mp4")
        else:
            result = podcli_clip(cache, video, part["start"], part["end"], work, f"part{i:02d}")
        total = round((part["end"] - start) * float(fps))
        part |= {"file": result["output_path"], "layout": result.get("layout_used") or "speaker",
                 "frames": total - done_frames, "from": done_frames / float(fps), "to": total / float(fps)}
        done_frames = total
    duration = done_frames / float(fps)

    caption_cfg = cfg["captions"]
    typeface = font(caption_cfg["font"], caption_cfg["font_size"])
    replace = caption_cfg["replacements"]
    local = [{"word": replace.get(w["word"], w["word"]), "start": max(0.0, w["start"] - start), "end": min(duration, w["end"] - start)}
             for w in words if start <= (w["start"] + w["end"]) / 2 < end]
    measure = (lambda text: typeface.getlength(text.upper())) if caption_cfg.get("uppercase") else typeface.getlength
    events = caption_events(local, [p["from"] for p in parts[1:]], measure,
                            W - 2 * caption_cfg["side_margin"], caption_cfg["max_lines"], caption_cfg.get("max_words", 99))
    write_ass(work / "captions.ass", events, parts, caption_cfg, title, cfg.get("title"))

    # Número exato de frames por parte: o áudio é contínuo e a imagem não pode derivar.
    graph = "".join(f"[{i}:v]fps={fps},scale={W}:{H},setsar=1,tpad=stop_mode=clone:stop_duration=1,"
                    f"trim=end_frame={p['frames']},setpts=PTS-STARTPTS[v{i}];" for i, p in enumerate(parts))
    graph += "".join(f"[v{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[cut];"
    logo = cfg.get("logo")  # só os perfis que o pedem; por omissão não há logótipo
    if logo:
        graph += (f"[{len(parts) + 1}:v]scale={logo['width']}:{logo['height']}:force_original_aspect_ratio=decrease,format=rgba[logo];"
                  f"[cut]ass=captions.ass[text];[text][logo]overlay=(W-w)/2:{logo['top']}:format=auto,format=yuv420p[v];")
    else:
        graph += "[cut]ass=captions.ass,format=yuv420p[v];"
    target = cfg["quality"]["target_lufs"]
    audio_input = ["-ss", start, "-t", duration, "-i", video]
    m = measure_loudness(audio_input, target)
    measured = ""
    if "inf" not in m["input_i"]:
        measured = (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                    f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    n = len(parts)
    graph += (f"[{n}:a:0]loudnorm=I={target}:TP=-1.5:LRA=11{measured},aresample=48000,"
              f"afade=t=in:d=0.03,afade=t=out:st={max(0, duration - 0.08):.3f}:d=0.08,apad,atrim=end={duration:.4f}[a]")
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error"]
    for part in parts:
        cmd += ["-i", part["file"]]
    comment = ["-metadata", "comment=SYNTHETIC TEST MEDIA - DO NOT PUBLISH"] if test_media else []
    # maxrate garante que nem um clipe de 90 s chega aos 100 MiB do GitHub.
    cmd += [*audio_input, *(["-i", logo["path"]] if logo else []), "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-map_metadata", "-1", *comment,
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-profile:v", "high", "-maxrate", "8M", "-bufsize", "16M",
            "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "+faststart", out.resolve()]
    run(cmd, cwd=work)
    return {"parts": [{"from": round(p["from"], 2), "to": round(p["to"], 2), "people": p["people"], "layout": p["layout"]}
                      for p in parts],
            "framed_share": round(framed_share(out, model), 2), "captions": events, "source_input_lufs": m["input_i"]}
