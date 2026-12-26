"""The exact Libri2Mix test other papers report, rebuilt from its published recipe.

3,000 two-person mixtures, each scored twice (once per person), with the fixed voice samples
that SpeakerBeam published and WeSep also uses. 16 kHz, shortest-length version, no noise.
"""
import csv
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent / "recipes"
# SpeakerBeam's licence allows evaluation but not redistribution, so this list is fetched, never shipped.
SAMPLES = ("https://raw.githubusercontent.com/BUTSpeechFIT/speakerbeam/main/egs/libri2mix/data/wav8k/min/"
           "{split}/map_mixture2enrollment")


def voice_samples(split):
    path = Path.home() / f".cache/focused_hearing/{split}_voice_samples.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(SAMPLES.format(split=split), timeout=60) as r:
            path.write_bytes(r.read())
    return path.read_text().splitlines()


def cases(split="test"):
    rows = {r["mixture_ID"]: r for r in csv.DictReader(open(HERE / f"libri2mix_{split}-clean.csv"))}
    for line in voice_samples(split):
        mix, target, sample = line.split()
        folder, other = sample.split("/")
        yield rows[mix], mix.split("_").index(target), rows[other], int(folder[1]) - 1


def sources(bank, row):
    """Both voices at the published levels, cut to the shorter one."""
    x = [bank.get(bank.at[Path(row[f"source_{k}_path"]).stem]) * float(row[f"source_{k}_gain"]) for k in (1, 2)]
    n = min(map(len, x))
    return [v[:n] for v in x]


def si_sdr(est, ref):
    est, ref = est - est.mean(), ref - ref.mean()
    part = ref * (est @ ref) / (ref @ ref + 1e-9)
    return 10 * np.log10((part @ part + 1e-9) / (((est - part) ** 2).sum() + 1e-9))


def score(model, bank, split="test", limit=None, device="cuda"):
    """Average improvement, and how often the right person comes out (gain above 1 dB, as in WeSep)."""
    import torch
    gains, wrong, repeat = [], 0, []
    todo = list(cases(split))
    if limit:                                                      # an even spread, for quick checks
        todo = todo[::max(1, len(todo) // limit)][:limit]
    model.eval()
    for row, k, sample, s in todo:
        voices = sources(bank, row)
        mix, voice = sum(voices), sources(bank, sample)[s]
        with torch.inference_mode():
            out = model(*(torch.from_numpy(a)[None].to(device) for a in (mix, voice)))[0].float().cpu().numpy()
        gains.append(si_sdr(out, voices[k]) - si_sdr(mix, voices[k]))
        repeat.append(row["mixture_ID"].split("_")[k] == sample["mixture_ID"].split("_")[s])
        wrong += si_sdr(out, voices[1 - k]) > si_sdr(out, voices[k])
    gains = np.array(gains)
    return {"tests": len(gains), "gain_db": float(gains.mean()), "median_db": float(np.median(gains)),
            "right_person": float((gains > 1).mean()), "other_person": wrong / len(gains),
            # 71 of the 6,000 official samples are the very recording being tested; also score without them.
            "gain_db_new_samples_only": float(gains[~np.array(repeat)].mean())}
