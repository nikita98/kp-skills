// title: big lines over the head or in the middle of a graphic scene, the *marked* line is larger and in the accent color. Lines come into focus one by one.
// "hand" - a handwritten word across the lines; "letters": true - letters of the marked line fly in one by one.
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
  const flying = c.fx.letters === true;
  const hand = str(c, 'hand').trim();
  const handAt = Math.max(...lines.map((l) => l.at)) + 0.3;
  const handK = ease(c.t, handAt, 0.55, Easing.inOut(Easing.cubic));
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
              filter: `blur(${flying && l.accent ? 0 : (1 - k) * 22}px) drop-shadow(0 6px 22px rgba(0,0,0,.6))`,
              transform: `scale(${(flying && l.accent ? 1 : 1.25 - 0.25 * k) * creep})`,
            }}
          >
            <text x={SAFE_BOX.width / 2} y={H - 40} textAnchor="middle" fontFamily={font} fontWeight={weight} fontSize={l.size * fit} fill={l.accent ? color(str(c, 'color') || undefined, 'accent') : color('light')}>
              {flying && l.accent ? null : l.text}
            </text>
            {flying && l.accent
              ? [...l.text].map((ch, j) => {
                  const px = l.size * fit;
                  const at = l.at + j * 0.05;
                  const fly = ease(c.t, at, 0.5);
                  const left = SAFE_BOX.width / 2 - (width100(l.text, font, weight) * px) / 200 + (width100(l.text.slice(0, j), font, weight) * px) / 100;
                  return (
                    <g key={j} opacity={ease(c.t, at, 0.12)} transform={`translate(${left - (1 - fly) * 260} ${H - 40 - (1 - fly) * 190}) rotate(${(1 - fly) * -24}) scale(${1 + (1 - fly) * 0.9})`}>
                      <text fontFamily={font} fontWeight={weight} fontSize={px} fill={color(str(c, 'color') || undefined, 'accent')}>
                        {ch}
                      </text>
                    </g>
                  );
                })
              : null}
          </svg>
        );
      })}
      {hand ? (
        <div
          style={{
            position: 'absolute',
            left: SAFE.left,
            width: SAFE_BOX.width,
            top: y - gap * fit - 78,
            textAlign: 'right',
            fontFamily: fonts.hand,
            fontWeight: 700,
            fontSize: Math.min(150, ((SAFE_BOX.width * 0.8) / width100(hand, fonts.hand, 700)) * 100),
            lineHeight: 1,
            color: color('light'),
            textShadow: `0 0 10px ${color('bg')}, 0 4px 18px rgba(0,0,0,.7)`,
            transform: 'rotate(-5deg)',
            clipPath: `inset(-40px ${(1 - handK) * 100}% -40px -40px)`, // written from left to right
          }}
        >
          {hand}
        </div>
      ) : null}
    </div>
  );
};

export const Title: EffectDef = {Front: Lines};
