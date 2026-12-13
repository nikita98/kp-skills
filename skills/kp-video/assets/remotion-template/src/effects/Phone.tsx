// phone: a chat that fills up, a screenshot or a screen recording. Over the person the shot moves aside and the phone swings in
// next to the face; in a graphic scene it rises to the middle.
import React from 'react';
import {Easing, Img, OffthreadVideo} from 'remotion';
import {HEIGHT, SAFE, SAFE_BOX, WIDTH} from '../lib/kit';
import {assetPath} from '../lib/load';
import {ease, graphicBand, num, personIn, str} from './core';
import type {EffectDef, FxCtx} from './core';

type Message = {text: string; me?: boolean; at_word?: number; at?: number};
const W = 400;
const H = 760;

const aside = (c: FxCtx) =>
  ease(c.t, 0, 0.45, Easing.inOut(Easing.cubic)) * (1 - ease(c.t, c.d - 0.3, 0.3, Easing.inOut(Easing.cubic)));
const onRight = (c: FxCtx) => str(c, 'side', 'right') !== 'left';

const Chat: React.FC<{c: FxCtx; list: Message[]}> = ({c, list}) => {
  const {fonts, c: color, data} = c.video;
  const start = c.scene.start + c.sceneOffset;
  const at = list.map((m, i) =>
    m.at_word !== undefined
      ? (data.words[m.at_word]?.start ?? start) - start
      : m.at !== undefined
        ? m.at - start
        : 0.6 + (i * (c.d - 1.6)) / list.length,
  );
  const name = str(c, 'title', 'Чат');
  return (
    <div style={{position: 'absolute', inset: 0, background: color('light'), fontFamily: fonts.body}}>
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          top: 0,
          height: 128,
          background: color('primary'),
          color: color('light'),
          display: 'flex',
          alignItems: 'flex-end',
          gap: 14,
          padding: '0 22px 16px',
          boxSizing: 'border-box',
        }}
      >
        <div style={{width: 50, height: 50, borderRadius: 25, background: color('accent'), color: color('bg'), fontWeight: 800, fontSize: 28, lineHeight: '50px', textAlign: 'center', flexShrink: 0}}>
          {name[0]?.toUpperCase()}
        </div>
        <div style={{fontWeight: 600, fontSize: 28, lineHeight: '50px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis'}}>{name}</div>
      </div>
      <div style={{position: 'absolute', left: 16, right: 16, top: 150, display: 'flex', flexDirection: 'column', gap: 14}}>
        {list.map((m, i) => {
          const k = ease(c.t, at[i], 0.28, Easing.out(Easing.back(1.2)));
          return (
            <div
              key={i}
              style={{
                alignSelf: m.me ? 'flex-end' : 'flex-start',
                maxWidth: '86%',
                background: m.me ? color('accent') : '#fff',
                color: '#1b1716',
                borderRadius: 26,
                borderBottomRightRadius: m.me ? 8 : 26,
                borderBottomLeftRadius: m.me ? 26 : 8,
                padding: '15px 20px',
                fontWeight: 600,
                fontSize: 30,
                lineHeight: 1.2,
                boxShadow: '0 3px 10px rgba(0,0,0,.1)',
                opacity: c.t >= at[i] ? 1 : 0,
                transformOrigin: m.me ? '100% 100%' : '0 100%',
                transform: `scale(${0.6 + 0.4 * k})`,
              }}
            >
              {m.text}
            </div>
          );
        })}
      </div>
    </div>
  );
};

const Device: React.FC<{c: FxCtx}> = ({c}) => {
  const {file, data} = c.video;
  const messages = Array.isArray(c.fx.messages) ? (c.fx.messages as Message[]) : [];
  const rel = assetPath(data, str(c, 'asset') || undefined);
  if (!rel && !messages.length) throw new Error(`Scene ${c.scene.id}: effect phone needs "messages" or "asset"`);
  const right = onRight(c);
  const dir = right ? 1 : -1;
  const k = ease(c.t, 0.1, 0.55);
  const out = ease(c.t, c.d - 0.5, 0.35, Easing.in(Easing.cubic));
  const float = Math.sin(c.t * 1.6) * 6;
  const left = right ? WIDTH - SAFE.right - W + 40 : SAFE.left - 10;
  // the lower edge stays over the captions
  const top = Math.min(HEIGHT - SAFE.bottom - 190 - H, Math.max(SAFE.top, (c.faceAvg?.y ?? 800) - H * 0.62));
  const alone = personIn(c) !== 'full';
  const band = graphicBand(c);
  const place: React.CSSProperties = alone
    ? {left: SAFE.left + (SAFE_BOX.width - W) / 2, top: band.top + (band.height - H) / 2, transform: `scale(${band.height / H})`}
    : {left, top};
  const move = alone
    ? `translateY(${(1 - k) * 1100 + out * 1300 + float}px) rotateX(${(1 - k) * 35}deg) rotateY(${-dir * (9 - 5 * Math.min(1, c.t / c.d))}deg)`
    : `translate(${dir * (1 - k + out) * 620}px, ${float}px) rotateY(${-dir * (14 + (1 - k) * 50)}deg) rotateZ(${dir * 2.5}deg)`;
  const fill: React.CSSProperties = {position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover'};
  return (
    <div style={{position: 'absolute', ...place, width: W, height: H, perspective: 1800}}>
      <div
        style={{
          position: 'absolute',
          inset: 0,
          borderRadius: 62,
          background: 'linear-gradient(145deg,#4a4a4f,#151517 30%,#0b0b0c 70%,#3a3a3f)',
          boxShadow: `${-dir * 30}px 50px 90px rgba(0,0,0,.55)`,
          transform: move,
        }}
      >
        <div style={{position: 'absolute', inset: 13, borderRadius: 50, overflow: 'hidden', background: '#000'}}>
          {!rel ? (
            <Chat c={c} list={messages} />
          ) : /\.(mp4|mov|webm|m4v)$/i.test(rel) ? (
            <OffthreadVideo muted src={file(rel)} trimBefore={Math.round(num(c, 'trim', 0) * data.fps)} style={fill} />
          ) : (
            <Img src={file(rel)} style={fill} />
          )}
          <div style={{position: 'absolute', left: '50%', top: 16, width: 112, height: 32, marginLeft: -56, borderRadius: 16, background: '#000'}} />
        </div>
      </div>
    </div>
  );
};

export const Phone: EffectDef = {
  // zoom around a point on the phone's side, below the chin: the face slides aside and up, away from the captions
  camera: (c) => ({
    zoom: 1 + (Math.min(1.6, Math.max(1, num(c, 'zoom', 1.32))) - 1) * aside(c),
    x: onRight(c) ? WIDTH : 0,
    y: (c.faceAvg?.chin ?? HEIGHT * 0.45) + 220,
  }),
  Front: Device,
};
