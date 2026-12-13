// punch-in: a hard zoom to the face on a word, a slow creep while it holds, a quick way back.
import {Easing} from 'remotion';
import {HEIGHT, WIDTH} from '../lib/kit';
import {ease, num} from './core';
import type {EffectDef} from './core';

export const PunchIn: EffectDef = {
  camera: (c) => {
    const zoom = Math.min(1.6, Math.max(1, num(c, 'zoom', 1.22)));
    const back = c.fx.hold === true ? 0 : ease(c.t, c.d - 0.2, 0.2, Easing.inOut(Easing.cubic));
    const k = ease(c.t, 0, 0.2) * (1 - back);
    const creep = 0.03 * (c.t / c.d);
    // the chin stays in place and the face grows upwards, so it does not slide under the captions
    return {zoom: 1 + (zoom - 1 + creep) * k, x: c.faceAvg?.x ?? WIDTH / 2, y: c.faceAvg?.chin ?? HEIGHT * 0.45};
  },
};
