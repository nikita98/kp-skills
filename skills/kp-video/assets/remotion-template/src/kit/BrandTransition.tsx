// Brand transition (фирменный переход): diagonal color bars wipe across the frame.
// Placed automatically on storyboard scenes with "transition_in": "brand",
// centered on the scene start; scenes may also use it directly.
import React from 'react';
import {AbsoluteFill, Easing, interpolate, useCurrentFrame} from 'remotion';
import {useVideo} from '../lib/context';
import {KitSound} from '../layers/Sound';

export const BrandTransition: React.FC<{durationInFrames: number}> = ({durationInFrames}) => {
  const {data, c} = useVideo();
  const k = data.kit.transition;
  const frame = useCurrentFrame();
  const colors = (k.colors?.length ? k.colors : ['accent', 'primary', 'bg']).map((x) => c(x));
  return (
    <AbsoluteFill style={{pointerEvents: 'none', overflow: 'hidden'}}>
      <KitSound rel={k.sfx} gainDb={k.gain_db ?? -10} />
      {colors.map((col, i) => {
        const delay = i * Math.max(1, Math.round(durationInFrames * 0.08));
        // Each bar enters from the left, covers the frame at mid-time, exits right.
        const x = interpolate(frame - delay, [0, durationInFrames * 0.75], [-130, 130], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
          easing: Easing.inOut(Easing.cubic),
        });
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              top: '-20%',
              left: 0,
              width: '100%',
              height: '140%',
              background: col,
              transform: `translateX(${x}%) skewX(-12deg)`,
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};
