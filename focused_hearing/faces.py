"""Find faces, follow each one from picture to picture, and cut out the mouth for the lip model.

YuNet (OpenCV, MIT) finds faces, including small ones across a table. MediaPipe's Face Landmarker (Apache 2.0)
then marks the lips of each. If it cannot (a hand or microphone in the way), YuNet's mouth corners are used.
"""
import multiprocessing as mp
import queue
import sys
import threading
import types
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

ASSETS = Path(__file__).parent / "assets"
CROP = 96
LEFT, RIGHT, NOSE, CHEEK_L, CHEEK_R, LIP_TOP, LIP_BOTTOM = 61, 291, 1, 234, 454, 13, 14
GONE, FORGET = 0.4, 1.5          # seconds unseen before a face counts as gone; before its number is retired
SMALL = 50                       # pixels across: below this, lip reading gets unreliable
# On screens, faces jump: tiles move and videos change shot. From one picture to the next the same face and what is
# around it match at 0.93 or more in 99 of 100 cases; two people in like clips stay under 0.89 in 99 of 100.
# A jump cut: someone in the same place who looks far more like that person did than like anyone else.
SAME, KNOWN, CLEAR, BEFORE, FAR_MORE = 0.85, 0.92, 0.03, 0.75, 0.1


def _load_mediapipe():
    """MediaPipe also loads the sound system. We do not use that part, and it fails on computers without sound."""
    try:
        import sounddevice  # noqa: F401
    except Exception:
        sys.modules["sounddevice"] = types.ModuleType("sounddevice")
        try:
            import mediapipe.tasks.python  # noqa: F401
        finally:
            del sys.modules["sounddevice"]


@dataclass
class Face:
    """One face in one picture. Positions are in pixels."""
    box: tuple                   # left, top, right, bottom
    nose: np.ndarray
    mouth: np.ndarray            # middle of the mouth
    width: float                 # cheek to cheek
    mouth_width: float
    opening: float               # gap between the lips, as a share of face width
    id: int = -1
    crop: np.ndarray = None      # 96 x 96 gray mouth picture
    sure: bool = False           # both models agree that this is a face
    row: np.ndarray = None       # what YuNet said
    jumped: bool = False         # screens only: the picture jumped here, so this number is a good guess


@dataclass
class Track:
    id: int
    nose: np.ndarray
    width: float
    seen: float
    first: float
    count: int = 0
    sure: int = 0
    scales: deque = field(default_factory=lambda: deque(maxlen=50))
    look: np.ndarray = None      # screens only: the face and what is around it, very small
    jumped: list = None          # looks kept since the last jump, in case it was someone else


