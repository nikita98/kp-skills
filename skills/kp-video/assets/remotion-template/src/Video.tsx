// Main composition: one per video in videos.json.
// Timeline: [intro] [voice.wav: scenes, avatar, captions, sfx] [outro]; music spans all.
// Layers bottom to top: background, scenes (Back), avatar (with effects behind the person), scenes (Front),
// brand transitions, author tag, captions, intro/outro, safe zone guides.
import React from 'react';
import {AbsoluteFill, getRemotionEnvironment, Sequence, useVideoConfig} from 'remotion';
import {VideoProvider, useVideo} from './lib/context';
import {useBrandFonts} from './lib/fonts';
import {PersonWithEffects} from './layers/Effects';
import {CaptionsLayer} from './layers/Captions';
import {MusicTrack, SfxTracks, VoiceTrack} from './layers/Sound';
import {SafeZoneOverlay} from './layers/SafeZone';
import {AuthorTag} from './kit/AuthorTag';
import {BrandCard} from './kit/BrandCard';
import {BrandTransition} from './kit/BrandTransition';
import {resolveScene} from './scenes';
import {Footage, FootageSoundOnly} from './scenes/Footage';
import type {VideoProps} from './types';

const ScenesLayer: React.FC<{part: 'Back' | 'Front'}> = ({part}) => {
  const {data, f} = useVideo();
  return (
    <>
      {data.storyboard.scenes.map((scene) => {
        const Comp = resolveScene(data.videoId, scene)[part];
        if (!Comp) return null;
        return (
          <Sequence
            key={`${part}-${scene.id}`}
            name={`${scene.id} ${part.toLowerCase()}`}
            from={f(scene.start)}
            durationInFrames={Math.max(1, f(scene.end) - f(scene.start))}
            premountFor={data.fps}
          >
            <Comp scene={scene} />
          </Sequence>
        );
      })}
    </>
  );
};

// remix.mjs: the scenes are not mounted, the footage with its own sound (media.volume_db) is still heard.
const FootageSound: React.FC = () => {
  const {data, f} = useVideo();
  return (
    <>
      {data.storyboard.scenes
        .filter((s) => resolveScene(data.videoId, s).Back === Footage)
        .map((s) => (
          <Sequence key={s.id} name={`footage ${s.id}`} from={f(s.start)} durationInFrames={Math.max(1, f(s.end) - f(s.start))}>
            <FootageSoundOnly scene={s} />
          </Sequence>
        ))}
    </>
  );
};

const TransitionsLayer: React.FC = () => {
  const {data, f} = useVideo();
  const k = data.kit.transition;
  if (k.enabled === false) return null;
  const dur = Math.max(2, f(k.duration ?? 0.5));
  return (
    <>
      {data.storyboard.scenes
        .filter((s) => s.transition_in === 'brand')
        .map((s) => (
          <Sequence key={`tr-${s.id}`} name={`transition ${s.id}`} from={f(s.start) - Math.floor(dur / 2)} durationInFrames={dur}>
            <BrandTransition durationInFrames={dur} />
          </Sequence>
        ))}
    </>
  );
};

const Timeline: React.FC<{showSafeZone: boolean; audioOnly: boolean}> = ({showSafeZone, audioOnly}) => {
  const {data, c, f} = useVideo();
  const {durationInFrames} = useVideoConfig();
  const voiceFrames = durationInFrames - data.introFrames - data.outroFrames;
  const tag = data.kit.author_tag;
  return (
    <AbsoluteFill style={{background: c('bg')}}>
      <Sequence name="voice" from={data.introFrames} durationInFrames={voiceFrames}>
        {audioOnly ? (
          <FootageSound />
        ) : (
          <>
            <ScenesLayer part="Back" />
            <PersonWithEffects />
            <ScenesLayer part="Front" />
          </>
        )}
        <TransitionsLayer />
        {tag.enabled && !audioOnly ? (
          <Sequence name="author tag" from={f(tag.from ?? 0.5)} durationInFrames={Math.max(1, f(tag.duration ?? 3.5))}>
            <AuthorTag durationInFrames={Math.max(1, f(tag.duration ?? 3.5))} />
          </Sequence>
        ) : null}
        {audioOnly ? null : <CaptionsLayer />}
        {data.storyboard.voice === 'none' ? null : <VoiceTrack />}
        <SfxTracks />
      </Sequence>
      <MusicTrack totalFrames={durationInFrames} />
      {data.introFrames > 0 ? (
        <Sequence name="intro" durationInFrames={data.introFrames}>
          <BrandCard spec={data.kit.intro} durationInFrames={data.introFrames} />
        </Sequence>
      ) : null}
      {data.outroFrames > 0 ? (
        <Sequence name="outro" from={data.introFrames + voiceFrames} durationInFrames={data.outroFrames}>
          <BrandCard spec={data.kit.outro} durationInFrames={data.outroFrames} />
        </Sequence>
      ) : null}
      {showSafeZone ? <SafeZoneOverlay /> : null}
    </AbsoluteFill>
  );
};

// Safe zone guides: on in Studio, off in renders, unless the prop says otherwise.
export const useShowSafeZone = (prop: boolean | undefined): boolean =>
  prop ?? getRemotionEnvironment().isStudio;

export const VideoComposition: React.FC<VideoProps> = ({data, showSafeZone, audioOnly}) => {
  const fonts = useBrandFonts(data?.brand);
  const show = useShowSafeZone(showSafeZone);
  if (!data || !fonts) return null;
  return (
    <VideoProvider data={data} fonts={fonts}>
      <Timeline showSafeZone={show && !audioOnly} audioOnly={audioOnly === true} />
    </VideoProvider>
  );
};
