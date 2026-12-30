# The glasses (an experiment)

Focused Hearing began as an idea for glasses. The product is now [the app on your screen](../README.md); this page keeps the design and the open questions.

The idea: a camera that notices who you choose, microphones that hear the room, and speakers that leave your ears open.

<img src="images/wireframe.webp" width="100%" alt="A turning wireframe of the glasses">

<img src="images/blueprint.png" width="100%" alt="Concept drawing of the glasses with camera, recording light, microphones, open-ear speakers and battery marked, and front, side and top views">

This is a design study from our own 3D model. **No hardware exists yet.** Until it does, the [Android app](../android/README.md) is meant to use the camera in Ray-Ban Meta and Oakley Meta glasses.

**What the hardware has to solve**

| Question | Why it is hard |
| --- | --- |
| Where does the lip model run? | It is far heavier than the follower. The phone in your pocket is the likely answer |
| Can the follower run on the frame? | It is small (0.99 M parameters), but a frame has very little power |
| How long does the battery last? | The camera is the biggest worry, which is one reason to need it only for seconds |
| How do people nearby know? | A visible light whenever the camera is on, that cannot be turned off |
| Do open-ear speakers work in noise? | The room still reaches the ear, so there is a limit to how much they can help |

The drawings were modelled in Blender.
