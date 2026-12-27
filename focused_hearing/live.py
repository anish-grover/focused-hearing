"""The slow loop: watch faces, learn the chosen voice from the lips, and keep checking the lock.

Nothing here is in the path of the sound you hear. It hands the fast loop a few seconds of the chosen voice.
Everything is kept in memory only: 8 s of sound, about 6 s of small gray mouth pictures.
"""
import threading
import time
from collections import deque

import cv2
import numpy as np

from .falcon import best_lag
from .faces import Finder, even
from .lock import Lock

SR, FPS = 16000, 25
KEEP = 8
HOLD = SR // 50                                      # 20 ms kept back to blend one piece into the next


class Ring:
    """The newest few seconds of a sound, found by sample number."""

    def __init__(self, seconds=KEEP):
        self.x, self.n, self.end, self.lock = np.zeros(seconds * SR, np.float32), seconds * SR, 0, threading.Lock()

    def add(self, index, x):
        with self.lock:
            if index > self.end:                      # something was lost on the way: leave silence
                gap = min(index - self.end, self.n)
                self.x[(np.arange(index - gap, index)) % self.n] = 0
            elif index < self.end:
                return
            self.x[np.arange(index, index + len(x)) % self.n] = x
            self.end = index + len(x)

    def get(self, start, stop):
        with self.lock:
            if start < 0 or stop > self.end or start < self.end - self.n:
                return None
            return self.x[np.arange(start, stop) % self.n].copy()


