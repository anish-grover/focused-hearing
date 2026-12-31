"""Which of a call's separate sounds belongs to the chosen face."""
import numpy as np
import pytest

from focused_hearing.tracks import Tracks

rng = np.random.default_rng(0)


def talk(level=0.05):
    return (rng.normal(size=16000) * level).astype(np.float32)


@pytest.fixture
def call():
    """Two people talking at once, each in a stream of their own, and what the lips gave for the first."""
    a, b = talk(), talk()
    return a, b, a + 0.2 * b


def test_finds_the_stream_only_after_two_agreeing_looks(call):
    a, b, lips = call
    t = Tracks()
    assert not t.judge(lips, {0: b, 1: a, 2: a * 0}) and t.mine is None
    assert t.judge(lips, {0: b, 1: a, 2: a * 0}) and t.mine == 1


def test_one_mixed_sound_is_never_taken_for_one_person(call):
    a, b, lips = call
    t = Tracks()
    for _ in range(9):
        assert not t.judge(lips, {0: a + b, 1: a * 0})
        assert not t.judge(lips, {0: a + b, 1: a + b})                       # the same mix twice is no better
    assert t.mine is None


def test_follows_when_the_call_moves_them_to_another_stream(call):
    a, b, lips = call
    t = Tracks()
    for _ in range(2):
        t.judge(lips, {0: a, 1: b})
    assert t.mine == 0
    for _ in range(2):
        t.judge(lips, {0: b, 1: a})
    assert t.mine == 1


def test_their_silence_keeps_the_stream_but_a_stranger_in_it_is_silenced(call):
    a, b, lips = call
    t = Tracks()
    for _ in range(2):
        t.judge(lips, {0: a, 1: b})
    for _ in range(5):
        assert not t.judge(talk(0.0001), {0: a * 0, 1: b})                    # nobody in their stream: keep it
    assert t.mine == 0
    for _ in range(2):
        assert not t.judge(talk(0.001), {0: b, 1: a * 0})                     # one bad moment must not silence them
    assert t.judge(talk(0.001), {0: b, 1: a * 0}) and t.mine == Tracks.NOBODY


def test_choosing_someone_else_starts_again(call):
    a, b, lips = call
    t = Tracks()
    for _ in range(2):
        t.judge(lips, {0: a, 1: b})
    t.choose()
    assert t.mine is None and t.apart
