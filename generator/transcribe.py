"""Transcrição local: Whisper large-v3-turbo escreve o texto, Parakeet v3 dá o relógio.

O modelo Whisper exportado para ONNX não devolve tempos por palavra. O Parakeet
devolve, por isso as palavras do Whisper são emparelhadas com as dele dentro de
cada bloco de fala. A concordância entre ambos serve de sinal de qualidade.
"""
import difflib
import json
import re
import subprocess

RATE = 16000
MAX_BLOCK = 28.0  # o Whisper só ouve 30 s de cada vez


def norm(word):
    return re.sub(r"[^\w]+", "", word.lower())


def group_blocks(speech, max_block=MAX_BLOCK, max_gap=1.5):
    """Junta trechos de fala (início, fim) em blocos, cortando sempre em pausas."""
    blocks = []
    for start, end in speech:
        if blocks and end - blocks[-1][0] <= max_block and start - blocks[-1][1] <= max_gap:
            blocks[-1][1] = end
        else:
            blocks.append([start, end])
    return blocks


def tokens_to_words(tokens, times, durations, offset, limit):
    """Junta sub-palavras; um token que começa por espaço (ou ▁) abre uma palavra nova."""
    words = []
    for i, (token, start) in enumerate(zip(tokens, times)):
        text = token.replace("▁", " ")
        following = times[i + 1] if i + 1 < len(times) else start + 0.3
        length = durations[i] if i < len(durations) and durations[i] > 0 else min(following - start, 0.4)
        end = min(offset + start + max(length, 0.04), limit)
        if text.startswith(" ") or not words:
            words.append({"word": text.strip(), "start": offset + start, "end": end})
        else:
            words[-1]["word"] += text
            if norm(text):
                words[-1]["end"] = end
    return [w for w in words if norm(w["word"])]


def snap_to_speech(words, speech, reach=0.5):
    """O motor adianta a primeira palavra depois de uma pausa; o VAD sabe quando a voz começa."""
    out = []
    for w in words:
        if not any(a <= w["start"] < b for a, b in speech):
            onset = min((a for a, _ in speech if w["start"] < a <= w["start"] + reach), default=w["start"])
            w = w | {"start": onset, "end": max(w["end"], onset + 0.05)}
        out.append(w)
    return out


def align(text, clock, start, end):
    """Dá às palavras de `text` os tempos de `clock`. Devolve (palavras, concordância)."""
    words = text.split()
    # As reticências do Whisper marcam hesitações e fins de bloco, não fins de frase.
    words = [w for w in (re.sub(r"(\.{2,}|…)$", "", w) for w in words) if w]
    # Pontuação solta fica colada à palavra anterior.
    merged = []
    for w in words:
        if not norm(w) and merged:
            merged[-1] += w
        elif norm(w):
            merged.append(w)
    if not merged:
        return [], 0.0
    ours, ref = [norm(w) for w in merged], [norm(w["word"]) for w in clock]
    timed = [None] * len(merged)
    matched = 0
    for a, b, size in difflib.SequenceMatcher(None, ours, ref, autojunk=False).get_matching_blocks():
        for k in range(size):
            timed[a + k] = (clock[b + k]["start"], clock[b + k]["end"])
            matched += 1
    # As que não casaram repartem, por tamanho, o espaço entre as vizinhas.
    i = 0
    while i < len(merged):
        if timed[i]:
            i += 1
            continue
        j = i
        while j < len(merged) and not timed[j]:
            j += 1
        lo = timed[i - 1][1] if i else start
        hi = max(lo, timed[j][0] if j < len(merged) else end)
        total, at = sum(len(w) for w in merged[i:j]), lo
        for k in range(i, j):
            step = (hi - lo) * len(merged[k]) / total
            timed[k] = (at, at + step)
            at += step
        i = j
    out, floor = [], start
    for w, (s, e) in zip(merged, timed):
        s = max(s, floor)
        e = max(e, s + 0.02)
        floor = s
        out.append({"word": w, "start": round(s, 3), "end": round(e, 3)})
    return out, matched / max(len(ours), len(ref), 1)


