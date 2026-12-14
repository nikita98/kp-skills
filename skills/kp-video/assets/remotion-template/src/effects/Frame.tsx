// frame: the shot shrinks into a card or a circle on the brand background; the head sticks out over the edge of the card,
// a big word stands behind it.
import React from 'react';
import {AbsoluteFill, Easing} from 'remotion';
import {HEIGHT, SAFE, SAFE_BOX, WIDTH} from '../lib/kit';
import {Backdrop} from '../scenes/Backdrop';
import {capHeight, ease, graphicBand, str, width100} from './core';
import type {EffectDef, FxCtx} from './core';

const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

const geometry = (c: FxCtx) => {
  const circle = str(c, 'shape') === 'circle';
  const pop = typeof c.fx.pop === 'boolean' ? c.fx.pop : !circle;
  const f = c.faceAvg ?? {x: WIDTH / 2, y: HEIGHT * 0.45, w: 280, top: HEIGHT * 0.36, chin: HEIGHT * 0.56};
  const band = graphicBand(c);
  const above = str(c, 'text') ? 210 : pop ? 90 : 0;
  const h = Math.min(circle ? 660 : 620, band.height - above);
  const w = circle ? h : 780;
  const left = SAFE.left + (SAFE_BOX.width - w) / 2;
  const top = band.top + above + (band.height - above - h) / 2;
  const z = clamp((0.32 * w) / f.w, Math.max(w / WIDTH, h / HEIGHT), 1.2);
  const tx = clamp(left + w / 2 - f.x * z, left + w - WIDTH * z, left);
  const ty = clamp(pop ? top - 70 - f.top * z : top + h * 0.47 - f.y * z, top + h - HEIGHT * z, top);
  // 0 - the whole frame, 1 - the card
  const k = ease(c.t, 0, 0.55, Easing.inOut(Easing.cubic)) * (1 - ease(c.t, c.d - 0.4, 0.4, Easing.inOut(Easing.cubic)));
  const zoom = mix(1, z, k);
  const inset = {
    top: ((top - ty) / z) * k,
    right: (WIDTH - (left + w - tx) / z) * k,
    bottom: (HEIGHT - (top + h - ty) / z) * k,
    left: ((left - tx) / z) * k,
  };
  const r = ((circle ? h / 2 : 56) / zoom) * k;
  const x = tx * k;
  const y = ty * k;
  const box = {
    left: x + inset.left * zoom,
    top: y + inset.top * zoom,
    width: (WIDTH - inset.left - inset.right) * zoom,
    height: (HEIGHT - inset.top - inset.bottom) * zoom,
  };
  return {k, pop, inset, r, box, top, transform: `translate(${x}px, ${y}px) scale(${zoom})`};
};

const style = (c: FxCtx, open: boolean): React.CSSProperties => {
  const {inset: i, r, transform} = geometry(c);
  return {
    transformOrigin: '0 0',
    transform,
    clipPath: open ? `inset(0px ${i.right}px ${i.bottom}px ${i.left}px round 0 0 ${r}px ${r}px)` : `inset(${i.top}px ${i.right}px ${i.bottom}px ${i.left}px round ${r}px)`,
  };
};

const Under: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color} = c.video;
  const {k, r, box, top} = geometry(c);
  const text = str(c, 'text').trim().toUpperCase();
  const size = text ? Math.min(250, (SAFE_BOX.width / width100(text, fonts.display, 700)) * 100) : 0;
  const edge = 7;
  return (
    <AbsoluteFill>
      <Backdrop scene={c.scene} />
      {text ? (
        <svg width={WIDTH} height={HEIGHT} style={{position: 'absolute', left: 0, top: 0, opacity: k, transform: `translateY(${(1 - k) * 160}px)`}}>
          <text
            x={SAFE.left + SAFE_BOX.width / 2}
            y={top - 34}
            textAnchor="middle"
            fontFamily={fonts.display}
            fontWeight={700}
            fontSize={Math.min(size, (185 / capHeight(text, fonts.display, 700)))}
            fill={color(str(c, 'color') || undefined, 'accent')}
          >
            {text}
          </text>
        </svg>
      ) : null}
      <div
        style={{
          position: 'absolute',
          left: box.left - edge,
          top: box.top - edge,
          width: box.width + edge * 2,
          height: box.height + edge * 2,
          borderRadius: r * 1.2 + edge,
          background: `linear-gradient(160deg, ${color('primary')}, ${color('bg')})`, // seen when the clip has no room (alpha)
          border: `${edge}px solid ${color('light')}`,
          boxSizing: 'border-box',
          boxShadow: '0 40px 90px rgba(0,0,0,.5)',
        }}
      />
    </AbsoluteFill>
  );
};

export const Frame: EffectDef = {Under, room: (c) => style(c, false), cut: (c) => style(c, geometry(c).pop)};
