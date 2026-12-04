// Author plate (плашка автора): name and role, slides in inside the safe zone.
import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {useVideo} from '../lib/context';
import {SAFE, SAFE_BOX} from '../lib/kit';

export const AuthorTag: React.FC<{durationInFrames: number}> = ({durationInFrames}) => {
  const {data, fonts, c} = useVideo();
  const k = data.kit.author_tag;
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({frame, fps, config: {damping: 18, stiffness: 120}});
  const exit = interpolate(frame, [durationInFrames - 10, durationInFrames], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const top = k.position === 'bottom' ? SAFE.top + SAFE_BOX.height - 420 : SAFE.top + 30;
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          top,
          maxWidth: SAFE_BOX.width,
          display: 'flex',
          alignItems: 'stretch',
          transform: `translateX(${(enter - 1) * 120}px)`,
          opacity: Math.min(enter, exit),
        }}
      >
        <div style={{width: 14, background: c(k.accent, 'accent')}} />
        <div style={{background: c(k.bg, 'primary'), padding: '18px 30px 20px 26px'}}>
          <div
            style={{
              fontFamily: fonts.display,
              fontWeight: 700,
              fontSize: 54,
              lineHeight: 1.05,
              textTransform: 'uppercase',
              color: c(k.color, 'light'),
            }}
          >
            {k.name}
          </div>
          {k.role ? (
            <div style={{fontFamily: fonts.body, fontWeight: 600, fontSize: 32, marginTop: 6, color: c(k.color, 'light'), opacity: 0.85}}>
              {k.role}
            </div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};
