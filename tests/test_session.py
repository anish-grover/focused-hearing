"""The listening session with a stand-in lip model: a second voice, and measuring the delay on a slow computer."""
import time
from collections import deque

import numpy as np
import pytest

import focused_hearing.live as live

SR = 16000


class Lips:
    """Gives the sound back at the brightness of the face, as slowly as we like."""

    def __init__(self, seconds):
        self.seconds, self.tried = seconds, 0

    def __call__(self, sound, crops):
        time.sleep(self.seconds)
        return np.asarray(sound) * float(crops.mean() / 255)

    def each_lag(self, sound, crops, spare, lags):
        for lag in lags:
            time.sleep(self.seconds * 0.7)
            self.tried += 1
            yield 0.9 if lag == 2 else 0.4


class NoFinder:
    def get(self, wait):
        time.sleep(wait)

    def close(self):
        pass


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(live, "FarFinder", NoFinder)

    def go(seconds, slow, orders):
        lips, out = Lips(slow), []
        models = type("Models", (), {"falcon": lips, "prints": staticmethod(lambda x: np.ones(256) / 16)})
        s, noise, n, begin = live.Session(models, out.append, True, "call"), np.random.default_rng(0), 0, time.monotonic()
        try:
            while n < seconds * SR:
                s.sound(n, (noise.normal(size=1600) * 0.05).astype(np.float32))
                n += 1600
                with s.guard:
                    s.newest = s.now
                    for i, v in ((1, 200), (2, 100)):
                        s.looks.setdefault(i, deque()).append((s.now, np.full((96, 96), v, np.uint8)))
                        s.last_seen[i] = s.now
                        s.first.setdefault(i, 0)
                for at in [t for t in orders if n == int(t * SR)]:
                    s.order(orders[at])
                time.sleep(max(0, begin + n / SR - time.monotonic()))
        finally:
            s.close()
        return s, out
    return go


def test_two_people_come_as_two_voices_for_the_same_moments(run):
    _, out = run(6, 0.02, {2.5: {"type": "choose", "face": 1}, 4: {"type": "also", "face": 2}})
    first = {m[1]: m[2] for m in out if isinstance(m, tuple) and m[0] == "lips"}
    second = {m[1]: m[2] for m in out if isinstance(m, tuple) and m[0] == "second"}
    assert len(second) >= 2 and set(second) <= set(first)
    k = max(second)
    assert np.abs(second[k]).mean() == pytest.approx(np.abs(first[k]).mean() / 2, rel=0.05)


def test_a_slow_computer_still_measures_the_delay_while_listening(run):
    s, out = run(14, 0.3, {2.5: {"type": "choose", "face": 1}})
    assert len(s.levels) >= 2 and abs(s.lag - 2) <= 1
