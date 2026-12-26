"""Train the voice follower.

    python train/train.py --setup benchmark --hours 1      two clean voices, to compare with published models
    python train/train.py --setup real --start <file.pt>   noise, echo, crowds: the model people will use

It stops at --hours whatever happens, keeps the best checkpoint by score on held-out people,
and carries on from the last checkpoint if you run it again with the same --name.
"""
import argparse
import copy
import json
import math
import os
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


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--setup", choices=["benchmark", "real"], default="benchmark")
    p.add_argument("--size", choices=list(SIZES), default="live")
    p.add_argument("--speech", choices=["100", "460"], default="100",
                   help="hours of speech; 100 matches the published models")
    p.add_argument("--hours", type=float, default=1.0, help="stop after this long, setup and final test included")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--seconds", type=float, default=3.0, help="length of each training example")
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--start", help="begin from these weights (hub:path for a file in --repo)")
    p.add_argument("--name", help="folder for this run")
    p.add_argument("--folder", default=os.environ.get("FH_DATA", "training-data"))
    p.add_argument("--repo", help="Hugging Face model repo to save to, for example you/focused-hearing")
    p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--check-every", type=float, default=10, help="minutes between held-out tests")
    p.add_argument("--rooms", type=int, default=2000)
    p.add_argument("--banks", help="folder with ready-made train/ and dev/ banks (for trying this without downloads)")
    a = p.parse_args()

    torch.set_float32_matmul_precision("high")
    begun, device = time.time(), "cuda" if torch.cuda.is_available() else "cpu"
    name = a.name or f"{a.setup}-{a.size}"
    run = Path(a.folder) / "runs" / name
    run.mkdir(parents=True, exist_ok=True)
    plain = a.setup == "benchmark"
    print(f"Run {name} on {torch.cuda.get_device_name() if device == 'cuda' else 'CPU'}, {a.hours:g} h at most", flush=True)

    if a.banks:
        speech, dev = data.Bank(Path(a.banks) / "train"), data.Bank(Path(a.banks) / "dev")
        test, noise, rooms = None, None, None if plain else data.rooms(a.folder, a.rooms)
    else:
        speech, dev = data.speech(a.speech, a.folder), data.speech("dev", a.folder)
        test = data.speech("test", a.folder)
        noise, rooms = (None, None) if plain else (data.noise(a.folder), data.rooms(a.folder, a.rooms))
    assert not set(speech.people) & set(dev.people), "the same person is in training and held-out speech"

    checks = []
    fixed, rng = data.Mixtures(dev, noise, rooms, plain, seconds=4), np.random.default_rng(1)
    for _ in range(12 if device == "cuda" else 5):
        rows = [fixed.example(rng) for _ in range(16)]
        checks.append([torch.from_numpy(np.stack(x)) for x in zip(*rows)])

    model = Follower(a.size).to(device)
    if a.start and a.start.startswith("hub:"):
        from huggingface_hub import hf_hub_download
        a.start = hf_hub_download(a.repo, a.start[4:])
    if a.start:
        model.load_state_dict(torch.load(a.start, map_location=device, weights_only=True)["model"])
    smooth = copy.deepcopy(model).requires_grad_(False)            # running average: steadier than the last step
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=0.01, betas=(0.9, 0.98))
    step, used, best = 0, 0.0, -99.0
    last = run / "last.pt"
    if a.repo and not last.exists():
        from huggingface_hub import hf_hub_download
        from huggingface_hub.errors import HfHubHTTPError
        try:
            last.write_bytes(Path(hf_hub_download(a.repo, f"runs/{name}/last.pt")).read_bytes())
        except HfHubHTTPError:
            pass
    if last.exists():
        old = torch.load(last, map_location=device, weights_only=True)
        model.load_state_dict(old["live"]), smooth.load_state_dict(old["model"]), opt.load_state_dict(old["opt"])
        step, used, best = old["step"], old["used"], old["best"]
        print(f"Carrying on from step {step}", flush=True)
    print(f"{sum(p.numel() for p in model.parameters()) / 1e6:.2f} M parameters", flush=True)

    class Fresh(torch.utils.data.IterableDataset):
        def __iter__(self):
            return iter(data.Mixtures(speech, noise, rooms, plain, a.seconds, a.seconds, seed=step))

    loader = iter(torch.utils.data.DataLoader(Fresh(), batch_size=a.batch, num_workers=a.workers,
                                              pin_memory=device == "cuda", persistent_workers=a.workers > 0))

    ready = time.time()
    # Leave time for the final test: 6,000 clips takes a while.
    ends = begun + a.hours * 3600 - (0 if test is None else min(900, a.hours * 3600 * 0.2))
    budget = max(1.0, ends - ready) + used
    print(f"Set up in {(ready - begun) / 60:.1f} min; training for {(ends - ready) / 60:.0f} min", flush=True)
    log, seen, checked, window = open(run / "log.jsonl", "a"), 0, time.time(), []

    def keep(file):
        torch.save({"config": model.config, "model": smooth.state_dict(), "step": step, "setup": a.setup,
                    "speech": a.speech}, file)

    def upload(files):
        if a.repo:
            from huggingface_hub import HfApi
            for f in files:
                HfApi().upload_file(path_or_fileobj=str(f), path_in_repo=f"runs/{name}/{Path(f).name}", repo_id=a.repo)

    def check():
        nonlocal best
        r = held_out(smooth, checks, device)
        r.update(step=step, minutes=round((time.time() - ready) / 60, 1), loss=round(float(np.mean(window or [0])), 2))
        print("  held-out people: " + json.dumps(r), flush=True)
        log.write(json.dumps(r) + "\n"), log.flush()
        if r["gain_db"] > best:
            best = r["gain_db"]
            keep(run / "best.pt")
        torch.save({"live": model.state_dict(), "model": smooth.state_dict(), "opt": opt.state_dict(), "step": step,
                    "used": used + time.time() - ready, "best": best}, last)
        upload([run / "best.pt", last, run / "log.jsonl"])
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
            check()
            checked = time.time()
    check()

    chosen = Follower(a.size).to(device)
    chosen.load_state_dict(torch.load(run / "best.pt", map_location=device, weights_only=True)["model"])
    result = {"run": name, "size": a.size, "parameters": sum(p.numel() for p in model.parameters()),
              "steps": step, "speech_hours": None if a.banks else int(a.speech), "held_out": held_out(chosen, checks, device)}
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


if __name__ == "__main__":
    main()
