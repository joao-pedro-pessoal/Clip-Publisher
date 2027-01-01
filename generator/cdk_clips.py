#!/usr/bin/env python3
"""Gerador de clipes verticais do CdK. Não publica nada em redes sociais.

  check      verifica máquina, dependências, modelos e login
  generate   episódio -> clipes validados em generator/output/<episódio>/
  deliver    copia os clipes aprovados para clips/inbox/ (repo público: exige confirmação)
"""
import argparse
import datetime
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CACHE = Path(os.environ.get("CDK_CACHE", HERE / ".cache")).resolve()
INBOX = REPO / "clips" / "inbox"
DELIVERED = REPO / "clips" / "manifest.json"
VENV = CACHE / "venv" / "bin" / "python"


def die(message, code=2):
    print(f"ERRO: {message}", file=sys.stderr)
    raise SystemExit(code)


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def empty_manifest():
    return {"schema_version": 1, "runs": {}, "clips": []}


def timecode(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def run_key(source_sha, start, duration):
    return f"{source_sha[:16]}@{start:g}+{f'{duration:g}' if duration else 'fim'}"


def clip_name(episode, number, test_media):
    return f"{'test-' if test_media else ''}cdk-{episode}-clip{number:02d}"


def apply_edits(edits, manifest, out, words, run):
    """Título, início, fim e correções decididos na revisão. Só mexe em clipes ainda não entregues."""
    entries = {c["id"]: c for c in manifest["clips"]}
    for name, edit in edits.items():
        entry = entries.get(name)
        if not entry or entry["run"] != run:
            die(f"{name} não existe neste episódio/intervalo")
        if entry["status"] == "delivered":
            die(f"{name} já foi entregue e não se altera")
        if set(edit) - {"title", "start", "end", "corrections"}:
            die(f"{name}: só se pode editar title, start, end e corrections")
        start, end = edit.get("start", entry["start_seconds"]), edit.get("end", entry["end_seconds"])
        if not any(start <= (w["start"] + w["end"]) / 2 < end for w in words):
            die(f"{name}: não há fala entre {start} e {end}")
        meta = read_json(out / entry["metadata"])
        meta |= {"start_seconds": start, "end_seconds": end, "start_timecode": timecode(start), "end_timecode": timecode(end),
                 "title": edit.get("title", meta.get("title", "")),
                 "caption_corrections": edit.get("corrections", meta.get("caption_corrections", [])), "edited": True}
        entry |= {"start_seconds": start, "end_seconds": end, "status": "planned"}
        write_json(out / entry["metadata"], meta)


def sibling_clips(out, episode):
    """Clipes já feitos a partir de outro ficheiro do mesmo episódio (EP001 e EP001A): contam para não repetir."""
    base, found = re.match(r"EP\d+", episode).group(), []
    for folder in out.parent.glob(f"{base}*"):
        if folder != out and re.fullmatch(base + "[A-Z]?", folder.name):
            for entry in read_json(folder / "manifest.json", empty_manifest())["clips"]:
                text = (read_json(folder / entry["metadata"]) or {}).get("transcript", "")
                found.append({"start": entry["start_seconds"], "end": entry["end_seconds"], "same_source": False, "transcript": text})
    return found


def needs_render(entry, out):
    """Já entregue nunca se refaz; o resto refaz-se se faltar ou tiver mudado."""
    from quality import scan_clips
    if entry["status"] in ("delivered", "rejected"):
        return False
    path = out / entry["file"]
    return entry["status"] != "ready" or not path.exists() or scan_clips.digest(path) != entry["sha256"]


def cmd_check(args):
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    disk = shutil.disk_usage(CACHE if CACHE.exists() else HERE).free / 2**30
    rows = [(f"CPU: {os.cpu_count()} núcleos (recomendado 4)", os.cpu_count() >= 2),
            (f"RAM: {memory:.1f} GiB (mínimo 6)", memory >= 6),
            (f"Disco livre: {disk:.1f} GiB (mínimo 10)", disk >= 10)]
    for tool in ("ffmpeg", "ffprobe", "fc-match"):
        rows.append((tool, bool(shutil.which(tool))))
    filters = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout if shutil.which("ffmpeg") else ""
    rows.append(("FFmpeg com libass e loudnorm", " ass " in filters and " loudnorm " in filters))
    rows.append(("Podcli", (CACHE / "podcli/backend/main.py").exists()))
    for model in ("silero_vad.onnx", "sherpa-onnx-whisper-turbo/.ok", "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/.ok"):
        rows.append((f"modelo {model.split('/')[0]}", (CACHE / "models" / model).exists()))
    imports = subprocess.run([str(VENV), "-c", "import sherpa_onnx, cv2, PIL"], capture_output=True) if VENV.exists() else None
    rows.append(("dependências Python", bool(imports) and imports.returncode == 0))
    for label, ok in rows:
        print(f"[{'ok' if ok else 'FALTA'}] {label}")
    login = False
    if shutil.which("claude"):
        status = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True).stdout
        login = '"loggedIn": true' in status
    print(f"[{'ok' if login else 'aviso'}] login Claude Code" + ("" if login else " em falta: será usada a heurística"))
    if not all(ok for _, ok in rows):
        raise SystemExit("Corre generator/setup.sh")


