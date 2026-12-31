"""Training sounds: openly licensed speech, mixed fresh for every example.

Speech  LibriSpeech (CC BY 4.0), the same source as the Libri2Mix benchmark
Noise   DEMAND (CC BY 4.0)
Indian  IndicVoices-R (CC BY 4.0), if you ask for it with --also
Rooms   simulated with pyroomacoustics (MIT)

Everything is kept as 16-bit samples in one file on disk, so memory stays small.
"""
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SR = 16000
INDIAN = "ai4bharat/indicvoices_r"
LANGUAGES = {k.lower(): k for k in ("Assamese", "Bengali", "Gujarati", "Hindi", "Kannada", "Malayalam", "Marathi", "Nepali",
                                    "Odia", "Punjabi", "Tamil", "Telugu", "Urdu")}
SPEECH = "openslr/librispeech_asr"
NOISE = "voice-biomarkers/DEMAND-acoustic-noise"
PARTS = {"100": ["all/train.clean.100"], "460": ["all/train.clean.100", "all/train.clean.360"],
         "dev": ["all/validation.clean"], "test": ["all/test.clean"]}


def _read(item):
    import soundfile as sf
    import soxr
    x, rate = sf.read(io.BytesIO(item["bytes"]), dtype="float32", always_2d=True)
    x = x[:, 0]
    x = x if rate == SR else soxr.resample(x, rate, SR)
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


class Bank:
    """Many recordings in one file, with who is speaking in each."""

    def __init__(self, path, keep=slice(None)):
        """keep picks which people are used, so some can be held out for testing."""
        self.path, self.keep = Path(path), keep
        index = json.loads((self.path / "index.json").read_text())
        self.ids, self.who = index["ids"], np.array(index["who"])
        self.start, self.length = np.array(index["start"]), np.array(index["length"])
        self.samples = np.memmap(self.path / "samples.i16", np.int16, "r")
        self.at = {u: i for i, u in enumerate(self.ids)}
        self.by = {w: np.flatnonzero(self.who == w) for w in dict.fromkeys(index["who"])}
        self.people = [w for w, u in self.by.items() if len(u) > 1][keep]

    def __reduce__(self):                          # worker processes reopen the file instead of copying it
        return Bank, (self.path, self.keep)

    def get(self, i, start=0, n=None):
        a = self.start[i] + start
        b = self.start[i] + self.length[i] if n is None else min(a + n, self.start[i] + self.length[i])
        return np.asarray(self.samples[a:b], np.float32) / 32767

    @staticmethod
    def write(path, sounds):
        """sounds yields (id, person, int16 samples)."""
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        index, at = dict(ids=[], who=[], start=[], length=[]), 0
        with open(path / "samples.i16", "wb") as f:
            for uid, who, x in sounds:
                f.write(x.tobytes())
                for key, value in zip(index, (uid, str(who), at, len(x))):
                    index[key].append(value)
                at += len(x)
        (path / "index.json").write_text(json.dumps(index))
        print(f"  {path.name}: {len(index['ids'])} recordings, {len(set(index['who']))} people, "
              f"{at / SR / 3600:.1f} hours", flush=True)
        return Bank(path)


class Banks:
    """Several banks used as one. People in different banks are different people."""

    def __init__(self, banks):
        self.banks, self.by, self.length, self.where = banks, {}, np.concatenate([b.length for b in banks]), []
        first = 0
        for k, b in enumerate(banks):
            self.by.update({(k, who): rows + first for who, rows in b.by.items()})
            self.where += [(k, i) for i in range(len(b.ids))]
            first += len(b.ids)
        self.people = [(k, who) for k, b in enumerate(banks) for who in b.people]

    def __reduce__(self):
        return Banks, (self.banks,)

    def get(self, i, start=0, n=None):
        k, j = self.where[i]
        return self.banks[k].get(j, start, n)


def _files(repo, folder):
    from huggingface_hub import HfApi, hf_hub_download
    names = sorted(f for f in HfApi().list_repo_files(repo, repo_type="dataset")
                   if f.startswith(folder) and f.endswith(".parquet"))
    if not names:
        raise FileNotFoundError(f"No files under {folder} in {repo}. Has the dataset moved?")
    for name in names:
        yield Path(hf_hub_download(repo, name, repo_type="dataset"))


def _rows(path):
    import pyarrow.parquet as pq
    for batch in pq.ParquetFile(path).iter_batches(64):
        yield batch.to_pylist()


def speech(part, folder):
    """Download one part of LibriSpeech and unpack it (kept for the next run)."""
    path = Path(folder) / f"speech-{part}"
    if (path / "index.json").exists():
        return Bank(path)

    def sounds():
        with ThreadPoolExecutor(8) as pool:
            for group in PARTS[part]:
                for file in _files(SPEECH, group):
                    for rows in _rows(file):
                        for row, x in zip(rows, pool.map(_read, (r["audio"] for r in rows))):
                            yield row["id"], row["speaker_id"], x
                    file.resolve().unlink(missing_ok=True)      # free the disk as we go
    return Bank.write(path, sounds())


