// checklist: a card whose rows get ticked when the speaker names them.
import React from 'react';
import {Easing} from 'remotion';
import {SAFE, SAFE_BOX, withAlpha} from '../lib/kit';
import {ease, freeBand, str, width100} from './core';
import {Panel} from './Panel';
import type {EffectDef, FxCtx} from './core';

type Item = {text: string; at_word?: number; at?: number};

const Card: React.FC<{c: FxCtx}> = ({c}) => {
  const {fonts, c: color, data} = c.video;
  const items = (Array.isArray(c.fx.items) ? (c.fx.items as (string | Item)[]) : []).map((i): Item => (typeof i === 'string' ? {text: i} : i));
  if (items.length < 2 || items.length > 5) throw new Error(`Scene ${c.scene.id}: effect checklist needs 2-5 "items"`);
  const title = str(c, 'title');
  const start = c.scene.start + c.sceneOffset;
  const at = items.map((it, i) =>
    it.at_word !== undefined
      ? (data.words[it.at_word]?.start ?? start) - start
      : it.at !== undefined
        ? it.at - start
        : 0.5 + (i * (c.d - 1.3)) / items.length,
  );
  const pad = 40;
  const W = SAFE_BOX.width;
  const head = title ? 84 : 0;
  const frame = 2 * pad - 10;
  const band = freeBand(c, frame + head + 76 * items.length);
  const H = Math.min(band.height, frame + head + items.length * (band.graphic ? 132 : 96));
  const row = (H - frame - head) / items.length;
  const box = Math.min(band.graphic ? 76 : 60, row * 0.68);
  const longest = Math.max(...items.map((i) => width100(i.text, fonts.body, 600)));
  const size = Math.min(band.graphic ? 62 : 50, row * 0.56, ((W - pad * 2 - box - 28) / longest) * 100);
  const accent = color(str(c, 'color') || undefined, 'accent');
  const light = color('light');
  return (
    <Panel c={c} left={SAFE.left} top={band.top + Math.max(0, (band.height - H) * (band.graphic ? 0.5 : 0.7))} width={W} height={H}>
      <div style={{position: 'absolute', left: pad, right: pad, top: pad - 5}}>
        {title ? (
          <div
            style={{
              height: head,
              fontFamily: fonts.display,
              fontWeight: 700,
              fontSize: Math.min(62, ((W - pad * 2) / width100(title, fonts.display, 700)) * 100),
              lineHeight: '66px',
              whiteSpace: 'nowrap',
              color: light,
            }}
          >
            {title}
          </div>
        ) : null}
        {items.map((it, i) => {
          const on = ease(c.t, at[i], 0.16, Easing.out(Easing.cubic));
          const draw = ease(c.t, at[i] + 0.04, 0.22, Easing.out(Easing.cubic));
          const pop = c.t >= at[i] ? 1 + 0.22 * (1 - ease(c.t, at[i], 0.35)) : 1;
          const come = ease(c.t, 0.06 + i * 0.06, 0.35);
          return (
            <div key={i} style={{height: row, display: 'flex', alignItems: 'center', gap: 28, transform: `translateX(${(1 - come) * 90}px)`, opacity: come}}>
              <svg width={box} height={box} viewBox="0 0 60 60" style={{flexShrink: 0, transform: `scale(${pop})`, overflow: 'visible'}}>
                <rect x={3} y={3} width={54} height={54} rx={16} fill={accent} fillOpacity={on} stroke={on > 0.5 ? accent : withAlpha(light, 0.5)} strokeWidth={5} />
                <path
                  d="M16 31 L26 41 L45 20"
                  fill="none"
                  stroke={color('bg')}
                  strokeWidth={8}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  pathLength={1}
                  strokeDasharray={1}
                  strokeDashoffset={1 - draw}
                  opacity={draw > 0 ? 1 : 0}
                />
              </svg>
              <div style={{fontFamily: fonts.body, fontWeight: 600, fontSize: size, lineHeight: 1.1, whiteSpace: 'nowrap', color: light, opacity: 0.55 + 0.45 * on}}>
                {it.text}
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
};

export const Checklist: EffectDef = {Front: Card};