def choose(sents, taken, cfg, selector, log, limit):
    import select_moments as sm
    if not sents:
        return []
    if selector in ("auto", "claude"):
        try:
            found = sm.from_claude(sents, sm.ask_by_parts(sents, cfg["clips"], cfg["selection"], taken, limit, log), cfg["clips"], log)
            return sm.distinct(found, taken, cfg["clips"], limit)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            if selector == "claude":
                die(f"Claude Code não conseguiu escolher: {exc}", 1)
            log(f"  Claude Code indisponível ({exc}); a usar a heurística local")
    return sm.distinct(sm.heuristic(sents, cfg["clips"]), taken, cfg["clips"], limit)


def cmd_generate(args):
    if VENV.exists() and Path(sys.prefix).resolve() != VENV.parents[1].resolve():
        os.execv(str(VENV), [str(VENV), *sys.argv])
    import quality
    import render
    import select_moments as sm
    import transcribe as tr

    if not args.authorized:
        die("confirma com --authorized que tens autorização para usar este ficheiro")
    if not re.fullmatch(r"EP\d{3,}[A-Z]?", args.episode_id):
        die("--episode-id deve ser do tipo EP001 (ou EP001A para um excerto)")
    video = args.episode.resolve()
    if not video.is_file():
        die(f"ficheiro não encontrado: {video}")
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    source = render.probe(video)
    if not source["video"] or not source["audio"]:
        die("o episódio precisa de imagem e som")
    if int(source["video"]["height"]) < cfg["quality"]["min_source_height"]:
        die(f"resolução insuficiente: {source['video']['width']}x{source['video']['height']}")
    if "SYNTHETIC TEST MEDIA" in json.dumps(source_tags(video)) and not args.test_media:
        die("este ficheiro é media de teste; usa --test-media")
    if args.start >= source["duration"]:
        die("--start fica depois do fim do episódio")

    out = (args.out or HERE / "output" / (("TEST-" if args.test_media else "") + args.episode_id)).resolve()
    if INBOX.resolve() in (out, *out.parents):
        die("a geração não escreve na inbox; usa `deliver` depois da revisão")
    out.mkdir(parents=True, exist_ok=True)
    began, stages = time.monotonic(), {}
    log = lambda text: print(text, flush=True)

    log("A identificar o episódio...")
    sha = quality.scan_clips.digest(video)
    manifest_path = out / "manifest.json"
    manifest = read_json(manifest_path, empty_manifest())
    delivered = empty_manifest() if args.test_media else read_json(DELIVERED, empty_manifest())
    known = manifest["clips"] + [c for c in delivered["clips"] if c["id"] not in {m["id"] for m in manifest["clips"]}]
    for entry in known:
        if entry["episode_id"] == args.episode_id and entry["source_sha256"] != sha:
            die(f"{args.episode_id} já foi usado com outro ficheiro. Se for um excerto ou nova versão, usa outro ID ({args.episode_id}A).")
    key = run_key(sha, args.start, args.duration)
    mine = [c for c in manifest["clips"] if c["run"] == key]
    pending = [c for c in mine if needs_render(c, out)]
    seen = key in manifest["runs"] or key in delivered["runs"]
    if seen and not pending and not args.more and not args.edits:
        log("Nada a fazer: este episódio/intervalo já foi processado. Usa --more para procurar outros momentos.")
        return
    look = args.more or not seen

    cached = out / f"transcript-{key.replace('@', '_').replace('+', '_')}.json"
    transcript = read_json(cached)
    if transcript is None:
        log("A transcrever localmente...")
        at = time.monotonic()
        transcript = tr.transcribe(video, CACHE / "models", args.start, args.duration, cfg["language"], args.threads, log)
        tr.save(cached, transcript)
        stages["transcription_seconds"] = round(time.monotonic() - at, 1)
    words = transcript["words"]

    if args.edits:
        apply_edits(json.loads(args.edits.read_text(encoding="utf-8")), manifest, out, words, key)
        write_json(manifest_path, manifest)
        pending = [c for c in mine if needs_render(c, out)]

    if look:
        goal = sm.target(min(args.duration or source["duration"], source["duration"] - args.start), cfg["clips"])
        # `--more` completa o objetivo; se já foi atingido, tenta mais alguns.
        wanted = max(goal - len(mine), cfg["clips"]["min_per_episode"])
        log(f"A escolher momentos (objetivo {goal} para esta duração, já existem {len(mine)}, a procurar até {wanted})...")
        at = time.monotonic()
        taken = [{"start": c["start_seconds"], "end": c["end_seconds"], "same_source": c["source_sha256"] == sha,
                  "transcript": (read_json(out / f"{c['id']}.json") or read_json(INBOX / f"{c['id']}.json") or {}).get("transcript", "")}
                 for c in known]
        taken += sibling_clips(out, args.episode_id)
        chosen = choose(tr.sentences(words), taken, cfg, args.selector, log, wanted)
        stages["selection_seconds"] = round(time.monotonic() - at, 1)
        number = max([c["number"] for c in known if c["episode_id"] == args.episode_id], default=0)
        limit = min(source["duration"], args.start + args.duration if args.duration else source["duration"])
        for clip in chosen:
            spoken = sm.skip_opener([w for w in words if clip["start"] <= w["start"] and w["end"] <= clip["end"]])
            corrections = []
            if clip["selector"] == "claude":
                second = " ".join(b.get("second_opinion", "") for b in transcript["blocks"] if b["start"] < clip["end"] and b["end"] > clip["start"])
                try:
                    corrections = sm.review_captions(spoken, second, cfg["selection"])
                except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
                    log(f"  legendas por rever: {exc}")
            clip |= {"start": spoken[0]["start"], "transcript": " ".join(w["word"] for w in sm.apply_corrections(spoken, corrections)[0])}
            number += 1
            name = clip_name(args.episode_id, number, args.test_media)
            before = max([w["end"] for w in words if w["end"] <= clip["start"]], default=0.0)
            after = min([w["start"] for w in words if w["start"] >= clip["end"]], default=limit)
            inside = [w["agreement"] for w in words if clip["start"] <= w["start"] < clip["end"]]
            pad = cfg["clips"]
            # A margem nunca entra na palavra vizinha nem no plano vizinho.
            begin, finish = render.trim_edges(
                video, max(clip["start"] - pad["pad_start_seconds"], (before + clip["start"]) / 2, args.start),
                min(clip["end"] + pad["pad_end_seconds"], (after + clip["end"]) / 2, limit), clip["start"], clip["end"], source["fps"])
            entry = {"id": name, "number": number, "episode_id": args.episode_id, "source_sha256": sha, "run": key,
                     "test_media": args.test_media, "status": "planned", "file": f"{name}.mp4", "metadata": f"{name}.json",
                     "start_seconds": round(begin, 3), "end_seconds": round(finish, 3),
                     "sha256": None}
            manifest["clips"].append(entry)
            pending.append(entry)
            write_json(out / entry["metadata"], {
                "schema_version": 1, "id": name, "test_media": args.test_media, "episode_id": args.episode_id,
                "source_sha256": sha, "start_seconds": entry["start_seconds"], "end_seconds": entry["end_seconds"],
                "start_timecode": timecode(entry["start_seconds"]), "end_timecode": timecode(entry["end_seconds"]),
                "transcript": clip["transcript"], "transcript_agreement": round(sum(inside) / max(1, len(inside)), 2),
                "caption_corrections": corrections, "title": clip.get("title", ""), "summary": clip["summary"], "selection": {k: clip[k] for k in ("selector", "score", "reason")},
                "required_hashtag": cfg["required_hashtag"], "review_required": True})
        manifest["runs"][key] = {"episode_id": args.episode_id, "start_seconds": args.start, "duration_seconds": args.duration}
        write_json(manifest_path, manifest)
        log(f"  {len(chosen)} momento(s) escolhido(s)")

    at = time.monotonic()
    for entry in pending:
        log(f"A renderizar {entry['id']} ({entry['end_seconds'] - entry['start_seconds']:.1f}s)...")
        final, work = out / entry["file"], out / "tmp" / entry["id"]
        shutil.rmtree(work, ignore_errors=True)
        meta = read_json(out / entry["metadata"])
        try:
            inside = [w for w in words if entry["start_seconds"] <= (w["start"] + w["end"]) / 2 < entry["end_seconds"]]
            captions, _ = sm.apply_corrections(inside, meta.get("caption_corrections", []))
            meta["transcript"] = " ".join(w["word"] for w in captions)
            framing = render.render(video, entry, captions, final, CACHE, work, cfg, args.test_media, meta.get("title"))
            result = quality.check(final, meta, framing, cfg)
            entry["status"] = "rejected" if result["errors"] else "ready"
        except (RuntimeError, OSError) as exc:
            # Falha técnica: fica por fazer e a próxima execução tenta outra vez.
            framing, result = {"parts": []}, {"errors": [str(exc)], "notes": []}
            entry["status"] = "failed"
            final.unlink(missing_ok=True)
        entry["sha256"] = quality.scan_clips.digest(final) if final.exists() else None
        meta |= {"file": entry["file"], "sha256": entry["sha256"],
                 "duration_seconds": result.get("metrics", {}).get("duration_seconds"),
                 "framing": framing["parts"], "quality": result, "status": entry["status"]}
        write_json(out / entry["metadata"], meta)
        write_json(manifest_path, manifest)
        shutil.rmtree(work, ignore_errors=True)
        log(f"  {entry['status']}" + "".join(f"\n    - {t}" for t in result["errors"] + result["notes"]))
    stages["render_seconds"] = round(time.monotonic() - at, 1)
    stages["total_seconds"] = round(time.monotonic() - began, 1)
    peak = max(resource.getrusage(w).ru_maxrss for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)) / 2**20
    stages |= {"peak_process_rss_gib": round(peak, 2), "audio_seconds": round((args.duration or source["duration"] - args.start), 1),
               "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    manifest["runs"][key]["last_run"] = stages
    write_json(manifest_path, manifest)
    log(json.dumps(stages, ensure_ascii=False))
    log(f"Pronto: {out}. Vê os clipes antes de usar `deliver`.")
    if any(c["status"] == "failed" for c in pending):
        raise SystemExit(1)


def source_tags(video):
    from render import run
    return json.loads(run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", video]).stdout)


def cmd_deliver(args, inbox=INBOX, delivered_path=DELIVERED):
    from quality import scan_clips
    folder = args.folder.resolve()
    manifest = read_json(folder / "manifest.json") or die(f"não há manifesto em {folder}")
    wanted = [c for c in manifest["clips"] if c["status"] == "ready" and (not args.clips or c["id"] in args.clips)]
    unknown = set(args.clips or ()) - {c["id"] for c in wanted}
    if unknown:
        die(f"não estão prontos a entregar: {', '.join(sorted(unknown))}")
    if not wanted:
        print("Nada para entregar.")
        return
    if any(c["test_media"] or c["id"].startswith("test-") for c in wanted):
        die("media de teste nunca vai para a inbox de produção")
    if not args.confirm_third_party_access:
        die("o repositório é público: um MP4 de clips/inbox/ com commit fica acessível a qualquer pessoa, e continua no "
            "histórico mesmo depois de apagado. Se aceitas isso, repete com --confirm-third-party-access.")
    existing = {row["sha256"]: row["name"] for row in scan_clips.inventory(inbox)}
    delivered = read_json(delivered_path, empty_manifest())
    done = {c["sha256"] for c in delivered["clips"]}
    # Validar tudo antes de copiar o primeiro ficheiro.
    checked = {row["name"]: row for row in scan_clips.inventory(folder)}
    for entry in wanted:
        row = checked.get(entry["file"])
        if not row or row["sha256"] != entry["sha256"]:
            die(f"{entry['file']} mudou ou desapareceu desde a validação")
        blocking = set(row["warnings"]) - {"above_github_web_upload_limit"}
        if blocking:
            die(f"{entry['file']}: {', '.join(sorted(blocking))}")
        target = inbox / entry["file"]
        if target.exists() and scan_clips.digest(target) != entry["sha256"]:
            die(f"{target.name} já existe na inbox com outro conteúdo")
    for entry in wanted:
        if entry["sha256"] in existing or entry["sha256"] in done:
            print(f"{entry['id']}: já entregue")
        else:
            meta = read_json(folder / entry["metadata"]) | {"status": "delivered"}
            write_json(inbox / entry["metadata"], meta)
            # A fila (`publisher`) lê a inbox a qualquer momento: o MP4 só aparece completo e já com o JSON.
            partial = inbox / f"{entry['file']}.part"
            shutil.copyfile(folder / entry["file"], partial)
            partial.replace(inbox / entry["file"])
            print(f"{entry['id']}: copiado para {inbox}")
        entry["status"] = "delivered"
        if entry["sha256"] not in done:
            delivered["clips"].append(entry | {"path": f"clips/inbox/{entry['file']}"})
        delivered["runs"][entry["run"]] = {k: v for k, v in manifest["runs"][entry["run"]].items() if k != "last_run"}
    write_json(delivered_path, delivered)
    write_json(folder / "manifest.json", manifest)
    print("A fila lê-os com `python3 -m publisher scan`. Commit só se quiseres os vídeos no repositório público.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="verifica o ambiente").set_defaults(run=cmd_check)
    g = commands.add_parser("generate", help="gera clipes de um episódio")
    g.add_argument("episode", type=Path)
    g.add_argument("--episode-id", required=True, help="EP001")
    g.add_argument("--authorized", action="store_true", help="confirmo que posso usar este ficheiro")
    g.add_argument("--start", type=float, default=0.0, help="início do excerto, em segundos")
    g.add_argument("--duration", type=float, help="duração do excerto, em segundos (ex.: 720)")
    g.add_argument("--selector", choices=("auto", "claude", "heuristic"), default="auto")
    g.add_argument("--more", action="store_true", help="procura mais momentos num episódio já processado")
    g.add_argument("--edits", type=Path, help="JSON com title, start, end e corrections por clipe, para refazer depois da revisão")
    g.add_argument("--test-media", action="store_true", help="ficheiro sintético; nunca pode ser entregue")
    g.add_argument("--out", type=Path)
    g.add_argument("--config", type=Path, default=HERE / "config.json")
    g.add_argument("--threads", type=int, default=min(4, os.cpu_count() or 1))
    g.set_defaults(run=cmd_generate)
    d = commands.add_parser("deliver", help="copia clipes prontos para clips/inbox")
    d.add_argument("folder", type=Path)
    d.add_argument("--clips", nargs="+", help="IDs; por omissão, todos os prontos")
    d.add_argument("--confirm-third-party-access", action="store_true")
    d.set_defaults(run=cmd_deliver)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
