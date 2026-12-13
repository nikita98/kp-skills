// graph: a glass card with a climbing curve and a number that counts up and lands on a word.
// "value" is what the speaker says. "points" are real data; without them the curve is only an illustration of growth.
import React from 'react';
import {Easing} from 'remotion';
import {SAFE, SAFE_BOX, withAlpha} from '../lib/kit';
import {ease, freeBand, num, str, width100} from './core';
import {Panel} from './Panel';
import type {EffectDef, FxCtx} from './core';

const groups = (v: number, decimals: number) => {
  const [int, frac] = Math.abs(v).toFixed(decimals).split('.');
  return `${v < 0 ? '−' : ''}${int.replace(/\B(?=(\d{3})+$)/g, '\u00a0')}${frac ? `,${frac}` : ''}`;
};

// Smooth path through the points (monotone cubic): no bumps above or below the data.
const curve = (p: [number, number][]) => {
  const slope = p.slice(1).map(([x, y], i) => (y - p[i][1]) / (x - p[i][0]));
  const tan = p.map((_, i) => {
    const l = slope[i - 1] ?? slope[i];
    const r = slope[i] ?? slope[i - 1];
    return l * r <= 0 ? 0 : (2 * l * r) / (l + r);
  });
  return p.reduce((s, [x, y], i) => {
    if (!i) return `M${x} ${y}`;
    const [px, py] = p[i - 1];
    const h = (x - px) / 3;
    return `${s} C${px + h} ${py + tan[i - 1] * h} ${x - h} ${y - tan[i] * h} ${x} ${y}`;
  }, '');
};

const Card: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color, data} = c.video;
  if (typeof c.fx.value !== 'number') throw new Error(`Scene ${c.scene.id}: effect graph needs a number in "value"`);
  const value = c.fx.value;
  const from = num(c, 'from', 0);
  const decimals = Math.max(0, Math.round(num(c, 'decimals', Number.isInteger(value) ? 0 : 1)));
  const label = str(c, 'label');
  const raw = Array.isArray(c.fx.points) ? (c.fx.points as unknown[]).filter((v): v is number => typeof v === 'number') : [];
  const points = raw.length > 1 ? raw : [0, 0.05, 0.13, 0.27, 0.52, 1];

  // the number lands when the word is said ("land_word"), else after 1.2 s
  const start = c.scene.start + c.sceneOffset;
  const land = c.fx.land_word !== undefined ? data.words[c.fx.land_word as number]?.start : undefined;
  const run = Math.min(Math.max(0.5, land !== undefined ? land + 0.15 - start : 1.2), c.d * 0.8);
  const k = ease(c.t, 0.1, run - 0.1, Easing.inOut(Easing.cubic));
  const landed = c.t >= run;

  const band = freeBand(c, 380);
  const H = Math.min(band.graphic ? 640 : 470, Math.max(300, band.height));
  const W = SAFE_BOX.width;
  const top = band.top + Math.max(0, (band.height - H) / 2);
  const pad = 40;
  const final = `${str(c, 'prefix')}${groups(value, decimals)}${str(c, 'suffix')}`;
  const shown = `${str(c, 'prefix')}${groups(landed ? value : from + (value - from) * k, decimals)}${str(c, 'suffix')}`;
  const numSize = Math.min(H * 0.34, ((W - pad * 2) / width100(final, fonts.display, 700)) * 100);

  // the plot fills the whole card behind the text
  const plotTop = pad + numSize + (label ? 70 : 20);
  const lo = Math.min(...points);
  const hi = Math.max(...points);
  const xy = points.map((v, i): [number, number] => [
    (i / (points.length - 1)) * (W - pad - 14),
    H - 24 - ((v - lo) / (hi - lo || 1)) * (H - 24 - plotTop),
  ]);
  const line = curve(xy);
  const accent = color(str(c, 'color') || undefined, 'accent');
  const pop = landed ? 1 + 0.06 * (1 - ease(c.t, run, 0.35)) : 1;
  const id = `g-${c.scene.id}`;
  return (
    <Panel c={c} left={SAFE.left} top={top} width={W} height={H}>
      <svg width={W} height={H} style={{position: 'absolute', left: 0, top: 0}}>
        <defs>
          <linearGradient id={`${id}-f`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={accent} stopOpacity="0.45" />
            <stop offset="1" stopColor={accent} stopOpacity="0" />
          </linearGradient>
          <clipPath id={`${id}-c`}>
            <rect x="0" y="0" width={xy[xy.length - 1][0] * k} height={H} />
          </clipPath>
        </defs>
        <g clipPath={`url(#${id}-c)`}>
          <path d={`${line} L${xy[xy.length - 1][0]} ${H} L0 ${H} Z`} fill={`url(#${id}-f)`} />
          <path d={line} fill="none" stroke={accent} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" />
        </g>
        {landed ? (
          <>
            <circle cx={xy[xy.length - 1][0]} cy={xy[xy.length - 1][1]} r={14 + 34 * ease(c.t, run, 0.5)} fill={accent} opacity={0.4 * (1 - ease(c.t, run, 0.5))} />
            <circle cx={xy[xy.length - 1][0]} cy={xy[xy.length - 1][1]} r={14} fill={color('light')} stroke={accent} strokeWidth={7} />
          </>
        ) : null}
      </svg>
      <div style={{position: 'absolute', left: pad, top: pad - 8, right: pad}}>
        <div
          style={{
            fontFamily: fonts.display,
            fontWeight: 700,
            fontSize: numSize,
            lineHeight: 1.05,
            color: color('light'),
            whiteSpace: 'pre',
            fontVariantNumeric: 'tabular-nums',
            transformOrigin: '0 60%',
            transform: `scale(${pop})`,
          }}
        >
          {shown}
        </div>
        {label ? (
          <div style={{fontFamily: fonts.body, fontWeight: 600, fontSize: band.graphic ? 44 : 38, lineHeight: 1.2, marginTop: 8, color: withAlpha(color('light'), 0.85)}}>{label}</div>
        ) : null}
      </div>
    </Panel>
  );
};

export const Graph: EffectDef = {Front: Card};