class Finder:
    """Gives every face in every picture a steady number. One Finder per video or live session."""

    def __init__(self, most=4, screen=False):
        """screen: pictures come from a video call or an edited video, not from a camera in the room."""
        _load_mediapipe()
        from mediapipe.tasks import python as tasks
        from mediapipe.tasks.python import vision
        self.options = vision.FaceLandmarkerOptions(
            base_options=tasks.BaseOptions(model_asset_buffer=(ASSETS / "face_landmarker.task").read_bytes()),
            running_mode=vision.RunningMode.IMAGE, num_faces=1)
        self.make, self.own, self.models = vision.FaceLandmarker.create_from_options, threading.local(), []
        self.most, self.tracks, self.next, self.lock, self.before = most, {}, 1, threading.Lock(), None
        self.screen, self.known = screen, {}                 # known: number -> how that face has looked
        self.last, self.since = [], 0                        # faces and looks of the last picture; pictures since a search
        self.pool = ThreadPoolExecutor(3) if screen else None

    def close(self):
        if self.pool:
            self.pool.shutdown()
        with self.lock:
            for m in self.models:
                m.close()
            self.models = None

    def _mine(self):
        """Each thread gets its own copies of the two models."""
        if not hasattr(self.own, "model"):
            with self.lock:
                if self.models is None:
                    return False
                self.own.model = self.make(self.options)
                self.models.append(self.own.model)
            self.own.detector = cv2.FaceDetectorYN.create(str(ASSETS / "yunet.onnx"), "", (320, 320), 0.7, 0.3, 50)
        return self.models is not None

    def __call__(self, picture, when):
        """picture (height, width, RGB) at `when` seconds -> list of Face."""
        return self.name(self.find(picture), picture, when)

    def find(self, picture):
        """Faces without numbers. Does not depend on other pictures, so threads can share the work."""
        if not self._mine():
            return []
        found = self._again(picture) if self.screen else None
        if found is None:
            found = self._detect(picture)
        one = lambda r: self._mine() and self.look(picture, r)
        faces = list(self.pool.map(one, found)) if self.pool and len(found) > 1 else [one(r) for r in found]
        for r, f in zip(found, faces):
            if f:
                f.row = r
        return [f for f in faces if f]

    def _again(self, picture):
        """Screens: between searches, look where the faces just were. None: time to search the whole picture."""
        self.since += 1
        last = self.last
        if not last or self.since > 3 or any(not f.sure or alike(around(picture, f.box), look) < 0.95 for f, look in last):
            return None                                       # not sure, or it moved, or someone else is there
        return [f.row for f, _ in last]

    def _detect(self, picture):
        self.since = 0
        h, w = picture.shape[:2]
        scale = min(1.0, 960 / max(h, w))
        small = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else picture
        self.own.detector.setInputSize((small.shape[1], small.shape[0]))
        found = self.own.detector.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))[1]
        found = [] if found is None else sorted(found[:, :14] / scale, key=lambda r: -r[2])
        return [r for r in found[:self.most] if r[2] >= 28]                              # smaller: lips cannot be read

    def cut(self, picture):
        """True when the film jumps to another shot: everyone gets a new number."""
        now = cv2.resize(cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32)
        jump = self.before is not None and np.abs(now - self.before).mean() > 28
        self.before = now
        if jump:
            self.tracks.clear()
        return jump

    def look(self, picture, r):
        """r is one YuNet row: box, then eyes, nose and mouth corners."""
        import mediapipe as mp
        x, y, w, h = r[:4]
        corner_a, corner_b, nose = r[10:12], r[12:14], r[8:10]
        side = max(w, h) * 1.7
        left, top = max(0, int(x + w / 2 - side / 2)), max(0, int(y + h / 2 - side / 2))
        part = picture[top:int(top + side), left:int(left + side)]
        if min(part.shape[:2]) < 16:
            return None
        grow = max(1.0, 256 / max(part.shape[:2]))
        big = cv2.resize(part, None, fx=grow, fy=grow, interpolation=cv2.INTER_LINEAR) if grow > 1 else part
        marks = self.own.model.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(big))).face_landmarks
        box = (float(x), float(y), float(x + w), float(y + h))
        if marks:
            p = np.array([[m.x * part.shape[1] + left, m.y * part.shape[0] + top] for m in marks[0]], np.float32)
            wide, lips = float(np.hypot(*(p[CHEEK_L] - p[CHEEK_R]))), float(np.hypot(*(p[LEFT] - p[RIGHT])))
            if np.hypot(*(p[NOSE] - nose)) < 0.5 * w and wide > 1:
                return Face(box, p[NOSE], (p[LEFT] + p[RIGHT]) / 2, wide, lips,
                            float(np.hypot(*(p[LIP_TOP] - p[LIP_BOTTOM])) / wide), sure=True)
        return Face(box, nose, (corner_a + corner_b) / 2, float(w), float(np.hypot(*(corner_a - corner_b))), 0.0)

    def name(self, faces, picture, when):
        for i in [i for i, t in self.tracks.items() if when - t.seen > FORGET]:
            del self.tracks[i]
        looks = [around(picture, f.box) if self.screen else None for f in faces]
        pairs = sorted((np.hypot(*(f.nose - t.nose)) / t.width, a, t.id) for a, f in enumerate(faces)
                       for t in self.tracks.values() if 0.55 < f.width / t.width < 1.8)
        taken = set()
        for jumps in (False, True) if self.screen else (False,):      # those who plainly stayed are no rivals after a cut
            for far, a, i in pairs:                                   # nearest first
                if far < 0.75 and faces[a].id < 0 and i not in taken and (
                        not self.screen or (self._who(looks[a], BEFORE, FAR_MORE, taken) == i if jumps
                                            else alike(looks[a], self.tracks[i].look) > SAME)):
                    faces[a].id, faces[a].jumped = i, jumps
                    taken.add(i)
        if self.screen:
            self._remember(faces, looks, taken)
        for f, look in zip(faces, looks):
            if f.id < 0:
                f.id, self.next = self.next, self.next + 1
            if f.id not in self.tracks:
                self.tracks[f.id] = Track(f.id, f.nose, f.width, when, when)
            t = self.tracks[f.id]
            t.look = look
            if f.jumped:
                t.jumped = []
            if self.screen and t.count % 5 == 0:
                known = self.known.setdefault(f.id, deque(maxlen=20))
                if all(alike(look, k) < 0.97 for k in known):                             # only new looks are worth keeping
                    known.append(look)
                    if t.jumped is not None:
                        t.jumped.append(look)
            t.nose, t.width, t.seen, t.count = f.nose, f.width, when, t.count + 1
            t.sure += f.sure
            t.scales.append(np.clip(2.13 * f.mouth_width / f.width, 0.45, 1.1))
            side = max(8.0, f.width * float(np.median(t.scales)))
            x, y = (max(0, int(m - 1.5 * side) - 2) for m in f.mouth)                    # gray only where it is needed
            part = picture[y:int(f.mouth[1] + 1.5 * side) + 3, x:int(f.mouth[0] + 1.5 * side) + 3]
            f.crop = mouth(cv2.cvtColor(part, cv2.COLOR_RGB2GRAY), f.mouth - np.float32((x, y)), side)
        self.last = list(zip(faces, looks))
        return [f for f in faces if self.tracks[f.id].sure > 0.2 * self.tracks[f.id].count]

    def _remember(self, faces, looks, taken):
        """A tile that moved, or a shot that came back: give the face its old number, if only one person fits."""
        for a, f in enumerate(faces):
            i = self._who(looks[a], KNOWN, CLEAR, taken) if f.id < 0 else None
            if i is not None:
                faces[a].id, faces[a].jumped = i, True
                taken.add(i)
                self.tracks.pop(i, None)
        while len(self.known) > 40:                                    # the longest out of use goes first
            gone = next((i for i in self.known if i not in self.tracks), None)
            if gone is None:
                break
            del self.known[gone]

    def see(self, jpeg, when):
        """The same for a JPEG -> (faces, width, height), or None if this is not a picture."""
        picture = read(jpeg)
        return None if picture is None else (self(picture, when), picture.shape[1], picture.shape[0])

    def _who(self, look, least, clear, taken):
        """The one person not yet found who has looked like this. None if nobody has, or it could be two people."""
        best = sorted(((max(alike(look, k) for k in v), i) for i, v in self.known.items() if i not in taken), reverse=True)
        return best[0][1] if best and best[0][0] > least and (len(best) < 2 or best[0][0] - best[1][0] > clear) else None

    def split(self, i):
        """The voice shows that since the last jump this has been someone else: they get a number of their own."""
        t = self.tracks.pop(i, None)
        if t:
            looks = t.jumped or []
            self.known[i] = deque((k for k in self.known.get(i, ()) if not any(k is x for x in looks)), maxlen=20)
            t.id, self.next, t.jumped = self.next, self.next + 1, None
            self.tracks[t.id], self.known[t.id] = t, deque(looks or [t.look], maxlen=20)

    def rename(self, new, old):
        """The voice shows that these two numbers are one person."""
        if new in self.tracks:
            t = self.tracks.pop(new)
            t.id = old
            self.tracks[old] = t
        self.known.setdefault(old, deque(maxlen=20)).extend(self.known.pop(new, ()))


