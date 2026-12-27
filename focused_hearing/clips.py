"""Recorded clips: find everyone, then make a separate sound for each person."""
import shutil
import tempfile
import threading
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import media
from .falcon import best_lag
from .faces import Finder, even

FPS, SR = media.FPS, media.SR
MOST_PEOPLE, SHORTEST = 6, 1.0
SPARE = 6                                # pictures of sound/picture error we look for either way


class Clip:
    def __init__(self, source, name, falcon):
        self.id, self.name = uuid.uuid4().hex, name
        self.folder = Path(tempfile.mkdtemp(prefix="focused-hearing-"))
        self.video = self.folder / "clip.mp4"
        self.stage, self.progress, self.error = "reading", 0.0, None
        self.people, self.faces, self.lag, self.stop = [], [], 0, threading.Event()
        self.source, self.falcon = Path(source), falcon
        self.thread = threading.Thread(target=self._work, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _work(self):
        try:
            media.prepare(self.source, self.video)
            self.source.unlink(missing_ok=True)
            room = media.sound(self.video)
            if len(room) < SR:
                raise media.BadClip("This clip is shorter than one second.")
            media.save_wav(self.folder / "0.wav", room)
            self.room, self.stage = room, "faces"
            tracks = self._look(max(1, round(len(room) / SR * FPS)))
            self.stage, self.progress = "voices", 0.0
            self._listen(tracks)
            if not self.stop.is_set():
                self.stage, self.progress = "ready", 1.0
        except media.BadClip as e:
            self.stage, self.error = "failed", str(e)
        except Exception as e:
            if not self.stop.is_set():
                self.stage, self.error = "failed", f"Something went wrong: {type(e).__name__}"
                raise
        finally:
            self.source.unlink(missing_ok=True)

    def _look(self, total):
        finder, tracks, waiting = Finder(MOST_PEOPLE), {}, deque()

        def finish():
            k, picture, job = waiting.popleft()
            finder.cut(picture)
            h, w = picture.shape[:2]
            row = []
            for f in finder.name(job.result(), picture, k / FPS):
                tracks.setdefault(f.id, []).append((k / FPS, f.crop, f.opening))
                row.append([f.id, *(round(v, 4) for v in (f.box[0] / w, f.box[1] / h, f.box[2] / w, f.box[3] / h))])
            self.faces.append(row)
            self.progress = min(1.0, len(self.faces) / total)
        try:
            with ThreadPoolExecutor(4) as pool:
                for k, picture in enumerate(media.pictures(self.video)):
                    if self.stop.is_set():
                        break
                    waiting.append((k, picture, pool.submit(finder.find, picture)))
                    if len(waiting) >= 8:
                        finish()
                while waiting:
                    finish()
        finally:
            finder.close()
        return {i: t for i, t in tracks.items() if len(t) >= SHORTEST * FPS}

    def _listen(self, tracks):
        if not tracks:
            raise media.BadClip("No face was found that is large and clear enough to read the lips.")
        # Whoever moves their lips most is most likely to be talking, so do them first.
        order = sorted(tracks, key=lambda i: -np.std([o for *_, o in tracks[i]]) * len(tracks[i]) ** 0.5)[:MOST_PEOPLE]
        self.faces = [[f for f in row if f[0] in order] for row in self.faces]
        falcon = self.falcon()
        self.lag = self._lag(falcon, tracks[order[0]])
        for n, i in enumerate(order):
            if self.stop.is_set():
                return
            times, crops = [t for t, *_ in tracks[i]], [c for _, c, _ in tracks[i]]
            a, b = round(times[0] * FPS), round(times[-1] * FPS) + 1
            part = self.room[a * SR // FPS:b * SR // FPS]
            voice = np.zeros(len(self.room), np.float32)
            if len(part) >= SR // 2:
                looks = even(times, crops, b / FPS + self.lag / FPS, (b - a) / FPS)
                got = falcon(part, looks[:-(-len(part) * FPS // SR)])
                voice[a * SR // FPS:a * SR // FPS + len(got)] = got
            media.save_wav(self.folder / f"{i}.wav", voice)
            loud = float(np.sqrt((voice ** 2).mean()) / (np.sqrt((self.room ** 2).mean()) + 1e-6))
            self.people.append({"id": i, "from": times[0], "to": times[-1], "talks": loud > 0.08})
            self.progress = (n + 1) / len(order)

    def _lag(self, falcon, track):
        """Some files have sound and picture out of step. Lip reading fails at 80 ms, so measure and correct it."""
        times, crops, seconds = [t for t, *_ in track], [c for _, c, _ in track], 2.4
        begin, end = times[0] + SPARE / FPS, times[-1] - SPARE / FPS
        moves = lambda s: np.std([o for t, _, o in track if s <= t < s + seconds] or [0])
        starts = sorted(np.arange(begin, end - seconds, seconds), key=moves)[-3:]          # where the lips move most
        lags, levels = list(range(-SPARE, SPARE + 1, 2)), []
        for s in starts:
            looks = even(times, crops, s + seconds + SPARE / FPS, seconds + 2 * SPARE / FPS)
            levels.append(falcon.loudness_by_lag(self.room[int(s * SR):int((s + seconds) * SR)], looks, SPARE, lags))
        if len(levels) < 2:
            return 0
        best, level = best_lag(levels, lags)
        return best if abs(best) >= 2 and level > 0.12 else 0                                # leave a file that is fine alone

    def about(self):
        info = {"id": self.id, "name": self.name, "stage": self.stage, "progress": round(self.progress, 3),
                "error": self.error, "people": self.people, "lag_ms": self.lag * 40}
        return {**info, "fps": FPS, "faces": self.faces} if self.stage in ("voices", "ready") else info

    def delete(self):
        self.stop.set()
        if self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(20)
        shutil.rmtree(self.folder, ignore_errors=True)
        self.source.unlink(missing_ok=True)


class Shelf:
    """The clips that are open now. The oldest goes when there are too many; all go when the app closes."""

    def __init__(self, falcon, most=4):
        self.falcon, self.most, self.clips, self.lock = falcon, most, {}, threading.Lock()

    def add(self, source, name):
        with self.lock:
            old = [self.clips.pop(i) for i in list(self.clips)[:max(0, len(self.clips) - self.most + 1)]]
            clip = Clip(source, name, self.falcon)
            self.clips[clip.id] = clip
        for c in old:
            c.delete()
        return clip.start()

    def get(self, i):
        return self.clips.get(i)

    def remove(self, i):
        with self.lock:
            clip = self.clips.pop(i, None)
        if clip:
            clip.delete()
        return bool(clip)

    def clear(self):
        for i in list(self.clips):
            self.remove(i)
