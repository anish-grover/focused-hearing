# The Chrome button

Press it on a tab, then click a face to hear only that person.

- **In a Google Meet call,** the faces become buttons inside the call itself. Your own picture is left out.
- **On any other tab,** the tab opens in Focused Hearing. There is no window to pick it in, and no box to tick for its sound.

The listening happens in the app on your computer, which has to be running.

## In a Meet call

| What the call sends | What you hear | Delay |
| --- | --- | --- |
| Each speaker as a separate sound | Only their sound, untouched | None |
| Everyone in one sound | Their voice, read from their lips. The picture is held back to match | 2 s |

You do not have to know which it is: the button works it out and says which one you have. **Everyone** or **Escape** gives the whole call back, and so does pressing the button again.

## Add it to Chrome

It is not in the Chrome Web Store yet.

1. Start the app: `focused-hearing`
2. Open `chrome://extensions` and turn on **Developer mode**.
3. Choose **Load unpacked** and pick this `extension` folder.
4. Pin the button, go to your video or call, and press it.

Press it on another tab to switch to that one. **Stop** in the app gives the tab its own sound back.

## What it may do

| Permission | Why |
| --- | --- |
| `activeTab`, `tabCapture` | To hand over the tab you press it on, and no other |
| `scripting`, `http://localhost/` | To add the face buttons to a call, and to reach the app on this computer |

It has no servers and collects nothing.

## Why other tabs open in the app

Capturing a tab also captures everything drawn on top of it, so a late picture laid over the tab would be captured again. In Meet the button reads each person's video directly, which avoids this.

## Limits

- The app must use its usual address, `localhost:7860`.
- Chrome's own pages and the Web Store cannot be captured.
- **Not yet tried in a real Meet call.** It was tested on a stand-in page with real browser-to-browser video and sound. Whether Meet sends separate sounds is still to be confirmed.
- When a call moves someone to another stream, it takes 1.6 to 5 seconds to follow, longer on a slow computer. You may hear someone else until then.
- In a call you hear one person at a time.
- Tested in Chrome for Testing 156. Not yet tried by hand or in Edge.
