# The built-in voice follower

The first fully trained [voice follower](../../../docs/MODEL.md): size `live`, 990,210 parameters. The app uses it unless you install your own with `focused-hearing install FOLDER`.

**It learned from clean speech only: two people, no noise, no echo.** It works best there and gets weaker in real rooms. Training for real rooms is the [next step](../../../docs/TRAINING.md#what-to-train-in-order).

## Files

| File | What it is |
| --- | --- |
| `learn.onnx`, `follow.onnx`, `follower.json` | What the app runs |
| `best.pt` | The same weights for PyTorch, from step 124,366. Use it to carry on training |
| `result.json` | Scores written at the end of training |
| `settings.json`, `log.jsonl` | How it was trained, and its progress |

`best.pt` and `log.jsonl` are only in the repository, not in the installed package.

## Libri2Mix

The complete test, 6,000 cases, as written by the training run:

| | This model | Best published live result we found |
| --- | --- | --- |
| Cleaner voice | 11.60 dB | 14.15 dB |
| Right person | 96.73% | 95.93% |

We scored it again ourselves on 750 of those cases, picked at random: 11.72 ± 0.20 dB and 97.7% right person, in line with the full result.

## Harder sound

Our own test: 120 made-up mixtures of LibriSpeech test voices for each row, 4 seconds long, all voices equally loud, with a 3-second voice sample. Noise and echo are computer-made, so real rooms may differ.

| What is in the room | Cleaner by | Right person ¹ |
| --- | --- | --- |
| Two voices | 11.0 dB | 93% |
| Three voices | 4.2 dB | 85% |
| Two voices, steady noise 10 dB quieter than each voice | 7.1 dB | 84% |
| Two voices, steady noise as loud as each voice | 3.3 dB | 79% |
| Two voices, crowd of five 5 dB quieter | 4.0 dB | 78% |
| Two voices, 0.3 s echo ² | 5.6 dB | 87% |
| Two voices, 0.6 s echo ² | 4.2 dB | 80% |
| Two voices, other person 10 dB quieter in the voice sample | 7.4 dB | 80% |
| Two voices, other person 5 dB quieter in the voice sample | 3.4 dB | 69% |

¹ Improved by more than 1 dB. ² Strong echo, scored against the echoed voice.

When the chosen person is silent, someone else talking drops by 28 dB in a typical case, but by less than 6 dB in the worst tenth. Steady noise drops by only 7 dB.

## Training

LibriSpeech `train-clean-100`, mixed fresh for each example: 130,000 steps on Tesla T4 GPUs, about 24 hours. Speech: [LibriSpeech](https://www.openslr.org/12) by Vassil Panayotov and others, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

To carry on from these weights with noise, echo and crowds:

```bash
python train/train.py --setup real --start focused_hearing/assets/follower/best.pt
```
