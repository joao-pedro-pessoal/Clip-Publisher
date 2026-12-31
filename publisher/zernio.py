"""Opt-in Zernio media probe. It can only upload a generated test pattern."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PRESIGN = "https://zernio.com/api/v1/media/presign"
FILENAME = "clip-publisher-test.mp4"


class ProbeError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def synthetic_mp4():
    with TemporaryDirectory() as directory:
        path = Path(directory) / FILENAME
        subprocess.run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
            "-i", "testsrc2=s=180x320:r=24", "-t", "1", "-threads", "1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
        ], check=True, timeout=30)
        return path.read_bytes()


def send(request):
    # Independent requests: no shared cookies or bearer credentials.
    try:
        with build_opener(NoRedirect).open(request, timeout=30) as response:
            if request.method == "POST":
                if response.status != 200:
                    raise ProbeError("Resposta de pré-assinatura inesperada.")
                return json.loads(response.read(16384))
            if response.status not in (200, 201, 204):
                raise ProbeError("Transferência não confirmada.")
    except HTTPError as exc:
        exc.close()
        raise ProbeError(f"{request.method} recusado (HTTP {exc.code}).") from None
    except (OSError, ValueError, HTTPException, RecursionError):
        raise ProbeError(f"{request.method} sem confirmação. Não repetir automaticamente.") from None


def probe(api_key, upload_host):
    """Pin the exact, independently verified storage host. No /posts call exists."""
    if not api_key or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", upload_host):
        raise ProbeError("Falta a chave dedicada ou o domínio de armazenamento validado.")
    data = synthetic_mp4()
    body = {"filename": FILENAME, "contentType": "video/mp4", "size": len(data)}
    result = send(Request(PRESIGN, method="POST", data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + api_key, "Content-Type": "application/json",
    }))
    try:
        url = result["uploadUrl"]
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != upload_host or not parts.path
                or parts.fragment or not parts.query or not url.isascii()
                or any(ord(char) < 33 or ord(char) == 127 for char in url)
                or not 0 < result["expiresIn"] <= 3600):
            raise ValueError
    except (KeyError, AttributeError, TypeError, ValueError):
        raise ProbeError("URL assinado, validade ou domínio de armazenamento inválido.") from None
    send(Request(url, method="PUT", data=data, headers={"Content-Type": "video/mp4"}))
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upload-host", required=True, help="Nome DNS exato confirmado pelo Zernio")
    parser.add_argument("--confirm-public-test", action="store_true", required=True,
                        help="Autoriza o MP4 sintético público numa conta exclusiva de clipes")
    args = parser.parse_args()
    try:
        print(json.dumps(probe(os.environ.get("CLIPS_ZERNIO_API_KEY"), args.upload_host)))
    except ProbeError as error:
        parser.exit(1, str(error) + "\n")
