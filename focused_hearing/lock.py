"""Staying locked on to one voice. Only rules here: no camera, no models, so every rule can be tested.

    everyone   nobody is chosen; you hear the room
    learning   a face is chosen; collecting two seconds of that voice
    following  the voice is known and the face is in view
    away       the face left; the voice is followed by sound alone
    lost       the sound no longer matches the voice; the app says so

Scores are judged against each person's own usual score. Two different people can match at 0.84, so one
threshold for everyone does not work.
"""
from dataclasses import dataclass, field

import numpy as np

from .prints import SR, match, voiced

LEARN = 2.0            # seconds of speech needed to learn a voice
KEEP = 4.0             # seconds of the newest speech kept as the voice sample
GONE = 0.4             # seconds unseen before the face counts as gone
REJECT = 0.15          # a new sample this far below the usual match is not used
WRONG = 3              # rejected samples in a row, agreeing with each other, that replace the voice
LOST_BY, LOST_AFTER = 0.10, 3
RETURN = 0.88          # match needed to recognise the same person coming back
MOST = 4               # voices kept
JUMPED = 2             # the same, when the picture has just jumped: then the face is someone else's
LITTLE = 0.5           # less speech than this says nothing about who it is


@dataclass
class Voice:
    id: int
    face: int
    print: np.ndarray
    sample: np.ndarray
    usual: float = None         # usual match of what the lips give
    heard: float = None         # usual match of what the ear plays
    fresh: float = 0.0
    rejected: list = field(default_factory=list)


def _unit(x):
    return x / (np.linalg.norm(x) + 1e-9)


