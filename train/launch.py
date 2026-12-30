"""Train on Hugging Face from your own computer. Nothing heavy runs here.

    pip install -U huggingface_hub
    hf auth login                                   a token with write access; it stays on your computer
    python train/launch.py                          1-hour trial: does it learn, how fast, what would more cost?
    python train/launch.py --setup benchmark --hours 12
    python train/launch.py --setup real --speech 460 --hours 16 --start-run benchmark-live
    python train/launch.py --code-only              free: only upload the code, for the Colab and Kaggle notebooks

Prices are Hugging Face's, checked 27 December 2026. The job is stopped at the time you give,
so it can never cost more than the amount shown before you say yes.
"""
import argparse
import sys
from pathlib import Path

PRICE = {"t4-small": 0.40, "t4-medium": 0.60, "l4x1": 0.80, "a10g-small": 1.00, "a10g-large": 1.50,
         "l40sx1": 1.80, "a100-large": 2.50, "rtx-pro-6000": 2.75, "h200": 5.00}
CODE = Path(__file__).resolve().parent.parent


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--setup", choices=["benchmark", "real", "call"], default="benchmark")
    p.add_argument("--size", default="live")
    p.add_argument("--speech", choices=["100", "460"], default="100")
    p.add_argument("--also", nargs="*", default=[], help="Indian languages to add, for example: hindi punjabi")
    p.add_argument("--hours", type=float, default=1.0)
    p.add_argument("--gpu", choices=list(PRICE), default="a10g-large")
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--start-run", help="begin from the best weights of an earlier run, or built-in for the ones that come with the app")
    p.add_argument("--name", help="reuse a name to carry on that run")
    p.add_argument("--repo", help="default: your-name/focused-hearing (made private)")
    p.add_argument("--code-only", action="store_true", help="upload the training code to your private repo, start nothing")
    p.add_argument("--yes", action="store_true", help="skip the cost question")
    a = p.parse_args()
    from huggingface_hub import HfApi, get_token, run_uv_job
    api = HfApi()
    token = get_token()
    if not token:
        sys.exit("Sign in first: hf auth login")
    repo = a.repo or f"{api.whoami()['name']}/focused-hearing"

    def send_code():
        api.create_repo(repo, private=True, exist_ok=True)
        api.upload_folder(repo_id=repo, folder_path=CODE, path_in_repo="code", commit_message="Training code",
                          allow_patterns=["train/*.py", "train/recipes/*", "focused_hearing/__init__.py",
                                          "focused_hearing/follower.py", "focused_hearing/assets/follower/best.pt", "LICENSE"])

    if a.code_only:
        send_code()
        sys.exit(f"The training code is in {repo} (private). Open a notebook from notebooks/ next.")
    limit = a.hours + 0.25                                          # a little room to finish uploading
    print(f"{a.setup} training, {a.size} model, on {a.gpu} for up to {a.hours:g} h.\n"
          f"Cost: at most ${PRICE[a.gpu] * limit:.2f} from your Hugging Face credit.\nResults go to {repo} (private).")
    if not a.yes and input("Start? [y/N] ").strip().lower() != "y":
        sys.exit("Nothing was started.")
    send_code()
    options = ["--setup", a.setup, "--size", a.size, "--speech", a.speech, "--hours", str(a.hours),
               "--batch", str(a.batch), "--name", a.name or f"{a.setup}-{a.size}"]
    options += ["--also", *a.also] if a.also else []
    if a.start_run:
        options += ["--start", "built-in" if a.start_run == "built-in" else f"hub:runs/{a.start_run}/best.pt"]
    job = run_uv_job(str(CODE / "train/job.py"), script_args=[repo, *options], flavor=a.gpu,
                     timeout=f"{int(limit * 60)}m", secrets={"HF_TOKEN": token})
    print(f"Started. Watch it here: {job.url}\nWhen it ends, the last line starts with RESULT.")


if __name__ == "__main__":
    main()
