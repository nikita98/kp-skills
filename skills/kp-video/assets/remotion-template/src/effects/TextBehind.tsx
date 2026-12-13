// text-behind: a giant word behind the person. The room goes dark, the head covers the lower middle of the word.
import React from 'react';
import {AbsoluteFill, Easing} from 'remotion';
import {HEIGHT, SAFE, WIDTH} from '../lib/kit';
import {capHeight, ease, num, str, width100} from './core';
import type {EffectDef, FxCtx} from './core';

const MAX_STRETCH = 1.75; // letters may get this much taller than the font draws them

const Word: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color} = c.video;
  const text = str(c, 'text').trim().toUpperCase();
  const kicker = str(c, 'kicker').trim();
  if (!text) throw new Error(`Scene ${c.scene.id}: effect text-behind needs "text"`);
  const font = fonts.display;
  const weight = 700;
  const cap = capHeight(text, font, weight);
  const headTop = c.faceAvg?.top ?? HEIGHT * 0.36;
  const overlap = Math.min(0.6, Math.max(0, num(c, 'overlap', 0.3))); // share of the letter height behind the head
  const kickerSize = kicker ? 104 : 0;
  const roof = SAFE.top + (kicker ? kickerSize + 30 : 0);
  const room = (headTop - roof) / (1 - overlap); // the tallest letters that fit between the roof and the head
  // Almost the full frame width: the platform buttons on the right start lower (y > 860).
  const byWidth = (num(c, 'width', 960) / width100(text, font, weight)) * 100;
  const size = Math.max(100, Math.min(byWidth, room / cap));
  const stretch = Math.min(MAX_STRETCH, Math.max(1, room / (size * cap)));
  const letterH = size * cap * stretch;
  const base = headTop + letterH * overlap; // baseline
  const out = ease(c.t, c.d - 0.22, 0.22, Easing.in(Easing.cubic));
  const drift = 1 + 0.03 * (c.t / c.d);
  const dim = Math.min(0.9, Math.max(0, num(c, 'dim', 0.6))) * ease(c.t, 0, 0.35, Easing.out(Easing.cubic)) * (1 - out);
  const widths = [...text].map((ch) => (width100(ch, font, weight) * size) / 100);
  const total = widths.reduce((a, b) => a + b, 0);
  let x = WIDTH / 2 - total / 2;
  return (
    <>
      <AbsoluteFill style={{background: '#000', opacity: dim}} />
      <div
        style={{
          position: 'absolute',
          inset: 0,
          transformOrigin: `${WIDTH / 2}px ${base}px`,
          transform: `scale(${drift + out * 0.25})`,
          filter: out > 0 ? `blur(${out * 14}px)` : undefined,
          opacity: 1 - out,
        }}
      >
        {kicker ? (
          <div
            style={{
              position: 'absolute',
              left: 0,
              width: WIDTH,
              top: base - letterH - kickerSize - 30,
              textAlign: 'center',
              fontFamily: fonts.hand,
              fontWeight: 700,
              fontSize: kickerSize,
              lineHeight: 1,
              color: color('light'),
              opacity: ease(c.t, 0, 0.12),
              transform: `translateY(${(1 - ease(c.t, 0, 0.35)) * 40}px)`,
            }}
          >
            {kicker}
          </div>
        ) : null}
        {/* SVG text stands exactly on the baseline whatever the line height of the font is */}
        <svg width={WIDTH} height={HEIGHT} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
          <g fontFamily={font} fontWeight={weight} fontSize={size} fill={color(str(c, 'color') || undefined, 'accent')}>
            {[...text].map((ch, i) => {
              // letters rise from behind the shoulders one by one
              const k = ease(c.t, i * 0.04, 0.42, Easing.out(Easing.back(1.3)));
              const left = x;
              x += widths[i];
              return (
                <text key={i} opacity={ease(c.t, i * 0.04, 0.1)} transform={`translate(${left} ${base + (1 - k) * letterH * 1.1}) scale(1 ${stretch})`}>
                  {ch}
                </text>
              );
            })}
          </g>
        </svg>
      </div>
    </>
  );
};

export const TextBehind: EffectDef = {Behind: Word};
