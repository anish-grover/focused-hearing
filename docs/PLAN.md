# Plan: from glasses to any screen

Written 30 December 2026. This replaces the glasses as the main direction.

## The new product

> **Click a person on your screen. Hear only them.**

Share a Google Meet tab, a webinar or a YouTube video. It opens full screen, every face can be clicked, and everyone except the person you click goes quiet.

## Why this is a better first product than glasses

| | Glasses | Screen |
| --- | --- | --- |
| Hardware | Someone else's, or ours to build | None |
| Can the original sound be removed? | No. The real room still reaches your ear | Yes. The tab can be silenced and only our sound played |
| Delay allowed | About 30 ms | Much more, because picture and sound only have to match each other |
| Trying it | Buy glasses, build an app | Open a page |

The lip model, voice follower, voice lock and clickable faces all carry over. The main change is where picture and sound come from.

## Where it helps, and where it does not

In a normal Meet call, everyone has their own microphone and Meet already handles each voice separately. Google documents [three audio streams for the loudest people](https://developers.google.com/workspace/meet/media-api/guides/virtual-streams). We add little there, and should not claim otherwise.

We are useful when **several voices share one soundtrack**:

| Use | Why it fits | Priority |
| --- | --- | --- |
| A meeting room: several people, one camera, one microphone | Meet receives them as one voice. Its [noise cancellation](https://support.google.com/meet/answer/9919960) is described for noises such as typing and doors, not other people | 1 |
| Debates, panels, podcasts and interviews with crosstalk | One finished soundtrack, usually with large, clear faces. The easiest to do well and to show | 1 |
| Recorded lectures and webinars | Same, and mistakes cost less than in a live call | 2 |
| Recorded meetings and interviews, saved per person | Clips already does this for 60 seconds | 2 |
| Ordinary calls, one person per tile | Little to add | Not a selling point |

**Launch with video, then meeting rooms.** Video is easier, public and makes the best demo. Meeting rooms are the stronger reason to pay, but have echo and small faces, which are our weak spots today.

## Who else is there

- **Krisp** mainly keeps *your* voice and removes others near *your* microphone. We found nothing showing that it lets a listener pick one person in a remote room.
- **Meet extensions** we found change the volume of the whole call.
- **Research** has done "click a face" since [Looking to Listen (2018)](https://research.google/pubs/looking-to-listen-at-the-cocktail-party-audio-visual-speech-separation/). We found no released product doing it on live screen sound. This was a quick search, so check again before writing "first" anywhere.

## Three ways to deliver it

| | A. Share into our page | B. Chrome extension | C. Desktop app |
| --- | --- | --- | --- |
| How it feels | Press **Share a tab**; it opens large in our page | A button on the Meet or YouTube tab, faces clickable in place | Works over Zoom, Teams or anything else |
| Works with | Any Chrome tab | Any Chrome tab | Every app |
| Silences the original | Chrome's `suppressLocalAudioPlayback` | Automatic: capturing a tab [stops its sound](https://developer.chrome.com/docs/extensions/reference/api/tabCapture) | A Core Audio tap on macOS, which can mute the app it listens to |
| Work | Small: today's Live page with a new source | Medium | Large: a native app for each system |
| Order | **First** | **Second** | Third, only if people ask |

A and B still need our Python app running, because the lip model is there. That is fine for early users and a barrier for everyone else; phase 4 deals with it.

## Queue

Worked through in this order. Updated as each item finishes.

| # | Item | Phase | State |
| --- | --- | --- | --- |
| 1 | This screen: share a tab, click a face | 1 | Done, 10 of 10 test clips |
| 2 | New front page and app wording; glasses moved to their own page | 2 | Done |
| 3 | Demo recording from the real app, with drawn figures over the people | 2 | Done, 20 s with sound |
| 4 | Training for calls: phone-style sound compression, checked with a short run | 3 | Done. The full run needs a GPU account |
| 5 | Chrome extension, first version, using the Python app | 4 | Done, as a button that opens the tab in the app |
| 6 | Faces clickable inside a Google Meet call | 4 | Built; works on a stand-in call, a real one is next |
| 7 | New page: start screen, people panel, two voices, names, volumes, captions, saving a voice | 2 | Built; captions not tested with speech |

**Needs a person:** a real debate and a real Meet call (phase 1), five people who have never seen it (phase 2), a GPU account for the full training run and consented meeting-room recordings (phase 3), the Chrome store and all launch posts (phases 4 and 5), and whether we may publish the trained model.

## Phases

Each phase has a test to pass before the next one starts.

### 0. Prove it on screen video

- Play short two-person clips, with known separate voices, through a real shared tab.
- Score them at several face sizes and after call-style compression of picture and sound.
- Record which face size stops working. The code now ignores faces under 28 pixels wide.

**Pass:** the right person in at least 9 of 10 clips with large faces, and a known minimum face size.
**If it fails:** offer recorded video only, through Clips, and train before going further.

**Result, 30 December 2026: the lip model passes, today's Live mode does not.**

Ten pairs of people from [CREMA-D](https://github.com/CheyneyComputerScience/CREMA-D) talking over each other, 11 seconds each, played in a Chrome tab and captured by a second one. Each person was chosen in turn, so 20 tries for each size. The number is how often the other voice dropped by at least 6 dB.

| Face width on screen | Lip model, clean video | Lip model, call quality | Voice follower, clean video |
| --- | --- | --- | --- |
| 152 px | 20/20 | 20/20 | 6/20 |
| 100 px | 20/20 | 18/20 | 7/20 |
| 68 px | 20/20 | 18/20 | 7/20 |
| 48 px | 20/20 | 17/20 | 7/20 |
| 33 px | 16/20 | 14/20 | 5/20 |
| 29 px | 4/20 | 3/20 | 2/20 |

- **Smallest useful face: about 50 px wide.** Faces near 30 px are mostly not found.
- **The voice follower does not carry over to these recordings.** Even with a perfect voice sample it gained 2.9 dB, against 11 dB on LibriSpeech voices.
- **The follower is also too slow in the page** while the page sends pictures: about 9 ms for each 10 ms step on an M4, so it often fell back to the full sound.
- **The real app, live, playing the lip model's own output:** the other voice dropped by 6 dB in 8 of 10 clips. One never started.
- **The picture delay is the likely cause of what was lost live.** The app settled on -40 ms; -120 ms worked best on these captures. Reprocessing in live-sized pieces, that change alone took clips improved by over 1 dB from 3/10 to 10/10 on clean video, and from 8/10 to 9/10 at call quality. The fix has not been run live yet.

Limits: actors facing the camera, one sentence at a time, two people, no echo. No real Meet call has been tested. "Call quality" is our imitation of one.

### 1. Screen mode

- Add **This screen** beside **Clip** and **Live**: pick a tab, silence its own sound, show it full screen with clickable faces.
- **Play the lip model's own output, and hold the picture back to match.** Sound comes 2 s late, so our page shows the video equally late and the two stay together. This suits videos and webinars. It does not suit taking part in a call, which needs the follower and phase 3.
- **Fix the picture delay.** Search wider and in finer steps for screens, and keep checking it.
- Escape brings everyone back. Closing the app or the share returns the original sound.
- Fix four things built for a camera:
  - **Only four faces are tracked.** A Meet grid shows more.
  - **Small faces.** Pictures are shrunk to 1280 pixels wide before they are sent. Send full detail, and say so when a face is under 50 pixels.
  - **Moving tiles.** Faces are followed by position, so a layout change could swap two people. Recheck the voice after any jump.
  - **Camera cuts.** Edited video changes shot often. Keep the voice, and match faces again after a cut.
- Say clearly when a tab was shared without sound, or when no face is big enough.

**Pass:** the ten test clips live with at least 9 right, then 10 minutes of a debate video and 10 minutes of watching a real Meet call, without a crash, stuck silence or doubled sound.

**Result, 30 December 2026: built, and the ten-clip test passes. The debate and Meet tests still need a person.**

The same ten pairs, played in one Chrome tab and shared with the real page. The sound leaving the page was scored, from 3 s after each pair begins.

| Test | Clips over 1 dB better | Other voice down 6 dB or more | Average gain |
| --- | --- | --- | --- |
| Clean video, one person of each pair | 10/10 | 10/10 | 7.0 dB |
| Clean video, the other person | 10/10 | 9/10 | 5.7 dB |
| Call quality, one person of each pair | 10/10 | 10/10 | 5.7 dB |

- **In step:** on a flash-and-beep video, the held-back picture ran a steady 60 ms behind the sound.
- **Ten minutes of repeating scenes:** no crash, and the chosen person was found again all 7 times their scene came back. The browser's memory rose slowly, from 1.6 to 1.9 GB; worth watching over an hour.
- **Lip reading needs 15 pictures a second, not 30.** Sending half as many is what lets an M4 keep up.
- **Known weak spot:** if a different person takes the same place, in front of the same background, their number was wrongly kept in 58 of 380 tries. The voice check after a jump is there to catch this. It has unit tests but has not been measured on real cuts.

The second and third rows ran before small final fixes to face numbering; the first row and half of the third were repeated after them. Not tried yet: a real debate, a real Meet call, echo, more than two people talking, or a computer other than an M4.

### 2. New story

- **README and site:** new opening line, a screen recording as the hero, the use cases above, honest limits.
- **App:** new words on the start screen; the glasses checkbox goes.
- **Glasses:** remove from the front page, product plan and roadmap. Keep the Android code in the repository, marked as an experiment.
- **Pictures:** replace the glasses images and `results.png`, which still shows the old 1.8 dB trial.
- **Demo:** a 30-second video. Two people talk over each other, one click, one voice. Use footage we have the right to publish.

**Pass:** five people who have never seen it can say what it does after ten seconds on the page.

### 3. Train for meeting rooms

Our own tests show why: 11 dB better with two clean voices, but about 4 dB with three voices, a crowd or strong echo.

- Use many more kinds of recording than LibriSpeech. Phase 0 showed the follower has learned audiobook sound too closely.
- Continue from the built-in weights with echo, noise and up to three other people (`--setup real`).
- Add call-style sound compression to training. **Done:** `--setup call`.
- Build a small test set of real meeting-room recordings, with written consent.

**Trial run:** 3 minutes on the laptop, 81 steps, from the built-in weights. It ran to the end and exported a working model. The score did not improve (1.23 to 1.21 dB), which is expected from so short a run. It also shows how far there is to go on call-like sound, though that test was tiny.

**Pass:** at least 7 dB and 90% right person with three voices or echo, from about 4 dB and 80 to 85% now. These targets are ours to adjust after the first run.

### 4. Chrome extension

- **First version: done.** A button hands the tab to the Python app, with no window to choose it in. See [extension/](../extension/README.md).
- **Changed from the plan:** faces are clicked in the app's page, not in the tab. Capturing a tab also captures what is drawn over it, so the late picture would be captured again. Google Meet is the exception: there the button reads each person's video directly.
- Next, test whether the lip model runs well enough in the browser (WebGPU) to need no installation.
- Everything ships inside the extension. Chrome's store [does not allow logic loaded from elsewhere](https://developer.chrome.com/docs/webstore/program-policies/mv3-requirements). Check how it treats bundled model files before building.

**Pass:** someone installs it and hears one person in under a minute, without help.

### 5. Launch, then decide

- Post the demo, open the extension, and ask early users what they use it for.
- Build the desktop app only if people ask for Zoom or Teams outside the browser.
- Decide on a paid version after seeing repeat use. Rooms, saved recordings and teams are the likely candidates.

## Risks

| Risk | What we do |
| --- | --- |
| Faces in a meeting room are too small to read lips | Phase 0 measures it. Fallback: let people pick a voice from a few seconds of someone speaking alone |
| Quality disappoints in echo | Launch on clean video first; phase 3 before promising meeting rooms |
| Protected video, such as films on streaming services | It may appear black when shared. Do not promise it |
| Chrome only | Say so. Firefox does not reliably support silencing the tab |
| Meet changes its layout | Work from the picture, not from Meet's page code |
| People on a call do not know | Sound is processed on the user's computer and never saved. Say this in the app, and remind users about consent |
| Google's name | Say "works with Google Meet". Do not use its logo as ours or suggest it endorses us |
| Existing patents on choosing a speaker | Get them checked before selling anything |

## Not doing now

Our own hardware, more work on the glasses app, phone version, Hindi and Punjabi training, accounts, or cloud processing.
