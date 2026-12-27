"""How well did it work? Needs the true voice, so this is for tests, not for real rooms."""
import numpy as np


def si_sdr(got, want):
    """Closeness of `got` to `want` in dB, ignoring loudness. Higher is better."""
    got, want = got - got.mean(), want - want.mean()
    part = want * (got @ want) / (want @ want + 1e-9)
    return float(10 * np.log10((part @ part + 1e-9) / ((got - part) @ (got - part) + 1e-9)))


def gain(got, room, want):
    """dB of improvement over the untouched room sound."""
    return si_sdr(got, want) - si_sdr(room, want)


def right_person(got, want, others):
    """Is the output closer to the chosen person than to anyone else?"""
    return all(si_sdr(got, want) > si_sdr(got, x) for x in others)
