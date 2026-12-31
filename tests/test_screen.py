"""A shared screen: faces keep their numbers when tiles move and films cut, and the voice settles doubtful cases."""
import cv2
import numpy as np
import pytest

from focused_hearing.faces import Face, FarFinder, Finder
from focused_hearing.lock import SR, Lock

W, H = 960, 540


def person(seed):
    """A made-up face: a blurry pattern that is steady for each person."""
    x = np.random.default_rng(seed).integers(0, 255, (9, 9, 3), np.uint8)
    return cv2.resize(x, (200, 200), interpolation=cv2.INTER_CUBIC)


def scene(*who):
    """who: (person, x, y), the middle of each. -> picture, faces as Finder.find gives them"""
    picture, faces = np.full((H, W, 3), 40, np.uint8), []
    for p, x, y in who:
        picture[y - 100:y + 100, x - 100:x + 100] = p
        faces.append(Face((x - 50.0, y - 60.0, x + 50.0, y + 60.0), np.float32([x, y]), np.float32([x, y + 25]), 100.0, 40.0, 0.1, sure=True))
    return picture, faces


@pytest.fixture
def finder():
    f = Finder(12, True)
    f.time = 0.0
    yield f
    f.close()


def show(f, *who, times=1):
    for _ in range(times):
        picture, faces = scene(*who)
        out = f.name(faces, picture, f.time)
        f.time += 0.07
    return [x.id for x in out]


ANNA, BEN, CARL = person(1), person(2), person(3)


def test_numbers_follow_tiles_that_swap_places(finder):
    a, b = show(finder, (ANNA, 200, 200), (BEN, 700, 200), times=12)
    assert show(finder, (BEN, 200, 200), (ANNA, 700, 200)) == [b, a]


def test_a_new_person_in_the_same_place_gets_a_new_number(finder):
    a, = show(finder, (ANNA, 200, 200), times=12)
    c, = show(finder, (CARL, 200, 200))
    assert c != a
    assert show(finder, (ANNA, 500, 300)) == [a]                       # and she gets hers back after the cut


def test_a_jump_cut_keeps_the_number_even_beside_someone_alike(finder):
    twin = cv2.addWeighted(ANNA, 0.75, BEN, 0.25, 0)
    a, b = show(finder, (ANNA, 200, 200), (twin, 700, 200), times=12)
    later = cv2.addWeighted(ANNA, 0.62, CARL, 0.38, 0)
    assert show(finder, (later, 215, 210), (twin, 700, 200)) == [a, b]


def test_a_camera_in_the_room_still_goes_by_place_alone():
    f = Finder()
    f.time = 0.0
    a, = show(f, (ANNA, 200, 200), times=3)
    assert show(f, (CARL, 210, 200)) == [a]
    f.close()


def test_splitting_off_a_stranger_leaves_the_old_looks_alone(finder):
    a, = show(finder, (ANNA, 200, 200), times=12)
    near = cv2.addWeighted(ANNA, 0.62, CARL, 0.38, 0)                   # someone rather like her, after a cut
    assert show(finder, (near, 200, 200), times=12) == [a]
    finder.split(a)
    s, = show(finder, (near, 200, 200))
    assert s != a and show(finder, (ANNA, 600, 300)) == [a]


def prints(x):
    return {1: np.array([1.0, 0]), 2: np.array([0.6, 0.8])}[int(round(float(np.median(np.abs(x))) * 10))]


def say(who, seconds=1.0):
    return np.full(int(seconds * SR), who / 10, np.float32)


def following():
    events = []
    k = Lock(prints, lambda kind, voice: events.append(kind))
    k.choose(1)
    for t in range(4):
        k.lips(say(1), t)
    assert k.state == "following"
    return k, events


def test_after_a_jump_another_voice_means_another_person():
    k, events = following()
    k.jump()
    for t in range(4):
        k.lips(say(2), t)
    assert k.state == "away" and "stranger" in events and prints(say(1)) @ k.current.print > 0.99


def test_after_a_jump_the_same_voice_settles_it():
    k, events = following()
    k.jump()
    k.lips(say(1), 5), k.lips(say(1), 6)
    assert k.state == "following" and not k.jumped and "stranger" not in events


def test_a_face_lost_early_is_known_from_one_second():
    k = Lock(prints)
    k.choose(1)
    k.lips(say(1), 0)
    k.left(1)
    assert k.state == "away" and k.current
    assert k.returning(1, say(1, 2.0), 3) and k.state == "following"


def test_the_finder_in_its_own_process_answers_in_order():
    f = FarFinder()
    jpeg = cv2.imencode(".jpg", scene((ANNA, 300, 250))[0])[1].tobytes()
    try:
        f.put(b"not a picture", 0.0)
        assert f.get(10) == (0.0, None)
        for k in (1, 2):
            f.put(jpeg, float(k))
        got = [f.get(10), f.get(10)]
        assert [when for when, _ in got] == [1.0, 2.0] and got[0][1][1:] == (W, H)
    finally:
        f.close()
    assert not f.process.is_alive()
