// orbit: picture cards fly around the head in a ring, behind the person at the top and in front at the bottom.
import React from 'react';
import {Easing, Img} from 'remotion';
import {HEIGHT, SAFE, SAFE_BOX} from '../lib/kit';
import {assetPath} from '../lib/load';
import {ease, num} from './core';
import type {EffectDef, FxCtx} from './core';

const Ring: React.FC<{c: FxCtx; front: boolean}> = ({c, front}) => {
  const {file, data, c: color} = c.video;
  const src = (Array.isArray(c.fx.images) ? (c.fx.images as string[]) : []).map((i) => assetPath(data, i)!);
  if (src.length < 3) throw new Error(`Scene ${c.scene.id}: effect orbit needs at least 3 "images"`);
  const n = src.length < 5 ? src.length * 2 : src.length; // few pictures go round twice
  const f = c.faceAvg ?? {x: SAFE.left + SAFE_BOX.width / 2, y: HEIGHT * 0.45, w: 300, top: HEIGHT * 0.36, chin: HEIGHT * 0.56};
  const size = num(c, 'size', 220);
  const spread = ease(c.t, 0, 0.6, Easing.out(Easing.back(1.1))) * (1 - ease(c.t, c.d - 0.3, 0.3, Easing.in(Easing.cubic)));
  const rx = Math.max(f.w * 1.35, 400) * spread;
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

export const Orbit: EffectDef = {
  Behind: ({c}) => <Ring c={c} front={false} />,
  Front: ({c}) => <Ring c={c} front />,
};
