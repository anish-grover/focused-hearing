# Contributing

Anyone may use, change and share this project under the [Apache 2.0 licence](LICENSE), including commercially.

**The most useful things right now**

- Train the voice follower and share the score ([guide](docs/TRAINING.md))
- Try the phone page on a real phone, or the [glasses app](android/README.md) on real glasses, and report what happened
- Report clips where it keeps the wrong person. Describe them; please do not upload recordings of people

**Before a pull request**

```bash
pip install -e ".[train,test]"
pytest
```

- Keep one change per pull request.
- Never commit recordings, voice samples or model weights.
- Add only code and data whose licence allows commercial use.
- Only claim a score you can reproduce. `train/scoreboard.py` updates the README from a complete test.

Found a security problem? Use **Report a vulnerability** on the Security tab instead of opening an issue.
