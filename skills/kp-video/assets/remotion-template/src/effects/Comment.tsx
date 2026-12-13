// comment: a comments window, the code word types itself and gets posted. A call to action for the end of the video.
import React from 'react';
import {Easing} from 'remotion';
import {SAFE, SAFE_BOX, withAlpha} from '../lib/kit';
import {ease, freeBand, num, str, width100} from './core';
import {Panel} from './Panel';
import type {EffectDef, FxCtx} from './core';

const HEART = 'M12 20.5C5.500 15.800 3 12.700 3 9.200 3 6.600 5 4.600 7.500 4.600c1.800 0 3.500 1 4.500 2.600 1-1.600 2.700-2.600 4.500-2.600C19 4.600 21 6.600 21 9.200c0 3.500-2.500 6.600-9 11.300z';

const Card: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color} = c.video;
  const text = str(c, 'text').trim();
  if (!text) throw new Error(`Scene ${c.scene.id}: effect comment needs "text"`);
  const name = str(c, 'author', 'Вы');
  const letters = [...text];
  const typeFrom = 0.55;
  const perLetter = Math.min(0.12, num(c, 'type_time', 1.1) / letters.length);
  const send = typeFrom + letters.length * perLetter + 0.3; // the button is pressed
  const typed = letters.slice(0, Math.max(0, Math.floor((c.t - typeFrom) / perLetter) + 1)).join('');
  const isSent = c.t >= send + 0.08;
  const typing = Boolean(typed) && !isSent;
  const sent = ease(c.t, send + 0.08, 0.35, Easing.out(Easing.back(1.3)));
  const press = c.t >= send - 0.08 && c.t < send + 0.12 ? 0.86 : 1;
  const liked = c.t >= send + 0.7;
  const like = ease(c.t, send + 0.7, 0.3, Easing.out(Easing.back(2.5)));
  const band = freeBand(c, 360);
  const H = Math.min(band.graphic ? 480 : 420, Math.max(330, band.height));
  const W = SAFE_BOX.width;
  const pad = 36;
  const accent = color(str(c, 'color') || undefined, 'accent');
  const light = color('light');
  const size = Math.min(76, ((W - pad * 2 - 200) / width100(text, fonts.display, 700)) * 100);
  return (
    <Panel c={c} left={SAFE.left} top={band.top + Math.max(0, (band.height - H) * (band.graphic ? 0.5 : 0.7))} width={W} height={H}>
      <div style={{position: 'absolute', left: 0, right: 0, top: 24, textAlign: 'center', fontFamily: fonts.body, fontWeight: 600, fontSize: 34, lineHeight: '44px', color: withAlpha(light, 0.8)}}>
        {str(c, 'title', 'Комментарии')}
      </div>
      <div style={{position: 'absolute', left: 0, right: 0, top: 84, height: 2, background: withAlpha(light, 0.16)}} />
      {isSent ? (
        <div
          style={{
            position: 'absolute',
            left: pad,
            right: pad,
            top: 84,
            bottom: 124,
            display: 'flex',
            alignItems: 'center',
            gap: 24,
            transformOrigin: '20% 100%',
            transform: `translateY(${(1 - sent) * 120}px) scale(${0.85 + 0.15 * sent})`,
          }}
        >
          <div style={{width: 86, height: 86, borderRadius: 43, background: accent, color: color('bg'), fontFamily: fonts.display, fontWeight: 700, fontSize: 46, lineHeight: '86px', textAlign: 'center', flexShrink: 0}}>
            {name[0]?.toUpperCase()}
          </div>
          <div style={{flex: 1}}>
            <div style={{fontFamily: fonts.body, fontWeight: 600, fontSize: 28, color: withAlpha(light, 0.65)}}>{name}</div>
            <div style={{fontFamily: fonts.display, fontWeight: 700, fontSize: size, lineHeight: 1.15, color: light, whiteSpace: 'nowrap'}}>{text}</div>
          </div>
          <svg width={64} height={64} viewBox="0 0 24 24" style={{transform: `scale(${liked ? 0.6 + 0.4 * like : 1})`, flexShrink: 0}}>
            <path d={HEART} fill={liked ? accent : 'none'} stroke={liked ? accent : withAlpha(light, 0.6)} strokeWidth={1.8} />
          </svg>
        </div>
      ) : null}
      <div
        style={{
          position: 'absolute',
          left: pad - 8,
          right: pad - 8,
          bottom: 26,
          height: 90,
          borderRadius: 45,
          background: withAlpha(light, 0.12),
          border: `2px solid ${withAlpha(light, 0.2)}`,
          boxSizing: 'border-box',
          display: 'flex',
          alignItems: 'center',
          padding: '0 10px 0 34px',
        }}
      >
        <div style={{flex: 1, fontFamily: fonts.body, fontWeight: 600, fontSize: 40, whiteSpace: 'pre', color: typing ? light : withAlpha(light, 0.45)}}>
          {typing ? typed : str(c, 'hint', 'Напишите комментарий…')}
          {typing && Math.floor(c.t * 4) % 2 === 0 ? <span style={{color: accent}}>|</span> : null}
        </div>
        <div style={{width: 68, height: 68, borderRadius: 34, background: typing ? accent : withAlpha(light, 0.2), transform: `scale(${press})`, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
          <svg width={34} height={34} viewBox="0 0 24 24">
            <path d="M12 20V4M5 11l7-7 7 7" fill="none" stroke={color('bg')} strokeWidth={3.2} strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
      </div>
    </Panel>
  );
};

export const Comment: EffectDef = {Front: Card};
