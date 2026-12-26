# Remotion project for kp-video

One project per project of the user: `<project>/remotion/`. Every video is two compositions (the video and the cover) made from a record in `videos.json`; its data are copied from `<project>/topics/<topic>/videos/<video folder>/` to `public/<video_id>/`. The code is not changed for a new video, except the motion design scenes (`src/scenes/`).

Remotion licence: free for individuals and companies of up to 3 people, above that a paid Company License (https://www.remotion.dev/license).

Everything is run by one script of the skill, `render.py`: it creates the project, links the packages (one copy per computer, `~/.kp-video/remotion/<versions>/node_modules`), copies the data of the video before every render, picks the next free version, checks the result. Never run `npm` in this folder: it has no commands of its own.

## Commands
```
python scripts/render.py sync --folder "<video folder>"                   data of the video into the project, nothing is rendered
python scripts/render.py brief --folder "<video folder>" --scene s02,s03   sync, then all that is needed to write these scenes
python scripts/render.py look --folder "<video folder>" --scene s02,s03   frames of scenes on sheets; --at 4.2,9.6: chosen seconds
python scripts/render.py test --folder "<video folder>"                   the first 8-12 s for checkpoint D; --until <s>: up to here
python scripts/render.py draft --folder "<video folder>"                  the whole video at half size, then the check
python scripts/render.py final --folder "<video folder>"                  full render, loudness, cover, then the check
python scripts/render.py patch --folder "<video folder>" --scene s08      new pictures of some scenes in the last final video
python scripts/render.py sound --folder "<video folder>"                  new music, effects and levels in the last final video
python scripts/render.py cover --folder "<video folder>"                  the cover only
python scripts/render.py studio --folder "<video folder>"                 preview at http://localhost:3000, works until stopped
```
- Failed: the end of the output of Node is on the screen, all of it in `work/render.log` of the video folder.
- Files of the template are refreshed when the skill is updated; a file changed in the project goes to `.old/`. Your own code belongs in `src/scenes/`.
- Video card: rendering starts with `--gl=angle` and repeats once without it if that fails.
- `patch` draws again the frames between the nearest key frames around each scene and copies the rest and the sound; times, words, subtitles and the brand kit must be the same as in the final video, otherwise it refuses. Changed both picture and sound: `patch`, then `sound`.
- Studio picks up changes of the code itself; after a change of the video files run `sync` and reload the page.

## Video data
`video_id` = `<topic>_<video folder>`. The composition id is the same with `-` instead of `_`, the cover ends with `-cover`: `cooking_2026-12-01_slug` → `cooking-2026-12-01-slug`, `cooking-2026-12-01-slug-cover`. Studio shows the videos in folders by `topic`.

Required are `storyboard/storyboard.json`, `audio/voice.wav`, `audio/words.json` and `audio/captions.json`; without the last three only a video without voice: `"voice": "none"` in `storyboard.json` (music and plates, it lasts until the end of the last scene, no subtitles, music at −14 LUFS). No `avatar/segments.json`: no person.

## Brand kit
`brand.json` → `kit`; the values below are the defaults (`src/lib/kit.ts`), write only the differences:
```json
"kit": {
  "captions":   {"enabled": true, "font": "display", "weight": 700, "size": 84, "uppercase": true,
                 "color": "light", "highlight": "accent", "stroke": "bg", "stroke_px": 10,
                 "bottom_px": 40, "bottom_layout": "seam", "combine_ms": 800, "hold_ms": 600},
  "intro":      {"enabled": false, "duration": 1.0, "title": "Название серии", "subtitle": "выпуск №1",
                 "logo": true, "bg": "bg", "color": "light", "sfx": null},
  "outro":      {"enabled": false, "duration": 2.0, "title": "Подпишись", "subtitle": "…",
                 "logo": true, "bg": "bg", "color": "light", "sfx": null},
  "author_tag": {"enabled": false, "name": "Имя Фамилия", "role": "кто это", "from": 0.5, "duration": 3.5,
                 "position": "top", "bg": "primary", "color": "light", "accent": "accent"},
  "transition": {"enabled": true, "duration": 0.5, "colors": ["accent", "primary", "bg"], "sfx": null, "gain_db": -10},
  "avatar":     {"layout": "full", "zoom": 1.0, "focus_x": 0.5, "focus_y": 0.35, "circle_px": 560, "border": "light", "background_dim": 0.45, "background_blur": 0}
}
```
A colour is a role of the palette or HEX. Paths (`logo`, `sfx`) are relative to the folder of `brand.json`. Next to `kit` there may be `"font_weights": {"display": ["700"]}`. `kit` in a record of `videos.json` overrides the brand kit for one video.
- `intro` goes before the voice and shifts the whole video, `outro` after the voice. Both are off by default: the hook must be in the first second.
- `author_tag` is shown from `from` for `duration` seconds from the start of the voice, at the top or bottom of the text window.
- `captions.bottom_layout`, the subtitles in the layout `bottom`: `seam` at the join of the graphics and the avatar window, `above` over the window, `inside` as in the other layouts, by `bottom_px`.
- `transition` works in scenes with `"transition_in": "brand"`, centred on the start of the scene.
- `avatar`: `layout` is the default for all clips; `zoom` > 1 crops the edges (for example the logo of a service); `focus_y` is where the face is in the height of the clip (0 is the top); `background_dim` (0…1) and `background_blur` (px) darken and blur the person under the graphics in the layout `background`.

## Scenes
Layers from the bottom: `Back`, the person, `Front`, the brand transition, subtitles. A `brand` transition covers the frame around the start of a scene, 0.5 s unless the kit says otherwise: entrances are seen from 0.25 s on.

`src/scenes/index.ts`: the object `SCENES`, the key is `"<video_id>/<scene id>"`, `"<scene id>"` or the type of the shot (`shot`). The value is `{Back, Front}`: `Back` is drawn under the person, `Front` above them and under the subtitles. A scene lives in a `<Sequence>` from `start` to `end`; `useCurrentFrame()` counts from the start of the scene.
- `useVideo()`: words, brand, fonts `fonts.display`, colours `c('accent')`, files `file('assets/x.png')`, seconds to frames `f(1.2)`. `useWordFrame()(i)`: the frame a word starts at, counted from the start of the voice; inside a scene it is `useWordFrame()(i) - f(scene.start)`, `scene` comes to the component as a prop.
- Text and numbers are in `SAFE_BOX`; objects, photos and shapes over the whole frame, `FRAME_BOX` (`src/lib/kit.ts`).
- Without a component: a scene with `media` is drawn by `Footage` (`src/scenes/Footage.tsx`: a photo or video over the whole frame, `on_screen` as plates at the top of the text window), any other by `Placeholder`: a background from the palette and `on_screen` at its word.
- In `cover`, `at` is a second of the clip, `zoom` enlarges from the lower edge and lifts the face under the hook. `avatar_layout: background`: the person over the whole frame under `Front`, darkened.
- Clips of the person are placed by `segments.json`, their sound is off: `.webm` with alpha through `<OffthreadVideo transparent>`, MP4 through `<Video>` of `@remotion/media`; `trim` is the second of the recording a part starts at.

A component as code: only the wiring, how a frame must look is in `frame.md`. In `src/scenes/index.ts`: `import {Count} from './<video_id>/Count';` and in `SCENES` `'<video_id>/s02': {Back: Count},`.
```tsx
import React from 'react';
import {AbsoluteFill, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {useVideo, useWordFrame} from '../../lib/context';
import {fitWords} from '../../lib/fit';
import {SAFE_BOX} from '../../lib/kit';
import type {SceneProps} from '../index';

export const Count: React.FC<SceneProps> = ({scene}) => {
  const {fonts, c, f} = useVideo();
  const {fps} = useVideoConfig();
  const frame = useCurrentFrame();
  const word = useWordFrame();
  const at = (i: number) => word(i) - f(scene.start); // the frame of the scene when word i is said
  const line = scene.on_screen?.[0];
  if (!line) return null;
  const s = spring({frame: frame - at(line.at_word ?? 0), fps, config: {damping: 14, stiffness: 160}});
  const fontSize = fitWords(line.text, {family: fonts.display, size: 150, room: SAFE_BOX.width});
  return (
    <AbsoluteFill style={{background: c('bg')}}>
      <div style={{position: 'absolute', ...SAFE_BOX, fontFamily: fonts.display, fontWeight: 700, fontSize, color: c('light'), opacity: s, transform: `scale(${s})`}}>{line.text}</div>
    </AbsoluteFill>
  );
};
```

## Files
```
videos.json                registry of videos
scripts/                   parts of render.py in Node
src/Root.tsx               compositions from the registry
src/Video.tsx, Cover.tsx   layers of the video; the cover
src/layers/                Avatar, Effects, Captions, Sound, SafeZone
src/effects/               a word and a picture behind the person (the field effects)
src/kit/                   BrandCard (intro, outro), AuthorTag, BrandTransition
src/scenes/                extension point for scenes, Footage, Placeholder
src/lib/                   data loading, fonts (fonts.generated.ts is written by sync), brand kit, paths
```
