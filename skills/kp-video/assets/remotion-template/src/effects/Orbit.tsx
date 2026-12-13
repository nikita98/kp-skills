// orbit: picture cards fly in a ring around the head, behind the person at the top and in front at the bottom;
// in a graphic scene - around a short "text".
import React from 'react';
import {Easing, Img} from 'remotion';
import {HEIGHT, SAFE, SAFE_BOX} from '../lib/kit';
import {assetPath} from '../lib/load';
import {ease, graphicBand, num, personIn, str, width100} from './core';
import type {EffectDef, FxCtx} from './core';

const Ring: React.FC<{c: FxCtx; front: boolean}> = ({c, front}) => {
  const {file, data, c: color} = c.video;
  const src = (Array.isArray(c.fx.images) ? (c.fx.images as string[]) : []).map((i) => assetPath(data, i)!);
  if (src.length < 3) throw new Error(`Scene ${c.scene.id}: effect orbit needs at least 3 "images"`);
  const n = src.length < 5 ? src.length * 2 : src.length; // few pictures go round twice
  const alone = personIn(c) !== 'full';
  const size = num(c, 'size', alone ? 190 : 220);
  const band = graphicBand(c);
  const mid = {x: SAFE.left + SAFE_BOX.width / 2, y: band.top + band.height / 2, w: 0, top: band.top + 227, chin: band.top + band.height - 331};
  const f = alone ? mid : c.faceAvg ?? {x: SAFE.left + SAFE_BOX.width / 2, y: HEIGHT * 0.45, w: 300, top: HEIGHT * 0.36, chin: HEIGHT * 0.56};
  const spread = ease(c.t, 0, 0.6, Easing.out(Easing.back(1.1))) * (1 - ease(c.t, c.d - 0.3, 0.3, Easing.in(Easing.cubic)));
  const rx = (alone ? 320 : Math.max(f.w * 1.35, 400)) * spread;
  // top of the ring over the head, bottom of it under the chin: the face is never covered
  const up = f.top - size * 0.35;
  const down = f.chin + size * 0.78;
  const cy = (up + down) / 2;
  const ry = ((down - up) / 2) * spread;
  const turn = c.t * num(c, 'speed', 0.17) + 0.35 * ease(c.t, 0, 0.9);
  return (
    <>
      {Array.from({length: n}, (_, i) => {
        const a = (i / n + turn) * Math.PI * 2;
        const z = Math.sin(a); // -1 far (top), 1 near (bottom)
        if (z >= 0 !== front) return null;
        const s = (0.92 + 0.2 * z) * (0.4 + 0.6 * spread);
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: f.x + Math.cos(a) * rx - size / 2,
              top: cy + z * ry - size * 0.625,
              width: size,
              height: size * 1.25,
              zIndex: Math.round(z * 100) + 100,
              borderRadius: 30,
              overflow: 'hidden',
              border: `6px solid ${color('light')}`,
              boxSizing: 'border-box',
              boxShadow: '0 22px 50px rgba(0,0,0,.5)',
              opacity: ease(c.t, 0, 0.12) * Math.min(1, spread * 4),
              filter: `brightness(${0.86 + 0.14 * z})`,
              transform: `scale(${s}) rotate(${Math.cos(a) * 9}deg)`,
            }}
          >
            <Img src={file(src[i % src.length])} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
          </div>
        );
      })}
    </>
  );
};

const Middle: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color} = c.video;
  const lines = str(c, 'text').toUpperCase().split('\n').map((l) => l.trim()).filter(Boolean);
  if (!lines.length || personIn(c) === 'full') return null;
  const band = graphicBand(c);
  const size = Math.min(150, (370 / Math.max(...lines.map((l) => width100(l, fonts.display, 700)))) * 100);
  const k = ease(c.t, 0.15, 0.5);
  const out = ease(c.t, c.d - 0.25, 0.25, Easing.in(Easing.cubic));
  return (
    <div
      style={{
        position: 'absolute',
        left: SAFE.left,
        width: SAFE_BOX.width,
        top: band.top,
        height: band.height,
        zIndex: 300, // over the cards that pass by
        textShadow: '0 6px 22px rgba(0,0,0,.6)',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        textAlign: 'center',
        fontFamily: fonts.display,
        fontWeight: 700,
        fontSize: size,
        lineHeight: 1.12,
        color: color('accent'),
        opacity: k * (1 - out),
        transform: `scale(${0.7 + 0.3 * k})`,
      }}
    >
      {lines.map((l, i) => (
        <div key={i}>{l}</div>
      ))}
    </div>
  );
};

export const Orbit: EffectDef = {
  Behind: ({c}) => <Ring c={c} front={false} />,
  Front: ({c}) => (
    <>
      <Ring c={c} front />
      <Middle c={c} />
    </>
  ),
};
