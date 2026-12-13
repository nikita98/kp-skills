// Shared look of the cards: dark glass in brand colors, lands from a slightly larger size, leaves upwards.
import React from 'react';
import {Easing} from 'remotion';
import {withAlpha} from '../lib/kit';
import {ease} from './core';
import type {FxCtx} from './core';

export const Panel: React.FC<{c: FxCtx; left: number; top: number; width: number; height: number; children: React.ReactNode}> = ({
  c,
  left,
  top,
  width,
  height,
  children,
}) => {
  const color = c.video.c;
  const inK = ease(c.t, 0, 0.3);
  const out = ease(c.t, c.d - 0.25, 0.25, Easing.in(Easing.cubic));
  return (
    <div
      style={{
        position: 'absolute',
        left,
        top,
        width,
        height,
        borderRadius: 44,
        overflow: 'hidden',
        background: withAlpha(color('bg'), 0.66),
        backdropFilter: 'blur(26px) saturate(1.3)',
        border: `2px solid ${withAlpha(color('light'), 0.22)}`,
        boxSizing: 'border-box',
        boxShadow: '0 30px 80px rgba(0,0,0,.45)',
        opacity: Math.min(ease(c.t, 0, 0.1), 1 - out),
        transform: `translateY(${-out * 160}px) scale(${1.18 - 0.18 * inK})`,
      }}
    >
      {children}
    </div>
  );
};
