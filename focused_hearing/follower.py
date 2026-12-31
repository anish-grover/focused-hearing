"""The voice follower: keeps one person's voice using sound alone, 10 ms at a time.

It never sees video. The slow loop hands it a few seconds of the chosen person's voice
(learned through lips); `learn` turns that into a memory, and every layer looks things up in
that memory while the room sound streams through `step`.

A memory of the real voice is used instead of a single voice print because, in published
live models, a voice print alone keeps the right person far less often (see docs/MODEL.md).

Delay: a 20 ms window with a 10 ms step and no future sound.
"""
import math

import torch
import torch.nn as nn
import torch.nn.functional as F

SR, WIN, HOP, BINS = 16000, 320, 160, 161
SHORTEST = 5 * HOP      # 50 ms: the shortest voice sample that gives the memory one entry

SIZES = {
    "tiny": dict(channels=32, hidden=48, blocks=2, stages=2, heads=4),    # for checking the code on a CPU
    "small": dict(channels=64, hidden=96, blocks=3, stages=2, heads=4),   # phone: 0.5M parameters
    "live": dict(channels=64, hidden=128, blocks=4, stages=2, heads=4),   # laptop: 1.0M
    "large": dict(channels=64, hidden=128, blocks=5, stages=1, heads=4),  # finer bands, about twice the work
}


class Spectrum(nn.Module):
    """Short-time Fourier transform as plain matrix products, so export needs no FFT."""

    def __init__(self):
        super().__init__()
        n = torch.arange(WIN, dtype=torch.float64)
        window = torch.sin(math.pi * (n + 0.5) / WIN)                   # window^2 overlaps to exactly 1
        angle = 2 * math.pi * torch.arange(BINS, dtype=torch.float64)[:, None] * n / WIN
        weight = torch.full((BINS, 1), 2.0 / WIN, dtype=torch.float64)
        weight[0] = weight[-1] = 1.0 / WIN
        forward = torch.cat([torch.cos(angle), -torch.sin(angle)]) * window
        inverse = torch.cat([torch.cos(angle), -torch.sin(angle)]) * window * torch.cat([weight, weight])
        self.register_buffer("forward_m", forward.float().T, persistent=False)   # (WIN, 2*BINS)
        self.register_buffer("inverse_m", inverse.float(), persistent=False)     # (2*BINS, WIN)

    def analyse(self, frames):
        """(B, T, WIN) -> (B, 2, T, BINS)"""
        s = frames @ self.forward_m
        return torch.stack([s[..., :BINS], s[..., BINS:]], 1)

    def synthesise(self, spec):
        """(B, 2, T, BINS) -> (B, T, WIN)"""
        return torch.cat([spec[:, 0], spec[:, 1]], -1) @ self.inverse_m


