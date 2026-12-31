#!/usr/bin/env python3
"""Read-only inventory and basic media preflight. Never publishes."""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

MAX_GIT = 100 * 1024 * 1024
MAX_WEB = 25 * 1024 * 1024

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def inspect(path):
    if not shutil.which("ffprobe"):
        return None, ["ffprobe_unavailable"]
    try:
        raw = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file",
             "-f", "mov", "-show_streams", "-show_format",
             "-of", "json", str(path.resolve())],
            capture_output=True, text=True, timeout=30, check=True
        ).stdout
        result = json.loads(raw)
        video = next(s for s in result["streams"] if s["codec_type"] == "video")
        audio = next((s for s in result["streams"] if s["codec_type"] == "audio"), None)
        width, height = video["width"], video["height"]
        duration = float(result["format"]["duration"])
        meta = {"width": width, "height": height, "duration_seconds": duration,
                "video_codec": video.get("codec_name"),
                "audio_codec": audio.get("codec_name") if audio else None}
        warnings = []
        if width >= height: warnings.append("not_vertical")
        if (width, height) != (1080, 1920): warnings.append("not_1080x1920")
        if meta["video_codec"] != "h264": warnings.append("prefer_h264")
        if audio and meta["audio_codec"] != "aac": warnings.append("prefer_aac")
        if duration <= 0: warnings.append("invalid_duration")
        return meta, warnings
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError, StopIteration):
        return None, ["invalid_or_unreadable_media"]

def inventory(root):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(root)
    rows, seen = [], {}
    for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        if path.is_symlink() or not path.is_file() or path.suffix.casefold() != ".mp4":
            continue
        size = path.stat().st_size
        sha = digest(path)
        meta, warnings = inspect(path)
        if size > MAX_GIT: warnings.append("above_git_regular_file_limit")
        elif size > MAX_WEB: warnings.append("above_github_web_upload_limit")
        if sha in seen: warnings.append("duplicate_content")
        else: seen[sha] = path.name
        rows.append({"name": path.name, "size_bytes": size, "sha256": sha,
                     "media": meta, "warnings": warnings,
                     "review_required": True})
    return rows

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inbox", type=Path,
                        default=Path(__file__).resolve().parents[1] / "clips" / "inbox")
    args = parser.parse_args()
    print(json.dumps(inventory(args.inbox), ensure_ascii=False, indent=2))
