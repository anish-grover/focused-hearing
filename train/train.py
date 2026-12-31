"""Train the voice follower.

    python train/train.py --setup benchmark --hours 1      two clean voices, to compare with published models
    python train/train.py --setup real --start built-in   noise, echo and crowds
    python train/train.py --setup call --start built-in   that, plus call compression and many microphones: for the app

It uses an NVIDIA GPU, an Apple GPU or the CPU, whichever is there. It stops at --hours whatever happens, keeps the best
checkpoint by score on held-out people, and carries on from the last checkpoint if you run it again with the same --name.

Free GPUs come in short sessions. Give the whole plan with --total-hours and run the same command in each session:
    python train/train.py --hours 8 --total-hours 24 --repo you/focused-hearing
"""
import argparse
import copy
import json
import math
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import benchmark                                    # noqa: E402
import data                                         # noqa: E402
from focused_hearing.follower import SIZES, Follower, export  # noqa: E402


def loss_fn(out, want, mix):
    """Quality when the person speaks (level included, so it plays at the right loudness); silence when not."""
    out, want, mix = out.float(), want.float(), mix.float()
    energy = lambda x: (x ** 2).sum(-1)
    speaks = energy(want) > 1e-3 * energy(mix)
    snr = 10 * torch.log10((energy(want) + 1e-7) / (energy(out - want) + 1e-3 * energy(want) + 1e-7))
    part = want * ((out * want).sum(-1) / (energy(want) + 1e-7))[:, None]
    shape = 10 * torch.log10((energy(part) + 1e-7) / (energy(out - part) + 1e-3 * energy(part) + 1e-7))
    quiet = 10 * torch.log10((energy(out) + 1e-3 * energy(mix)) / (energy(mix) + 1e-7) + 1e-7)
    return torch.where(speaks, -(snr + shape) / 2, quiet * 0.3).mean()


def held_out(model, sets, device):
    """Mean improvement and right-person rate on fixed mixtures of people never trained on."""
    model.eval()
    gains, silent = [], []
    with torch.inference_mode():
        for mix, voice, want in sets:
            out = model(mix.to(device), voice.to(device)).float().cpu().numpy()
            for o, m, w in zip(out, mix.numpy(), want.numpy()):
                if (w ** 2).sum() > 1e-3 * (m ** 2).sum():
                    gains.append(benchmark.si_sdr(o, w) - benchmark.si_sdr(m, w))
                else:
                    silent.append(10 * np.log10(((o ** 2).sum() + 1e-9) / ((m ** 2).sum() + 1e-9)))
    model.train()
    g = np.array(gains)
    result = {"gain_db": float(g.mean()), "right_person": float((g > 1).mean())}
    if silent:
        result["when_silent_db"] = float(np.mean(silent))
    return result


