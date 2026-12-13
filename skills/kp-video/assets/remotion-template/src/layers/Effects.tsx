// Effects of storyboard scenes ("effects") around the person:
//   clip without alpha: [room + person] -> Behind -> [person cut out, mask/<scene>.webm] -> ... -> Front
//   clip with alpha:    Behind -> [person] -> ... -> Front
// The camera of an effect (punch-in) moves the person layer and the cut-out together.
import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence, useCurrentFrame} from 'remotion';
import {EFFECTS} from '../effects';
import {averageFace, effectRange, faceAt} from '../effects/core';
import type {FxCtx} from '../effects/core';
import {useVideo} from '../lib/context';
import type {VideoCtx} from '../lib/context';
import {HEIGHT, WIDTH} from '../lib/kit';
import type {Effect, Scene} from '../types';
import {AvatarLayer, coverRect} from './Avatar';

type Item = {key: string; scene: Scene; fx: Effect; from: number; to: number}; // frames of the voice track

const itemsOf = (video: VideoCtx): Item[] =>
  video.data.storyboard.scenes.flatMap((scene) =>
    (scene.effects ?? []).map((fx, i) => {
      if (!EFFECTS[fx.name]) {
        throw new Error(`Scene ${scene.id}: no effect "${fx.name}". Available: ${Object.keys(EFFECTS).join(', ')}`);
      }
      const [a, b] = effectRange(video, scene, fx);
      return {key: `${scene.id}-${i}-${fx.name}`, scene, fx, from: video.f(a), to: video.f(b)};
    }),
  );

const ctxOf = (video: VideoCtx, it: Item, frame: number): FxCtx => {
  const s0 = video.f(it.scene.start);
  const fps = video.data.fps;
  return {
    fx: it.fx,
    scene: it.scene,
    video,
    sceneOffset: (it.from - s0) / fps,
    t: frame / fps,
    d: (it.to - it.from) / fps,
    face: faceAt(video, it.scene, it.from - s0 + frame),
    faceAvg: averageFace(video, it.scene, it.from - s0, it.to - s0),
  };
};

const Slot: React.FC<{it: Item; slot: 'Behind' | 'Front'}> = ({it, slot}) => {
  const video = useVideo();
  const frame = useCurrentFrame();
  const Comp = EFFECTS[it.fx.name][slot]!;
  return (
    <AbsoluteFill>
      <Comp c={ctxOf(video, it, frame)} />
    </AbsoluteFill>
  );
};

const SlotLayer: React.FC<{items: Item[]; slot: 'Behind' | 'Front'}> = ({items, slot}) => (
  <>
    {items
      .filter((it) => EFFECTS[it.fx.name][slot])
      .map((it) => (
        <Sequence key={it.key} name={`${it.scene.id} ${it.fx.name}`} from={it.from} durationInFrames={it.to - it.from}>
          <Slot it={it} slot={slot} />
        </Sequence>
      ))}
  </>
);

const CameraRig: React.FC<{items: Item[]; children: React.ReactNode}> = ({items, children}) => {
  const video = useVideo();
  const frame = useCurrentFrame();
  const it = items.find((i) => EFFECTS[i.fx.name].camera && frame >= i.from && frame < i.to);
  const cam = it ? EFFECTS[it.fx.name].camera!(ctxOf(video, it, frame - it.from)) : null;
  return (
    <AbsoluteFill style={cam ? {transformOrigin: `${cam.x}px ${cam.y}px`, transform: `scale(${cam.zoom})`} : undefined}>
      {children}
    </AbsoluteFill>
  );
};

// The person without background over the Behind effect, frame to frame the same as the clip under it.
const Cutout: React.FC<{it: Item}> = ({it}) => {
  const {data, file, f} = useVideo();
  const track = data.tracks[it.scene.id];
  const kit = data.kit.avatar;
  const rect = coverRect({width: WIDTH, height: HEIGHT}, data.meta.clips?.[track.clip] ?? {width: WIDTH, height: HEIGHT}, kit);
  const bg = it.scene.avatar_layout === 'background';
  return (
    <AbsoluteFill style={{overflow: 'hidden'}}>
      <OffthreadVideo
        src={file(track.cutout!)}
        transparent
        muted
        trimBefore={it.from - f(it.scene.start)}
        style={{position: 'absolute', ...rect, filter: bg ? `brightness(${1 - (kit.background_dim ?? 0.45)})` : undefined}}
      />
    </AbsoluteFill>
  );
};

export const PersonWithEffects: React.FC = () => {
  const video = useVideo();
  const items = itemsOf(video);
  const behind = items.filter((it) => EFFECTS[it.fx.name].Behind);
  const cut = behind.filter((it) => video.data.tracks[it.scene.id]?.cutout);
  return (
    <>
      <SlotLayer items={behind.filter((it) => !cut.includes(it))} slot="Behind" />
      <CameraRig items={items}>
        <AvatarLayer />
      </CameraRig>
      <SlotLayer items={cut} slot="Behind" />
      {cut.length ? (
        <CameraRig items={items}>
          {cut.map((it) => (
            <Sequence key={it.key} name={`${it.scene.id} cut-out`} from={it.from} durationInFrames={it.to - it.from} premountFor={video.data.fps}>
              <Cutout it={it} />
            </Sequence>
          ))}
        </CameraRig>
      ) : null}
    </>
  );
};

export const EffectsFront: React.FC = () => <SlotLayer items={itemsOf(useVideo())} slot="Front" />;
