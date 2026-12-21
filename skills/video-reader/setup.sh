#!/usr/bin/env bash
# Provision CLI tools and the verified multilingual model. Run manually on NixOS.
set -euo pipefail
umask 077
dir="$HOME/.local/share/pi-video-reader"
mkdir -p "$dir"
cd "$dir"
nix build nixpkgs#whisper-cpp -o whisper
nix build nixpkgs#tesseract -o ocr
sha=1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b
if ! echo "$sha  ggml-small.bin" | sha256sum --status -c -; then
  curl -fsSL --retry 2 --max-time 600 'https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small.bin' -o small.part
  echo "$sha  small.part" | sha256sum -c -
  mv small.part ggml-small.bin
fi
sha=2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987
if ! echo "$sha  silero.bin" | sha256sum --status -c -; then
  curl -fsSL --retry 2 --max-time 60 'https://huggingface.co/ggml-org/whisper-vad/resolve/9ffd54a1e1ee413ddf265af9913beaf518d1639b/ggml-silero-v6.2.0.bin' -o silero.part
  echo "$sha  silero.part" | sha256sum -c -
  mv silero.part silero.bin
fi