def indian(language, folder, hours=60):
    """Up to `hours` of one language. Free, but you must first sign in to Hugging Face and accept the terms at
    https://huggingface.co/datasets/ai4bharat/indicvoices_r"""
    path = Path(folder) / f"speech-{language}"
    if (path / "index.json").exists():
        return Bank(path)

    def sounds():
        n, most = 0, hours * 3600 * SR
        for file in _files(INDIAN, f"{LANGUAGES[language]}/train"):
            for rows in _rows(file):
                for row in rows:
                    who = next((row[k] for k in ("speaker_id", "speaker", "spk_id") if row.get(k)), None)
                    audio = next((v for v in row.values() if isinstance(v, dict) and v.get("bytes")), None)
                    if who is None or audio is None:
                        raise KeyError(f"No speaker or sound column in {INDIAN}: found {list(row)}")
                    x = _read(audio)
                    if len(x) < SR:
                        continue
                    n += len(x)
                    yield f"{language}-{n}", f"{language}-{who}", x
            file.resolve().unlink(missing_ok=True)
            if n > most:
                return
    return Bank.write(path, sounds())


def noise(folder):
    """Two recordings from every file. The set has 16 microphones per place, stored one after another,
    so this covers many places instead of the same café sixteen times."""
    path = Path(folder) / "noise"
    if (path / "index.json").exists():
        return Bank(path)

    def sounds():
        n = 0
        for file in _files(NOISE, "data"):
            rows = [r for group in _rows(file) for r in group]
            for row in {0: rows[0], 1: rows[len(rows) // 2]}.values():
                audio = next(v for v in row.values() if isinstance(v, dict) and v.get("bytes"))
                yield f"noise{n}", n, _read(audio)
                n += 1
            file.resolve().unlink(missing_ok=True)
    return Bank.write(path, sounds())


def rooms(folder, count=2000, seed=0):
    """Echo recordings for a listener and four people at conversation distance."""
    path = Path(folder) / f"rooms-{count}.npz"
    if not path.exists():
        with ThreadPoolExecutor(4) as pool:
            made = list(pool.map(_room, range(seed, seed + count)))
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, full=np.stack([a for a, _ in made]), early=np.stack([b for _, b in made]))
        print(f"  rooms: {count}", flush=True)
    data = np.load(path)
    return data["full"], data["early"]


def _room(seed, n=int(0.5 * SR), people=4):
    import pyroomacoustics as pra
    rng = np.random.default_rng(seed)
    size = rng.uniform([3, 3, 2.4], [9, 8, 3.6])
    echo = rng.uniform(0.15, 0.6)
    try:
        absorb, order = pra.inverse_sabine(echo, size)
    except ValueError:
        absorb, order = 0.35, 12
    room = pra.ShoeBox(size, fs=SR, materials=pra.Material(absorb), max_order=min(order, 12))
    ear = rng.uniform([1, 1, 1.1], [size[0] - 1, size[1] - 1, 1.7])
    room.add_microphone(ear)
    for k in range(people):
        for _ in range(50):
            turn, far = rng.uniform(0, 2 * np.pi), rng.uniform(0.6, 1.8 if k == 0 else 4.0)
            spot = ear + far * np.array([np.cos(turn), np.sin(turn), 0]) + [0, 0, rng.uniform(-0.3, 0.3)]
            if np.all(spot > 0.2) and np.all(spot < size - 0.2):
                break
        else:
            spot = np.clip(spot, 0.2, size - 0.2)
        room.add_source(spot)
    room.compute_rir()
    full, early = np.zeros((people, n), np.float32), np.zeros((people, n), np.float32)
    for k in range(people):
        h = np.asarray(room.rir[0][k], np.float32)
        first = int(np.argmax(np.abs(h)))
        h = h[max(0, first - 8):][:n] / (np.abs(h[first]) + 1e-9)     # direct sound at time zero, level one
        full[k, :len(h)] = h
        cut = min(len(h), 8 + int(0.02 * SR))
        early[k, :cut] = h[:cut]                                      # what we want to keep: the first 20 ms
    return full, early


def loudness(x):
    return np.sqrt(np.mean(x ** 2) + 1e-9)


def microphone(rng):
    """A made-up microphone: up to 8 dB louder or quieter from pitch to pitch, sometimes without the lowest or highest
    sounds. Returns a function, so that one person's sound and voice sample go through the same one."""
    at, up = np.log(np.geomspace(60, 8000, 7)), rng.uniform(-8, 8, 7)
    low = rng.uniform(60, 250) if rng.random() < 0.5 else 0
    high = rng.uniform(3400, 7500) if rng.random() < 0.3 else SR

    def hear(x):
        f = np.fft.rfftfreq(len(x), 1 / SR)
        shape = 10 ** (np.interp(np.log(np.maximum(f, 1)), at, up) / 20)
        shape = shape / np.sqrt(1 + (low / np.maximum(f, 1)) ** 4) / np.sqrt(1 + (f / high) ** 16)
        y = np.fft.irfft(np.fft.rfft(x) * shape, len(x)).astype(np.float32)
        return y * (loudness(x) / loudness(y))
    return hear


def call(x, level):
    """Through Opus, which web calls use, and back. level 0.8 is about 60 kbit/s and 0.95 about 20. Adds no delay."""
    import soundfile as sf
    file = io.BytesIO()
    sf.write(file, x, SR, format="OGG", subtype="OPUS", compression_level=float(level))
    file.seek(0)
    y = sf.read(file, dtype="float32")[0]
    return np.pad(y[:len(x)], (0, max(0, len(x) - len(y))))


class Mixtures:
    """Endless fresh examples: room sound, a few seconds of the wanted voice, and the answer.

    plain=True   two people, no noise, no echo: the Libri2Mix benchmark conditions
    plain=False  up to three other people, noise, echo, silent stretches, imperfect voice samples
    calls=True   that, plus different microphones and the sound compression of web calls
    """

    def __init__(self, bank, noise=None, rooms=None, plain=True, seconds=3.0, voice_seconds=3.0, seed=0, calls=False):
        self.calls = calls and not plain
        self.bank, self.noise, self.rooms, self.plain = bank, noise, rooms, plain
        self.n, self.v, self.seed = int(seconds * SR), int(voice_seconds * SR), seed

    def __iter__(self):
        import torch
        info = torch.utils.data.get_worker_info()
        rng = np.random.default_rng([self.seed, info.id if info else 0, torch.initial_seed() % 2 ** 31])
        while True:
            yield self.example(rng)

    def _voice(self, rng, person, n, avoid=None):
        """n samples of one person: a random part of a recording, topped up if it is short."""
        options = self.bank.by[person]
        i = rng.choice(options)
        while avoid is not None and i == avoid and len(options) > 1:
            i = rng.choice(options)
        spare = self.bank.length[i] - n
        x = self.bank.get(i, int(rng.integers(0, spare + 1)) if spare > 0 else 0, n)
        while len(x) < n:
            x = np.concatenate([x, self.bank.get(rng.choice(options))[:n - len(x)]])
        return x, i

    def example(self, rng):
        others = 1 if self.plain else int(rng.choice([0, 1, 2, 3], p=[0.1, 0.45, 0.3, 0.15]))
        people = rng.choice(len(self.bank.people), others + 1, replace=False)
        people = [self.bank.people[k] for k in people]
        wanted, used = self._voice(rng, people[0], self.n)
        voice, _ = self._voice(rng, people[0], self.v, avoid=used)
        crowd = [self._voice(rng, p, self.n)[0] for p in people[1:]]
        levels = rng.uniform(-33, -25, others + 1) if self.plain else rng.uniform(-38, -22, others + 1)
        gain = lambda x, db: x * (10 ** (db / 20) / loudness(x))
        wanted, crowd = gain(wanted, levels[0]), [gain(x, db) for x, db in zip(crowd, levels[1:])]
        voice = gain(voice, rng.uniform(-33, -22))
        if not self.plain:
            from scipy.signal import fftconvolve
            if self.calls:
                mics = [microphone(rng) if rng.random() < 0.8 else np.copy for _ in people]
                wanted, voice, crowd = mics[0](wanted), mics[0](voice), [m(x) for m, x in zip(mics[1:], crowd)]
            for x in [wanted, *crowd]:                              # people pause and start
                if rng.random() < 0.3:
                    a, b = np.sort(rng.integers(0, self.n, 2))
                    x[a:b] = 0
            if others and rng.random() < 0.08:
                wanted[:] = 0                                       # the chosen person says nothing
            keep = wanted
            if self.rooms is not None and rng.random() < 0.8:
                full, early = (r[rng.integers(len(self.rooms[0]))] for r in self.rooms)
                keep = fftconvolve(wanted, early[0])[:self.n]
                wanted = fftconvolve(wanted, full[0])[:self.n]
                crowd = [fftconvolve(x, full[k + 1])[:self.n] for k, x in enumerate(crowd)]
                voice = fftconvolve(voice, full[0])[:self.v]
            if crowd and rng.random() < 0.7:                        # lips never give a perfectly clean sample
                leak, _ = self._voice(rng, people[1], self.v)
                voice = voice + gain(leak, 20 * np.log10(loudness(voice)) - rng.uniform(6, 25))
            mix = wanted + sum(crowd, np.zeros(self.n, np.float32))
            if self.noise is not None and rng.random() < 0.8:
                hiss = self._noise(rng, self.n)
                mix = mix + gain(hiss, levels[0] - rng.uniform(0, 25))
            wanted = keep
        else:
            mix = wanted + crowd[0]
        top = max(1.0, np.abs(mix).max() / 0.95)
        if self.calls and rng.random() < 0.6:                       # the answer stays as it was before the call
            level = rng.uniform(0.8, 0.95)
            return tuple(np.asarray(a, np.float32) for a in (call(mix / top, level), call(voice, level), wanted / top))
        return tuple(np.asarray(a, np.float32) for a in (mix / top, voice, wanted / top))

    def _noise(self, rng, n):
        i = int(rng.integers(len(self.noise.ids)))
        spare = self.noise.length[i] - n
        x = self.noise.get(i, int(rng.integers(0, spare + 1)) if spare > 0 else 0, n)
        return np.resize(x, n)
