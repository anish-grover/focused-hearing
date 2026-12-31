<p align="center"><img src="docs/images/screen.webp" width="100%" alt="The app showing a shared tab with two people talking. Clicking Person 1 darkens the rest of the picture and keeps only that voice, then the same for Person 2."></p>
<p align="center"><sub>The real app, recorded. Drawn figures cover the people in the test clip. <a href="docs/images/demo.mp4">Watch it with sound</a> (20 seconds).</sub></p>

<p align="center">
  <b>Click a person on your screen. Hear only them.</b><br>
  Free, open source, and it runs on your own computer.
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
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/PRODUCT.md">Product plan</a>
</p>

---

## Everyone is talking. You want one voice.

A debate where they all speak at once. A panel with one microphone. A meeting room where four people share one laptop. You want to hear **one** of them.

Turning it up makes everyone louder. Noise cancelling removes the fan, not the other people. Neither knows who you care about.

**So click the person you want.** Share the tab, click a face, and everyone else goes quiet.

One recording goes in. Each person comes out on their own:

<p align="center"><img src="docs/images/split.png" width="100%" alt="Three sound strips: the mixed recording, then the separate voice the app produced for Person 1 and for Person 2"></p>
<p align="center"><sub>Real output. The top strip is a 13-second test mix; the other two are what the app made from it.</sub></p>

It all runs on your own computer, with no account and no cloud.

**Good for:** debates, panels, podcasts and interviews with people talking over each other, webinars, and recorded meetings.

**Not for:** ordinary calls where everyone has their own microphone, because the call already keeps those voices apart. And not yet for talking in a call, because the sound comes 2 seconds late.

## What works today

There are four ways to use it, all built on the same engine.

| Version | What it does | Status |
| --- | --- | --- |
| **Clips** | Open a video of people talking over each other and click a face | ✅ **Works now** |
| **This screen** | Share a browser tab, click a face in it, and hear only that person, full screen if you like | 🟡 **New, for watching.** Picture and sound play together, 2 seconds late. Needs Chrome or Edge, and faces about 50 pixels wide or more. Not yet tried on a real call |
| **Live on a laptop** | The same with your camera and microphone | 🟡 **Early version.** The voice comes about 1.6 seconds late. Our trained voice follower has almost no delay and can be switched on, but it learned from clean speech and often lets other voices through |
| **Phone** | Open the page on your phone, over your own Wi-Fi | 🟡 **Same early version.** The page was tested with an emulated phone, not yet a real one |

