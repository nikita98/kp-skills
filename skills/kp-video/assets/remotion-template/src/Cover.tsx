// Cover (обложка) 1080x1920 for `npm run cover`: avatar frame + hook inside the safe zone.
// Data: storyboard.json "cover": {"text": "...", "avatar": "v1", "at": 1.2, "image": null}.
//   text   - hook; *word* is drawn in the accent color; default: chosen hook = first words of the voice
//   avatar - segment id for the face frame (default: first segment)
//   at     - seconds from the segment start (default: middle of the segment)
//   image  - picture in the video folder instead of the avatar frame, e.g. "assets/cover.jpg" or an id of assets.json
//   shade  - darkening of the top under the hook, 0..1 (default 1)
//   zoom   - scale of the frame from its bottom edge (default 1.2): lifts the face into the
//            safe zone (y 250..1250) under the hook
// Instagram shows the cover in the profile grid cropped to 3:4 (1080x1440, centered) - text
// inside the safe zone (y 250..1250) stays visible there.
import React from 'react';
import {AbsoluteFill, Img} from 'remotion';
import {VideoProvider, useVideo} from './lib/context';
import {fitWords} from './lib/fit';
import {useBrandFonts} from './lib/fonts';
import {SAFE, SAFE_BOX, withAlpha} from './lib/kit';
import {assetPath} from './lib/load';
import {AvatarClip} from './layers/Avatar';
import {SafeZoneOverlay} from './layers/SafeZone';
import {useShowSafeZone} from './Video';
import type {VideoProps} from './types';

const HookText: React.FC<{text: string}> = ({text}) => {
  const {fonts, c} = useVideo();
  const parts = text.split(/(\*[^*]+\*)/g).filter(Boolean);
  const size = fitWords(text.replace(/\*/g, ''), {
    family: fonts.display,
    size: Math.round(150 * Math.max(0.55, Math.min(1, 26 / Math.max(text.length, 1)))),
    room: SAFE_BOX.width - 8,
    uppercase: true,
  });
  return (
    <div
      style={{
        fontFamily: fonts.display,
        fontWeight: 700,
        fontSize: size,
        lineHeight: 1.02,
        textTransform: 'uppercase',
        color: c('light'),
        textAlign: 'left',
        WebkitTextStroke: `8px ${c('bg')}`,
        paintOrder: 'stroke fill',
      }}
    >
      {parts.map((p, i) =>
        p.startsWith('*') && p.endsWith('*') ? (
          <span key={i} style={{color: c('accent')}}>
            {p.slice(1, -1)}
          </span>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </div>
  );
};

const CoverLayout: React.FC<{showSafeZone: boolean}> = ({showSafeZone}) => {
  const {data, c, file, f} = useVideo();
  const spec = data.storyboard.cover ?? {};
  const seg = data.segments.find((s) => s.id === spec.avatar) ?? data.segments[0];
  const text = spec.text ?? data.words.slice(0, 6).map((w) => w.text).join(' ');
  const at = spec.at ?? (seg ? seg.duration / 2 : 0);
  const shade = Math.max(0, Math.min(1, spec.shade ?? 1));
  const zoom = Math.max(1, spec.zoom ?? 1.2);
  return (
    <AbsoluteFill style={{background: c('bg')}}>
      <AbsoluteFill style={{transform: `scale(${zoom})`, transformOrigin: '50% 100%'}}>
        {spec.image ? (
          <Img src={file(assetPath(data, spec.image)!)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
        ) : seg ? (
          <AvatarClip segment={seg} layout="full" trimBefore={f((seg.trim ?? 0) + at)} />
        ) : null}
      </AbsoluteFill>
      {/* Darken the top for the hook */}
      <AbsoluteFill
        style={{
          background: `linear-gradient(180deg, ${withAlpha(c('bg'), 0.93 * shade)} 0%, ${withAlpha(c('bg'), 0.6 * shade)} 38%, transparent 62%)`,
        }}
      />
      <div style={{position: 'absolute', left: SAFE.left, top: SAFE.top + 20, width: SAFE_BOX.width}}>
        <div style={{width: 120, height: 12, background: c('accent'), marginBottom: 28}} />
        <HookText text={text} />
      </div>
      {showSafeZone ? <SafeZoneOverlay /> : null}
    </AbsoluteFill>
  );
};

export const CoverComposition: React.FC<VideoProps> = ({data, showSafeZone}) => {
  const fonts = useBrandFonts(data?.brand);
  const show = useShowSafeZone(showSafeZone);
  if (!data || !fonts) return null;
  return (
    <VideoProvider data={data} fonts={fonts}>
      <CoverLayout showSafeZone={show} />
    </VideoProvider>
  );
};
