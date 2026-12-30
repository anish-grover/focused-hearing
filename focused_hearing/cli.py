"""Start the app, or use one part of it from the terminal.

    focused-hearing                       open the app in your browser
    focused-hearing --phone               also let your phone open it, over your Wi-Fi
    focused-hearing check                 what works on this computer
    focused-hearing clip talk.mp4         write one sound file per person, without the browser
    focused-hearing install FOLDER        use a live model you trained (or you/repo:runs/name on Hugging Face)
    focused-hearing speed                 time the live model
    focused-hearing measure               delay from microphone to earphones, with a loopback cable
"""
import argparse
import shutil
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path


def serve(a):
    import uvicorn

    from . import phone
    from .app import LOCAL, create_app
    from .ear import installed
    from .models import Models
    runtime = None
    try:
        runtime = phone.runtime(download=a.phone or installed())
    except Exception as e:
        print(f"The browser's sound runtime could not be fetched ({type(e).__name__}). Laptop sound still works.")
    options, key, hosts, address = {}, None, set(LOCAL), f"http://localhost:{a.port}"
    if a.phone:
        names = phone.addresses()
        if not names:
            raise SystemExit("This computer does not seem to be on a network your phone could reach.")
        cert, private, mark = phone.certificate(names)
        key, options = phone.new_key(), {"ssl_certfile": str(cert), "ssl_keyfile": str(private)}
        hosts |= set(names)
        address = f"https://{names[0]}:{a.port}/?key={key}#cert={mark}"
    app = create_app(Models(a.device).warm(), key, hosts, runtime=runtime)
    print(f"\n  Focused Hearing\n  {address}\n")
    if a.phone:
        import segno
        if sys.stdout.isatty():
            segno.make(address).terminal(compact=True)
        print("  Scan the code or open that address on your phone, on the same Wi-Fi. The key changes every time.\n"
              "  Your phone will warn about the certificate, because this computer made it. That is expected;\n"
              "  the long code after #cert= is its fingerprint. The glasses app checks it for you.\n")
    if not installed():
        print("  The live model is missing, so Live runs as a preview, about 1.6 s behind.\n")
    sys.stdout.flush()
    if not a.no_open:
        threading.Timer(1.2, webbrowser.open, (address,)).start()
    uvicorn.run(app, host="0.0.0.0" if a.phone else "127.0.0.1", port=a.port, log_level="warning", ws_max_size=2_000_000, **options)


def check(_):
    ok = True

    def line(name, test, need=True):
        nonlocal ok
        try:
            good, text = True, test()
        except Exception as e:
            good, text = False, f"{type(e).__name__}: {e}".splitlines()[0][:140]
            ok &= not need
        print(f"  {'ok' if good else 'no':<4}{name:<22}{text}")

    def lips():
        import numpy as np

        from .falcon import Falcon
        f, x, c = Falcon(), np.zeros(32000, np.float32), np.full((50, 96, 96), 107, np.uint8)
        t = time.time()
        for _ in range(3):
            f(x, c)
        return f"{(time.time() - t) / 3:.2f} s for 2 s of sound, on {f.device}" + (" (too slow for live)" if time.time() - t > 4.5 else "")

    def faces():
        import numpy as np

        from .faces import Finder
        f = Finder()
        f(np.zeros((360, 640, 3), np.uint8), 0)
        f.close()
        return "YuNet and MediaPipe"

    def ears():
        import sounddevice as sd
        return f"{sd.query_devices(kind='input')['name']} -> {sd.query_devices(kind='output')['name']}"

    def live():
        from .ear import BUILT_IN, installed, model_folder
        from .sound import speed
        if not installed():
            raise RuntimeError("the built-in model is missing: Live runs as a preview")
        return "%s, %.1f ms typical, %.1f ms worst 1 in 100, per 10 ms step" % (
            "built in" if model_folder() == BUILT_IN else "your own", *speed())

    from .media import ffmpeg
    from .prints import Prints
    line("FFmpeg", lambda: ffmpeg())
    line("Faces", faces)
    line("Lip model", lips)
    line("Voice prints", lambda: Prints() and "Resemblyzer")
    line("Sound card", ears, need=False)
    line("Live model", live, need=False)
    return 0 if ok else 1


def clip(a):
    from . import media
    from .clips import Clip
    from .models import Models
    source = Path(a.video)
    if not source.is_file():
        raise SystemExit(f"{source} was not found.")
    models, copy = Models(a.device), Path(shutil.copy(source, Path(tempfile.mkdtemp()) / "in"))
    c = Clip(copy, source.name, lambda: models.falcon)
    c.start()
    while c.thread.is_alive():
        if sys.stdout.isatty():
            print(f"\r  {c.stage:<8}{c.progress:5.0%}", end="", flush=True)
        c.thread.join(0.3)
    print()
    copy.parent.rmdir()
    if c.stage != "ready":
        c.delete()
        raise SystemExit(c.error)
    out = Path(a.out or source.with_suffix(""))
    out.mkdir(parents=True, exist_ok=True)
    for p in c.people:
        shutil.copy(c.folder / f"{p['id']}.wav", out / f"person-{p['id']}.wav")
        print(f"  person {p['id']}: {p['from']:.1f} to {p['to']:.1f} s{'' if p['talks'] else ', hardly speaks'} -> {out / ('person-%d.wav' % p['id'])}")
    c.delete()


def install(a):
    from .ear import MODEL, Follower, installed
    names = ("learn.onnx", "follow.onnx", "follower.json")
    if ":" in a.folder and not Path(a.folder).exists():
        from huggingface_hub import hf_hub_download
        repo, _, inside = a.folder.partition(":")
        files = [Path(hf_hub_download(repo, f"{inside.strip('/')}/{n}")) for n in names]
    else:
        files = [Path(a.folder) / n for n in names]
        if not installed(a.folder):
            raise SystemExit(f"{a.folder} needs these files: {', '.join(names)}. train/train.py writes them.")
    trial = MODEL.with_name("follower.new")
    shutil.rmtree(trial, ignore_errors=True)
    trial.mkdir(parents=True)
    for f, n in zip(files, names):
        shutil.copy(f, trial / n)
    Follower(trial)                                             # fails here, not in your ear
    shutil.rmtree(MODEL, ignore_errors=True)
    trial.rename(MODEL)
    from .sound import speed
    print(f"  Installed in {MODEL}\n  %.1f ms typical, %.1f ms worst 1 in 100, per 10 ms step" % speed())


def main(argv=None):
    p = argparse.ArgumentParser(prog="focused-hearing", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--phone", action="store_true", help="let a phone on your Wi-Fi open the app")
    p.add_argument("--port", type=int, default=7860)
    p.add_argument("--device", choices=["cpu", "cuda", "mps"], help="where to run the lip model")
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    sub = p.add_subparsers(dest="what")
    sub.add_parser("check"), sub.add_parser("speed"), sub.add_parser("measure")
    c = sub.add_parser("clip")
    c.add_argument("video"), c.add_argument("--out")
    sub.add_parser("install").add_argument("folder")
    a = p.parse_args(argv)
    if a.what in ("speed", "measure"):
        from . import sound
        sys.argv = ["sound", f"--{a.what}"]
        return sound.main()
    return {None: serve, "check": check, "clip": clip, "install": install}[a.what](a)


if __name__ == "__main__":
    sys.exit(main())
