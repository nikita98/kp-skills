// Pictures and recordings that fill a part of the frame around the person.
// Shared: a file cropped to the box; a tall screenshot pans down instead of being cut.
import React from 'react';
import {AbsoluteFill, Easing, Img, OffthreadVideo} from 'remotion';
import {HEIGHT, WIDTH} from '../lib/kit';
import {assetPath} from '../lib/load';
import {ease, graphicBand, num, str} from './core';
import type {EffectDef, FxCtx} from './core';

export const Media: React.FC<{c: FxCtx; id: string; pan?: number; style?: React.CSSProperties}> = ({c, id, pan = 0, style}) => {
  const {file, data} = c.video;
  const rel = assetPath(data, id)!;
  const all: React.CSSProperties = {width: '100%', height: '100%', objectFit: 'cover', ...style};
  return /\.(mp4|mov|webm|m4v)$/i.test(rel) ? (
    <OffthreadVideo muted src={file(rel)} trimBefore={Math.round(num(c, 'trim', 0) * data.fps)} style={all} />
  ) : (
    <Img src={file(rel)} style={{...all, objectPosition: `50% ${pan * 100}%`}} />
  );
};

const inOut = (c: FxCtx, dur: number) =>
  ease(c.t, 0, dur, Easing.out(Easing.cubic)) * (1 - ease(c.t, c.d - 0.3, 0.3, Easing.in(Easing.cubic)));

// ---------- picture: behind the person ----------
// "half" - the upper part of the frame is the picture, the person stays in the room below and covers its edge;
// "wall" - half-transparent: one tall screenshot or a grid of pictures slowly moves over the wall of the room.
const Wall: React.FC<{c: FxCtx; images: string[]}> = ({c, images}) => {
  const cols = 3;
  const w = 312;
  const h = 470;
  const gap = 24;
  const rows = 5;
  return (
    <div style={{position: 'absolute', left: (WIDTH - cols * w - (cols - 1) * gap) / 2, top: 0, transform: `translateY(${-60 - c.t * 46}px)`}}>
      {Array.from({length: rows * cols}, (_, i) => {
        const k = ease(c.t, (i % cols) * 0.06 + Math.floor(i / cols) * 0.05, 0.5);
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: (i % cols) * (w + gap),
              top: Math.floor(i / cols) * (h + gap) + (1 - k) * 120,
              width: w,
              height: h,
              borderRadius: 22,
              overflow: 'hidden',
              opacity: k,
            }}
          >
            {/* a step of one picture per row: the same pictures do not stand in columns */}
            <Media c={c} id={images[(i + Math.floor(i / cols) * (images.length % cols === 0 ? 1 : 0)) % images.length]} />
          </div>
        );
      })}
    </div>
  );
};

const Behind: React.FC<{c: FxCtx}> = ({c}) => {
  const asset = str(c, 'asset');
  const images = Array.isArray(c.fx.images) ? (c.fx.images as string[]) : [];
  if (!asset && images.length < 3) throw new Error(`Scene ${c.scene.id}: effect picture needs "asset" or 3 and more "images"`);
  const k = inOut(c, 0.45);
  const half = str(c, 'mode', images.length ? 'wall' : 'half') === 'half';
  if (half && asset) {
    const f = c.faceAvg;
    const edge = Math.min(1180, Math.max(820, f ? f.chin + f.w * 0.55 : 1000)); // at the shoulders
    return (
      <div style={{position: 'absolute', left: 0, top: 0, width: WIDTH, height: edge, overflow: 'hidden', transform: `translateY(${-(1 - k) * 102}%)`, boxShadow: '0 12px 40px rgba(0,0,0,.45)'}}>
        <Media c={c} id={asset} pan={0.5} style={{transform: `scale(${1.02 + 0.06 * (c.t / c.d)})`}} />
      </div>
    );
  }
  const fade = 'linear-gradient(180deg, #000 0%, #000 55%, transparent 82%)';
  return (
    <AbsoluteFill style={{opacity: k * num(c, 'opacity', 0.62), overflow: 'hidden', maskImage: fade, WebkitMaskImage: fade}}>
      {asset ? <Media c={c} id={asset} pan={0.6 * (c.t / c.d)} /> : <Wall c={c} images={images} />}
    </AbsoluteFill>
  );
};
export const Picture: EffectDef = {Behind};

// ---------- sticker: the person cut out with a white outline over a full-screen screenshot or recording ----------
const Screen: React.FC<{c: FxCtx}> = ({c}) => {
  const asset = str(c, 'asset');
  if (!asset) throw new Error(`Scene ${c.scene.id}: effect sticker needs "asset"`);
  const pan = Math.min(1, Math.max(0, num(c, 'scroll', 0.6))) * ease(c.t, 0.3, Math.max(0.5, c.d - 0.6), Easing.inOut(Easing.quad));
  return (
    <AbsoluteFill style={{background: c.video.c('bg')}}>
      <Media c={c} id={asset} pan={pan} />
    </AbsoluteFill>
  );
};
export const Sticker: EffectDef = {
  Under: Screen,
  room: (c) => ({opacity: 1 - inOut(c, 0.18)}),
  cut: (c) => {
    const k = ease(c.t, 0, 0.5, Easing.out(Easing.back(1.4))) * (1 - ease(c.t, c.d - 0.3, 0.3, Easing.inOut(Easing.cubic)));
    const side = {left: -150, right: 150}[str(c, 'side')] ?? 0;
    // with captions the figure hangs higher, so that they lie on the chest and not on the face; without - stands on the lower edge
    const captions = graphicBand(c).height < 900;
    const size = num(c, 'size', captions ? 0.66 : 0.8);
    const chin = c.faceAvg?.chin ?? HEIGHT * 0.56;
    const lift = captions ? Math.min(0, 985 - (HEIGHT - (HEIGHT - chin) * size)) : 0;
    const px = 8 * Math.min(1, Math.max(0, k));
    const white = `${c.video.c('light')}`;
    const line = [[px, 0], [-px, 0], [0, px], [0, -px]].map(([x, y]) => `drop-shadow(${x}px ${y}px 0 ${white})`).join(' ');
    return {
      transformOrigin: `50% ${HEIGHT}px`,
      transform: `translate(${side * k}px, ${lift * k}px) scale(${1 - (1 - size) * k})`,
      filter: px > 0.2 ? `${line} drop-shadow(0 24px 40px rgba(0,0,0,.45))` : undefined,
    };
  },
};