class Fresh(torch.utils.data.IterableDataset):
    """At the top of the file so that worker processes on macOS and Windows can load it."""

    def __init__(self, *args, **options):
        self.made_from = args, options

    def __iter__(self):
        args, options = self.made_from
        return iter(data.Mixtures(*args, **options))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--setup", choices=["benchmark", "real", "call"], default="benchmark")
    p.add_argument("--size", choices=list(SIZES), default="live")
    p.add_argument("--speech", choices=["mini", "100", "460"], default="100",
                   help="hours of speech; 100 matches the published models, mini (5 h) is for trying things out")
    p.add_argument("--also", nargs="*", default=[], choices=list(data.LANGUAGES), metavar="LANGUAGE",
                   help="add Indian languages, for example: --also hindi punjabi (accept the dataset's terms first)")
    p.add_argument("--hours", type=float, default=1.0, help="stop after this long, setup and final test included")
    p.add_argument("--total-hours", type=float, help="training time over all sessions, if you will run this more than once")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--seconds", type=float, default=3.0, help="length of each training example")
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--start", help="begin from these weights: a file, hub:path for one in --repo, or built-in")
    p.add_argument("--name", help="folder for this run")
    p.add_argument("--folder", default=os.environ.get("FH_DATA", "training-data"))
    p.add_argument("--repo", help="Hugging Face model repo to save to, for example you/focused-hearing")
    p.add_argument("--workers", type=int, default=max(1, min(8, (os.cpu_count() or 2) - 1)))
    p.add_argument("--check-every", type=float, default=10, help="minutes between held-out tests")
    p.add_argument("--rooms", type=int, default=2000)
    p.add_argument("--banks", help="folder with ready-made train/ and dev/ banks (for trying this without downloads)")
    a = p.parse_args()

    torch.set_float32_matmul_precision("high")
    begun = time.time()
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    if device == "cpu":
        torch.backends.mkldnn.enabled = platform.machine().lower() not in ("arm64", "aarch64")
    name = a.name or f"{a.setup}-{a.size}"
    run = Path(a.folder) / "runs" / name
    run.mkdir(parents=True, exist_ok=True)
    plain = a.setup == "benchmark"
    print(f"Run {name} on {torch.cuda.get_device_name() if device == 'cuda' else 'the Apple GPU' if device == 'mps' else 'the CPU'}, {a.hours:g} h at most", flush=True)

    if a.banks:
        speech, dev = data.Bank(Path(a.banks) / "train"), data.Bank(Path(a.banks) / "dev")
        extra, test, noise, rooms = {}, None, None, None if plain else data.rooms(a.folder, a.rooms)
    else:
        mini = a.speech == "mini"                                   # learns from the small set, is checked on the test people
        speech, test = data.speech("dev" if mini else a.speech, a.folder), data.speech("test", a.folder)
        dev = test if mini else data.speech("dev", a.folder)
        test = None if mini else test
        extra = {x: data.indian(x, a.folder) for x in a.also}
        if extra:                                                   # the last ten people of each language are kept for testing
            speech = data.Banks([speech, *(data.Bank(b.path, slice(None, -10)) for b in extra.values())])
        noise, rooms = (None, None) if plain else (data.noise(a.folder), data.rooms(a.folder, a.rooms))
    assert not set(speech.people) & set(dev.people), "the same person is in training and held-out speech"

    calls = a.setup == "call"

    def fixed(bank, groups):
        mixtures, rng = data.Mixtures(bank, noise, rooms, plain, seconds=4, calls=calls), np.random.default_rng(1)
        rows = [[mixtures.example(rng) for _ in range(16)] for _ in range(groups)]
        return [[torch.from_numpy(np.stack(x)) for x in zip(*r)] for r in rows]

    checks = fixed(dev, 12 if device == "cuda" else 5)
    abroad = {x: fixed(data.Bank(b.path, slice(-10, None)), 6) for x, b in extra.items()}

    model = Follower(a.size).to(device)
    want = [f for f in ("last.pt", "best.pt") if a.repo and not (run / f).exists()]
    if a.start == "built-in":
        a.start = HERE.parent / "focused_hearing/assets/follower/best.pt"
    elif a.start and a.start.startswith("hub:"):
        from huggingface_hub import hf_hub_download
        a.start = hf_hub_download(a.repo, a.start[4:])
    if a.start:
        model.load_state_dict(torch.load(a.start, map_location=device, weights_only=True)["model"])
    smooth = copy.deepcopy(model).requires_grad_(False)            # running average: steadier than the last step
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01, betas=(0.9, 0.98))
    step, used, best = 0, 0.0, -99.0
    last = run / "last.pt"
    if want:                                                        # a new machine: fetch what earlier sessions saved
        from huggingface_hub import hf_hub_download
        from huggingface_hub.errors import EntryNotFoundError, RepositoryNotFoundError
        try:
            for f in want:
                (run / f).write_bytes(Path(hf_hub_download(a.repo, f"runs/{name}/{f}")).read_bytes())
        except (EntryNotFoundError, RepositoryNotFoundError):       # the first session; any other failure should stop us
            pass
    if last.exists():
        old = torch.load(last, map_location=device, weights_only=True)
        model.load_state_dict(old["live"]), smooth.load_state_dict(old["model"]), opt.load_state_dict(old["opt"])
        step, used, best = old["step"], old["used"], old["best"]
        print(f"Carrying on from step {step}, {used / 3600:.1f} h in", flush=True)
    print(f"{sum(p.numel() for p in model.parameters()) / 1e6:.2f} M parameters", flush=True)

    loader = iter(torch.utils.data.DataLoader(Fresh(speech, noise, rooms, plain, a.seconds, a.seconds, seed=step, calls=calls), batch_size=a.batch, num_workers=a.workers,
                                              pin_memory=device == "cuda", persistent_workers=a.workers > 0))

    ready = time.time()
    # Leave time for the final test: 6,000 clips takes a while.
    ends = begun + a.hours * 3600 - (0 if test is None else min(900, a.hours * 3600 * 0.2))
    budget = a.total_hours * 3600 if a.total_hours else max(1.0, ends - ready) + used
    ends = min(ends, ready + max(0.0, budget - used))
    print(f"Set up in {(ready - begun) / 60:.1f} min; training for {(ends - ready) / 60:.0f} min", flush=True)
    log, seen, checked, window = open(run / "log.jsonl", "a"), 0, time.time(), []

    def save(what, file):
        torch.save(what, file.with_suffix(".new"))                  # a session cut short here cannot spoil the old file
        file.with_suffix(".new").replace(file)

    sent = 0.0

    def upload(files, wait=0):
        nonlocal sent
        if a.repo and time.time() - sent > wait:
            sent = time.time()
            from huggingface_hub import HfApi
            for f in files:
                HfApi().upload_file(path_or_fileobj=str(f), path_in_repo=f"runs/{name}/{Path(f).name}", repo_id=a.repo)

    def check(wait=0):
        nonlocal best
        r = held_out(smooth, checks, device)
        r.update(step=step, minutes=round((time.time() - ready) / 60, 1), loss=round(float(np.mean(window or [0])), 2))
        print("  held-out people: " + json.dumps(r), flush=True)
        log.write(json.dumps(r) + "\n"), log.flush()
        if r["gain_db"] > best:
            best = r["gain_db"]
            save({"config": model.config, "model": smooth.state_dict(), "step": step, "setup": a.setup, "speech": a.speech},
                 run / "best.pt")
        save({"live": model.state_dict(), "model": smooth.state_dict(), "opt": opt.state_dict(), "step": step,
              "used": used + time.time() - ready, "best": best}, last)
        upload([f for f in (run / "best.pt", last, run / "log.jsonl") if f.exists()], wait)
        window.clear()

    model.train()
    while time.time() < ends:
        mix, voice, want = (x.to(device, non_blocking=True) for x in next(loader))
        done = min(1.0, (used + time.time() - ready) / budget)      # the schedule follows the clock, so any budget works
        warm = min(1.0, (step + 1) / 500)
        for g in opt.param_groups:
            g["lr"] = a.lr * warm * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * done)))
        loss = loss_fn(model(mix, voice), want, mix)                # full precision: the model is small
        opt.zero_grad(set_to_none=True)
        loss.backward()
        size = torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        if torch.isfinite(size):
            opt.step()
        step, seen = step + 1, seen + 1
        with torch.no_grad():
            for s, m in zip(smooth.parameters(), model.parameters()):
                s.lerp_(m, 1 - min(0.999, step / (step + 10)))
        window.append(loss.item())
        if seen in (50, 300):
            rate = seen / (time.time() - ready)
            print(f"  {rate:.1f} steps a second: about {rate * (ends - ready):,.0f} steps in this run", flush=True)
        if time.time() - checked > a.check_every * 60:
            check(wait=25 * 60)                                     # saved here every time, on the Hub every half hour
            checked = time.time()
    check()
    spent = used + time.time() - ready
    if a.total_hours and spent < budget * 0.99:
        print(f"\n{spent / 3600:.1f} of {a.total_hours:g} hours done. Run the same command again to carry on.", flush=True)
        return

    chosen = Follower(a.size).to(device)
    chosen.load_state_dict(torch.load(run / "best.pt", map_location=device, weights_only=True)["model"])
    result = {"run": name, "size": a.size, "parameters": sum(p.numel() for p in model.parameters()),
              "steps": step, "also": a.also, "speech_hours": None if a.banks or a.speech == "mini" else int(a.speech), "held_out": held_out(chosen, checks, device)}
    result.update({f"held_out_{x}": held_out(chosen, c, device) for x, c in abroad.items()})
    if test is not None:
        spare = begun + a.hours * 3600 - time.time()
        probe = time.time()
        benchmark.score(chosen, test, limit=60, device=device)
        whole = (time.time() - probe) / 60 * 6000
        limit = None if whole < spare * 0.8 else max(200, int(6000 * spare * 0.8 / whole))
        result["libri2mix_test"] = benchmark.score(chosen, test, limit=limit, device=device)
        result["libri2mix_test"]["complete"] = limit is None
    export(chosen, run)
    (run / "result.json").write_text(json.dumps(result, indent=1))
    upload([run / f for f in ("result.json", "learn.onnx", "follow.onnx", "follower.json")])
    print("RESULT " + json.dumps(result), flush=True)
    print(f"\nTo use it on your computer:\n  focused-hearing install {'you/repo:runs/' + name if a.repo else run}", flush=True)


if __name__ == "__main__":
    main()
