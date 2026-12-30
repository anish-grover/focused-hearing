<p align="center"><img src="docs/images/hero.webp" width="100%" alt="AI glasses above a field of gray pins. Then one row of pins rises in violet: pick a face, hear only that person."></p>

<p align="center">
  <b>Open-source hearing for noisy rooms.</b><br>
  Click a person. Everyone else goes quiet.
</p>

<p align="center">
  <a href="https://github.com/anish-grover/focused-hearing/actions/workflows/tests.yml"><img src="https://github.com/anish-grover/focused-hearing/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/licence-Apache_2.0-5a14d6" alt="Apache 2.0 licence">
  <img src="https://img.shields.io/badge/runs-on_your_computer-0e0e12" alt="Runs on your computer">
</p>

<p align="center">
  <a href="#start-in-two-minutes">Start</a> ·
  <a href="#what-works-today">What works today</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="docs/TRAINING.md">Train it</a> ·
  <a href="#where-this-is-going">Where it is going</a>
</p>

---

## Everyone is talking. You want one voice.

You are at a loud dinner. Six people are talking. You want to hear **one** of them.

Earbuds make everyone quieter. Directional microphones follow wherever *you* turn. Neither knows who you care about.

**What if you could simply point at a person?**

<p align="center"><img src="docs/images/clip.webp" width="88%" alt="The app: clicking Person 1 darkens the rest of the picture and keeps only that voice, then the same for Person 2"></p>
<p align="center"><sub>The real app, recorded on a test clip. Drawn figures cover the people in it.</sub></p>

One recording goes in. Each person comes out on their own:

<p align="center"><img src="docs/images/split.png" width="100%" alt="Three sound strips: the mixed recording, then the separate voice the app produced for Person 1 and for Person 2"></p>
<p align="center"><sub>Real output. The top strip is a 13-second test mix; the other two are what the app made from it.</sub></p>

It all runs on your own computer, with no account and no cloud. One day this should live in a pair of glasses. The software comes first, and you can run it today.

## What works today

There are four versions, all built on the same engine.

| Version | What it does | Status |
| --- | --- | --- |
| **Clips** | Open a video of people talking over each other and click a face | ✅ **Works now** |
| **Live on a laptop** | The same with your camera and microphone | 🟡 **Early version.** Our trained voice follower is built in, but it learned from clean speech, so noise, echo and crowds weaken it. Not yet tried in real rooms |
| **Phone** | Open the page on your phone, over your own Wi-Fi | 🟡 **Same early version.** The page was tested with an emulated phone, not yet a real one |
| **Glasses** | An Android app for Ray-Ban Meta and Oakley Meta cameras | 🟠 **Written, not yet tried on glasses.** [Details](android/README.md) |

