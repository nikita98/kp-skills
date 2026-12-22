// Series intro (заставка) and outro (концовка): a full-screen brand card.
// Intro plays before the voice, outro after it; both are off by default
// and are switched on in brand.json "kit" (or per video in videos.json).
import React from 'react';
import {AbsoluteFill, Img, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {useVideo} from '../lib/context';
import {fitWords} from '../lib/fit';
import {SAFE, SAFE_BOX} from '../lib/kit';
import {brandFile} from '../lib/paths';
import type {KitIntro} from '../types';
import {KitSound} from '../layers/Sound';

export const BrandCard: React.FC<{spec: KitIntro; durationInFrames: number}> = ({spec, durationInFrames}) => {
  const {data, fonts, c} = useVideo();
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({frame, fps, config: {damping: 200}, durationInFrames: Math.min(15, durationInFrames)});
  const exit = interpolate(frame, [durationInFrames - 6, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const logo = spec.logo !== false ? data.brand.logo : null;
  return (
    <AbsoluteFill style={{background: c(spec.bg, 'bg'), opacity: exit}}>
      <KitSound rel={spec.sfx} />
      <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          top: SAFE.top,
          width: SAFE_BOX.width,
          height: SAFE_BOX.height,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 36,
          textAlign: 'center',
          transform: `translateY(${(1 - enter) * 60}px)`,
          opacity: enter,
        }}
      >
        {logo ? <Img src={brandFile(logo)} style={{maxWidth: 420, maxHeight: 320, objectFit: 'contain'}} /> : null}
        {spec.title ? (
          <div
            style={{
              fontFamily: fonts.display,
              fontWeight: 700,
              fontSize: fitWords(spec.title, {family: fonts.display, size: 110, room: SAFE_BOX.width, uppercase: true}),
              lineHeight: 1.05,
              textTransform: 'uppercase',
              color: c(spec.color, 'light'),
            }}
          >
            {spec.title}
          </div>
        ) : null}
        <div style={{width: 160 * enter, height: 10, background: c('accent')}} />
        {spec.subtitle ? (
          <div style={{fontFamily: fonts.hand, fontSize: 72, color: c(spec.color, 'light')}}>{spec.subtitle}</div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