class Lock:
    def __init__(self, prints, changed=None):
        """prints: sound -> 256 numbers. changed(kind, voice): kind is "voice" (use this sample now),
        "refresh" (same person, newer sample) or "state"."""
        self.prints, self.changed = prints, changed or (lambda kind, voice: None)
        self.voices, self.current, self.next = [], None, 1
        self.face, self.state, self.buffer, self.misses = None, "everyone", np.zeros(0, np.float32), 0
        self.jumped = False                 # the picture jumped, and the voice has not confirmed this face since

    # -- what the user does -----------------------------------------------------------
    def everyone(self):
        self.face = self.current = None
        self._to("everyone")

    def choose(self, face):
        """A face was clicked. If we know that voice already, the switch is instant."""
        self.face, self.buffer, self.misses, self.jumped = face, np.zeros(0, np.float32), 0, False
        self.current = next((v for v in self.voices if v.face == face), None)
        if self.current:
            self._to("following"), self.changed("voice", self.current)
        else:
            self._to("learning", always=True)

    def choose_voice(self, voice_id, visible=()):
        v = next((v for v in self.voices if v.id == voice_id), None)
        if v:
            self.current, self.face, self.misses = v, v.face, 0
            self._to("following" if v.face in visible else "away"), self.changed("voice", v)

    def relearn(self):
        """What we learned for the chosen face cannot be trusted: drop it and learn again."""
        if self.face is not None:
            self.voices = [v for v in self.voices if v.face != self.face]
            self.choose(self.face)

    def forget(self, voice_id):
        gone = [v for v in self.voices if v.id == voice_id]
        self.voices = [v for v in self.voices if v.id != voice_id]
        if self.current in gone:
            self.everyone()

    @property
    def progress(self):
        return 1.0 if self.current else min(1.0, len(self.buffer) / SR / LEARN)

    # -- what the camera and models say -------------------------------------------------
    def seen(self, last_seen, now):
        """last_seen: seconds at which the chosen face was last in view, or None."""
        if self.state in ("following", "away", "lost") and self.current:
            here = last_seen is not None and now - last_seen <= GONE
            if here and self.state != "following":
                self.misses = 0
                self._to("following")
            elif not here and self.state == "following":
                self._to("away")

    def lips(self, sound, now):
        """New sound of the chosen person, made by the lip model."""
        said = voiced(sound)
        if self.state == "learning":
            self.buffer = np.concatenate([self.buffer, said])[-int(KEEP * SR):]
            if len(self.buffer) >= LEARN * SR:
                self._learn(self.prints(self.buffer), now)
            return
        v = self.current
        if self.state != "following" or not v:
            return
        self.buffer = np.concatenate([self.buffer, said])[-int(KEEP * SR):]
        if len(said) < LITTLE * SR or len(self.buffer) < LEARN * SR:       # silence never breaks a lock
            return
        newest = self.buffer[-int(LEARN * SR):]
        p = self.prints(newest)
        m = match(p, v.print)
        if v.usual is None or m >= v.usual - REJECT:
            v.rejected, self.jumped = [], False
            v.usual = m if v.usual is None else 0.9 * v.usual + 0.1 * m
            v.print = _unit(0.9 * v.print + 0.1 * p)
            v.sample = self.buffer.copy()
            v.fresh = now
            self.changed("refresh", v)
            return
        v.rejected = (v.rejected + [(p, newest)])[-WRONG:]
        agree = all(match(a[0], b[0]) >= v.usual - REJECT for a in v.rejected for b in v.rejected)
        if self.jumped and len(v.rejected) >= JUMPED and agree:
            v.rejected, self.jumped, self.buffer = [], False, self.buffer[:0]
            self._to("away"), self.changed("stranger", v)
        elif len(v.rejected) == WRONG and agree:                             # we had learned the wrong voice
            v.print, v.sample = _unit(sum(r[0] for r in v.rejected)), newest.copy()
            v.usual = v.heard = None
            v.rejected, v.fresh, self.buffer = [], now, newest.copy()
            self.changed("voice", v)
        else:
            self.buffer = self.buffer[:-len(said)] if len(said) < len(self.buffer) else self.buffer[:0]

    def jump(self):
        """The film cut or the tiles moved. The face looks like them; only their voice can confirm it."""
        if self.state == "following":
            self.jumped, self.buffer = True, self.buffer[:0]
            if self.current:
                self.current.rejected = []

    def left(self, now):
        """The face went before two seconds were heard. One second is enough to know them if they come back."""
        if self.state == "learning" and len(self.buffer) >= SR:
            self._learn(self.prints(self.buffer), now)
            self._to("away")

    def played(self, sound):
        """What the ear played: is it still that person?"""
        v, said = self.current, voiced(sound)
        if not v or self.state not in ("following", "away", "lost") or len(said) < 1.2 * SR:
            return None
        m = match(self.prints(said), v.print)
        if v.heard is None:
            v.heard = m
        if m >= v.heard - LOST_BY:
            v.heard, self.misses = 0.9 * v.heard + 0.1 * m, 0
            if self.state == "lost":
                self._to("away")
        else:
            self.misses += 1
            if self.misses >= LOST_AFTER and self.state == "away":           # with the face in view, lips repair it
                self._to("lost")
        return m

    def returning(self, face, sound, now):
        """Someone new came into view while the chosen face is gone. Is it the same person?"""
        said, v = voiced(sound), self.current
        if not v or self.state not in ("away", "lost") or len(said) < 1.6 * SR:
            return False
        if match(self.prints(said), v.print) < RETURN:
            return False
        v.face = self.face = face
        v.sample, v.fresh, self.buffer, self.misses = said[-int(KEEP * SR):].copy(), now, said[-int(KEEP * SR):].copy(), 0
        self._to("following"), self.changed("voice", v)
        return True

    # ----------------------------------------------------------------------------------
    def _learn(self, p, now):
        v = Voice(self.next, self.face, p, self.buffer.copy(), fresh=now)
        self.next += 1
        self.voices = (self.voices + [v])[-MOST:]
        self.current = v
        self._to("following"), self.changed("voice", v)

    def _to(self, state, always=False):
        if state != self.state or always:
            self.state = state
            self.changed("state", self.current)
