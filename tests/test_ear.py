"""The fast loop: no gaps, no overloads, and "hear everyone" always works."""
import numpy as np
import pytest

from focused_hearing import ear as ears
from focused_hearing.ear import BUILT_IN, HOP, SR, Ear, Follower, Preview

rng = np.random.default_rng(0)


class Fake:
    """Returns silence for the voice; can be told to fail."""
    broken = False

    def start(self):
        return 0

    def step(self, chunk, memory, state):
        if self.broken:
            raise RuntimeError
        return np.zeros(HOP, np.float32), state + 1


def play(ear, x):
    return np.concatenate([ear(c) for c in x.reshape(-1, HOP)])


def test_everyone_is_the_room_ten_ms_later():
    x = rng.normal(0, 0.1, SR).astype(np.float32)
    assert np.allclose(play(Ear(Fake()), x)[HOP:], x[:-HOP])


def test_focus_removes_the_room_and_everyone_brings_it_back():
    ear, x = Ear(Fake()), rng.normal(0, 0.1, SR).astype(np.float32)
    ear.hear("memory")
    assert np.abs(play(ear, x)[HOP * 4:]).max() == 0
    ear.everyone()
    assert np.allclose(play(ear, x)[HOP * 4:], x[HOP * 3:-HOP])
    before = ear.steps
    play(ear, x)
    assert ear.steps == before                              # the model is not even called


def test_a_broken_model_plays_the_room():
    ear, x = Ear(Fake()), rng.normal(0, 0.1, SR).astype(np.float32)
    ear.hear("memory")
    play(ear, x)
    ear.model.broken = True
    assert np.allclose(play(ear, x)[HOP:], x[:-HOP]) and ear.failed == 100


def test_never_louder_than_full_scale():
    ear = Ear()
    ear.volume = 2
    assert np.abs(play(ear, np.sign(rng.normal(size=SR)).astype(np.float32))).max() <= 1


def test_preview_lines_up_late_voice_with_its_moment():
    p, x = Preview(delay=1.0), rng.normal(0, 0.1, 4 * SR).astype(np.float32)
    voice, out = np.sin(np.arange(4 * SR) / 20).astype(np.float32) * 0.3, []
    p.want = 1.0
    for k in range(0, len(x), HOP):
        if k % 8000 == 0 and k >= 8000:
            p.add(k - 8000, voice[k - 8000:k])
        out.append(p(x[k:k + HOP]))
    out = np.concatenate(out)
    assert np.allclose(out[int(1.1 * SR):3 * SR], voice[int(0.1 * SR):2 * SR], atol=1e-6)


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    pytest.importorskip("onnx")
    import torch

    from focused_hearing.follower import Follower as Model, export
    torch.manual_seed(0)
    torch.backends.mkldnn.enabled = False
    model = Model("tiny").eval()
    return model, export(model, tmp_path_factory.mktemp("follower"))


def test_the_exported_model_matches_the_whole_clip(exported):
    import torch
    model, folder = exported
    f, x = Follower(folder), rng.normal(0, 0.05, SR).astype(np.float32)
    voice = rng.normal(0, 0.05, 2 * SR).astype(np.float32)
    memory, state, out = f.learn(voice), f.start(), []
    for chunk in x.reshape(-1, HOP):
        y, state = f.step(chunk, memory, state)
        out.append(y)
    with torch.no_grad():
        whole = model(torch.from_numpy(x)[None], torch.from_numpy(voice)[None])[0].numpy()
    assert np.abs(np.concatenate(out)[HOP:] - whole[:-HOP]).max() < 1e-4


def test_the_model_never_uses_future_sound(exported):
    import torch
    model, _ = exported
    x, voice = torch.randn(1, SR) * 0.05, torch.randn(1, SR) * 0.05
    y = x.clone()
    y[:, 8000:] = torch.randn(1, 8000)
    with torch.no_grad():
        memory = model.learn(voice)
        a, b = model(x, memory=memory), model(y, memory=memory)
    assert torch.equal(a[:, :8000 - HOP], b[:, :8000 - HOP])


def test_the_built_in_model_is_used_until_you_install_your_own(tmp_path, monkeypatch):
    monkeypatch.setattr(ears, "MODEL", tmp_path / "follower")
    assert ears.model_folder() == BUILT_IN and ears.installed()
    (tmp_path / "follower").mkdir()
    for name in ("learn.onnx", "follow.onnx", "follower.json"):
        assert ears.model_folder() == BUILT_IN                  # half a model is not used
        (tmp_path / "follower" / name).touch()
    assert ears.model_folder() == tmp_path / "follower"
    assert not ears.installed(tmp_path / "none")                # a folder asked for by name is never swapped


def test_the_built_in_files_are_one_model():
    import torch

    from focused_hearing.follower import load
    torch.backends.mkldnn.enabled = False
    model, f = load(BUILT_IN / "best.pt"), Follower(BUILT_IN)
    assert f.info["config"] == model.config and f.size == model.state_size
    x, voice = (rng.normal(0, 0.05, n * SR).astype(np.float32) for n in (1, 2))
    memory, state, out = f.learn(voice), f.start(), []
    for chunk in x.reshape(-1, HOP):
        y, state = f.step(chunk, memory, state)
        out.append(y)
    with torch.no_grad():
        whole = model(torch.from_numpy(x)[None], torch.from_numpy(voice)[None])[0].numpy()
    assert np.abs(np.concatenate(out)[HOP:] - whole[:-HOP]).max() < 1e-4


def test_streaming_works_in_pytorch_on_every_chip():
    """Apple chips could not run one step until oneDNN was turned off for it."""
    import torch

    from focused_hearing.follower import load
    before, torch.backends.mkldnn.enabled = torch.backends.mkldnn.enabled, True
    try:
        model = load(BUILT_IN / "best.pt")
        with torch.no_grad():
            sound, _ = model.step(torch.randn(1, HOP) * 0.05, model.learn(torch.randn(1, SR) * 0.05), torch.zeros(1, model.state_size))
        assert torch.isfinite(sound).all()
        with pytest.raises(ValueError, match="at least 800"):
            model.learn(torch.zeros(1, 799))
    finally:
        torch.backends.mkldnn.enabled = before
