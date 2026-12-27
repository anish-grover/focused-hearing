"""Put a finished benchmark run on the README scoreboard.

    python train/scoreboard.py training-data/runs/benchmark-live/result.json

A target is marked achieved only by a complete Libri2Mix test of a model trained on the same 100 hours of speech as
the published models. Anything else is refused.
"""
import json
import re
import sys
from pathlib import Path

TARGETS = {"gain_db": (14.15, lambda v: f"{v:.2f} dB"), "right_person": (0.9593, lambda v: f"{v:.2%}")}
README = Path(__file__).resolve().parent.parent / "README.md"


def update(text, result):
    test = result.get("libri2mix_test") or {}
    if not test.get("complete") or test.get("tests") != 6000:
        raise ValueError("This run has no complete Libri2Mix test, so it cannot go on the scoreboard.")
    if result.get("speech_hours") != 100 or result.get("also"):
        raise ValueError("Only runs with --speech 100 and no extra languages can be compared with the published models.")
    for name, (target, show) in TARGETS.items():
        ours = test[name]
        cell = f"<!--{name}-->{show(ours)} | {'✅ Achieved' if ours > target else '🎯 Not yet'}<!--/-->"
        text, found = re.subn(rf"<!--{name}-->.*?<!--/-->", lambda _: cell, text)
        if found != 1:
            raise ValueError(f"The README has no single place for {name}.")
    return text


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        README.write_text(update(README.read_text("utf8"), json.loads(Path(sys.argv[1]).read_text())), "utf8")
    except ValueError as e:
        sys.exit(str(e))
    print("README scoreboard updated.")
