#!/usr/bin/env bash
# Prepara o gerador em generator/.cache (ignorado pelo Git). Gratuito, sem chaves.
# Pode ser repetido: só faz o que falta. Usa apenas GitHub e PyPI.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CACHE="${CDK_CACHE:-$HERE/.cache}"
PODCLI_COMMIT=eb2b4c4e697d1e007c2e4fa46dac82eeca3de865   # v2.13.0
RELEASES=https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models

for tool in ffmpeg ffprobe git curl python3 tar sha256sum; do
  command -v "$tool" >/dev/null || { echo "Falta: $tool" >&2; exit 1; }
done
mkdir -p "$CACHE/models"

[ -x "$CACHE/venv/bin/python" ] || python3 -m venv "$CACHE/venv"
"$CACHE/venv/bin/python" -m pip install -q --disable-pip-version-check -r "$HERE/requirements.txt"

# Podcli (AGPL-3.0) corre como programa externo; não é copiado para este repositório.
if [ "$(git -C "$CACHE/podcli" rev-parse HEAD 2>/dev/null || true)" != "$PODCLI_COMMIT" ]; then
  mkdir -p "$CACHE/podcli"
  git -C "$CACHE/podcli" init -q
  git -C "$CACHE/podcli" fetch -q --depth 1 https://github.com/nmbrthirteen/podcli "$PODCLI_COMMIT"
  git -C "$CACHE/podcli" checkout -q --detach FETCH_HEAD
fi

fetch() { # ficheiro sha256
  local tmp="$CACHE/models/$1.part"
  curl -fsSL --retry 3 --proto '=https' -o "$tmp" "$RELEASES/$1"
  echo "$2  $tmp" | sha256sum -c --quiet - || { rm -f "$tmp"; echo "SHA-256 errado: $1" >&2; exit 1; }
  mv "$tmp" "$CACHE/models/$1"
}
model() { # arquivo sha256 pasta
  [ -f "$CACHE/models/$3/.ok" ] && return
  echo "A descarregar $1 ..."
  fetch "$1" "$2"
  tar -xjf "$CACHE/models/$1" -C "$CACHE/models" --no-same-owner
  rm "$CACHE/models/$1"
  touch "$CACHE/models/$3/.ok"
}
[ -f "$CACHE/models/silero_vad.onnx" ] || fetch silero_vad.onnx 9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6
model sherpa-onnx-whisper-turbo.tar.bz2 b11acbbcd660b44a8e0df33724feb5aaa709cf65668f2823d59f656312544f22 sherpa-onnx-whisper-turbo
model sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2 45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8

"$CACHE/venv/bin/python" "$HERE/cdk_clips.py" check
