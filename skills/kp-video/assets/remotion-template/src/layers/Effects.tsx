// Words and pictures behind the person (storyboard scene "effects"):
//   clip without alpha: [room + person] -> effect -> [person cut out, mask/<scene>.webm]
//   clip with alpha:    effect -> [person]
import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence, useCurrentFrame} from 'remotion';
import {EFFECTS} from '../effects';
import {averageFace, effectRange} from '../effects/core';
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

const Behind: React.FC<{it: Item}> = ({it}) => {
  const video = useVideo();
  const frame = useCurrentFrame();
  const fps = video.data.fps;
  const s0 = video.f(it.scene.start);
  const Comp = EFFECTS[it.fx.name];
  return (
    <AbsoluteFill>
      <Comp
        c={{
          fx: it.fx,
          scene: it.scene,
          video,
          t: frame / fps,
          d: (it.to - it.from) / fps,
          faceAvg: averageFace(video, it.scene, it.from - s0, it.to - s0),
        }}
      />
    </AbsoluteFill>
  );
};

const BehindLayer: React.FC<{items: Item[]}> = ({items}) => (
  <>
    {items.map((it) => (
      <Sequence key={it.key} name={`${it.scene.id} ${it.fx.name}`} from={it.from} durationInFrames={it.to - it.from}>
        <Behind it={it} />
      </Sequence>
    ))}
  </>
);

// The person without background over the effect, frame to frame the same as the clip under it.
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
  const cut = items.filter((it) => video.data.tracks[it.scene.id]?.cutout);
  return (
    <>
      <BehindLayer items={items.filter((it) => !cut.includes(it))} />
      <AvatarLayer />
      <BehindLayer items={cut} />
      {cut.map((it) => (
        <Sequence key={it.key} name={`${it.scene.id} cut-out`} from={it.from} durationInFrames={it.to - it.from} premountFor={video.data.fps}>
          <Cutout it={it} />
        </Sequence>
      ))}
    </>
  );
};