def windows(x):
    """(B, samples) -> (B, T, WIN): each window is two neighbouring 10 ms steps."""
    steps = x[:, :x.shape[-1] // HOP * HOP].reshape(x.shape[0], -1, HOP)
    return torch.cat([steps[:, :-1], steps[:, 1:]], -1)


def features(spec):
    """Real, imaginary and level, with loudness compressed so quiet speech still counts."""
    power = (spec ** 2).sum(1, keepdim=True) + 1e-8
    return torch.cat([spec * power ** -0.35, power ** 0.15], 1)


class Norm(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.size, self.weight, self.bias = (c,), nn.Parameter(torch.ones(c)), nn.Parameter(torch.zeros(c))

    def forward(self, x):
        return F.layer_norm(x, self.size, self.weight, self.bias)


class Front(nn.Module):
    """161 frequency bins down to 41 or 81 (large) bands, one frame of memory."""

    def __init__(self, c, stages):
        super().__init__()
        self.first = nn.Conv2d(3, c, (2, 5), (1, 2), (0, 2))
        self.rest = nn.ModuleList(nn.Conv2d(c, c, (1, 5), (1, 2), (0, 2), groups=2) for _ in range(stages - 1))

    def forward(self, x):
        """x holds one extra frame at the start."""
        skips = [F.gelu(self.first(x))]
        for conv in self.rest:
            skips.append(F.gelu(conv(skips[-1])))
        return skips


class Back(nn.Module):
    def __init__(self, c, stages):
        super().__init__()
        self.rest = nn.ModuleList(nn.ConvTranspose2d(c, c, (1, 5), (1, 2), (0, 2), groups=2)
                                  for _ in range(stages - 1))
        self.last = nn.ConvTranspose2d(c, 2, (1, 5), (1, 2), (0, 2))

    def forward(self, x, skips):
        for conv, skip in zip(self.rest, reversed(skips[1:])):
            x = F.gelu(conv(x + skip))
        return self.last(x + skips[0])


class Across(nn.Module):
    """Looks across frequency inside each frame (both directions: no future sound involved)."""

    def __init__(self, c, h):
        super().__init__()
        self.wide = h // 2 * 2
        self.norm, self.rnn = Norm(c), nn.LSTM(c, h // 2, batch_first=True, bidirectional=True)
        self.out = nn.Linear(h // 2 * 2, c)

    def forward(self, x):
        b, t, f, c = x.shape
        return x + self.out(self.rnn(self.norm(x).reshape(b * t, f, c))[0]).reshape(b, t, f, c)


class Along(nn.Module):
    """Looks along time in each band; past only when following, both ways when learning."""

    def __init__(self, c, h, both=False):
        super().__init__()
        self.norm = Norm(c)
        self.rnn = nn.LSTM(c, h // 2 if both else h, batch_first=True, bidirectional=both)
        self.out = nn.Linear(h // 2 * 2 if both else h, c)

    def forward(self, x, state=None):
        b, t, f, c = x.shape
        y, state = self.rnn(self.norm(x).transpose(1, 2).reshape(b * f, t, c), state)
        return x + self.out(y).reshape(b, f, t, c).transpose(1, 2), state


class LookUp(nn.Module):
    """Compares each band of the room sound with the same band of the remembered voice."""

    def __init__(self, c, heads):
        super().__init__()
        self.heads, self.size = heads, c // heads
        self.norm, self.q, self.kv = Norm(c), nn.Linear(c, c), nn.Linear(c, 2 * c)
        self.out, self.scale = nn.Linear(c, 2 * c), self.size ** -0.5

    def remember(self, m):
        """(B, L, F, C) -> (B, F, 2, heads, L, size)"""
        b, l, f, _ = m.shape
        return self.kv(m).reshape(b, l, f, 2, self.heads, self.size).permute(0, 2, 3, 4, 1, 5)

    def forward(self, x, memory):
        b, t, f, c = x.shape
        q = self.q(self.norm(x)).reshape(b, t, f, self.heads, self.size).permute(0, 2, 3, 1, 4)
        k, v = memory[:, :, 0], memory[:, :, 1]
        a = torch.softmax(q @ k.transpose(-1, -2) * self.scale, -1) @ v
        shift, scale = self.out(a.permute(0, 3, 1, 2, 4).reshape(b, t, f, c)).chunk(2, -1)
        return x * (1 + scale) + shift


class Follower(nn.Module):
    def __init__(self, size="live", **changes):
        super().__init__()
        self.config = {**SIZES[size], **changes} if isinstance(size, str) else dict(size)
        c, h, n, stages, heads = (self.config[k] for k in ("channels", "hidden", "blocks", "stages", "heads"))
        self.spectrum, self.front, self.back = Spectrum(), Front(c, stages), Back(c, stages)
        self.bands = 81 if stages == 1 else 41
        self.band = nn.Parameter(torch.zeros(self.bands, c))
        self.lookups = nn.ModuleList(LookUp(c, heads) for _ in range(n))
        self.across = nn.ModuleList(Across(c, h) for _ in range(n))
        self.along = nn.ModuleList(Along(c, h) for _ in range(n))
        self.study = nn.ModuleList(nn.ModuleList([Across(c, h), Along(c, h, both=True)]) for _ in range(1))
        self.study_norm = Norm(c)
        self.hidden, self.channels, self.blocks = h, c, n

    # -- learning a voice (slow loop) --------------------------------------------------
    def learn(self, voice):
        """voice (B, samples) -> memory (B, F, blocks, 2, heads, L, size); L is one entry per 40 ms.

        Two to four seconds is the intended length. learn.onnx cannot raise this error: it returns a memory with
        no entries, so apps that use it must check the length themselves."""
        if not torch.jit.is_tracing() and voice.shape[-1] < SHORTEST:
            raise ValueError(f"the voice sample has {voice.shape[-1]} samples; learning a voice needs at least "
                             f"{SHORTEST} ({1000 * SHORTEST // SR} ms)")
        skips = self.front(F.pad(features(self.spectrum.analyse(windows(voice))), (0, 0, 1, 0)))
        x = skips[-1].permute(0, 2, 3, 1) + self.band
        for across, along in self.study:
            x = along(across(x))[0]
        b, t, f, c = x.shape
        t4 = t // 4
        x = self.study_norm(x[:, :t4 * 4].reshape(b, t4, 4, f, c).mean(2))
        return torch.stack([look.remember(x) for look in self.lookups], 2)

    # -- following it (fast loop) ------------------------------------------------------
    def _separate(self, spec, seen, memory, states):
        skips = self.front(seen)
        x, new = skips[-1].permute(0, 2, 3, 1) + self.band, []
        for i in range(self.blocks):
            x = self.lookups[i](x, memory[:, :, i])
            x = self.across[i](x)
            x, s = self.along[i](x, None if states is None else states[i])
            new.append(s)
        mask = self.back(x.permute(0, 3, 1, 2), skips)
        re = spec[:, 0] * mask[:, 0] - spec[:, 1] * mask[:, 1]
        im = spec[:, 0] * mask[:, 1] + spec[:, 1] * mask[:, 0]
        return torch.stack([re, im], 1), new

    def forward(self, mix, voice=None, memory=None):
        """Whole recordings, for training and scoring. Gives the same sound as `step`, shifted back."""
        memory = self.learn(voice) if memory is None else memory
        n = mix.shape[-1]
        padded = F.pad(mix, (HOP, HOP + (-n) % HOP))
        spec = self.spectrum.analyse(windows(padded))
        out, _ = self._separate(spec, F.pad(features(spec), (0, 0, 1, 0)), memory, None)
        frames = self.spectrum.synthesise(out)
        sound = frames[:, 1:, :HOP] + frames[:, :-1, HOP:]
        return sound.reshape(len(mix), -1)[:, :n]

    @property
    def state_size(self):
        return HOP + HOP + 3 * BINS + 2 * self.blocks * self.bands * self.hidden

    def step(self, chunk, memory, state):
        """chunk (1, 160) -> 160 samples of the chosen voice, 10 ms behind the chunk. State starts as zeros."""
        past, tail, seen, *hidden = torch.split(
            state, [HOP, HOP, 3 * BINS] + [self.bands * self.hidden] * (2 * self.blocks), 1)
        spec = self.spectrum.analyse(torch.cat([past, chunk], 1)[:, None])
        now = features(spec)
        states = [tuple(h.reshape(1, self.bands, self.hidden) for h in hidden[2 * i:2 * i + 2])
                  for i in range(self.blocks)]
        # On Apple chips PyTorch's oneDNN cannot run an LSTM over a single sequence ("could not create a primitive"),
        # which is what one frame is. The setting is shared by the whole process, so call step from one thread only.
        with torch.backends.mkldnn.flags(enabled=False):
            out, new = self._separate(spec, torch.cat([seen.reshape(1, 3, 1, BINS), now], 2), memory, states)
        frame = self.spectrum.synthesise(out)[:, 0]
        flat = [h.reshape(1, -1) for pair in new for h in pair]
        return tail + frame[:, :HOP], torch.cat([chunk, frame[:, HOP:], now.reshape(1, -1)] + flat, 1)


def load(path, device="cpu"):
    """Read a checkpoint written by train/train.py (tensors only: nothing in it can run code)."""
    data = torch.load(path, map_location=device, weights_only=True)
    model = Follower(data["config"]).to(device).eval()
    model.load_state_dict(data["model"])
    return model


def export(model, folder):
    """Write learn.onnx and follow.onnx, which is all the live apps need."""
    import json
    from pathlib import Path
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    model = model.cpu().eval()

    class Learn(nn.Module):
        def __init__(self):
            super().__init__()
            self.m = model

        def forward(self, voice):
            return self.m.learn(voice)

    class Follow(Learn):
        def forward(self, chunk, memory, state):
            return self.m.step(chunk, memory, state)

    voice, state = torch.randn(1, 3 * SR) * 0.05, torch.zeros(1, model.state_size)
    with torch.no_grad():
        memory = model.learn(voice)
        torch.onnx.export(Learn(), (voice,), folder / "learn.onnx", input_names=["voice"], output_names=["memory"],
                          dynamic_axes={"voice": {1: "samples"}, "memory": {5: "length"}},
                          opset_version=17, dynamo=False)
        torch.onnx.export(Follow(), (torch.zeros(1, HOP), memory, state), folder / "follow.onnx",
                          input_names=["chunk", "memory", "state"], output_names=["voice", "next"],
                          dynamic_axes={"memory": {5: "length"}}, opset_version=17, dynamo=False)
    info = {"state": model.state_size, "memory": list(memory.shape), "config": model.config}
    (folder / "follower.json").write_text(json.dumps(info))
    return folder
