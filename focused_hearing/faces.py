"""Find faces, follow each one from picture to picture, and cut out the mouth for the lip model.

YuNet (OpenCV, MIT) finds faces, including small ones across a table. MediaPipe's Face Landmarker (Apache 2.0)
then marks the lips of each. If it cannot (a hand or microphone in the way), YuNet's mouth corners are used.
"""
import sys
import threading
import types
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

ASSETS = Path(__file__).parent / "assets"
CROP = 96
LEFT, RIGHT, NOSE, CHEEK_L, CHEEK_R, LIP_TOP, LIP_BOTTOM = 61, 291, 1, 234, 454, 13, 14
GONE, FORGET = 0.4, 1.5          # seconds unseen before a face counts as gone; before its number is retired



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


class Finder:
    """Gives every face in every picture a steady number. One Finder per video or live session."""

    def __init__(self, most=4):
        _load_mediapipe()
        from mediapipe.tasks import python as tasks
        from mediapipe.tasks.python import vision
        self.options = vision.FaceLandmarkerOptions(
            base_options=tasks.BaseOptions(model_asset_buffer=(ASSETS / "face_landmarker.task").read_bytes()),
            running_mode=vision.RunningMode.IMAGE, num_faces=1)
        self.make, self.own, self.models = vision.FaceLandmarker.create_from_options, threading.local(), []
        self.most, self.tracks, self.next, self.lock, self.before = most, {}, 1, threading.Lock(), None

    def close(self):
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
        h, w = picture.shape[:2]
        scale = min(1.0, 960 / max(h, w))
        small = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else picture
        self.own.detector.setInputSize((small.shape[1], small.shape[0]))
        found = self.own.detector.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))[1]
        found = [] if found is None else sorted(found[:, :14] / scale, key=lambda r: -r[2])
        faces = [self.look(picture, r) for r in found[:self.most] if r[2] >= 28]         # smaller: lips cannot be read
        return [f for f in faces if f]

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
        pairs = sorted((np.hypot(*(f.nose - t.nose)) / t.width, a, t.id) for a, f in enumerate(faces)
                       for t in self.tracks.values() if 0.55 < f.width / t.width < 1.8)
        taken = set()
        for far, a, i in pairs:                                       # nearest first
            if far < 0.75 and faces[a].id < 0 and i not in taken:
                faces[a].id = i
                taken.add(i)
        gray = cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY) if faces else None
        for f in faces:
            if f.id < 0:
                f.id, self.next = self.next, self.next + 1
                self.tracks[f.id] = Track(f.id, f.nose, f.width, when, when)
            t = self.tracks[f.id]
            t.nose, t.width, t.seen, t.count = f.nose, f.width, when, t.count + 1
            t.sure += f.sure
            t.scales.append(np.clip(2.13 * f.mouth_width / f.width, 0.45, 1.1))
            f.crop = mouth(gray, f.mouth, f.width * float(np.median(t.scales)))
        return [f for f in faces if self.tracks[f.id].sure > 0.2 * self.tracks[f.id].count]


def mouth(gray, middle, side):
    """A square of `side` pixels around the mouth, scaled to 96 x 96. The lip model was trained on mouths
    about 45 pixels wide in this square."""
    side = max(8.0, float(side))
    scale = CROP / side
    move = np.array([[scale, 0, CROP / 2 - middle[0] * scale], [0, scale, CROP / 2 - middle[1] * scale]], np.float32)
    how = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    if scale < 0.5:                                                    # warpAffine cannot average: shrink first
        by = scale * 2
        small = cv2.resize(gray, None, fx=by, fy=by, interpolation=cv2.INTER_AREA)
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
