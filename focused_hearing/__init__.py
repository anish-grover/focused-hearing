"""Focused hearing: pick a face, hear only that person."""
__version__ = "0.2.0"

import os

os.environ.setdefault("GLOG_minloglevel", "2")          # MediaPipe is chatty
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
