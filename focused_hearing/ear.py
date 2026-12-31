"""The fast loop: every 10 ms of room sound goes in, 10 ms of what you should hear comes out.

It never waits for the camera. If a step fails, the room plays for that moment, so there is never a gap.
"""
import json
import os
from pathlib import Path

import numpy as np

SR, HOP = 16000, 160
HOME = Path(os.environ.get("FH_HOME", Path.home() / ".focused-hearing"))
MODEL = HOME / "follower"                                      # one you installed yourself comes first
BUILT_IN = Path(__file__).parent / "assets" / "follower"        # the one that comes with the app


def complete(folder):
    return all((Path(folder) / f).exists() for f in ("learn.onnx", "follow.onnx", "follower.json"))


def model_folder(folder=None):
    """The folder asked for, or else your own model, or else the built-in one."""
    return Path(folder) if folder else MODEL if complete(MODEL) else BUILT_IN


def installed(folder=None):
    return complete(model_folder(folder))


class Follower:
    """The trained sound-only model, as exported by train/train.py."""

    def __init__(self, folder=None):
        import onnxruntime as ort
        folder, o = model_folder(folder), ort.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1                 # steady timing beats raw speed here
        o.add_session_config_entry("session.intra_op.allow_spinning", "0")
        run = lambda f: ort.InferenceSession(str(folder / f), o, providers=["CPUExecutionProvider"])
        self.info = json.loads((folder / "follower.json").read_text())
        self._learn, self._follow, self.size = run("learn.onnx"), run("follow.onnx"), self.info["state"]

    def learn(self, voice):
        return self._learn.run(None, {"voice": np.asarray(voice, np.float32)[None]})[0]

    def step(self, chunk, memory, state):
        voice, state = self._follow.run(None, {"chunk": chunk[None], "memory": memory, "state": state})
        return voice[0], state

    def start(self):
        return np.zeros((1, self.size), np.float32)


def limit(x, top=0.89):
    """Leave quiet sound alone and bend anything above `top` so it can never exceed full scale."""
    over = np.abs(x) > top
    if over.any():
        x = x.copy()
        x[over] = np.sign(x[over]) * (top + (1 - top) * np.tanh((np.abs(x[over]) - top) / (1 - top)))
    return x


class Ear:
    """Mixes the chosen voice with as much of the room as the user wants."""

    def __init__(self, model=None):
        self.model, self.memory = model, None
        self.state = model.start() if model else None
        self.room = 0.0                    # how much of the room to leave in while focused
        self.volume = 1.0
        self.focus, self.want = 0.0, 0.0   # 0 = everyone, 1 = only the chosen voice
        self.last = np.zeros(HOP, np.float32)
        self.steps = self.failed = 0
        self.voice = np.zeros(HOP, np.float32)

    def hear(self, memory, new_person=True):
        """Start following this voice. Safe to call from another thread."""
        if new_person or self.memory is None:
            self.state = self.model.start()
        self.memory, self.want = memory, 1.0

    def everyone(self):
        self.want = 0.0

    def __call__(self, chunk):
        chunk = np.asarray(chunk, np.float32)
        room, self.last = self.last, chunk.copy()        # the model runs 10 ms behind, so the room does too
        voice = room
        if self.memory is not None and (self.want or self.focus):
            self.steps += 1
            try:
                got, state = self.model.step(chunk, self.memory, self.state)
                if not np.isfinite(got).all():
                    raise FloatingPointError
                voice, self.state = got, state
            except Exception:
                self.failed += 1
                self.state = self.model.start()
        self.voice = voice
        begin, self.focus = self.focus, self.focus + np.clip(self.want - self.focus, -1 / 3, 1 / 3)      # 30 ms fade
        f = np.linspace(begin, self.focus, HOP, dtype=np.float32)
        return limit((voice * f + room * (1 - f + f * self.room)) * self.volume).astype(np.float32)


class Preview:
    """Plays the lip model's own output while no sound-only model is installed.

    That output arrives about a second late, so everything is played that much later. It shows what the product
    does; it is not good enough to wear.
    """

    def __init__(self, delay=1.6):
        n = 8 * SR
        self.rooms, self.voices, self.have, self.n = (np.zeros(n, np.float32), np.zeros(n, np.float32),
                                                     np.zeros(n, bool), n)
        self.at, self.delay, self.want, self.focus, self.room, self.volume = 0, int(delay * SR), 0.0, 0.0, 0.0, 1.0

    def add(self, start, voice):
        i = np.arange(start, start + len(voice))
        i, voice = i[i > self.at - self.n // 2], voice[i > self.at - self.n // 2]
        self.voices[i % self.n], self.have[i % self.n] = voice, True

    def everyone(self):
        self.want = 0.0

    def __call__(self, chunk):
        now = np.arange(self.at, self.at + len(chunk)) % self.n
        self.rooms[now], self.have[(now + self.n // 2) % self.n] = chunk, False
        then = (now - self.delay) % self.n
        self.at += len(chunk)
        begin, self.focus = self.focus, self.focus + np.clip(self.want - self.focus, -1 / 3, 1 / 3)
        f = np.linspace(begin, self.focus, len(chunk), dtype=np.float32)
        late = np.where(self.have[then], self.voices[then], 0) + self.rooms[then] * self.room
        return limit((late * f + chunk * (1 - f)) * self.volume).astype(np.float32)
