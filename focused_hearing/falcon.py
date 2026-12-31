"""The lip model: room sound plus one person's mouth pictures in, that person's voice out.

This is Falcon (Sang et al., NeurIPS 2026, Apache 2.0). Its weights download on first use.
"""
import copy
import platform
import threading
from pathlib import Path

import numpy as np
import torch

SR, FPS = 16000, 25
ARM = platform.machine().lower() in ("arm64", "aarch64")
HERE = Path(__file__).parent / "falcon_model"


def best_device():
    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


class Falcon:
    def __init__(self, device=None, weights=None):
        import yaml

        from .falcon_model.models.Falcon_Contrastive import FalconSpeakerContrastive
        from .falcon_model.videomodels.frcnn_videomodel import FRCNNVideoModel
        if weights is None:
            from huggingface_hub import hf_hub_download
            weights = hf_hub_download("JusperLee/Falcon", "falcon.pt")
        config = yaml.safe_load((HERE / "falcon.yml").read_text())
        looks = {**config["videonet"]["videonet_config"], "pretrain": None}
        self.ears = FalconSpeakerContrastive(sample_rate=SR, **copy.deepcopy(config["audionet"]["audionet_config"]))
        self.eyes = FRCNNVideoModel(**looks)
        state = torch.load(weights, map_location="cpu", weights_only=True)          # tensors only: cannot run code
        state = state.get("state_dict", state)
        for model, name in ((self.ears, "audio_model."), (self.eyes, "video_model.")):
            model.load_state_dict({k[len(name):]: v for k, v in state.items() if k.startswith(name)}, strict=True)
            model.eval()
            model.requires_grad_(False)
        self.lock, self.device = threading.Lock(), device or best_device()
        try:
            self._place()
        except Exception:
            if device or self.device == "cpu":
                raise
            self.device = "cpu"
            self._place()

    def _place(self):
        self.ears.to(self.device), self.eyes.to(self.device)
        self._pass(np.zeros(2 * SR, np.float32), np.full((2 * FPS, 96, 96), 107, np.uint8))

    @torch.inference_mode()
    def _batch(self, sounds, crops):
        """sounds (B, samples), crops (B, frames, 96, 96) -> (B, samples)"""
        look = (crops[:, :, 4:92, 4:92].astype(np.float32) / 255 - 0.421) / 0.165
        look = torch.from_numpy(look)[:, None].to(self.device)
        x = torch.from_numpy(np.array(sounds, np.float32)).to(self.device)
        # On some Apple chips PyTorch's CPU LSTM kernel fails ("could not create a primitive"), so ARM uses the plain one.
        torch.backends.mkldnn.enabled = not ARM
        y = self.ears(x, self.eyes(look))[:, 0].float().cpu().numpy()
        if not np.isfinite(y).all():
            raise RuntimeError("The lip model gave an invalid result.")
        return y.copy()

    def _pass(self, sound, crops):
        return self._batch(sound[None], crops[None])[0]

    def loudness_by_lag(self, sound, crops, spare, lags):
        return np.array(list(self.each_lag(sound, crops, spare, lags)))

    def each_lag(self, sound, crops, spare, lags):
        """Cameras run late, and lip reading fails when picture and sound are 80 ms apart. So try the same sound against
        pictures moved by some frames: the lip model lets most sound through when they line up.
        crops hold `spare` extra pictures at each end. Gives one level per lag, each worked out only when asked for; see best_lag."""
        frames = len(crops) - 2 * spare
        sound = np.asarray(sound[:frames * SR // FPS], np.float32)
        x = torch.from_numpy(sound)[None].to(self.device)
        look = (crops[None, None, :, 4:92, 4:92].astype(np.float32) / 255 - 0.421) / 0.165
        torch.backends.mkldnn.enabled = not ARM
        with self.lock, torch.inference_mode():
            seen = self.eyes(torch.from_numpy(look).to(self.device))                # once for all lags
        for k in lags:                                                               # one by one: batches only cost memory
            with self.lock, torch.inference_mode():
                y = self.ears(x, seen[..., spare + k:spare + k + frames])[0, 0].float().cpu().numpy()
            yield np.sqrt((y ** 2).mean()) / (np.sqrt((sound ** 2).mean()) + 1e-6)

    def __call__(self, sound, crops, window=12.0, before=2.0):
        """sound (samples at 16 kHz), crops (25 a second, 96 x 96, uint8) -> the chosen voice, same length.

        Long clips go through in overlapping windows; each new window starts `before` seconds early so the
        model is warmed up when its part is used, and neighbours are blended over 50 ms.
        """
        frames = -(-len(sound) * FPS // SR)
        if not frames or not len(crops):
            return np.zeros(len(sound), np.float32)
        crops = crops[:frames] if len(crops) >= frames else np.concatenate([crops, np.repeat(crops[-1:], frames - len(crops), 0)])
        room = np.pad(np.asarray(sound, np.float32), (0, frames * SR // FPS - len(sound)))
        step, early, blend = round((window - before) * FPS), round(before * FPS), SR // 20
        out, per = np.zeros(len(room), np.float32), SR // FPS
        for a in range(0, frames, step):
            begin, stop = max(0, a - early), min(frames, a + step)
            if stop - begin < FPS:                                     # the last scrap: use more of what came before
                begin = max(0, stop - FPS)
            with self.lock:
                y = self._pass(room[begin * per:stop * per], crops[begin:stop])
            cut = a * per
            if a:
                up = np.linspace(0, 1, blend, dtype=np.float32)
                out[cut - blend:cut] = out[cut - blend:cut] * (1 - up) + y[cut - blend - begin * per:cut - begin * per] * up
            out[cut:stop * per] = y[cut - begin * per:]
        return out[:len(sound)]


def best_lag(levels, lags):
    """levels: one row per stretch of sound, from loudness_by_lag. One stretch is often not enough: a wrong lag can let
    another voice through just as loudly. On five talkers, each mixed with another voice, this was right within two
    frames in 25 of 34 tries with one stretch, 38 of 42 with two and 22 of 22 with three."""
    v, lags = np.mean(levels, 0), np.asarray(lags)
    smooth = np.convolve(np.pad(v, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
    i = int(smooth.argmax())
    near = [k for k in (i - 1, i, i + 1) if 0 <= k < len(v)]
    weight = np.maximum(0, v[near] - 0.75 * v[near].max()) + 1e-9
    return int(round(float((weight * lags[near]).sum() / weight.sum()))), float(v[near].max())
