"""Read local MP4s and JSON sidecars. No input field controls delivery."""
import json
import re
from pathlib import Path

from scripts.scan_clips import digest, inspect

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "clips" / "inbox"
MAX_JSON = 256 * 1024


def read_object(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON:
        raise ValueError
    with path.open(encoding="utf-8-sig") as source:
        data = json.load(source)
    if not isinstance(data, dict):
        raise ValueError
    # Reject NaN, infinity and invalid Unicode before persisting or serving JSON.
    json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    return data


def dot_copy(data, sha):
    if not isinstance(data, dict) or data.get("sha256", sha) != sha:
        raise ValueError
    title, caption = data.get("title"), data.get("caption")
    if not all(isinstance(s, str) and s.strip() for s in (title, caption)):
        raise ValueError
    tags = data.get("hashtags", [])
    if not isinstance(tags, list):
        raise ValueError
    unique = {}
    for tag in tags:
        if not isinstance(tag, str) or not re.fullmatch(r"#?\w+", tag.strip()):
            raise ValueError
        tag = "#" + tag.strip().lstrip("#")
        unique.setdefault(tag.casefold(), tag)
    unique["#cdkclips"] = "#cdkclips"
    return {"title": title.strip(), "caption": caption.strip(), "hashtags": list(unique.values())}


def sidecars(path, sha):
    candidates = [path.with_suffix(".json"), path.with_suffix(path.suffix + ".json")]
    present = [p for p in candidates if p.exists() or p.is_symlink()]
    if len(present) > 1:
        raise ValueError
    metadata = read_object(present[0]) if present else {}
    if metadata.get("sha256", sha) != sha:
        raise ValueError
    reply = path.with_suffix(".dot.json")
    draft = metadata.pop("dot", None)
    if reply.exists() or reply.is_symlink():
        draft = read_object(reply)
        if draft.get("sha256") != sha:
            raise ValueError
    return metadata, dot_copy(draft, sha) if draft is not None else None


def snapshot(inbox):
    """Cheap change detection for dashboard polling, including atomic replacements."""
    if not inbox.is_dir() or inbox.is_symlink():
        raise FileNotFoundError(inbox)
    entries = {}
    for path in inbox.iterdir():
        if path.suffix.casefold() in (".mp4", ".json"):
            stat = path.lstat()
            entries[path] = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return entries


def collect(entries, previous):
    """Keep the original filename for duplicates, while it remains available."""
    paths = {}
    for path in sorted(entries, key=lambda p: (p.name.casefold(), p.name)):
        if path.suffix.casefold() != ".mp4" or path.is_symlink() or not path.is_file():
            continue
        sha = digest(path)
        if sha not in paths or previous.get(sha, {}).get("name") == path.name:
            paths[sha] = path

    for sha, path in paths.items():
        old = previous.get(sha, {})
        if old.get("media"):
            media, warnings = old["media"], old["warnings"]
        else:
            media, warnings = inspect(path)
        issue = None
        try:
            metadata, draft = sidecars(path, sha)
        except (ValueError, OSError, RecursionError):
            metadata, draft = {}, None
            issue = "Verifica os JSON associados, os campos do Dot e o SHA-256."
        if not media or "invalid_duration" in warnings:
            issue = "MP4 inválido ou ffprobe indisponível."
        yield sha, dict(name=path.name, media=media, warnings=warnings, available=True,
                        metadata=metadata, dot=draft, issue=issue)

    for sha in previous.keys() - paths.keys():
        yield sha, dict(previous[sha], available=False, issue="MP4 ausente ou substituído na inbox.")
