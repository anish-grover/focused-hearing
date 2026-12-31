# The Chrome button

Press it on a tab with a video or a call. The tab opens in Focused Hearing, ready for you to click a face. There is no window to pick the tab in, and no box to tick for its sound.

The button only hands over the tab. The listening happens in the app on your computer, which has to be running.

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
| `scripting`, `http://localhost/` | To find the app's page on this computer and give it that tab |

It has no servers and collects nothing.

## Why the faces are not outlined in the tab itself

Capturing a tab also captures everything drawn on top of it. The picture has to be held back 2 seconds to match the sound, and laying that late picture over the tab would make the app watch itself. So it plays in the app's own page.

## Limits

- The app must use its usual address, `localhost:7860`.
- Chrome's own pages and the Web Store cannot be captured.
- Tested in Chrome for Testing 156, with a test video. Not yet tried by hand, on a real call or in Edge.
