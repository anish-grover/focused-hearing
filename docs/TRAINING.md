# Training the live model

The app has one part of our own to train: the **voice follower**, which keeps one person by sound alone. Step 1 below has had [one full run](../focused_hearing/assets/follower/README.md), and those weights come with the app. Step 2 is the most useful thing to do next. This page covers which speech to use, where to train for little or nothing, and what to run.

Prices, limits and licences were read on 27 December 2026. Check them again before you spend anything.

## The short version

1. Put the code in your own private Hugging Face repository (free):
   ```bash
   pip install -e ".[train]"
   hf auth login
   python train/launch.py --code-only
   ```
2. Open [`notebooks/train_kaggle.ipynb`](../notebooks/train_kaggle.ipynb) on Kaggle and run it. Three or four 8-hour sessions make one full run.
3. Install the result:
   ```bash
   focused-hearing install YOUR-NAME/focused-hearing:runs/benchmark-live
   ```

**Expected effort:** about 19 to 38 GPU hours for one full `live` run. This is an estimate from the trial's speed (1.9 steps a second on a T4), not something we have measured. Look at the held-out score after the first session before you commit to the rest.

## Where to train

In the order to try them.

| Where | Cost | What you get | Watch out for |
| --- | --- | --- | --- |
| [Kaggle](https://www.kaggle.com/docs/efficient-gpu-usage) | Free | [Up to 30 GPU hours a week, sometimes more](https://www.kaggle.com/discussions/product-announcements/735239), on T4 x2. Runs with the browser closed | Sources disagree on session length (9 or 12 h), so the notebook uses 8. There can be queues. Needs a phone number |
| [Google Colab](https://research.google.com/colaboratory/faq.html) | Free | Up to 12 h at a time, GPU type varies | Limits are not published, sessions end without warning, and the tab must stay open |
| [Modal](https://modal.com/pricing) | $30 of credit a month | About 55 h of T4 (~$0.54/h) or 40 h of L4 (~$0.74/h), if spent on the GPU alone | CPU and memory are billed too. We have no Modal launcher yet. Up to $10,000 for academic work, on application |
| [Hugging Face Jobs](https://huggingface.co/docs/hub/jobs-pricing) | T4 $0.40/h, L4 $0.80/h, A10G $1.00/h | One command from your computer. A full run is roughly **$8 to $15** on a T4 | Needs credit in your account |
| [Lightning AI](https://lightning.ai/pricing) | T4 $0.55/h, L4 $0.79/h | A cloud desktop | The free plan restarts every 4 h, and its free GPU hours are not stated |
| Your own Mac | Free | `small`: 0.9 steps a second, `live`: 0.6 (M4, batch of 8) | At least six times slower than a T4. Good for trying things |

**Larger grants, on application**

- [Google TPU Research Cloud](https://sites.research.google/trc/about/): free TPUs. This code is written for GPUs, so it would need porting.
- [IndiaAI compute](https://smefutures.com/india-ai-mission-subsidy-rate-gpu-per-hour-service-provider/): reported at about ₹65 per GPU hour for approved startups, researchers and students. Reports differ on the rate.
- [GitHub Student Developer Pack](https://education.github.com/pack): includes $100 of Azure credit. Check that your account can use GPU machines before relying on it.

**Skip:** [Google Cloud's $300 trial](https://docs.cloud.google.com/free/docs/free-cloud-features). Trial accounts cannot use GPUs.

## What to train, in order

| Step | Goal | Command |
| --- | --- | --- |
| 1. Compare | Beat **14.15 dB and 95.93%** right person on Libri2Mix | `--setup benchmark --size live` |
| 2. Calls and rooms | Noise, echo, up to three other people, many microphones and web-call compression. **This is the model to use in the app** | `--setup call --size live --start-run built-in` |
| 3. Languages | Hindi and Punjabi, scored on people it never heard | step 2 plus `--also hindi punjabi`, new `--name` |
| 4. Phone | A smaller model for phones | `--setup call --size small` |

Those are options for `train/launch.py`; the notebooks have the same settings at the top. In the notebooks, step 2 is `SETUP = "call"` and `START_RUN = "built-in"`. `--setup real` is the same without the microphones and compression.

**Why `call`?** On recordings unlike its training speech, the built-in model gained 2.9 dB even with a perfect voice sample, against 11 dB on audiobook voices. Different microphones and web-call compression (Opus, about 20 to 60 kbit/s) are two likely reasons. This setup has had only a short trial to show that it runs; nobody has done the full run yet. Step 1 matters for credibility. Step 2 matters for users.

### Commands

```bash
# Hugging Face, paid: shows the most it can cost, then asks
python train/launch.py --setup benchmark --hours 20 --gpu t4-small

# Your own GPU, all in one go
python train/train.py --setup benchmark --hours 24

# Any machine that comes and goes: run the same line each time
python train/train.py --setup benchmark --hours 8 --total-hours 24 --repo YOUR-NAME/focused-hearing

# A few minutes on a laptop, to see that everything works
python train/train.py --size tiny --speech mini --hours 0.1
```

`--total-hours` matters on free GPUs. It spreads the learning schedule over every session, so the second one carries on instead of starting the schedule again. Work is saved on the machine every 10 minutes and to Hugging Face about every half hour.

### Disk space

| Speech | Download | On disk |
| --- | --- | --- |
| `--speech 100` | 6.4 GB | 11.5 GB |
| `--speech 460` | 29.6 GB | 53 GB |
| Noise, for `--setup real` | 10.4 GB, removed file by file | Under 2 GB |
| Each extra language | Not measured | Up to 7 GB (60 h) |

On free machines, stay with `--speech 100`.

## Speech and noise you can use

We want to publish the weights, so training uses only data that allows commercial use. Licences are as shown on each dataset's page.

### Already wired in

| Data | Use | Licence |
| --- | --- | --- |
| [LibriSpeech](https://huggingface.co/datasets/openslr/librispeech_asr) | English read speech; what published models train on | CC BY 4.0 |
| [DEMAND](https://huggingface.co/datasets/voice-biomarkers/DEMAND-acoustic-noise) | Cafés, streets, offices, transport | CC BY 4.0 |
| [IndicVoices-R](https://huggingface.co/datasets/ai4bharat/indicvoices_r) | 22 Indian languages, 1,704 h, 10,496 people. Use `--also` with any of 13 | CC BY 4.0 ¹ |
| Simulated rooms | Echo, made on your machine with [pyroomacoustics](https://github.com/LCAV/pyroomacoustics) | MIT |

¹ Free, but sign in and accept its terms first. AIKosh lists the same data as CC BY-ND. Ask AI4Bharat which applies before publishing weights trained on it.

### Worth adding, by goal

| Goal | Data | Notes |
| --- | --- | --- |
| More voices and accents | [VCTK](https://huggingface.co/datasets/CSTR-Edinburgh/vctk), [MLS English](https://huggingface.co/datasets/parler-tts/mls_eng) | CC BY 4.0. MLS is very large; take a part |
| Everyday Indian speech | [IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices) (7,348 h, 16,237 people), [Kathbath](https://huggingface.co/datasets/ai4bharat/Kathbath) | CC BY 4.0, accept terms. More natural than read speech |
| Emotion and expression | [Rasa](https://huggingface.co/datasets/ai4bharat/Rasa) | CC BY 4.0, accept terms |
| Clean Punjabi | [IndicTTS Punjabi](https://huggingface.co/datasets/SPRINGLab/IndicTTS_Punjabi) | CC BY 4.0. Studio voices, so few people |
| Other languages | [Multilingual LibriSpeech](https://huggingface.co/datasets/facebook/multilingual_librispeech), [VoxPopuli](https://huggingface.co/datasets/facebook/voxpopuli) | CC BY 4.0; VoxPopuli is CC0 with other terms attached |
| Music and more noise | [MUSAN](https://www.openslr.org/17/) | Creative Commons and public domain; check each part |

Training needs to know **who** is speaking in each recording. [FLEURS](https://huggingface.co/datasets/google/fleurs) has no speaker labels, so it cannot be used for this.

### Testing only

| Data | Why it is useful | Why not for training |
| --- | --- | --- |
| [EasyCom](https://github.com/facebookresearch/EasyComDataset) | Recorded on glasses, in restaurant noise | Non-commercial |
| [RealSSA-Real](https://huggingface.co/datasets/JusperLee/RealSSA-Real) | Real rooms, 10 people | Test set, research use, needs approval |
| [RealSSA-Sim](https://huggingface.co/datasets/JusperLee/RealSSA-Sim) | About 153 h of simulated scenes | Non-commercial, no derivatives |

### Avoid

- **VoxCeleb:** its licence is unclear and the speech comes from public videos.
- **Any recording made without written consent.**

### Recordings of your own

This is the most valuable test set you can make: two or three people talking over each other in a real café, 20 minutes, with written consent from everyone. Keep it out of the training data and out of this repository.

## Reading the results

| Score | Meaning |
| --- | --- |
| `gain_db` | How much cleaner the voice became |
| `right_person` | How often it kept the right person (over 1 dB better) |
| `held_out_hindi` | The same scores on ten Hindi speakers it never heard |
| `when_silent_db` | How quiet it goes when the person says nothing. More negative is better |
| `libri2mix_test` | The benchmark. Only quote it when `complete` is `true` |

After a complete benchmark run, put it on the README scoreboard with `python train/scoreboard.py path/to/result.json`.

**When to stop:** if `gain_db` has not improved by 0.3 dB in a whole session, more hours of the same will not help much. Move to step 2.

## If something goes wrong

- **Out of GPU memory**: `--batch 8`.
- **A language is refused (401 or 403)**: open its page while signed in, accept the terms, and use a token from that account.
- **A session ended early**: run the same thing again.
