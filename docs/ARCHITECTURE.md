# Architecture

How Focused Hearing is put together, and why. For the neural network itself, see [the voice follower](MODEL.md).

<img src="images/system-screen.png" width="100%" alt="System diagram: a browser tab, camera and microphone, or video file goes to your computer, where the lip model finds the chosen voice and an optional voice follower plays it with almost no delay">

## Contents

- [Design rules](#design-rules)
- [The slow loop](#the-slow-loop)
- [The fast loop](#the-fast-loop)
- [One session, step by step](#one-session-step-by-step)
- [Staying locked on](#staying-locked-on)
- [Delay budget](#delay-budget)
- [When things go wrong](#when-things-go-wrong)
- [Interfaces](#interfaces)
- [Security](#security)
- [Where the code lives](#where-the-code-lives)

## Design rules

1. **No picture is ever in the path of the sound.** The camera advises. It cannot delay what you hear.
2. **Failure means hearing the room.** Never silence, never a loud burst.
3. **Everything stays on the user's machine.** Live audio and pictures are held in memory only.
4. **One rule book.** What counts as "still the same person" lives in one small file with no camera and no models, so every rule can be tested.

## The slow loop

Runs about once a second when the voice follower is on, or about twice a second when the lip model is what you hear.

| Step | What happens | Built on |
| --- | --- | --- |
| Find faces | Finds every face, including small ones, and marks the lips | YuNet, MediaPipe Face Landmarker |
| Track | Gives each face a number and keeps it from picture to picture | Our code |
| Line up | Tries different camera delays and keeps the one where the lips explain the voice best | Our method, using Falcon |
| Read lips | Separates the chosen person's voice from the mix | Falcon |
| Hold the lock | Collects the voice sample and checks each new one | Our rules, with Resemblyzer voice prints |

**Lining up.** Lips and sound that are 80 ms apart break lip reading. The app tests delays from −160 to 480 ms, or 0 to 800 ms for glasses, in steps of 80 ms. It starts after two stretches of speech, checks up to four, and learns again if the answer moves.

## The fast loop

Every 10 ms, 160 samples of room sound go in and 160 samples come out.

1. The **voice follower** separates the chosen voice, using the sample as its guide.
2. The **mixer** blends in as much of the room as the user wants. Changes fade over 30 ms, so there are no clicks.
3. The **limiter** leaves quiet sound alone and bends loud peaks, so the output never exceeds full scale.

It runs in one of two places:

| Place | How | Best for |
| --- | --- | --- |
| Sound card process | Its own Python process, so nothing else can interrupt it | Lowest delay on a laptop |
| Browser page | ONNX Runtime Web in a worker, fed by an audio worklet | Phones, and any device without setup |

**Which follower.** One you installed yourself is used first, then the [built-in one](../focused_hearing/assets/follower/README.md).

**Without a follower.** The page's normal choice is to play the lip model's own output, about 1.6 s late. The follower is a switch on the Live page.

## Shared screens

**This screen** takes a browser tab instead of a camera and microphone. It always plays the lip model's own output.

- **Delay.** Sound plays 2 s late, and the page holds each picture back to match.
- **Pictures.** A worker turns the tab into JPEGs at full detail, up to 1920 pixels wide. The page shows about 30 a second and sends 15 for lip reading.
- **Faces.** The face finder runs in its own process and follows up to 12 faces.
- **Tiles that move and films that cut.** A small image of each face and its surroundings gives people their old number back. After a jump the voice must agree; if it does not, that face gets a new number. If a face comes back looking different, the voice can still recognise it.
- **Lining up.** It starts at −80 ms and keeps testing −360 to 240 ms in steps of 40 ms, between other work. A new delay must be clearly better before it is used.
- **When the person is off screen,** everyone is heard. There is never silence.
- **The Chrome button** gets a capture id from Chrome that only the app's own page can use, and passes it to that page. The page captures the tab, so the server still refuses every other origin.
- **In a Google Meet call** the button reads each video and sound from the page. A hidden frame of the extension carries them to the app, which accepts that one extension, on this computer only.
- **Separate sounds in a call.** [`tracks.py`](../focused_hearing/tracks.py) compares the voice read from the lips with each of the call's sounds. Two agreeing looks choose a stream; it then plays alone, with no delay, and is checked again every time the lips are read.
- **Slow computers.** Until the picture's delay is known, measuring it comes before everything but the next piece of voice.

## One session, step by step

```mermaid
sequenceDiagram
    actor You
    participant Page
    participant Slow as Slow loop
    participant Fast as Fast loop
    Page->>Slow: pictures and room sound
    Slow-->>Page: where every face is
    You->>Page: click a face
    Page->>Slow: choose this face
    Slow->>Slow: measure camera delay, read lips
    Slow-->>Page: learning, 60%
    Slow->>Fast: 2 to 4 s of that voice
    loop every 10 ms
        Page->>Fast: room sound
        Fast-->>You: only that person
    end
    Note over You,Fast: The person walks out of view. The fast loop carries on.
    Fast->>Slow: what is being played
    Slow->>Slow: still the same voice?
```

## Staying locked on

```mermaid
stateDiagram-v2
    [*] --> Everyone
    Everyone --> Learning: click a face
    Learning --> Following: 2 s of speech collected
    Learning --> Everyone: face gone for 3 s
    Following --> Away: face unseen for 0.4 s
    Away --> Following: the same person comes back
    Away --> Lost: 3 mismatches in a row
    Lost --> Away: the voice matches again
    Lost --> Following: seen again
    Following --> Everyone: Escape, or "Everyone"
```

| Rule | Value | Why |
| --- | --- | --- |
| Speech needed to learn a voice | 2 s | Enough to know someone, short enough to wait for |
| Newest speech kept as the sample | 4 s | Follows changes in tone |
| Allowed drop from someone's usual match | 0.15 from lips, 0.10 from playback | Two people can score 0.84 against each other, so one fixed limit fails. Each voice is judged against its own usual score |
| Mismatches before correcting itself | 3 that agree with each other | One odd second should not break a lock |
| Match needed to recognise a return | 0.88 | A new face must earn the lock |
| Voices remembered | 4 | Switching back is instant |

## Delay budget

<img src="images/delay.png" width="100%" alt="A 30 ms target: 10 ms to collect sound, 10 ms of overlap, 2.3 ms for the model and 7.7 ms left for sound hardware">

`focused-hearing measure` times the whole chain with a loopback cable. It has not been run on real hardware yet.

## When things go wrong

| What happens | What the user gets |
| --- | --- |
| A model step fails | The room plays for that moment, and the follower restarts |
| The slow loop fails once | The sound is untouched, and the page says it skipped a moment |
| The chosen face leaves before the voice is learned | Back to everyone, with an explanation |
| No voice matches the lips | A message asking whether they are talking, with their mouth in view |
| The voice stops matching | "This may no longer be them. Look at them again." |
| The connection drops | The session ends with a message |
| No sound card | Clips still work, and Live runs in the page |
| No voice follower | Everything works except the Live page's fast switch |
| The shared tab has no sound | A message says how to share it with sound |
| The chosen person is not on screen | Everyone is heard until they are back |

## Interfaces

**HTTP**

| Request | Purpose |
| --- | --- |
| `GET /api/about` | What this computer can do |
| `POST /api/clips` | Upload a video |
| `GET /api/clips/{id}` | Progress, people found and face positions |
| `GET /api/clips/{id}/sound/{n}` | One person's voice; 0 is the original |
| `DELETE /api/clips/{id}` | Remove the clip and everything made from it |
| `GET /api/devices` | Microphones and outputs |

**WebSocket.** `/api/live` carries a live session and `/api/eyes` receives glasses pictures. Text messages are JSON. Binary messages start with one byte:

| Byte | Content | Direction |
| --- | --- | --- |
| 1 | Picture, with its time on the sound's clock | Page to app |
| 2 | Room sound | Page to app |
| 3 | Sound that was played | Page to app |
| 4 | Voice sample | App to page |
| 5 | Lip preview | App to page |
| 6 | Glasses view | App to page |

## Security

- The app listens on this computer only, unless started with `--phone`.
- Phone mode uses HTTPS and a new random key each start. The glasses app also checks the certificate's fingerprint.
- Requests from other websites are refused, by checking both the host and the origin.
- Downloads that run code in the browser, and the voice-print weights, are checked against known fingerprints before use.
- To report a problem privately, see [CONTRIBUTING.md](../CONTRIBUTING.md).

## Where the code lives

| File | Job |
| --- | --- |
| [`app.py`](../focused_hearing/app.py) | Server, sessions and access rules |
| [`clips.py`](../focused_hearing/clips.py) | Video in, one voice per person out |
| [`live.py`](../focused_hearing/live.py) | The slow loop |
| [`lock.py`](../focused_hearing/lock.py) | The rule book |
| [`ear.py`](../focused_hearing/ear.py), [`sound.py`](../focused_hearing/sound.py) | The fast loop, and its sound card process |
| [`faces.py`](../focused_hearing/faces.py), [`falcon.py`](../focused_hearing/falcon.py), [`prints.py`](../focused_hearing/prints.py) | Faces, lips and voice prints |
| [`follower.py`](../focused_hearing/follower.py) | The voice follower |
| [`web/`](../focused_hearing/web) | The page |
| [`train/`](../train) | Data, training, benchmark and scoreboard |
