// Background of a graphic scene whose content is a ready-made effect ("effects", no person, no "media", no own component):
// brand colors, two slow light spots and a thin drifting grid. Pure function of the frame.
import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import {useVideo} from '../lib/context';
import {withAlpha} from '../lib/kit';
import type {SceneProps} from './index';

export const Backdrop: React.FC<SceneProps> = ({scene}) => {
  const {c} = useVideo();
  const {fps} = useVideoConfig();
  const t = useCurrentFrame() / fps + scene.start; // scenes do not all start from the same picture
  const line = withAlpha(c('light'), 0.07);
  const shift = (t * 14) % 120;
  const spot = (x: number, y: number, r: number, color: string, a: number) =>
    `radial-gradient(circle ${r}px at ${x}px ${y}px, ${withAlpha(color, a)} 0%, ${withAlpha(color, 0)} 100%)`;
  return (
    <AbsoluteFill style={{background: `linear-gradient(165deg, ${c('primary')} 0%, ${c('bg')} 78%)`}}>
      <AbsoluteFill
        style={{
          background: [
            spot(260 + 120 * Math.sin(t * 0.5), 420 + 90 * Math.cos(t * 0.4), 820, c('accent'), 0.22),
            spot(900 + 100 * Math.cos(t * 0.45), 1380 + 120 * Math.sin(t * 0.35), 900, c('primary'), 0.75),
          ].join(', '),
        }}
      />
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${line} 2px, transparent 2px), linear-gradient(90deg, ${line} 2px, transparent 2px)`,
          backgroundSize: '120px 120px',
          backgroundPosition: `0 ${-shift}px`,
          maskImage: 'linear-gradient(180deg, #000 0%, transparent 85%)',
          WebkitMaskImage: 'linear-gradient(180deg, #000 0%, transparent 85%)',
        }}
      />
    </AbsoluteFill>
  );
};
