"""Verificações do MP4 final. `errors` rejeita o clipe; `notes` vai para a revisão humana."""
import importlib.util
import re
from pathlib import Path

from render import H, W, measure_loudness, probe, run

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("scan_clips", REPO / "scripts" / "scan_clips.py")
scan_clips = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scan_clips)


def check(path, clip, framing, cfg):
    q, limits = cfg["quality"], cfg["clips"]
    errors, notes = [], []
    meta, warnings = scan_clips.inspect(path)
    errors += [f"scan_clips: {w}" for w in warnings]
    if path.stat().st_size > min(q["max_bytes"], scan_clips.MAX_GIT):
        errors.append("acima do limite de tamanho")
    if not meta or errors:
        return {"errors": errors or ["ilegível"], "notes": notes}
    info = probe(path)
    if (meta["width"], meta["height"]) != (W, H) or info["video"]["pix_fmt"] != "yuv420p":
        errors.append("formato de imagem inesperado")
    if not info["audio"]:
        errors.append("sem áudio")
        return {"errors": errors, "notes": notes}
    duration = meta["duration_seconds"]
    if abs(float(info["video"]["duration"]) - float(info["audio"]["duration"])) > 0.15:
        errors.append("imagem e áudio com durações diferentes")
    # Meio segundo de folga para as margens antes da primeira e depois da última palavra.
    if not limits["min_seconds"] - 0.5 <= duration <= limits["context_max_seconds"] + 1:
        errors.append(f"duração {duration:.1f}s fora dos limites")
    elif duration > limits["max_seconds"] + 0.5:
        notes.append(f"passa dos {limits['max_seconds']}s para manter o contexto")

    loud = measure_loudness(["-i", path], q["target_lufs"])
    lufs, peak = float(loud["input_i"]), float(loud["input_tp"])
    if abs(lufs - q["target_lufs"]) > q["lufs_tolerance"]:
        errors.append(f"volume {lufs:.1f} LUFS")
    if peak > q["max_true_peak_db"]:
        errors.append(f"pico de áudio {peak:.1f} dBTP")
    log = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", path, "-af", f"silencedetect=n=-45dB:d={q['max_silence_seconds']}",
               "-vf", "blackdetect=d=0.3:pix_th=0.08", "-f", "null", "-"]).stderr
    if re.search(r"silence_start", log):
        errors.append(f"silêncio superior a {q['max_silence_seconds']}s")
    if re.search(r"black_start", log):
        errors.append("imagem preta")

    agreement = clip.get("transcript_agreement", 1.0)
    if agreement < q["min_transcript_agreement"]:
        errors.append(f"transcrição pouco fiável ({agreement:.2f})")
    elif agreement < 0.8:
        notes.append(f"rever legendas: concordância da transcrição {agreement:.2f}")
    visible, share = any(p["people"] for p in framing["parts"]), framing.get("framed_share", 1.0)
    if visible and share < q["min_framed_share"]:
        errors.append(f"enquadramento: só se vê uma cara em {share:.0%} do clipe")
    elif visible and share < 0.95:
        notes.append(f"confirmar enquadramento: cara visível em {share:.0%} do clipe")
    for part in framing["parts"]:
        where = f"{part['from']:.1f}-{part['to']:.1f}s"
        if part["people"] == 0:
            notes.append(f"{where}: nenhuma cara detetada, enquadramento ao centro")
        elif part["people"] >= 2 and part["layout"] != "split":
            notes.append(f"{where}: várias pessoas sem split; confirmar que se vê quem fala")
        elif part["people"] > 2:
            notes.append(f"{where}: mais de duas pessoas, o split mostra só duas")
    return {"errors": errors, "notes": notes,
            "metrics": {"lufs": lufs, "true_peak_db": peak, "framed_share": share, "size_bytes": path.stat().st_size,
                        "fps": round(float(info["fps"]), 3), "duration_seconds": round(duration, 3)}}
