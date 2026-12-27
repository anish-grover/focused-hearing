# Falcon

The Python files in this folder and `falcon.yml` are copied from [Falcon](https://github.com/JusperLee/Falcon)
(`studio/falcon_model`, commit 398f922), by Wendi Sang, Kai Li, Yifan Li, Jianqiang Huang and Xiaolin Hu,
under the Apache License 2.0 (see `LICENSE`). Paper: https://arxiv.org/abs/2610.32749

Changes: Falcon-Big was left out, unused `pdb` imports were removed, and loading is done by
`focused_hearing/falcon.py`. No layer was changed.

The weights are not stored here. They are downloaded from
[JusperLee/Falcon](https://huggingface.co/JusperLee/Falcon) (Apache 2.0) on first use.

`../assets/face_landmarker.task` is Google's MediaPipe Face Landmarker, float16, version 1 (Apache 2.0).
