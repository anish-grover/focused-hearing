# How the voice follower works

The follower is the small model that runs every 10 ms. The code is in [`focused_hearing/follower.py`](../focused_hearing/follower.py).

1. **Spectrum.** A 20 ms window moves in 10 ms steps over 16 kHz mono sound.
2. **Bands.** Convolutions reduce 161 frequency bins to 41 bands, or 81 in `large`.
3. **Learning a voice.** A few seconds of the person go through the same front end and become a memory with one entry per 40 ms.
4. **Following it.** Each block compares the room with the memory using attention, then looks across frequency, then along time. Only the past is used.
5. **Output.** The model predicts a complex mask, applies it to the room and rebuilds the sound.

**Why a voice sample and not a voice print?** In [WeSep's](https://www.isca-archive.org/interspeech_2026/zhang26k_interspeech.pdf) published live comparison, a voice clip scored 14.15 dB and a single voice print scored 6.87 dB.

**Training goal.** When the person speaks, the loss rewards quality and correct loudness. When they are silent it rewards silence, so the model learns not to play someone else.

## Sizes

| Size | Parameters | For | Time per 10 ms step ¹ |
| --- | --- | --- | --- |
| `tiny` | 0.10 M | Trying the code | 0.7 ms |
| `small` | 0.54 M | Phones | 1.6 ms |
| `live` | 0.99 M | Laptops | 2.3 ms |
| `large` | 1.18 M | Finer bands, about twice the work | Not measured |

¹ Median, one CPU thread, Apple M4.

The model itself adds 20 ms: 10 to collect a step and 10 of overlap. Sound hardware comes on top.

## Use it from Python

```python
import torch
from focused_hearing.follower import HOP, load

model = load("training-data/runs/benchmark-live/best.pt")

# voice_sample: (1, samples), a few seconds of the person
# room:         (1, samples), both mono, 16 kHz
with torch.no_grad():
    memory = model.learn(voice_sample)
    state = torch.zeros(1, model.state_size)
    out = []
    for i in range(0, room.shape[1] - HOP + 1, HOP):
        sound, state = model.step(room[:, i:i + HOP], memory, state)
        out.append(sound)
```

Without PyTorch, use the exported files:

| File | Inputs | Outputs |
| --- | --- | --- |
| `learn.onnx` | `voice` | `memory` |
| `follow.onnx` | `chunk`, `memory`, `state` | `voice`, `next` |

`follower.json` gives the state size. The first state is all zeros.

## The benchmark

`train/benchmark.py` rebuilds the Libri2Mix test from its published recipe: 3,000 two-person mixtures, each scored once per person, at 16 kHz without noise, with the voice samples SpeakerBeam published. If time is short, `train.py` scores an even spread and marks the result `"complete": false`.

Two things to say when comparing with papers: we mix fresh training examples, which helps our score, and 71 of the 6,000 official voice samples are the very recording being tested. `gain_db_new_samples_only` leaves those out.
