"""The slow loop: watch faces, learn the chosen voice from the lips, and keep checking the lock.

Nothing here is in the path of the sound you hear. It hands the fast loop a few seconds of the chosen voice.
Everything is kept in memory only: 8 s of sound, about 6 s of small gray mouth pictures.
"""
import threading
import time
from collections import deque

import numpy as np

from .falcon import best_lag
from .faces import SMALL, FarFinder, Finder, even
from .lock import Lock
from .tracks import Tracks

SR, FPS = 16000, 25
KEEP = 8
HOLD = SR // 50                                      # 20 ms kept back to blend one piece into the next
CATCH_UP = 1.9                                       # screens play 2 s late, so this much of the past can still be mended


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
    ("voice", sample, is_new_person), ("lips", index, sound) or ("second", index, sound) for whatever is playing the sound."""

    def __init__(self, models, send, preview, source="camera"):
        """source: "camera", "glasses" (pictures come over Bluetooth) "screen" (a shared tab) or
        "call" (the pictures and sounds of a call, taken inside its page)."""
        self.models, self.send, self.screen, glasses = models, send, source in ("screen", "call"), source == "glasses"
        self.preview = preview or self.screen
        self.room, self.played = Ring(), Ring()
        # How late pictures can be, in frames: 480 ms for a camera here, 800 ms for one that comes over Bluetooth.
        # A shared tab's pictures arrive a little before its sound, and videos have offsets of their own.
        self.spare = 9 if self.screen else 20 if glasses else 12
        self.lags = list(range(-9, 7)) if self.screen else list(range(0 if glasses else -4, self.spare + 1, 2))
        self.looks, self.pictures, self.stopped = {}, deque(maxlen=3), threading.Event()
        self.woken, self.guard = threading.Event(), threading.RLock()
        self.finder, self.lock = FarFinder() if self.screen else Finder(), Lock(models.prints, self._changed)
        # On a screen we start with the usual delay at once and correct it while playing.
        self.lag, self.lag_sure = (0 if source == "call" else -2, True) if self.screen else (0, False)
        self.levels, self.lined, self.quiet = [], 0, 0
        self.trial, self.first, self.small, self.same, self.read_at, self.reads = None, {}, set(), {}, 0.0, 0
        self.done, self.tail, self.spent, self.last_seen = 0, None, 0.0, {}
        self.notice = None
        self.also, self.also_tail = None, None                       # a second person to hear at the same time
        self.streams, self.tracks = {}, Tracks()
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._watch, self._think)]
        for t in self.threads:
            t.start()

    # -- from the page ----------------------------------------------------------------
    def picture(self, when, jpeg):
        """A camera picture taken at `when` seconds on the sound's clock."""
        if self.screen:
            try:
                return self.finder.put(jpeg, when)
            except OSError:                              # the watching thread says so
                return
        self.pictures.append((when, jpeg))
        self.woken.set()

    def sound(self, index, x):
        self.room.add(index, x)

    def stream(self, k, index, x):
        """One of a call's separate sounds."""
        self.streams.setdefault(k, Ring()).add(index, x)

    def heard(self, index, x):
        self.played.add(index, x)

    def order(self, message):
        kind = message.get("type")
        with self.guard:
            if kind == "choose" and message.get("face") in self.looks:
                self.done, self.tail = 0, None
                if not self.lag_sure:
                    self.levels = []
                self.also = None
                self.tracks.choose()
                self.lock.choose(message["face"])
            elif kind == "also":
                other = message.get("face")
                self.also = other if other in self.looks and other != self.lock.face and self.lock.face is not None else None
                self.also_tail = None
            elif kind == "voice":
                self.done, self.tail = 0, None
                self.lock.choose_voice(message.get("id"), self._visible())
            elif kind == "forget":
                self.lock.forget(message.get("id"))
            elif kind == "everyone":
                self.also = None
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
        self.streams = {}

    # -- watching ----------------------------------------------------------------------
    @property
    def now(self):
        return self.room.end / SR

    def _visible(self):
        return {i for i, t in self.last_seen.items() if self.newest - t <= 0.4}

    newest = 0.0

    def _found(self):
        """Each picture's faces as (when, (faces, width, height)), until the session stops."""
        while not self.stopped.is_set():
            if self.screen:
                try:
                    got = self.finder.get(0.5)
                except (EOFError, OSError):
                    if not self.stopped.is_set():
                        self.send({"type": "error", "text": "The face finder stopped. Press Stop, then start again."})
                    return
                if got:
                    yield got
                continue
            self.woken.wait(0.5)
            self.woken.clear()
            while self.pictures and not self.stopped.is_set():
                when, jpeg = self.pictures.popleft()
                yield when, self.finder.see(jpeg, when) if when > self.newest else None

    def _watch(self):
        for when, got in self._found():
            if got is None or when <= self.newest:
                continue
            faces, w, h = got
            with self.guard:
                for f in faces:                      # a picture already on its way may still have the old number
                    f.id = self.same.get(f.id, f.id)
                self.newest = when
                self.small = {f.id for f in faces if f.box[2] - f.box[0] < SMALL}
                for f in faces:
                    self.first.setdefault(f.id, when)
                    self.looks.setdefault(f.id, deque()).append((when, f.crop))
                    self.last_seen[f.id] = when
                    if f.jumped and f.id == self.lock.face and not self.lock.jumped:
                        self.lock.jump()
                for i in list(self.looks):
                    while self.looks[i] and self.looks[i][0][0] < when - 6:
                        self.looks[i].popleft()
                    if not self.looks[i]:
                        del self.looks[i], self.last_seen[i]
                before = self.lock.state
                self.lock.seen(self.last_seen.get(self.lock.face), when)
                if self.lock.state == "learning" and when - self.last_seen.get(self.lock.face, -9) > (20 if self.screen else 3):
                    self.notice = "That face left before the voice was learned."
                    self.lock.everyone()
                if self.lock.state != before:
                    self.tell()
            self.send({"type": "faces", "t": when, "faces": [
                {"id": f.id, "box": [round(float(v), 4) for v in (f.box[0] / w, f.box[1] / h, f.box[2] / w, f.box[3] / h)],
                 "open": round(f.opening, 3), "small": f.id in self.small} for f in faces]})

    # -- thinking ----------------------------------------------------------------------
    def _think(self):
        checked = 0.0
        while not self.stopped.wait(0.02):
            try:
                with self.guard:
                    face, state = self.lock.face, self.lock.state
                    if self.screen and state == "learning" and self.newest - self.last_seen.get(face, 0) > 0.6:
                        self.lock.left(self.now)
                        state = self.lock.state
                        self.tell()
                if state in ("learning", "following"):
                    self._read_lips(face)
                elif state in ("away", "lost"):
                    self._look_for_them()
                if self.screen:
                    self._keep_lining_up(face, state)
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
        if not self.screen and len(self.levels) < 4 and self._line_up(face):
            return
        hop, window = (max(0.5, 1.4 * self.spent), 2.0) if self.preview else (max(1.0, 1.4 * self.spent), 3.0)
        if self.screen and len(self.levels) < 4 and self.spent > 0.15:
            hop = 0.85                                       # slow computer, delay not yet known: longer pieces leave time to measure it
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
        self._follow_stream(voice, end)
        also, other = self.also, None
        if also is not None:
            got = self._window(also, end, window)
            other = self.models.falcon(*got) if got else np.zeros(len(voice), np.float32)
        self.read_at, self.reads = time.monotonic(), self.reads + 1
        self.spent = 0.7 * self.spent + 0.3 * (self.read_at - begin)
        first = min(CATCH_UP, max(0.5, self._in_view(face, end))) if self.screen else 0.5
        new = min(len(voice) - HOLD, end - self.done) if self.done else int(first * SR)
        with self.guard:
            if self.lock.face != face:
                return
            self.lock.lips(voice[-new:] if self.done else voice, self.now)
            self.tell()
        if self.preview and self.lock.state in ("learning", "following"):
            piece, self.tail = self._piece(voice, new, self.tail)
            self.send(("lips", end - new - HOLD, piece))
            if other is not None and also == self.also:
                piece, self.also_tail = self._piece(other, new, self.also_tail)
                self.send(("second", end - new - HOLD, piece))
        self.done = end

    @staticmethod
    def _piece(voice, new, tail):
        """The newest part of a voice, blended into the part before it. -> the part, and its end for the next blend"""
        piece = voice[-new - HOLD:-HOLD].copy()
        if tail is not None:
            up = np.linspace(0, 1, HOLD, dtype=np.float32)
            piece[:HOLD] = piece[:HOLD] * up + tail * (1 - up)
        return piece, voice[-HOLD:].copy()

    def _follow_stream(self, voice, end):
        """In a call that keeps people apart, find out which of its streams is the chosen person's."""
        parts = {k: r.get(end - SR, end) for k, r in list(self.streams.items())}
        parts = {k: x for k, x in parts.items() if x is not None}
        if len(parts) > 1 and self.tracks.judge(voice[-SR:], parts):
            self.tell()

    def _in_view(self, face, end):
        """Seconds before sample `end` for which this face was in view without a break."""
        with self.guard:
            times = [t for t, _ in self.looks.get(face, ())]
        start = max((b for a, b in zip(times, times[1:]) if b - a > 0.4), default=times[0] if times else self.newest)
        return end / SR + self.lag / FPS - start

    def _keep_lining_up(self, face, state):
        """Screens: measure the picture's delay in small steps between other work, on whoever may be talking, and
        never stop, because the next video can have another delay. Works before anyone is chosen too."""
        if state not in ("learning", "following"):
            return self._measure_delay(face, state)
        behind = lambda: (self.room.end - self.done) / SR
        if len(self.levels) >= 4:
            if time.monotonic() - self.read_at <= 0.05 and behind() <= 0.6 and not self.reads % 2:
                self._measure_delay(face, state)                     # the voice comes first: only just after a piece of it
            self.read_at = 0.0
            return
        # Until the delay is known, the lips may be giving the wrong voice. So use all the time there is before the next
        # piece must be ready: sound plays 2 s late, and a piece takes `spent` to make. A slow computer has no idle time.
        while self.done and behind() < 1.25 - 1.5 * self.spent and self._measure_delay(face, state):
            pass

    def _measure_delay(self, face, state):
        """One small step of it. -> True while there is more to do now"""
        if self.trial is None:
            with self.guard:
                here = [i for i in self._visible() if i not in self.small] or list(self._visible())
                if face in here and state == "following":
                    here = [face]
            if not here or self.room.end - self.lined < (1.2 if len(self.levels) < 4 else 5) * SR:
                return False
            self.turn = getattr(self, "turn", 0) + 1
            who = sorted(here)[self.turn % len(here)]
            got = self._window(who, self._end(who, self.spare), 2.4, 0, self.spare)
            if got is None or np.sqrt((got[0] ** 2).mean()) < 0.002:
                return False
            self.lined = self.room.end
            half = self.lags[self.turn % 2::2]                       # every other delay now, the rest next time
            self.trial = [self.models.falcon.each_lag(*got, self.spare, half), [], half]
        level = next(self.trial[0], None)
        if level is not None:
            self.trial[1].append(level)
            return True
        (_, levels, tried), self.trial = self.trial, None
        if len(levels) < len(tried):                                 # the lip model failed part way
            return False
        levels = np.interp(self.lags, tried, levels)
        if levels.max() <= 0.12:                                     # not talking
            return False
        self.levels = (self.levels + [levels])[-8:]
        if len(self.levels) < 2:
            return True
        # Neighbours count too, and a new delay must be clearly better. In sessions replayed from 20 people the delay was
        # then more than two frames wrong 0.2% of the time.
        v = np.convolve(np.pad(np.mean(self.levels, 0), 2, mode="edge"), np.array([1, 2, 3, 2, 1]) / 9, "valid")
        lag = self.lags[int(v.argmax())]
        if v.max() > (1.05 if len(self.levels) >= 4 else 1.15) * v[self.lags.index(self.lag)]:       # two are a first guess
            with self.guard:
                far, self.lag = abs(lag - self.lag) > 2, lag
                if far and self.lock.face is not None and state in ("learning", "following"):
                    self.lock.relearn()                              # learned from badly misplaced lips
            self.tell()
        return len(self.levels) < 4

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
            if self.screen:                                          # those who were there all along are someone else
                gone = self.last_seen.get(self.lock.face, self.left)
                self.left = gone
                faces = [i for i in faces if self.first[i] > gone - 0.5]
        for face in faces:
            end = self._end(face, self.lag)
            if end - self.tried.get(face, 0) < 1.5 * SR:
                continue
            self.tried[face] = end
            got = self._window(face, end, 2.4 if self.screen else 3.0)
            if got is not None:
                voice = self.models.falcon(*got)
                with self.guard:
                    old = self.lock.face
                    if self.lock.returning(old if self.screen else face, voice, self.now):
                        if self.screen:                              # on the page they keep their number
                            self.finder.rename(face, old)
                            self.same[face] = old
                            self.looks[old] = self.looks.pop(face)
                            self.last_seen[old] = self.last_seen.pop(face)
                        self.done, self.tail = 0, None
                        self.tell()
                        return

    left = 0.0                                                       # when the chosen face was last in view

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
        if kind == "stranger":
            face = self.lock.face
            self.finder.split(face)
            self.looks.pop(face, None), self.last_seen.pop(face, None)
            self.done, self.tail = 0, None
        if kind in ("voice", "refresh") and not self.preview:
            self.send(("voice", voice.sample.copy(), kind == "voice"))

    def tell(self):
        k = self.lock
        self.send({"type": "state", "state": k.state, "face": k.face, "progress": round(k.progress, 2),
                   "voice": k.current.id if k.current else None,
                   "voices": [{"id": v.id, "face": v.face, "seconds": round(len(v.sample) / SR, 1)} for v in k.voices],
                   "small": k.face in self.small, "lining_up": not self.lag_sure and k.state == "learning", "lag_ms": self.lag * 40,
                   "slow_ms": round(self.spent * 1000), "also": self.also, "stream": self.tracks.mine, "notice": self.notice})
        self.notice = None
