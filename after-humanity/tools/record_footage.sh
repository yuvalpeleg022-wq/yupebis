#!/usr/bin/env bash
# Record real-time gameplay footage (video + game audio) on a headless Linux box.
#
#   tools/record_footage.sh media/footage/playthrough [game args...]
#
# - starts a private Xvfb display, runs the game in a visible window on it
# - captures the display in real time with ffmpeg x11grab (what you see is the
#   actual frame rate the game achieved on this hardware)
# - captures the game's audio with OpenAL Soft's WAV-writer backend
# - aligns both with the start timestamps and muxes <out>.mp4
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:?usage: record_footage.sh OUT_BASENAME [game args...]}
shift
RES=${RES:-1280x720}
FPS=${FPS:-24}
DISP=${DISP:-:97}
mkdir -p "$(dirname "$OUT")"
TMP=$(mktemp -d)
Xvfb "$DISP" -screen 0 "${RES}x24" -nolisten tcp >/dev/null 2>&1 &
XPID=$!
sleep 1.5
cat > "$TMP/alsoft.conf" <<EOF
[general]
drivers = wave
frequency = 44100
[wave]
file = $TMP/game_audio.wav
EOF
export DISPLAY=$DISP ALSOFT_CONF=$TMP/alsoft.conf AH_AUDIO_STAMP=$TMP/audio_start.txt
date +%s.%N > "$TMP/video_start.txt"
ffmpeg -y -v error -f x11grab -draw_mouse 0 -video_size "$RES" -framerate "$FPS" -i "$DISP" \
       -c:v libx264 -preset ultrafast -crf 22 -pix_fmt yuv420p "$TMP/video.mp4" &
FPID=$!
set +e
python3 -u -m game.main --res "$RES" "$@"
STATUS=$?
set -e
kill -INT $FPID 2>/dev/null || true
wait $FPID 2>/dev/null || true
kill $XPID 2>/dev/null || true
V0=$(cat "$TMP/video_start.txt")
A0=$(cat "$TMP/audio_start.txt" 2>/dev/null || echo "$V0")
OFF=$(python3 -c "print(max(0.0, $A0 - $V0))")
if [ -s "$TMP/game_audio.wav" ]; then
  ffmpeg -y -v error -i "$TMP/video.mp4" -itsoffset "$OFF" -i "$TMP/game_audio.wav" \
         -map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -shortest "$OUT.mp4"
else
  cp "$TMP/video.mp4" "$OUT.mp4"
fi
echo "footage: $OUT.mp4 (audio offset ${OFF}s, game exit $STATUS)"
rm -rf "$TMP"
