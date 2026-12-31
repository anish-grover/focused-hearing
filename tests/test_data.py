"""Training sounds for calls: compression that keeps time, and answers that stay clean."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "train"))
import data  # noqa: E402

SR = data.SR


@pytest.fixture
def bank(tmp_path):
    rng = np.random.default_rng(0)
    t = np.arange(5 * SR) / SR

    def sounds():
        for who in range(5):
            for k in range(3):
                x = sum(np.sin(2 * np.pi * (110 + 35 * who) * h * t + rng.uniform(0, 6)) / h for h in range(1, 20))
                x = x * (0.6 + 0.4 * np.sin(2 * np.pi * (2 + k) * t))
                yield f"{who}-{k}", who, (x / np.abs(x).max() * 9000).astype(np.int16)
    return data.Bank.write(tmp_path / "bank", sounds())


def test_call_compression_keeps_length_and_time():
    x = np.random.default_rng(1).normal(0, 0.05, 2 * SR).astype(np.float32)
    x[:SR // 2] = 0
    y = data.call(x, 0.8)
    assert len(y) == len(x)
    both = np.fft.irfft(np.fft.rfft(x, 4 * SR).conj() * np.fft.rfft(y, 4 * SR))
    assert int(both.argmax()) == 0 and not np.allclose(x, y, atol=1e-3)


def test_a_microphone_changes_the_colour_not_the_loudness():
    x = np.random.default_rng(2).normal(0, 0.05, SR).astype(np.float32)
    y = data.microphone(np.random.default_rng(3))(x)
    assert len(y) == len(x) and data.loudness(y) == pytest.approx(data.loudness(x), rel=0.01) and not np.allclose(x, y, atol=1e-3)


def test_examples_for_calls_are_whole_and_the_benchmark_is_untouched(bank):
    calls, rng = data.Mixtures(bank, plain=False, calls=True, seconds=2), np.random.default_rng(4)
    for _ in range(12):
        mix, voice, want = calls.example(rng)
        assert len(mix) == len(want) == 2 * SR and len(voice) == 3 * SR
        assert all(np.isfinite(x).all() and x.dtype == np.float32 for x in (mix, voice, want))
    a = data.Mixtures(bank, plain=True, calls=True).example(np.random.default_rng(5))
    b = data.Mixtures(bank, plain=True).example(np.random.default_rng(5))
    assert all(np.array_equal(x, y) for x, y in zip(a, b))