class Session:
    """One person using the live page. `send(message)` gets dictionaries (for the page) and
    ("voice", sample, is_new_person) or ("lips", index, sound) for whatever is playing the sound."""

    def __init__(self, models, send, preview, glasses=False):
        self.models, self.send, self.preview = models, send, preview
        self.room, self.played = Ring(), Ring()
        # How late pictures can be, in frames: 480 ms for a camera here, 800 ms for one that comes over Bluetooth.
        self.spare = 20 if glasses else 12
        self.lags = list(range(0 if glasses else -4, self.spare + 1, 2))
        self.looks, self.pictures, self.stopped = {}, deque(maxlen=3), threading.Event()
        self.woken, self.guard = threading.Event(), threading.RLock()
        self.finder, self.lock = Finder(), Lock(models.prints, self._changed)
        self.lag, self.lag_sure, self.levels, self.lined, self.quiet = 0, False, [], 0, 0
        self.done, self.tail, self.spent, self.last_seen = 0, None, 0.0, {}
        self.notice = None
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._watch, self._think)]
        for t in self.threads:
            t.start()

    # -- from the page ----------------------------------------------------------------
    def picture(self, when, jpeg):
        """A camera picture taken at `when` seconds on the sound's clock."""
        self.pictures.append((when, jpeg))
        self.woken.set()

    def sound(self, index, x):
        self.room.add(index, x)

    def heard(self, index, x):
        self.played.add(index, x)

    def order(self, message):
        kind = message.get("type")
        with self.guard:
            if kind == "choose" and message.get("face") in self.looks:
                self.done, self.tail = 0, None
                if not self.lag_sure:
                    self.levels = []
                self.lock.choose(message["face"])
            elif kind == "voice":
                self.done, self.tail = 0, None
                self.lock.choose_voice(message.get("id"), self._visible())
            elif kind == "forget":
                self.lock.forget(message.get("id"))
            elif kind == "everyone":
                self.lock.everyone()
            self.tell()

    def close(self):
        self.stopped.set()
        self.woken.set()
        for t in self.threads:
            if t is not threading.current_thread():
                t.join(5)
        self.finder.close()
        self.looks.clear()
        self.lock.voices, self.lock.current = [], None
        self.room = self.played = Ring(1)

    # -- watching ----------------------------------------------------------------------
    @property
    def now(self):
        return self.room.end / SR

    def _visible(self):
        return {i for i, t in self.last_seen.items() if self.newest - t <= 0.4}

    newest = 0.0

    def _watch(self):
        while not self.stopped.is_set():
            self.woken.wait(0.5)
            self.woken.clear()
            while self.pictures and not self.stopped.is_set():
                when, jpeg = self.pictures.popleft()
                picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                if picture is None or when <= self.newest:
                    continue
                faces = self.finder(cv2.cvtColor(picture, cv2.COLOR_BGR2RGB), when)
                h, w = picture.shape[:2]
                with self.guard:
                    self.newest = when
                    for f in faces:
                        self.looks.setdefault(f.id, deque()).append((when, f.crop))
                        self.last_seen[f.id] = when
                    for i in list(self.looks):
                        while self.looks[i] and self.looks[i][0][0] < when - 6:
                            self.looks[i].popleft()
                        if not self.looks[i]:
                            del self.looks[i], self.last_seen[i]
                    before = self.lock.state
                    self.lock.seen(self.last_seen.get(self.lock.face), when)
                    if self.lock.state == "learning" and when - self.last_seen.get(self.lock.face, -9) > 3:
                        self.notice = "That face left before the voice was learned."
                        self.lock.everyone()
                    if self.lock.state != before:
                        self.tell()
                self.send({"type": "faces", "t": when, "faces": [
                    {"id": f.id, "box": [round(float(v), 4) for v in (f.box[0] / w, f.box[1] / h, f.box[2] / w, f.box[3] / h)],
                     "open": round(f.opening, 3)} for f in faces]})

    # -- thinking ----------------------------------------------------------------------
    def _think(self):
        checked = 0.0
        while not self.stopped.wait(0.02):
            try:
                with self.guard:
                    face, state = self.lock.face, self.lock.state
                if state in ("learning", "following"):
                    self._read_lips(face)
                elif state in ("away", "lost"):
                    self._look_for_them()
                if state in ("following", "away", "lost") and time.monotonic() - checked > 1 and not self.preview:
                    checked = time.monotonic()
                    self._check_ear()
            except Exception as e:                       # one bad moment must not end the session
                self.notice = f"The slow loop skipped a moment ({type(e).__name__})."
                self.tell()
                time.sleep(0.3)

    def _window(self, face, end, seconds, lag=None, spare=0):
        """Room sound and mouth pictures for the `seconds` before sample `end`, or None if we lack either."""
        with self.guard:
            looks = list(self.looks.get(face, ()))
        room = self.room.get(end - int(seconds * SR), end)
        at = end / SR + (self.lag if lag is None else lag) / FPS
        if room is None or len(looks) < seconds * 8 or looks[0][0] > at - seconds + 0.2 or looks[-1][0] < at + spare / FPS - 0.3:
            return None
        return room, even([t for t, _ in looks], [c for _, c in looks], at + spare / FPS, seconds + 2 * spare / FPS)

    def _end(self, face, lag):
        """The newest moment for which we have both the sound and the matching picture."""
        with self.guard:
            seen = self.last_seen.get(face)
        return 0 if seen is None else min(self.room.end, int((seen - lag / FPS) * SR))

    def _read_lips(self, face):
        if len(self.levels) < 4 and self._line_up(face):
            return
        hop, window = (max(0.5, 1.4 * self.spent), 2.0) if self.preview else (max(1.0, 1.4 * self.spent), 3.0)
        end = self._end(face, self.lag)
        if self.done and end - self.done < hop * SR:
            return
        if self.done and end - self.done > window * SR:       # the face was away: start afresh
            self.done, self.tail = 0, None
        got = self._window(face, end, window)
        if got is None:
            return
        begin = time.monotonic()
        voice = self.models.falcon(*got)
        self.spent = 0.7 * self.spent + 0.3 * (time.monotonic() - begin)
        new = min(len(voice) - HOLD, end - self.done) if self.done else int(0.5 * SR)
        with self.guard:
            if self.lock.face != face:
                return
            self.lock.lips(voice[-new:] if self.done else voice, self.now)
            self.tell()
        if self.preview and self.lock.state in ("learning", "following"):
            piece = voice[-new - HOLD:-HOLD].copy()
            if self.tail is not None:
                up = np.linspace(0, 1, HOLD, dtype=np.float32)
                piece[:HOLD] = piece[:HOLD] * up + self.tail * (1 - up)
            self.tail = voice[-HOLD:].copy()
            self.send(("lips", end - new - HOLD, piece))
        self.done = end

    def _line_up(self, face):
        """Measure how late the camera is. True while there is still not enough to go on.
        Two stretches of sound are enough to start; two more are checked while already following."""
        end = self._end(face, self.spare)
        if end - self.lined < 1.2 * SR:
            return not self.lag_sure
        got = self._window(face, end, 2.4, 0, self.spare)
        if got is None:
            return not self.lag_sure
        self.lined = end
        if np.sqrt((got[0] ** 2).mean()) > 0.002:                # silence says nothing
            levels = self.models.falcon.loudness_by_lag(*got, self.spare, self.lags)
            if levels.max() > 0.12:                              # nor does someone who is not talking
                self.levels.append(levels)
                self.quiet = 0
            elif not self.lag_sure:
                self.quiet += 1
                if self.quiet == 4:
                    self.notice = "No voice matches those lips yet. Are they talking, with their mouth in view?"
        if len(self.levels) >= 2:
            lag, _ = best_lag(self.levels, self.lags)
            if not self.lag_sure or abs(lag - self.lag) >= 2:
                with self.guard:
                    self.lag, self.done, self.tail = lag, 0, None
                    if self.lag_sure and self.lock.face == face:
                        self.lock.relearn()                      # learned from misplaced lips: start over
                    self.lag_sure = True
        self.tell()
        return not self.lag_sure

    def _look_for_them(self):
        """The chosen face is gone. If a face is in view, check whether it is the same person come back."""
        with self.guard:
            faces = [i for i in self._visible() if len(self.looks.get(i, ())) > 50]
        for face in faces:
            end = self._end(face, self.lag)
            if end - self.tried.get(face, 0) < 1.5 * SR:
                continue
            self.tried[face] = end
            got = self._window(face, end, 3.0)
            if got is not None:
                voice = self.models.falcon(*got)
                with self.guard:
                    if self.lock.returning(face, voice, self.now):
                        self.done, self.tail = 0, None
                        self.tell()
                        return

    @property
    def tried(self):
        return self.__dict__.setdefault("_tried", {})

    def _check_ear(self):
        x = self.played.get(self.played.end - 3 * SR, self.played.end)
        if x is not None:
            with self.guard:
                before = self.lock.state
                self.lock.played(x)
                if self.lock.state != before:
                    self.tell()

    # -- to the page ------------------------------------------------------------------
    def _changed(self, kind, voice):
        if kind in ("voice", "refresh") and not self.preview:
            self.send(("voice", voice.sample.copy(), kind == "voice"))

    def tell(self):
        k = self.lock
        self.send({"type": "state", "state": k.state, "face": k.face, "progress": round(k.progress, 2),
                   "voice": k.current.id if k.current else None,
                   "voices": [{"id": v.id, "face": v.face, "seconds": round(len(v.sample) / SR, 1)} for v in k.voices],
                   "lining_up": not self.lag_sure and k.state == "learning", "lag_ms": self.lag * 40,
                   "slow_ms": round(self.spent * 1000), "notice": self.notice})
        self.notice = None
