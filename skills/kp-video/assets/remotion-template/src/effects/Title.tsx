// title: big lines over the head or in the middle of a graphic scene, the *marked* line is larger and in the accent color. Lines come into focus one by one.
import React from 'react';
import {Easing} from 'remotion';
import {SAFE, SAFE_BOX} from '../lib/kit';
import {capHeight, ease, freeBand, num, str, width100} from './core';
import type {EffectDef, FxCtx} from './core';

const Lines: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color, data} = c.video;
  const raw = str(c, 'text').split('\n').map((l) => l.trim()).filter(Boolean);
  if (!raw.length) throw new Error(`Scene ${c.scene.id}: effect title needs "text"`);
  const font = fonts.display;
  const weight = 700;
  const band = freeBand(c, 260);
  const gap = band.graphic ? 46 : 34;
  const start = c.scene.start + c.sceneOffset;
  const words = Array.isArray(c.fx.line_words) ? (c.fx.line_words as unknown[]) : [];
  const lines = raw.map((l, i) => {
    const accent = /^\*.*\*$/.test(l);
    const text = (accent ? l.slice(1, -1) : l).toUpperCase();
    const size = Math.min(accent ? 330 : band.graphic ? 170 : 128, (SAFE_BOX.width / width100(text, font, weight)) * 100);
    const w = typeof words[i] === 'number' ? data.words[words[i] as number] : undefined;
    return {text, accent, size, cap: size * capHeight(text, font, weight), at: w ? Math.max(0, w.start - start) : i * 0.18};
  });
  const total = lines.reduce((s, l) => s + l.cap, 0) + gap * (lines.length - 1);
  const fit = Math.min(1, (band.height - 10) / total);
  const out = ease(c.t, c.d - 0.22, 0.22, Easing.in(Easing.cubic));
  let y = band.top + Math.max(0, (band.height - total * fit) * num(c, 'align', band.graphic ? 0.5 : 0.75));
  return (
    <div style={{position: 'absolute', inset: 0, opacity: 1 - out, transform: `translateY(${-out * 120}px)`}}>
      {lines.map((l, i) => {
        y += l.cap * fit;
        const base = y;
        y += gap * fit;
        const k = ease(c.t, l.at, 0.4);
        const creep = 1 + 0.02 * Math.max(0, (c.t - l.at) / c.d);
        const H = l.cap * fit + 80;
        return (
          <svg
            key={i}
            width={SAFE_BOX.width}
            height={H}
            style={{
              position: 'absolute',
              left: SAFE.left,
              top: base - H + 40,
              overflow: 'visible',
              opacity: ease(c.t, l.at, 0.14),
              filter: `blur(${(1 - k) * 22}px) drop-shadow(0 6px 22px rgba(0,0,0,.6))`,
              transform: `scale(${(1.25 - 0.25 * k) * creep})`,
            }}
          >
            <text x={SAFE_BOX.width / 2} y={H - 40} textAnchor="middle" fontFamily={font} fontWeight={weight} fontSize={l.size * fit} fill={l.accent ? color(str(c, 'color') || undefined, 'accent') : color('light')}>
              {l.text}
            </text>
          </svg>
        );
      })}
    </div>
  );
};

export const Title: EffectDef = {Front: Lines};
