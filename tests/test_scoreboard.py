"""A benchmark is only called achieved when it was."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "train"))
from scoreboard import update  # noqa: E402

README = (ROOT / "README.md").read_text("utf8")


def result(gain=15.0, right=0.97, complete=True, hours=100, also=()):
    return {"speech_hours": hours, "also": list(also),
            "libri2mix_test": {"tests": 6000, "complete": complete, "gain_db": gain, "right_person": right}}


def test_only_a_passing_score_is_achieved():
    text = update(README, result(gain=15.0, right=0.95))
    assert "<!--gain_db-->15.00 dB | ✅ Achieved<!--/-->" in text
    assert "<!--right_person-->95.00% | 🎯 Not yet<!--/-->" in text


@pytest.mark.parametrize("bad", [{"complete": False}, {"hours": 460}, {"also": ["hindi"]}])
def test_runs_that_cannot_be_compared_are_refused(bad):
    with pytest.raises(ValueError):
        update(README, result(**bad))
