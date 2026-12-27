"""The lock rules, with made-up voices: each "voice" is a constant level that the fake print turns into a direction."""
import numpy as np
import pytest

from focused_hearing.lock import Lock, SR

ANNA, BEN, LIKE_ANNA = 0.1, 0.2, 0.3


def prints(x):
    """Anna and Ben are far apart (match 0.6). LIKE_ANNA matches her at 0.8, like two similar real voices."""
    level = float(np.median(np.abs(x)))
    kind = min((ANNA, BEN, LIKE_ANNA), key=lambda k: abs(k - level))
    return {ANNA: np.array([1.0, 0, 0]), BEN: np.array([0.6, 0.8, 0]), LIKE_ANNA: np.array([0.8, 0, 0.6])}[kind]


def say(who, seconds=1.0):
    return np.full(int(seconds * SR), who, np.float32)


@pytest.fixture
def lock():
    events = []
    k = Lock(prints, lambda kind, voice: events.append(kind))
    k.events = events
    return k


def learned(k, face=1, who=ANNA):
    k.choose(face)
    k.lips(say(who), 0)
    assert k.state == "learning" and k.progress == pytest.approx(0.5)
    k.lips(say(who), 1)
    assert k.state == "following"
    return k.current


def test_learns_after_two_seconds_of_speech_and_not_from_silence(lock):
    lock.choose(1)
    for t in range(5):
        lock.lips(np.zeros(SR, np.float32), t)
    assert lock.state == "learning" and lock.progress == 0
    learned(lock)
    assert lock.events.count("voice") == 1


def test_silence_never_breaks_the_lock(lock):
    v = learned(lock)
    for t in range(60):
        lock.seen(t, t)
        lock.lips(np.zeros(SR, np.float32), t)
        lock.played(np.zeros(3 * SR, np.float32))
    assert lock.state == "following" and lock.current is v


def test_keeps_following_when_the_face_leaves_and_returns(lock):
    v = learned(lock)
    lock.seen(10.0, 10.3)
    assert lock.state == "following"
    lock.seen(10.0, 10.5)
    assert lock.state == "away" and lock.current is v
    lock.seen(20.0, 20.0)
    assert lock.state == "following"


def test_one_wrong_sample_is_ignored_but_three_that_agree_replace_the_voice(lock):
    v = learned(lock)
    lock.lips(say(ANNA), 2)
    before = v.sample.copy()
    for t in range(2):
        lock.lips(say(BEN, 2), 3 + t)
    assert np.array_equal(v.sample, before) and lock.events.count("voice") == 1
    lock.lips(say(ANNA, 2), 6)
    assert not v.rejected
    for t in range(3):
        lock.lips(say(BEN, 2), 7 + t)
    assert lock.events.count("voice") == 2 and np.median(v.sample) == pytest.approx(BEN)


def test_says_so_when_the_sound_is_no_longer_that_person(lock):
    learned(lock)
    lock.played(say(ANNA, 3))
    lock.seen(None, 9)
    for _ in range(2):
        lock.played(say(BEN, 3))
    assert lock.state == "away"
    lock.played(say(BEN, 3))
    assert lock.state == "lost"
    lock.played(say(ANNA, 3))
    assert lock.state == "away"


def test_only_the_same_person_is_taken_back(lock):
    learned(lock)
    lock.seen(None, 9)
    assert not lock.returning(7, say(LIKE_ANNA, 3), 10)
    assert lock.returning(8, say(ANNA, 3), 11) and lock.face == 8 and lock.state == "following"


def test_a_known_voice_is_instant_and_only_four_are_kept(lock):
    for face in range(1, 7):
        learned(lock, face)
    assert [v.face for v in lock.voices] == [3, 4, 5, 6]
    lock.events.clear()
    lock.choose(4)
    assert lock.state == "following" and "voice" in lock.events


def test_everyone_works_from_every_state(lock):
    for prepare in (lambda: lock.choose(1), lambda: learned(lock), lambda: lock.seen(None, 99)):
        prepare()
        lock.everyone()
        assert lock.state == "everyone" and lock.current is None
