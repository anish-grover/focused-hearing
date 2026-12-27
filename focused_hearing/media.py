"""Video in, pictures and sound out. FFmpeg does the decoding."""
import shutil
import subprocess
from pathlib import Path

import numpy as np

SR, FPS, LONGEST = 16000, 25, 60


class BadClip(ValueError):
    """The file cannot be used; the message is safe to show to the user."""


def ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:
        raise RuntimeError("FFmpeg was not found. Install it, or run: pip install imageio-ffmpeg") from e


def _run(args):
    # "file:" stops a strange file name from being read as an option or a web address.
    done = subprocess.run([ffmpeg(), "-v", "error", "-nostdin", "-y", *map(str, args)], capture_output=True, timeout=300)
    if done.returncode:
        raise BadClip(done.stderr.decode(errors="replace").strip()[:2000] or "FFmpeg failed")
    return done.stdout


def prepare(source, target, seconds=LONGEST):
    """Rewrite any video as a 25 fps, up to 720p MP4 that every browser plays and that we then read back,
    so the picture on screen and the picture we analyse are the same."""
    size = "scale=w='trunc(iw*min(1,720/min(iw,ih))/2)*2':h='trunc(ih*min(1,720/min(iw,ih))/2)*2'"
    try:
        _run(["-protocol_whitelist", "file,pipe", "-t", seconds, "-i", f"file:{source}", "-map", "0:v:0", "-map", "0:a:0",
              "-vf", f"fps={FPS},{size},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
              "-c:a", "aac", "-ac", "2", "-ar", "48000", "-movflags", "+faststart", f"file:{target}"])
    except BadClip as e:
        if "matches no streams" in str(e) or "for option 'map'" in str(e):
            raise BadClip("This file needs both a picture and a sound track.") from e
        raise BadClip("This file could not be read as a video.") from e
    return Path(target)


def sound(path):
    """Mono sound at 16 kHz, as numbers from -1 to 1."""
    return np.frombuffer(_run(["-i", f"file:{path}", "-vn", "-ac", 1, "-ar", SR, "-f", "f32le", "-"]), np.float32).copy()


def pictures(path):
    """The pictures one at a time (height, width, RGB), so a long clip does not fill the memory."""
    import cv2
    video = cv2.VideoCapture(str(path))
    try:
        while True:
            ok, picture = video.read()
            if not ok:
                return
            yield cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)
    finally:
        video.release()


def save_wav(path_or_file, x, rate=SR):
    import soundfile as sf
    sf.write(path_or_file, np.clip(x, -1, 1), rate, format="WAV", subtype="PCM_16")
