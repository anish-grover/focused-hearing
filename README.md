# Focused hearing

Look at one person in a noisy room and hear only them, even after you look away.

Focused hearing is a research project towards AI glasses for people who struggle to follow one voice among many. A camera uses lip movement to learn *whose* voice to keep. A small sound model then follows that voice by sound alone, so the person can turn around or leave the picture.

**This repository holds the sound model, called the voice follower, and everything needed to train and score it.** The camera side and the live apps are not here yet.

> **Status: early research.** The model has only had a short training trial and is not usable for listening yet. It is not a medical device or a hearing aid.

## Contents

- [The idea](#the-idea)
- [What is in this repository](#what-is-in-this-repository)
- [Results so far](#results-so-far)
- [Quick start](#quick-start)
- [Training](#training)
- [Using a trained model](#using-a-trained-model)
- [How the voice follower works](#how-the-voice-follower-works)
- [Training data](#training-data)
- [Benchmark](#benchmark)
- [Known limits](#known-limits)
- [Roadmap](#roadmap)
- [Privacy and safety](#privacy-and-safety)
- [Related work](#related-work)
- [Licence and credits](#licence-and-credits)

## The idea

Existing options each miss something. Noise-cancelling earbuds quieten everyone. Directional systems follow where you face, not who you chose. Lip-based systems generally need the face to stay in view.

Focused hearing splits the job into two loops:

```mermaid
flowchart LR
    subgraph slow["Slow loop: whose voice? (not in this repo)"]
        cam[Camera] --> lips[Face and lip tracking]
        lips --> sample["Voice sample, 2-4 s"]
    end
    subgraph fast["Fast loop: every 10 ms"]
        mic[Microphone] --> follow["step()"]
        follow --> ear[Earphones]
    end
    sample --> learn["learn()"]
    learn -->|voice memory| follow
```

- **The slow loop** works out which voice belongs to the chosen face and collects a few seconds of it.
- **The fast loop** pulls that voice out of the room sound, 10 ms at a time.

Video never sits in the path of the sound, so a slow camera cannot delay what the wearer hears. This repository contains `learn()` and `step()`.

## What is in this repository

| Path | What it does |
| --- | --- |
| [`focused_hearing/follower.py`](focused_hearing/follower.py) | The voice follower: model, streaming step, checkpoint loading and ONNX export |
| [`train/train.py`](train/train.py) | Training loop, held-out checks, resume and final scoring |
| [`train/data.py`](train/data.py) | Downloads speech and noise, simulates rooms, mixes a fresh example every time |
| [`train/benchmark.py`](train/benchmark.py) | Rebuilds and scores the Libri2Mix two-speaker test |
| [`train/launch.py`](train/launch.py) | Starts a paid training job on Hugging Face, after showing the maximum cost |
| [`train/job.py`](train/job.py) | The script that job runs |
| [`train/recipes/`](train/recipes) | Libri2Mix mixture lists for the dev and test sets |
| [`notebooks/`](notebooks) | The Colab training trial, with its output |

**Not included:** the face and lip tracking, the live laptop and phone apps, the glasses app, and trained weights.

## Results so far

One trial of the `live` model on a free Colab GPU (Tesla T4), in the two-clean-voices setup. The session ended early, so this is the last saved check and not a finished result.

| Measure | Result |
| --- | --- |
| Training steps | 1,412 |
| Average improvement (SI-SDR) | +1.8 dB |
| Right person (improvement above 1 dB) | 56.8% of 192 held-out tests |

It has not been scored on the full Libri2Mix test. The target is the best live, sound-only result we found, from [WeSep (2026)](https://www.isca-archive.org/interspeech_2026/zhang26k_interspeech.pdf): **14.15 dB and 95.93% right person**.

These checks concern the code, not listening quality. They were run on an Apple M4 with untrained weights:

| Check | Result |
| --- | --- |
| Streaming output matches whole-clip output | Yes, within 1.1 × 10⁻⁷ |
| Output depends on future sound | No |
| ONNX export matches PyTorch | Yes, within 1.1 × 10⁻⁷ |
| Time per 10 ms step, `live`, one CPU thread | 2.3 ms median, 2.8 ms at the 99th percentile |
| Time per 10 ms step, `small`, one CPU thread | 1.6 ms median, 2.3 ms at the 99th percentile |

## Quick start

You need Python 3.11 or newer. Linux with an NVIDIA GPU is best for training; see [Known limits](#known-limits) for macOS.

```bash
git clone https://github.com/anish-grover/focused-hearing.git
cd focused-hearing
python -m venv .venv
source .venv/bin/activate
pip install torch numpy scipy soundfile soxr pyarrow pyroomacoustics onnx onnxruntime huggingface_hub
```

Check that the model runs. It is untrained here, so the output is not meaningful sound:

```python
import torch
from focused_hearing.follower import Follower

model = Follower("live").eval()
room = torch.randn(1, 16000) * 0.05       # 1 s of room sound at 16 kHz
voice = torch.randn(1, 48000) * 0.05      # 3 s of the person to follow

with torch.no_grad():
    print(model(room, voice).shape)       # torch.Size([1, 16000])
```

## Training

### On Colab, free

Open [`notebooks/focused_hearing_train_trial.ipynb`](notebooks/focused_hearing_train_trial.ipynb) in Google Colab, choose a GPU runtime and run the cells in order. The notebook carries its own copy of the training code, so later changes in this repository do not reach it. Free sessions can end without warning, and files on the Colab machine are lost when they do.

### On your own GPU

```bash
# Two clean voices, for comparison with published models
python train/train.py --setup benchmark --hours 1

# Crowds, noise and echo, starting from the benchmark model
python train/train.py --setup real --speech 460 --hours 16 \
    --start training-data/runs/benchmark-live/best.pt
```

The first run downloads the speech, which takes time and disk space. Training stops at `--hours`, including setup and the final test.

| Option | Default | Meaning |
| --- | --- | --- |
| `--setup` | `benchmark` | `benchmark`: two clean voices. `real`: up to three other people, noise, echo and silent targets |
| `--size` | `live` | `tiny`, `small`, `live` or `large`; see [model sizes](#model-sizes) |
| `--speech` | `100` | Hours of training speech, `100` or `460` |
| `--hours` | `1.0` | Time limit |
| `--batch` | `16` | Examples per step |
| `--check-every` | `10` | Minutes between held-out checks |
| `--workers` | CPU count − 1 | Data loading processes. Use `0` on macOS |
| `--folder` | `training-data` | Where downloads and runs are kept |
| `--name` | setup and size | Run folder. Reuse a name to carry on that run |

Each run writes these files to `training-data/runs/<name>/`:

| File | Contents |
| --- | --- |
| `best.pt` | Best weights by held-out score |
| `last.pt` | Everything needed to resume |
| `log.jsonl` | One line per held-out check |
| `result.json` | Final scores |
| `learn.onnx`, `follow.onnx`, `follower.json` | The exported model |

### On Hugging Face, paid

```bash
hf auth login
python train/launch.py --setup benchmark --hours 1
```

The launcher shows the most the job can cost and asks before starting. It creates a private model repository in your account, uploads the training code and saves results there. Prices are written into `launch.py` and were checked on 26 December 2026, so confirm them first.

## Using a trained model

`learn` runs once per voice sample. `step` runs for every 10 ms of sound:

```python
import torch
from focused_hearing.follower import HOP, load

model = load("training-data/runs/benchmark-live/best.pt")

# voice_sample: (1, samples), a few seconds of the chosen person
# room:         (1, samples), both float, mono, 16 kHz
with torch.no_grad():
    memory = model.learn(voice_sample)
    state = torch.zeros(1, model.state_size)
    out = []
    for i in range(0, room.shape[1] - HOP + 1, HOP):
        sound, state = model.step(room[:, i:i + HOP], memory, state)
        out.append(sound)
```

You can replace `memory` while streaming, to refresh the sample or switch person. To run without PyTorch, use the ONNX files:

| Model | Inputs | Outputs |
| --- | --- | --- |
| `learn.onnx` | `voice` | `memory` |
| `follow.onnx` | `chunk`, `memory`, `state` | `voice`, `next` (the state for the next step) |

`follower.json` gives the state size, and the first state is all zeros.

## How the voice follower works

1. **Spectrum.** A 20 ms window moves in 10 ms steps over 16 kHz mono sound. The transform is written as matrix products, so the export needs no FFT.
2. **Bands.** Convolutions reduce 161 frequency bins to 41 bands, or 81 in `large`.
3. **Learning a voice.** The voice sample goes through the same front end, then becomes a memory with one entry per 40 ms.
4. **Following it.** Each block compares the room with the memory band by band using attention, then looks across frequency, then along time. Only the past is used.
5. **Output.** The model predicts a complex mask, applies it to the room sound and rebuilds the waveform.

**Why a voice sample and not a voice print?** In WeSep's published live comparison, a voice clip scored 14.15 dB and a single voice print scored 6.87 dB.

**Training goal.** When the chosen person speaks, the loss rewards both quality and correct loudness. When they are silent, it rewards silence, so the model learns not to play someone else.

**Delay.** The model's window adds 20 ms: 10 ms to collect a step and 10 ms of overlap. Processing time and sound hardware come on top. The whole-system target is 30 ms, which has not been measured.

### Model sizes

| Size | Parameters | Intended for |
| --- | --- | --- |
| `tiny` | 0.10 M | Checking the code on a CPU |
| `small` | 0.54 M | Phones |
| `live` | 0.99 M | Laptops |
| `large` | 1.18 M | Finer frequency bands, about twice the work |

## Training data

| Data | Source | Licence |
| --- | --- | --- |
| Speech | [LibriSpeech](https://huggingface.co/datasets/openslr/librispeech_asr) | CC BY 4.0 |
| Noise | [DEMAND](https://huggingface.co/datasets/voice-biomarkers/DEMAND-acoustic-noise) | CC BY 4.0 |
| Room echo | Simulated with [pyroomacoustics](https://github.com/LCAV/pyroomacoustics) | MIT |

Nothing is pre-mixed: each example is made when it is needed. The `real` setup also includes:

- none to three other people, with pauses
- a chosen person who sometimes says nothing
- voice samples with another person faintly mixed in, because lips never give a perfectly clean sample

The code checks that nobody appears in both the training and held-out speech.

## Benchmark

`train/benchmark.py` rebuilds the Libri2Mix test from its published recipe: 3,000 two-person mixtures, each scored once per person, at 16 kHz without noise. It uses the fixed voice samples published with SpeakerBeam.

`train.py` runs it at the end of training. If time is short it scores an even spread of the tests and sets `"complete": false` in the result. Only quote complete runs.

| Score | Meaning |
| --- | --- |
| `gain_db` | Average SI-SDR improvement over the mixture |
| `right_person` | Share of tests that improve by more than 1 dB |
| `other_person` | Share of tests where the output is closer to the wrong person |
| `gain_db_new_samples_only` | `gain_db` without the 71 tests whose voice sample is the recording being tested |

When comparing with other papers, note that we mix fresh training examples, which helps our score.

## Known limits

- **Barely trained.** The current trial is far below published models.
- **English only.** LibriSpeech is read English. Hindi, Punjabi and mixed speech are planned.
- **No real rooms.** Echo is simulated, and nothing has been tested on real recordings.
- **One microphone.** Similar voices and strong echo will be hard.
- **macOS training.** Use `--workers 0`. With worker processes, training stops with `Can't get local object 'main.<locals>.Fresh'`.
- **macOS streaming in PyTorch.** On an Apple M4 with PyTorch 2.16, `step()` on the `live` model can fail with `could not create a primitive`. Setting `torch.backends.mkldnn.enabled = False` avoids it. The ONNX model is not affected.

## Roadmap

- [x] Streaming voice follower with ONNX export
- [x] Training, held-out checks and the Libri2Mix benchmark
- [ ] Finish the benchmark run and beat 14.15 dB
- [ ] Train for noise, echo and crowds
- [ ] Add the camera side and live laptop app
- [ ] Measure real microphone-to-earphone delay
- [ ] Test in real rooms, with written consent from everyone recorded
- [ ] Add Hindi, Punjabi and mixed speech
- [ ] Move to a phone, then glasses

## Privacy and safety

A system like this processes the voices of people who did not choose to use it. The project's rules are:

- Process sound on the user's own devices, and keep voice samples in memory only.
- Never name a person or match a voice to an identity.
- Use recordings of people only with written consent, and never commit them. `.gitignore` blocks common audio and video files.
- Do not use it to listen to people at a distance or without their knowledge.

Removing room sound can hide alarms and traffic. Test only while seated indoors.

## Related work

- [Look Once to Hear (2024)](https://doi.org/10.1145/3613904.3642057): choose a speaker by facing them
- [VoiceVector (2024)](https://doi.org/10.1109/ICASSPW62465.2024.10627309): learn a voice from lips and noisy sound; the closest earlier work
- [Proactive Hearing Assistants (2025)](https://doi.org/10.18653/v1/2025.emnlp-main.1289): a slow model steering a fast one
- [Falcon (2026)](https://doi.org/10.48550/arXiv.2610.32749): live lip-based extraction
- [Tap2Listen (2026)](https://doi.org/10.48550/arXiv.2610.36643): switch instantly between faces
- [WeSep (2026)](https://www.isca-archive.org/interspeech_2026/zhang26k_interspeech.pdf): the live, sound-only scores to beat

## Licence and credits

The code is under the [Apache License 2.0](LICENSE).

- The mixture lists in `train/recipes/` come from [LibriMix](https://github.com/JorisCos/LibriMix) (MIT; see [its licence](train/recipes/LICENSE-LibriMix.txt)).
- The benchmark's list of voice samples comes from [SpeakerBeam](https://github.com/BUTSpeechFIT/speakerbeam). Its licence allows evaluation only, so the code downloads the list when needed and it is not included here.
- LibriSpeech and DEMAND are CC BY 4.0. Credit both if you publish weights trained on them.
