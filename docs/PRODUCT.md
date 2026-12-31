# Product

What Focused Hearing is for, how it should feel, and what comes next.

## The problem

When several people talk over each other in one recording, following one of them is tiring for many people, and very hard for some. Making everything louder does not help, and noise cancelling keeps every voice.

**The promise:** click a person on your screen and hear only them.

## Who it is for

| Who | The moment | What they need |
| --- | --- | --- |
| Someone who struggles with crosstalk | A debate or panel where everyone talks at once | One voice, clearly |
| A student | A recorded discussion class | To follow one speaker, then switch |
| Someone watching a meeting | Four people around one laptop | To pick out the person who matters. Needs more training first |
| A video editor or journalist | An interview recorded in a café | Each person on a separate track |
| A researcher | Testing an idea about hearing | Open code, clear scores, repeatable tests |

These are the uses we are designing for. We have not run user studies yet.

## The app, screen by screen

<img src="images/screens.png" width="100%" alt="Six wireframes: everyone, learning, following, out of view, unsure, and switching between voices">

Every state above exists in the app. **Out of view** and **Unsure** belong to the voice follower. In This screen, you hear everyone until the person is back.

**How it should behave**

- **One action.** Click a face. Everything else is automatic.
- **One way out.** Escape, or "Everyone", always works and is instant.
- **It admits doubt.** A wrong voice played with confidence is the worst result, so it says when it is unsure.
- **People are numbers.** Never names, never identities.

## Roadmap

Each stage has a test to pass before the next one starts.

| Stage | What | Passes when | Now |
| --- | --- | --- | --- |
| 1. Clips | Click a face in a video | One voice per person comes out | ✅ Done |
| 2. Live preview | Camera and microphone, with a delay | It follows the right face | ✅ Done |
| 3. Benchmark | Train the voice follower | Over 14.15 dB and 95.93% right person on Libri2Mix | 🔄 First full run: 11.60 dB, 96.73% |
| 4. This screen | Share a tab, click a face | Ten test clips, then a real debate and a real call | 🔄 10 of 10 clips; real ones next |
| 5. Meeting rooms | Train for calls, echo and crowds | At least 7 dB and 90% right person with three voices or echo | Next |
| 6. Chrome button | Open the tab you are on in the app | Someone installs it and hears one person in under a minute | 🔄 First version works in our test; nobody has tried it yet |
| 7. Languages | Hindi, Punjabi and mixed speech | As good on people it never heard as in English | Planned |
| 8. Real people | Listening tests | People follow more of a conversation with it than without | Planned |

## Risks

| Risk | What we do about it |
| --- | --- |
| Training falls short of the target | Check held-out scores every session, and publish the real number either way |
| Similar voices get confused | Compare each voice with its own usual score, and say when unsure |
| It is used to listen in on people | No names, no recording, and a reminder to tell people in a call |
| It hides alarms or traffic | A "Room" control, clear warnings, and seated indoor use only for now |
| Others hold patents in this area | OrCam and others do. Check them before selling a product |

## What it is not

Not a hearing aid, not a medical device, and not a way to listen to people who do not know. If you have trouble hearing, please see an audiologist.
