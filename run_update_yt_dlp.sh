#!/usr/bin/env bash
# Install or update yt-dlp for the YouTube converter of the Web App
#
# yt-dlp is installed into shared/tools/yt-dlp, where the Jukebox finds it. YouTube changes often and breaks old
# versions, so run this script again when conversions start to fail. No restart of the Jukebox is needed.
#
# Needs: curl, python3. For the conversion itself ffmpeg is needed too: sudo apt install ffmpeg
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${ROOT}/shared/tools/yt-dlp"
BASE="https://github.com/yt-dlp/yt-dlp/releases/latest/download"

# The official standalone builds bring their own Python, so the Python of the Jukebox does not matter
case "$(uname -m)" in
  armv7l)  ASSET="yt-dlp_linux_armv7l.zip";  BIN="yt-dlp_linux_armv7l" ;;
  aarch64) ASSET="yt-dlp_linux_aarch64.zip"; BIN="yt-dlp_linux_aarch64" ;;
  x86_64)  ASSET="yt-dlp_linux";             BIN="yt-dlp_linux" ;;
  *) echo "No official yt-dlp build for the processor '$(uname -m)'." >&2; exit 1 ;;
esac

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

echo "Downloading ${ASSET} ..."
curl -fL --retry 3 --progress-bar -o "${WORK}/${ASSET}" "${BASE}/${ASSET}"

mkdir "${WORK}/new"
if [[ "${ASSET}" == *.zip ]]; then
  python3 -m zipfile -e "${WORK}/${ASSET}" "${WORK}/new"
else
  mv "${WORK}/${ASSET}" "${WORK}/new/${BIN}"
fi
chmod +x "${WORK}/new/${BIN}"

# Only replace what works so far if the new one runs
VERSION="$("${WORK}/new/${BIN}" --ignore-config --version)"

mkdir -p "$(dirname "${TARGET}")"
rm -rf "${TARGET}.old"
[[ -d "${TARGET}" ]] && mv "${TARGET}" "${TARGET}.old"
mv "${WORK}/new" "${TARGET}"
rm -rf "${TARGET}.old"

echo "yt-dlp ${VERSION} installed in ${TARGET}"
command -v ffmpeg >/dev/null || echo "Note: ffmpeg is missing. Install it with: sudo apt install ffmpeg"
