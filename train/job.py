# /// script
# requires-python = ">=3.11"
# dependencies = ["torch>=2.7", "numpy", "scipy", "soundfile", "soxr", "pyarrow", "pyroomacoustics", "onnx", "huggingface_hub"]
# ///
"""Runs on Hugging Face's machine: fetch our code from the private model repo, then train."""
import os
import subprocess
import sys

from huggingface_hub import snapshot_download

repo, *options = sys.argv[1:]
code = snapshot_download(repo, allow_patterns=["code/**"], local_dir="/tmp/focused-hearing") + "/code"
os.environ.setdefault("FH_DATA", "/tmp/training-data")
sys.exit(subprocess.call([sys.executable, code + "/train/train.py", "--repo", repo, *options]))
