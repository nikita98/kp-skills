// Real footage scene: a photo or a video from assets/ (user's product shots, process, photos found on the internet,
// fragments of popular videos - scripts/footage.py) with the scene's on_screen texts as plates on top.
// Used automatically for a scene that has "media" and no own component (scenes/index.ts).
//
//   "media": {"asset": "a07" | "file": "assets/clips/x.mp4",
//             "trim": 1.2,            video: start inside the file, s (default 0)
//             "fit": "cover",         cover - fill the 9:16 frame (crop); contain - whole picture on a blurred copy of itself
//             "focus_x": 0.5, "focus_y": 0.5,   crop centre for cover
//             "zoom": 1.08,           slow push-in to this scale over the scene (photos: default 1.08, video: 1)
//             "volume_db": null}      video sound relative to the voice; null/absent - muted (the voice / music stays)
import React from 'react';
import {AbsoluteFill, Img, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {Audio, Video} from '@remotion/media';
import {useVideo} from '../lib/context';
import {fitWords} from '../lib/fit';
import {assetPath} from '../lib/load';
import {SAFE, SAFE_BOX} from '../lib/kit';
import {relGain} from '../layers/Sound';
import type {SceneProps} from './index';

const isVideo = (rel: string) => /\.(mp4|mov|webm|m4v|mkv)$/i.test(rel);

export const FootageSoundOnly: React.FC<SceneProps> = ({scene}) => {
  const {data, f, file} = useVideo();
  const m = scene.media ?? {};
  const rel = assetPath(data, m.asset ?? m.file);
  if (!rel || !isVideo(rel) || m.volume_db === undefined || m.volume_db === null) return null;
  return <Audio src={file(rel)} trimBefore={f(m.trim ?? 0)} volume={relGain(data, rel, m.volume_db)} />;
};

/** @brief scene.media over the whole frame with on_screen as plates: what the template draws without a component */
export const Footage: React.FC<SceneProps> = ({scene}) => {
  const {data, fonts, c, f, file} = useVideo();
  const frame = useCurrentFrame(); // from scene start
  const {fps} = useVideoConfig();
  const m = scene.media ?? {};
  const rel = assetPath(data, m.asset ?? m.file);
  if (!rel) return null;
  const video = isVideo(rel);
  const dur = Math.max(1, f(scene.end) - f(scene.start));
  const zoomTo = m.zoom ?? (video ? 1 : 1.08);
  const scale = interpolate(frame, [0, dur], [1, zoomTo], {extrapolateRight: 'clamp'});
  const fit = m.fit ?? 'cover';
  const pos = `${(m.focus_x ?? 0.5) * 100}% ${(m.focus_y ?? 0.5) * 100}%`;
  const volume = m.volume_db === undefined || m.volume_db === null ? 0 : relGain(data, rel, m.volume_db);

  const layer = (objectFit: 'cover' | 'contain', extra: React.CSSProperties, withSound: boolean) => {
    const style: React.CSSProperties = {width: '100%', height: '100%', objectPosition: pos, ...extra};
    return video ? (
      <Video
        src={file(rel)}
        trimBefore={Math.round((m.trim ?? 0) * fps)}
        muted={!withSound || volume === 0}
        volume={volume}
        objectFit={objectFit}
        style={style}
      />
    ) : (
      <Img src={file(rel)} style={{...style, objectFit}} />
    );
  };

  const items = (scene.on_screen ?? []).map((o) => {
    const at = o.at_word !== undefined ? data.words[o.at_word]?.start ?? scene.start : o.at ?? scene.start;
    return {text: o.text, from: f(at - scene.start)};
  });

  return (
    <AbsoluteFill style={{background: '#000', overflow: 'hidden'}}>
      {fit === 'contain' ? (
        <>
          <AbsoluteFill style={{transform: 'scale(1.15)'}}>
            {layer('cover', {filter: 'blur(40px) brightness(0.55)'}, false)}
          </AbsoluteFill>
          <AbsoluteFill style={{transform: `scale(${scale})`}}>{layer('contain', {}, true)}</AbsoluteFill>
        </>
      ) : (
        <AbsoluteFill style={{transform: `scale(${scale})`}}>{layer('cover', {}, true)}</AbsoluteFill>
      )}
      <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          top: SAFE.top + 40,
          width: SAFE_BOX.width,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 18,
        }}
      >
        {items.map((it, i) => {
          const s = spring({frame: frame - it.from, fps, config: {damping: 16, stiffness: 170}});
          return (
            <div
              key={i}
              style={{
                fontFamily: fonts.display,
                fontWeight: 700,
                fontSize: fitWords(it.text, {family: fonts.display, size: 68, room: SAFE_BOX.width - 52}),
                lineHeight: 1.12,
                textAlign: 'center',
                color: c('light'),
                background: 'rgba(0,0,0,0.55)',
                borderRadius: 18,
                padding: '14px 26px',
                opacity: frame >= it.from ? 1 : 0,
                transform: `translateY(${(1 - s) * 30}px)`,
              }}
            >
              {it.text}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
