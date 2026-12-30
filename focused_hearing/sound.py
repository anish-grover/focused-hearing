"""The fast loop on this computer's sound card, in its own process so nothing else can interrupt it.

    python -m focused_hearing.sound --measure      delay from microphone to earphones, with a loopback cable
    python -m focused_hearing.sound --speed        time the installed model takes for each 10 ms step
"""
import argparse
import gc
import multiprocessing as mp
import threading
import time

import numpy as np

from .ear import HOP, SR, Ear, Follower, Preview, installed


def _devices(sd, mic, out):
    return (None if mic in (None, "") else int(mic), None if out in (None, "") else int(out))


def run(pipe, mic=None, out=None, model=None, preview=False):
    """Runs in the child process. Sends ("sound", index, room, played); takes orders from the page.
    preview: play the lip model's own output, even if a voice follower is installed."""
    import sounddevice as sd
    gc.disable()
    follower = Follower(model) if installed(model) and not preview else None
    ear = Ear(follower) if follower else Preview()
    box, stop, times = [], threading.Event(), []
    late = [0]

    def callback(data, output, frames, when, status):
        begin = time.perf_counter()
        late[0] += bool(status)
        x = data[:, 0].copy()
        y = ear(x)
        output[:] = y[:, None]
        box.append((x, ear.voice if follower else None))
        times.append(time.perf_counter() - begin)

    def orders():
        while not stop.is_set():
            try:
                kind, *rest = pipe.recv()
            except (EOFError, OSError):
                break
            if kind == "stop":
                break
            elif kind == "voice" and follower:
                ear.hear(follower.learn(rest[0]), rest[1])
            elif kind == "lips" and not follower:
                ear.want = 1.0
                ear.add(*rest)
            elif kind == "everyone":
                ear.everyone()
            elif kind == "mix":
                ear.room, ear.volume = rest
        stop.set()

    threading.Thread(target=orders, daemon=True).start()
    try:
        with sd.Stream(samplerate=SR, blocksize=HOP, channels=(1, 2), dtype="float32", latency="low",
                       device=_devices(sd, mic, out), callback=callback) as stream:
            card = sum(stream.latency) * 1000
            pipe.send(("ready", bool(follower), card))
            index = 0
            while not stop.wait(0.05):
                n = len(box)
                if not n:
                    continue
                part, spent = box[:n], times[:len(times)]
                del box[:n], times[:len(spent)]
                room = np.concatenate([a for a, _ in part])
                played = np.concatenate([b for _, b in part]) if follower else None
                pipe.send(("sound", index, room, played, max(spent) * 1000, late[0]))
                index += len(room)
    except Exception as e:
        try:
            pipe.send(("error", str(e)))
        except OSError:
            pass


class Card:
    """The page's side of the sound process."""

    def __init__(self, on_message, mic=None, out=None, model=None, preview=False):
        ours, theirs = mp.get_context("spawn").Pipe()
        self.pipe, self.lock = ours, threading.Lock()
        self.process = mp.get_context("spawn").Process(target=run, args=(theirs, mic, out, model, preview), daemon=True)
        self.process.start()
        theirs.close()
        threading.Thread(target=self._read, args=(on_message,), daemon=True).start()

    def _read(self, on_message):
        try:
            while True:
                on_message(self.pipe.recv())
        except (EOFError, OSError):
            on_message(("closed",))

    def send(self, *message):
        with self.lock:
            try:
                self.pipe.send(message)
            except (OSError, ValueError):
                pass

    def close(self):
        self.send("stop")
        self.process.join(2)
        if self.process.is_alive():
            self.process.terminate()


def speed(folder=None, seconds=5):
    """Milliseconds per 10 ms step: typical, and worst 1 in 100."""
    f = Follower(folder)
    memory, state = f.learn(np.random.randn(3 * SR).astype(np.float32) * 0.05), f.start()
    x, spent = np.random.randn(int(seconds * 100), HOP).astype(np.float32) * 0.05, []
    for chunk in x:
        t = time.perf_counter()
        _, state = f.step(chunk, memory, state)
        spent.append((time.perf_counter() - t) * 1000)
    return float(np.median(spent)), float(np.percentile(spent, 99))


def measure(mic=None, out=None):
    """Play clicks and time their return through the whole chain. Connect earphone output to microphone input."""
    import sounddevice as sd
    model = Follower() if installed() else None
    ear, rng = Ear(model), np.random.default_rng(0)
    if model:
        ear.hear(model.learn(rng.normal(0, 0.05, 3 * SR).astype(np.float32)))
        ear.room = 1.0                                    # let the click through whatever the model does
    n, click = 4 * SR, np.zeros(4 * SR, np.float32)
    for k in range(6):
        click[int((0.5 + 0.5 * k) * SR)] = 0.9
    heard, at = np.zeros(n, np.float32), [0]

    def callback(data, output, frames, when, status):
        i = at[0]
        ear(data[:, 0])                                   # do the real work, so its time counts
        output[:] = click[i:i + frames, None] if i + frames <= n else 0
        if i + frames <= n:
            heard[i:i + frames] = data[:, 0]
        at[0] += frames
    with sd.Stream(samplerate=SR, blocksize=HOP, channels=(1, 2), dtype="float32", latency="low",
                   device=_devices(sd, mic, out), callback=callback):
        time.sleep(4.4)
    gaps = []
    for i in np.flatnonzero(click):
        part = np.abs(heard[i:i + SR // 2])
        if len(part) and part.max() > 0.02 and part.max() > 8 * np.median(part):
            gaps.append(int(part.argmax()) / SR * 1000)
    if len(gaps) < 3:
        return None
    return float(np.median(gaps)) + (10 if model else 0)  # plus the 10 ms the model holds back


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--measure", action="store_true")
    p.add_argument("--speed", action="store_true")
    p.add_argument("--mic"), p.add_argument("--out")
    a = p.parse_args()
    if a.speed:
        if not installed():
            raise SystemExit("The built-in model is missing. Install the app again.")
        print("%.1f ms typical, %.1f ms worst 1 in 100. The limit is 10 ms; the target is 4 ms." % speed())
    elif a.measure:
        ms = measure(a.mic, a.out)
        print("No clicks came back. Join the earphone output to the microphone input with a cable." if ms is None else
              f"{ms:.0f} ms from microphone to earphones" + ("" if installed() else " (sound card only: no model installed)"))
    else:
        import sounddevice as sd
        print(sd.query_devices())


if __name__ == "__main__":
    main()
