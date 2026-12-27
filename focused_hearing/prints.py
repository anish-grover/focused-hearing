"""Voice prints: 256 numbers that are close together for the same voice. Used to check that the lock is still
on the right person, never to name anyone. Prints live in memory only."""
import hashlib
import threading
from pathlib import Path

import numpy as np

SR = 16000


def voiced(x, frame=320, floor=0.003):
    """Keep only the 20 ms pieces with speech-like level, so silence does not dilute a voice sample."""
    if len(x) < frame:
        return x[:0]
    pieces = x[:len(x) // frame * frame].reshape(-1, frame)
    level = np.sqrt((pieces ** 2).mean(1))
    loud = level > max(floor, 0.12 * np.percentile(level, 95))
    near = np.convolve(loud, np.ones(5), "same") > 0                  # keep 40 ms either side of speech
    return pieces[near].reshape(-1)


class Prints:
    KNOWN = "39373b86598fa3da9fcddee6142382efe09777e8d37dc9c0561f41f0070f134e"

    def __init__(self):
        import warnings
        import torch
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import resemblyzer
        # The weights come in an old file format that PyTorch's tensor-only mode cannot read, and reading it
        # any other way could run code. So first check that it is exactly the file Resemblyzer published.
        file = Path(resemblyzer.__file__).with_name("pretrained.pt")
        if hashlib.sha256(file.read_bytes()).hexdigest() != self.KNOWN:
            raise RuntimeError(f"{file} is not the voice print model we know. Reinstall resemblyzer.")
        state = torch.load(file, map_location="cpu", weights_only=False)["model_state"]
        self.model = resemblyzer.VoiceEncoder.__new__(resemblyzer.VoiceEncoder)
        torch.nn.Module.__init__(self.model)
        self.model.lstm = torch.nn.LSTM(40, 256, 3, batch_first=True)
        self.model.linear, self.model.relu = torch.nn.Linear(256, 256), torch.nn.ReLU()
        self.model.device = torch.device("cpu")
        self.model.load_state_dict(state, strict=False)
        self.model.eval()
        self.lock = threading.Lock()
        self(np.random.default_rng(0).normal(0, 0.05, 2 * SR))      # the first use compiles code for some seconds

    def __call__(self, x):
        """Sound at 16 kHz (1.6 s or more is best) -> 256 numbers of length one."""
        from resemblyzer import normalize_volume
        with self.lock:
            return self.model.embed_utterance(normalize_volume(np.asarray(x, np.float32), -30, increase_only=False))


def match(a, b):
    return float(np.dot(a, b))