def load_audio(video, start, duration):
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start:
        cmd += ["-ss", str(start)]
    if duration:
        cmd += ["-t", str(duration)]
    cmd += ["-i", str(video), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, "<i2").astype(np.float32) / 32768


def transcribe(video, models, start=0.0, duration=None, language="pt", threads=4, log=print):
    """Tempos devolvidos são absolutos no ficheiro original."""
    import sherpa_onnx as so

    audio = load_audio(video, start, duration)
    vad_config = so.VadModelConfig()
    vad_config.silero_vad.model = str(models / "silero_vad.onnx")
    vad_config.silero_vad.min_silence_duration = 0.25
    vad_config.silero_vad.max_speech_duration = 20
    vad_config.sample_rate = RATE
    vad = so.VoiceActivityDetector(vad_config, buffer_size_in_seconds=60)
    speech = []

    def drain():
        while not vad.empty():
            speech.append((vad.front.start / RATE, (vad.front.start + len(vad.front.samples)) / RATE))
            vad.pop()

    for i in range(0, len(audio), 512):
        vad.accept_waveform(audio[i:i + 512])
        drain()
    vad.flush()
    drain()
    blocks = group_blocks(speech)

    w = models / "sherpa-onnx-whisper-turbo"
    whisper = so.OfflineRecognizer.from_whisper(
        str(w / "turbo-encoder.int8.onnx"), str(w / "turbo-decoder.int8.onnx"), str(w / "turbo-tokens.txt"),
        language=language, num_threads=threads)
    p = models / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
    parakeet = so.OfflineRecognizer.from_transducer(
        str(p / "encoder.int8.onnx"), str(p / "decoder.int8.onnx"), str(p / "joiner.int8.onnx"), str(p / "tokens.txt"),
        num_threads=threads, model_type="nemo_transducer")

    words, report = [], []
    for n, (lo, hi) in enumerate(blocks, 1):
        a, b = max(0.0, lo - 0.15), min(len(audio) / RATE, hi + 0.15)
        results = []
        for engine in (whisper, parakeet):
            stream = engine.create_stream()
            stream.accept_waveform(RATE, audio[int(a * RATE):int(b * RATE)])
            engine.decode_stream(stream)
            results.append(stream.result)
        clock = tokens_to_words(results[1].tokens, results[1].timestamps, results[1].durations, start + a, start + b)
        clock = snap_to_speech(clock, [(start + x, start + y) for x, y in speech if x < b and y > a])
        # Sem fala para o segundo motor, texto do Whisper é provavelmente alucinação.
        aligned, agreement = align(results[0].text, clock, start + a, start + b) if clock else ([], 0.0)
        for word in aligned:
            word["agreement"] = round(agreement, 2)
        words += aligned
        report.append({"start": round(start + a, 2), "end": round(start + b, 2), "agreement": round(agreement, 2),
                       "second_opinion": results[1].text.strip()})
        if n % 10 == 0 or n == len(blocks):
            log(f"  transcrição: bloco {n}/{len(blocks)}")
    return {"language": language, "engine": "whisper-large-v3-turbo-int8 + parakeet-tdt-0.6b-v3-int8 (tempos)",
            "words": words, "blocks": report}


def sentences(words, max_gap=1.2):
    """Frases com índice, tempos e texto. Fecham na pontuação final ou numa pausa longa."""
    out, current = [], []

    def close():
        if current:
            out.append({"id": len(out), "start": current[0]["start"], "end": current[-1]["end"],
                        "text": " ".join(w["word"] for w in current),
                        "complete": bool(re.search(r"[.?!…][\"'»”)]*$", current[-1]["word"]))})
            current.clear()

    for word in words:
        if current and word["start"] - current[-1]["end"] > max_gap:
            close()
        current.append(word)
        if re.search(r"[.?!…][\"'»”)]*$", word["word"]):
            close()
    close()
    return out


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
