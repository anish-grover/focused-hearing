# Glasses app (an experiment)

Not part of the main product. [Why, and the design](../docs/GLASSES.md).

An Android app that sends the camera of Ray-Ban Meta or Oakley Meta glasses to Focused Hearing on your computer, and shows the same page you see there.

**Status:** the code compiles against Meta's toolkit 1.2.0, and its connection to the computer has been tested. It has **not** been built into an app or run with real glasses yet.

## What you need

- Android 12 or newer, on the same Wi-Fi as your computer
- Glasses paired in the Meta AI app, with Developer Mode on
- Android Studio, which also installs the Android SDK and asks you to accept Google's licence

## Build and run

1. Open this folder in Android Studio, or run `./gradlew installDebug` with your phone connected.
2. On your computer, run `focused-hearing --phone`.
3. Copy the full address it shows into the app. Scanning the code with your phone's camera is an easy way to get it there. The part after `#cert=` lets the app check that it is really talking to your computer.
4. Tap **Start listening** and pick a face.

The camera is in the glasses. Sound goes through your phone's microphone and whichever earphones it is using. Meta's toolkit can also stream the glasses' own microphones, but that is experimental, so this app does not use it.

## Before you share it

The Wearables Device Access Toolkit has its own [developer terms](https://github.com/facebook/meta-wearables-dat-android) and is not open source. It is downloaded when you build and is not part of this repository.
