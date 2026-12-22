# Third-party notices

`scripts/mask.py` (matte refinement, face path smoothing) and `assets/remotion-template/src/effects/TextBehind.tsx` (idea and timing) are adapted from **facecammaxxing**, https://github.com/aaksa/facecammaxxing:

> MIT License. Copyright (c) 2026 aaksa
>
> facecammaxxing is based on claude-video-effects, MIT License, Copyright (c) 2026 Vibha Ramprakash
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

`scripts/voice_net.py` is a reduced, inference-only version of three projects; it was changed: training code, other models and unused options removed, features and filters rewritten.

- **ClearerVoice-Studio** (MossFormer2_SE_48K), https://github.com/modelscope/ClearerVoice-Studio, MossFormer2 by Shengkui Zhao and co-authors. Apache License 2.0, full text in `LICENSE-Apache-2.0.txt`
- **LavaSR**, https://github.com/ysharma3501/LavaSR. Apache License 2.0, the same text
- **Vocos**, https://github.com/gemelo-ai/vocos (fork https://github.com/langtech-bsc/vocos). MIT License, Copyright (c) 2023 Charactr Inc.:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

MediaPipe, MossFormer2 and LavaSR models are downloaded on first use and are not part of this repository.

## Фото в превью `assets/effects/picture.mp4`
Найдено через Openverse и Wikimedia Commons, автор и лицензия — на странице:
- Cutlet Pork Fillet with Franch Fries on Sizzling Plate.jpg: https://commons.wikimedia.org/wiki/File:Cutlet_Pork_Fillet_with_Franch_Fries_on_Sizzling_Plate.jpg