def around(picture, box):
    """The face and what is around it, as 24 x 24 numbers whose mean is 0 and length is 1."""
    l, t, r, b = box
    w, h = r - l, b - t
    part = picture[max(0, int(t - 0.3 * h)):int(b + 0.2 * h) + 1, max(0, int(l - 0.3 * w)):int(r + 0.3 * w) + 1]
    x = cv2.cvtColor(cv2.resize(part, (24, 24), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
    x -= x.mean()
    return x / (np.linalg.norm(x) + 1e-6)


def alike(a, b):
    return 0.0 if a is None or b is None else float((a * b).sum())


def mouth(gray, middle, side):
    """A square of `side` pixels around the mouth, scaled to 96 x 96. The lip model was trained on mouths
    about 45 pixels wide in this square."""
    side = max(8.0, float(side))
    scale = CROP / side
    move = np.array([[scale, 0, CROP / 2 - middle[0] * scale], [0, scale, CROP / 2 - middle[1] * scale]], np.float32)
    how = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    if scale < 0.5:                                                    # warpAffine cannot average: shrink first
        by = scale * 2
        x, y = (max(0, int(m - side)) for m in middle)                 # only the part around the mouth
        small = cv2.resize(gray[y:int(middle[1] + side) + 2, x:int(middle[0] + side) + 2], None, fx=by, fy=by, interpolation=cv2.INTER_AREA)
        move[:, 2] += move[:, :2] @ (x, y)
        move[:, :2] /= by
        return cv2.warpAffine(small, move, (CROP, CROP), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.warpAffine(gray, move, (CROP, CROP), flags=how if how != cv2.INTER_AREA else cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def even(times, crops, end, seconds, fps=25):
    """Mouth pictures at exactly 25 a second for the `seconds` before `end`, whatever the camera's speed.
    Each slot takes the nearest picture, so a missed one repeats its neighbour."""
    want = end - seconds + (np.arange(round(seconds * fps)) + 0.5) / fps
    times = np.asarray(times)
    at = np.clip(np.searchsorted(times, want), 1, max(1, len(times) - 1))
    if len(times) > 1:
        at = np.where(want - times[at - 1] < times[at] - want, at - 1, at)
    else:
        at = np.zeros(len(want), int)
    return np.stack([crops[i] for i in at])


def read(jpeg):
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    return None if picture is None else cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)


def _work(pipe, most, screen):
    """The other process. Marking lips is mostly waiting, so three pictures are worked on at once and then numbered
    in order. Pictures that would have to wait longer than that are skipped."""
    finder, line, room, hands = Finder(most, screen), queue.Queue(), threading.Semaphore(3), ThreadPoolExecutor(3)

    def start(jpeg):
        picture = read(jpeg)
        return None if picture is None else (finder.find(picture), picture)

    def listen():
        try:
            while True:
                kind, *rest = pipe.recv()
                if kind == "picture":
                    if room.acquire(blocking=False):
                        line.put((kind, rest[0], hands.submit(start, rest[1])))
                else:
                    line.put((kind, *rest))
        except (EOFError, OSError):
            line.put(("stop",))
    threading.Thread(target=listen, daemon=True).start()
    try:
        pipe.send("ready")
        while True:
            kind, *rest = line.get()
            if kind == "stop":
                break
            elif kind == "rename":
                finder.rename(*rest)
            elif kind == "split":
                finder.split(*rest)
            else:
                when, got = rest[0], rest[1].result()
                room.release()
                pipe.send((when, got and (finder.name(*got, when), got[1].shape[1], got[1].shape[0])))
    except (OSError, KeyboardInterrupt):
        pass
    hands.shutdown()
    finder.close()


class FarFinder:
    """A Finder in a process of its own. Screens have large pictures and many faces; in the same process that work
    and the lip model slow each other to a third of the speed."""

    def __init__(self, most=12, screen=True):
        self.pipe, theirs = mp.get_context("spawn").Pipe()
        self.process = mp.get_context("spawn").Process(target=_work, args=(theirs, most, screen), daemon=True)
        self.process.start()
        theirs.close()
        self.sending = threading.Lock()
        if not self.pipe.poll(60):
            self.process.terminate()
            raise RuntimeError("The face finder did not start.")
        self.pipe.recv()

    def _send(self, *message):
        with self.sending:
            self.pipe.send(message)

    def put(self, jpeg, when):
        """Hand over a picture without waiting for the answer."""
        self._send("picture", when, jpeg)

    def get(self, wait):
        """The next answer: (when, (faces, width, height)), or None if none comes within `wait` seconds."""
        return self.pipe.recv() if self.pipe.poll(wait) else None

    def rename(self, new, old):
        self._send("rename", new, old)

    def split(self, i):
        self._send("split", i)

    def close(self):
        try:
            self._send("stop")
        except OSError:
            pass
        self.process.join(2)
        if self.process.is_alive():
            self.process.terminate()