**The missing piece is training for real rooms.** Clips use [Falcon](https://github.com/JusperLee/Falcon), a published open model that reads lips. Live uses Falcon to learn a voice, then our own model, the *voice follower*, to follow it by sound alone within milliseconds. The follower has now had its first full training run and [comes with the app](focused_hearing/assets/follower/README.md). That run used clean recordings of two people. Next it must [learn noise, echo and crowds](docs/TRAINING.md), which can be done on free GPUs.

<p align="center"><img src="docs/images/live.png" width="100%" alt="The live page following Person 1, on a laptop and on a phone"></p>
<p align="center"><sub>The earlier preview on a laptop and in an emulated phone. Drawn figures cover the people in the test clip.</sub></p>

## Start in two minutes

You need Python 3.10 to 3.12. The first start also downloads the lip model (47 MB).

```bash
git clone https://github.com/anish-grover/focused-hearing.git
cd focused-hearing
python3 -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install .
focused-hearing
```

Your browser opens. Choose a video, or switch to **Live**. Wear earphones for Live, or the sound feeds back into the microphone.

| Command | What it does |
| --- | --- |
| `focused-hearing` | Open the app |
| `focused-hearing --phone` | Also let your phone open it: scan the code it shows |
| `focused-hearing check` | Show what works on this computer |
| `focused-hearing clip talk.mp4` | Write one sound file per person, without the browser |
| `focused-hearing install FOLDER` | Use a voice follower you trained instead of the built-in one |
| `focused-hearing speed` | Time the installed model |
| `focused-hearing measure` | Measure microphone-to-earphone delay, using a loopback cable |

On an Apple M4, a 13-second clip with two people is ready in about 20 seconds. A computer without a GPU will be slower; `check` tells you if it is too slow for Live.

## How it works

<p align="center"><img src="docs/images/how.png" width="100%" alt="Three steps: it sees who is talking, learns that voice, then follows it by sound alone"></p>

Here is the puzzle. Lips tell you *exactly* whose voice is whose, but reading them is slow. Live sound cannot wait: a late voice is worse than a noisy one.

So we split the job in two. **A slow loop decides who. A fast loop does the listening.** The camera is a guide, not a middleman.

```mermaid
flowchart LR
    subgraph slow["Slow loop: whose voice?"]
        cam[Camera] --> faces[Find faces] --> lips[Read lips] --> sample["Voice sample<br/>2 to 4 s"]
    end
    subgraph fast["Fast loop: every 10 ms"]
        mic[Microphone] --> follow[Voice follower] --> ear[Earphones]
    end
    sample --> follow
```

Pictures are never in the path of the sound, so a slow camera cannot delay what you hear.

### Three problems worth solving

<details>
<summary><b>What happens when they turn away?</b></summary><br>

Many lip-based systems need the face the whole time. Real people look down, turn round and walk behind you. So we use the face for a few seconds, only to learn the voice. After that, a small sound model follows it alone.
</details>

<details>
<summary><b>Why does a 0.08-second mistake ruin everything?</b></summary><br>

Lip reading falls apart when picture and sound are 80 ms out of step, and every camera is late by a different amount. Nobody wants to calibrate one. So the app shifts the picture back and forth against the sound and keeps the position where the lips explain the voice best. With three stretches of speech, that was right in 22 of 22 tests.
</details>

<details>
<summary><b>How does it know it has the wrong person?</b></summary><br>

While the voice follower runs, the app keeps comparing what you hear with the voice you chose. If they stop matching, it tells you. And if anything breaks, you hear the whole room, never silence.
</details>

## Results, honestly

Some of this is proven and some is still a target. We would rather show you which is which.

<p align="center"><img src="docs/images/results.png" width="100%" alt="The live model improved speech by 1.8 dB in a short trial; the published result to beat is 14.15 dB. The camera delay was found within 80 ms in 25 of 34, 38 of 42 and 22 of 22 tests with one, two and three stretches of speech."></p>
<p align="center"><sub>The 1.8 dB here is from the first short trial. The full run is in the scoreboard below.</sub></p>

### Scoreboard

| Goal | Target | Ours | Status |
| --- | --- | --- | --- |
| Keep up with live sound, worst 1 step in 100 | Under 10 ms | 2.8 ms | ✅ Achieved |
| Delay added by the model | 20 ms or less | 20 ms | ✅ Achieved |
| Live output identical to processing the whole clip | Difference under 0.00001 | 0.0000001 | ✅ Achieved |
| Cleaner voice on Libri2Mix | Over 14.15 dB | <!--gain_db-->11.60 dB | 🎯 Not yet<!--/--> |
| Right person on Libri2Mix | Over 95.93% | <!--right_person-->96.73% | ✅ Achieved<!--/--> |
| Whole delay, microphone to earphones | 30 ms or less | Not measured | 🎯 Target |

The full run keeps the right person more often than the best published result, but its voice is less clean. It gets weaker with noise, echo or a third voice: [all the numbers](focused_hearing/assets/follower/README.md). The Libri2Mix targets are the best live, sound-only result we found: [WeSep (2026)](https://www.isca-archive.org/interspeech_2026/zhang26k_interspeech.pdf). When a full run finishes, `python train/scoreboard.py result.json` fills in our score, and marks a target achieved only if it was passed.

| Measured on an Apple M4 | Result |
| --- | --- |
| Voice follower, typical time per 10 ms of sound | 2.3 ms |
| Voice follower size | 0.99 million parameters |
| Lip model, for 2 s of sound | About 0.3 s |
| Right person kept, 60 mixtures of two voices | 88%, against 63% with the lips frozen |
| Face tracking | 42 to 57 pictures a second |

## Train it

**This is where you can make the biggest difference.** Everything needed is in the repository: data download, room simulation, training, scoring and export. Pick a route:

| Route | Cost |
| --- | --- |
| [Kaggle notebook](notebooks/train_kaggle.ipynb) | Free, up to 30 GPU hours a week |
| [Colab notebook](notebooks/train_colab.ipynb) | Free, sessions vary |
| [`train/launch.py`](train/launch.py) on Hugging Face | Roughly $8 to $15 for a full run (estimate) |

Runs survive being cut off and carry on in the next session. The **[training guide](docs/TRAINING.md)** lists every dataset with its licence, including 13 Indian languages, and every free or cheap GPU we found.

## Where this is going

- [x] Voice follower: model, streaming, export
- [x] Clips: click a face, hear that person
- [x] Live on a laptop and phone, as a preview
- [x] Glasses app code
- [x] Training on free GPUs, English and Indian languages
- [x] First full training run, built into the app
- [ ] **Next: train for noise, echo and crowds**
- [ ] Pass 14.15 dB on Libri2Mix
- [ ] Try it on real phones and glasses, and measure the real delay
- [ ] Hindi, Punjabi and mixed speech
- [ ] Listening tests in real rooms, with people who find noisy places hard
- [ ] Run fully on the phone, then on glasses of our own

## Privacy and safety

- **Nothing leaves your computer.** No account, no analytics. The internet is used only to download models.
- **Live keeps nothing.** Sound, mouth pictures and voice samples stay in memory and go when you stop. Clips are deleted when you close them.
- **It never says who someone is.** People are "Person 1" and "Person 2".
- **Phone access is locked** with a new key each start and an encrypted connection.
- Do not use it to listen to people without their knowledge.

This is not a hearing aid or a medical device. It can hide alarms and traffic, so use it sitting down, indoors.

## Known limits

- The voice follower learned from clean speech. Noise, echo and three or more voices weaken it, and it may let others through.
- Very similar voices, strong echo and covered mouths are hard.
- Clips are limited to 60 seconds and 300 MB.
- Lip quality depends on seeing the mouth. Small, dark or side-on faces work less well.

## Inside

| Path | What is there |
| --- | --- |
| [`focused_hearing/`](focused_hearing) | The app: faces, lips, lock, sound, server and page |
| [`focused_hearing/follower.py`](focused_hearing/follower.py) | The voice follower ([how it works](docs/MODEL.md)) |
| [`train/`](train) and [`notebooks/`](notebooks) | Training, benchmark and free-GPU notebooks |
| [`android/`](android) | The glasses app |
| [`tests/`](tests) | `pip install ".[test]" && pytest` |

## Use it, change it, share it

Focused Hearing is open source under [Apache 2.0](LICENSE): free for anyone, including in commercial products. Help is welcome, above all with training and with testing on real phones and glasses. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Related work

The idea of a camera choosing whose voice you hear is not new, and we do not claim it. What we add is a free, open version that anyone can run, check and improve.

**Products**

- [OrCam Hear](https://hearinghealthmatters.org/thisweek/2024/orcam-hear-ai-sound-separation-noise/): isolates chosen speakers through earbuds and a phone. OrCam also holds [patents](https://patents.google.com/patent/US11496842) on choosing a speaker with a wearable camera
- [Meta Conversation Focus](https://www.meta.com/help/ai-glasses/1384571770097740/): glasses that boost the person you are facing
- [Nuance Audio](https://hearinghealthmatters.org/hearing-technologies/2026/nuance-audio-plus-otc-hearing-glasses/): hearing glasses cleared by the FDA

**Research**

- [Look Once to Hear (2024)](https://doi.org/10.1145/3613904.3642057): choose a speaker by facing them
- [VoiceVector (2024)](https://doi.org/10.1109/ICASSPW62465.2024.10627309): learn a voice from lips and noisy sound; the closest earlier work
- [Proactive Hearing Assistants (2025)](https://doi.org/10.18653/v1/2025.emnlp-main.1289): a slow model steering a fast one
- [Falcon (2026)](https://doi.org/10.48550/arXiv.2610.32749): the lip model used here
- [Tap2Listen (2026)](https://doi.org/10.48550/arXiv.2610.36643): switch instantly between faces

## Licence and credits

The licence covers our code. It cannot give you rights to other companies' patents, so check those before selling a product.

[Apache 2.0](LICENSE). Also included or used, under their own licences:

- [Falcon](focused_hearing/falcon_model/NOTICE.md) and MediaPipe Face Landmarker (Apache 2.0), YuNet (MIT), Figtree typeface (OFL)
- [Resemblyzer](https://github.com/resemble-ai/Resemblyzer) (Apache 2.0), for checking the voice is still the right one
- [LibriMix](https://github.com/JorisCos/LibriMix) mixture lists ([MIT](train/recipes/LICENSE-LibriMix.txt)). SpeakerBeam's list of voice samples allows evaluation only, so it is downloaded when needed and not included
- LibriSpeech and DEMAND (CC BY 4.0). Credit both if you publish weights trained on them

The glasses in the pictures are a design concept, rendered in Blender.