**The missing piece is training for real rooms.** Clips, This screen and Live use [Falcon](https://github.com/JusperLee/Falcon), a published open model that reads lips but needs a second or more. For instant sound, our own model, the *voice follower*, learns a voice from Falcon and then follows it by sound alone within milliseconds. The follower has now had its first full training run and [comes with the app](focused_hearing/assets/follower/README.md). That run used clean recordings of two people. Next it must [learn noise, echo and crowds](docs/TRAINING.md), which can be done on free GPUs.

<p align="center"><img src="docs/images/live.png" width="100%" alt="The live page following Person 1, on a laptop and on a phone"></p>
<p align="center"><sub>The earlier preview on a laptop and in an emulated phone. Drawn figures cover the people in the test clip.</sub></p>

### From click to clear, screen by screen

<p align="center"><img src="docs/images/screens.png" width="100%" alt="Six wireframes: everyone, learning, following, out of view, unsure, and switching between voices"></p>
<p align="center"><sub>Every state is in the app. Screens 4 and 5 use the voice follower.</sub></p>

## Start in two minutes

You need Python 3.10 to 3.12. The first start also downloads the lip model (47 MB).

```bash
git clone https://github.com/anish-grover/focused-hearing.git
cd focused-hearing
python3 -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install .
focused-hearing
```

Your browser opens. Then:

1. Under **A video**, click **From a tab**, then **Choose a tab**.
2. Pick the tab with your video, and leave **Also share tab audio** on.
3. Click a face. Press **F** for full screen, and **Escape** to hear everyone again.

The tab goes silent and plays inside the app instead, 2 seconds late, with picture and sound together. This needs Chrome or Edge.

**Fewer steps:** add the [Chrome button](extension/README.md) and press it on the tab you are watching. It opens in the app straight away. In a Google Meet call, you click faces inside the call itself; this has not been tried on a real call yet.

Once someone is chosen you can also hear a second person, set each voice's volume and give people names. You can also open a video file, or use your camera and microphone under **This room**. Wear earphones for that, or the sound feeds back into the microphone.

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

Lips tell you *exactly* whose voice is whose. The app finds every face, reads the lips of the one you click, and keeps only the sound that fits them.

Reading lips takes a second or more. When you are watching something, that does not matter: the app plays the voice 2 seconds late and holds the picture back to match.

<p align="center"><img src="docs/images/system-screen.png" width="100%" alt="System diagram: a browser tab, camera and microphone, or video file goes to your computer. It finds faces, lines up picture and sound, reads lips and checks the voice, then plays the chosen voice 2 seconds late with the picture held back to match. A voice follower is optional in Live."></p>

Talking face to face, or in a call, is harder: late sound is worse than noisy sound. For that we are training a small model of our own, the *voice follower*. Lips teach it a voice, and then it follows that voice by sound alone, 10 ms at a time. It is not good enough yet.

The [architecture guide](docs/ARCHITECTURE.md) covers every step, rule, message and failure.

### Three problems worth solving

<details>
<summary><b>What happens when they turn away?</b></summary><br>

You hear everyone until they are back, never silence. Videos cut between cameras all the time, so the app remembers how each person looked and sounded, and carries on when they return. The voice follower goes further: it keeps the voice with no face in view.
</details>

<details>
<summary><b>Why does a 0.08-second mistake ruin everything?</b></summary><br>

Lip reading falls apart when picture and sound are 80 ms out of step, and every camera is late by a different amount. Nobody wants to calibrate one. So the app shifts the picture back and forth against the sound and keeps the position where the lips explain the voice best. With three stretches of speech, that was right in 22 of 22 tests.
</details>

<details>
<summary><b>How does it know it has the wrong person?</b></summary><br>

It keeps comparing each new piece of the voice with the one you chose. After a cut, a face that looks right but sounds wrong is treated as someone else. And if anything breaks, you hear everyone, never silence.
</details>

## Results, honestly

Some of this is proven and some is still a target. We would rather show you which is which.

### This screen

Ten pairs of people from [CREMA-D](https://github.com/CheyneyComputerScience/CREMA-D) talking over each other, played in one Chrome tab and shared with the app. We scored the sound that came out.

| Test | Right person | Voice cleaner by |
| --- | --- | --- |
| Clean video | 10 of 10 | 7.0 dB |
| Clean video, choosing the other person | 10 of 10 | 5.7 dB |
| Imitated call quality | 10 of 10 | 5.7 dB |

These were actors facing the camera, two at a time, with no echo. Lip reading works best on faces at least 50 pixels wide.

### Voice follower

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
- [x] **This screen**: share a tab, click a face, full screen
- [x] Training on free GPUs, English and Indian languages
- [x] First full training run, built into the app
- [ ] **Next: train for calls, echo and crowds**, so it can work without the delay
- [x] A [Chrome button](extension/README.md) that opens the tab you are on in the app, or puts face buttons inside a Google Meet call (first version)
- [ ] The button in the Chrome Web Store, working without the Python app
- [ ] Pass 14.15 dB on Libri2Mix
- [ ] Try it on real phones, and measure the real delay
- [ ] Hindi, Punjabi and mixed speech
- [ ] Listening tests in real rooms, with people who find noisy places hard
- [ ] Run without installing anything

## Privacy and safety

- **Nothing leaves your computer.** No account, no analytics. The internet is used only to download models.
- **Nothing is recorded.** In This screen and Live, sound, mouth pictures and voice samples stay in memory and go when you stop. Clips are deleted when you close them.
- **It never says who someone is.** People are "Person 1" and "Person 2".
- **Phone access is locked** with a new key each start and an encrypted connection.
- In a call, tell people you use it. Do not use it to listen to people without their knowledge.

This is not a hearing aid or a medical device. It can hide alarms and traffic, so use it sitting down, indoors.

## Known limits

- The voice follower learned from clean speech. Noise, echo and three or more voices weaken it, and it may let others through.
- Very similar voices, strong echo and covered mouths are hard.
- This screen plays 2 seconds late and needs Chrome or Edge. It has been tested on two people at a time, on an Apple M4, and not yet on a real call.
- If someone else appears in the same place with the same background, it can take them for the person you chose.
- Clips are limited to 60 seconds and 300 MB.
- Lip quality depends on seeing the mouth. Small, dark or side-on faces work less well.

## Inside

| Path | What is there |
| --- | --- |
| [`focused_hearing/`](focused_hearing) | The app: faces, lips, lock, sound, server and page |
| [`focused_hearing/follower.py`](focused_hearing/follower.py) | The voice follower ([how it works](docs/MODEL.md)) |
| [`train/`](train) and [`notebooks/`](notebooks) | Training, benchmark and free-GPU notebooks |
| [`android/`](android) | An experiment: [the glasses](docs/GLASSES.md) and their Android app |
| [`docs/`](docs) | [Architecture](docs/ARCHITECTURE.md), [product plan](docs/PRODUCT.md), [model](docs/MODEL.md) and [training](docs/TRAINING.md) |
| [`extension/`](extension) | The Chrome button |
| [`tests/`](tests) | `pip install ".[test]" && pytest` |

## Use it, change it, share it

Focused Hearing is open source under [Apache 2.0](LICENSE): free for anyone, including in commercial products. Help is welcome, above all with training, and with trying it on real calls and videos. See [CONTRIBUTING.md](CONTRIBUTING.md).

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
- [CREMA-D](https://github.com/CheyneyComputerScience/CREMA-D) (Open Database License): the voices in the demo and the This screen tests
- LibriSpeech and DEMAND (CC BY 4.0). Credit both if you publish weights trained on them
