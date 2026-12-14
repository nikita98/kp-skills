// screenshot: a review, a post, a profile header lands as a card. "fold" - it opens like a folded sheet,
// "stack" - copies fly up one after another and stay behind as a pile.
import React from 'react';
import {Easing, Img} from 'remotion';
import {SAFE, SAFE_BOX} from '../lib/kit';
import {assetPath} from '../lib/load';
import {ease, freeBand, str} from './core';
import type {EffectDef, FxCtx} from './core';

const COPIES = 4;

const Card: React.FC<{c: FxCtx}> = ({c}) => {
  const {file, data} = c.video;
  const rel = assetPath(data, str(c, 'asset') || undefined);
  if (!rel) throw new Error(`Scene ${c.scene.id}: effect screenshot needs "asset"`);
  const band = freeBand(c, 300);
  const stack = str(c, 'enter', 'fold') === 'stack';
  const out = ease(c.t, c.d - 0.28, 0.28, Easing.in(Easing.cubic));
  const tail = stack ? 80 : 0; // the pile looks out over the card
  const size: React.CSSProperties = {display: 'block', maxWidth: SAFE_BOX.width, maxHeight: band.height - tail - 10, minWidth: Math.min(SAFE_BOX.width, 560), borderRadius: 26};
  const img = (extra: React.CSSProperties) => <Img src={file(rel)} style={{...size, ...extra}} />;
  const open = ease(c.t, 0, 0.6, Easing.out(Easing.back(1.2)));
  const creep = 1 + 0.02 * (c.t / c.d);
  return (
    <div
      style={{
        position: 'absolute',
        left: SAFE.left,
        width: SAFE_BOX.width,
        top: band.top + tail,
        height: band.height - tail,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        perspective: 1400,
        opacity: 1 - out,
        transform: `translateY(${-out * 160}px) scale(${creep})`,
      }}
    >
      <div style={{position: 'relative', transformStyle: 'preserve-3d'}}>
        {img({visibility: 'hidden'})}
        {stack
          ? Array.from({length: COPIES}, (_, i) => {
              const depth = COPIES - 1 - i; // 0 - the front card, comes last
              const k = ease(c.t, i * 0.13, 0.5, Easing.out(Easing.back(1.1)));
              return (
                <div key={i} style={{position: 'absolute', inset: 0, opacity: ease(c.t, i * 0.13, 0.1), transform: `translateY(${(1 - k) * 420 - depth * 26}px) scale(${(1 - depth * 0.06) * (0.7 + 0.3 * k)})`, filter: `brightness(${1 - depth * 0.13})`}}>
                  {img({boxShadow: '0 18px 46px rgba(0,0,0,.4)'})}
                </div>
              );
            })
          : [0, 1].map((half) => (
              <div
                key={half}
                style={{
                  position: 'absolute',
                  inset: 0,
                  clipPath: half ? 'inset(50% -60px -80px -60px)' : 'inset(-60px -60px 49.9% -60px)',
                  transformOrigin: '50% 50%',
                  transform: `rotateX(${(half ? -1 : 1) * (1 - open) * 84}deg) scale(${0.86 + 0.14 * open})`,
                  opacity: ease(c.t, 0, 0.08),
                  filter: `brightness(${half ? 0.6 + 0.4 * open : 0.8 + 0.2 * open})`,
                }}
              >
                {img({boxShadow: '0 18px 46px rgba(0,0,0,.4)'})}
              </div>
            ))}
      </div>
    </div>
  );
};

export const Screenshot: EffectDef = {Front: Card};
