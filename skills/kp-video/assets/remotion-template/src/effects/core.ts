// What every effect gets, and helpers. Effects are pure functions of the frame: Remotion renders frames in any order.
import type React from 'react';
import {Easing, interpolate} from 'remotion';
import {coverRect} from '../layers/Avatar';
import type {VideoCtx} from '../lib/context';
import {HEIGHT, WIDTH} from '../lib/kit';
import type {Effect, Scene} from '../types';

// Face on the 1080x1920 frame, px: center, width, top of the head, chin.
export type Face = {x: number; y: number; w: number; top: number; chin: number};

export type FxCtx = {
  fx: Effect;
  scene: Scene;
  video: VideoCtx;
  t: number; // seconds from the effect start
  d: number; // effect length, seconds
  faceAvg: Face | null; // over the whole effect, so that the layout does not shake with the head; null - no person full frame
};

// Drawn between the room and the person: the person covers it. Needs scripts/mask.py.
export type BehindEffect = React.FC<{c: FxCtx}>;

export const num = (c: FxCtx, key: string, fallback: number): number => {
  const v = c.fx[key];
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback;
};
export const str = (c: FxCtx, key: string, fallback = ''): string => {
  const v = c.fx[key];
  return typeof v === 'string' ? v : fallback;
};

// Eased 0..1 progress of a move that starts at t0 and lasts dur.
export const ease = (t: number, t0: number, dur: number, easing: (p: number) => number = Easing.out(Easing.exp)) =>
  interpolate(t, [t0, t0 + dur], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});

// Effect start and end, seconds of the voice track.
export const effectRange = (video: VideoCtx, scene: Scene, fx: Effect): [number, number] => {
  const word = (i: number) => {
    const w = video.data.words[i];
    if (!w) throw new Error(`Scene ${scene.id}, effect ${fx.name}: no word ${i} in words.json`);
    return w;
  };
  const from = fx.at_word !== undefined ? word(fx.at_word).start : fx.at ?? scene.start;
  const to = fx.to_word !== undefined ? word(fx.to_word).end : fx.to ?? scene.end;
  const a = Math.max(scene.start, from);
  const b = Math.min(scene.end, to);
  if (b - a < 0.2) throw new Error(`Scene ${scene.id}, effect ${fx.name}: ${a.toFixed(2)}-${b.toFixed(2)} s is empty or outside the scene`);
  return [a, b];
};

// Face at a frame of the scene, in frame pixels. Only when the person fills the frame.
const faceAt = (video: VideoCtx, scene: Scene, sceneFrame: number): Face | null => {
  const track = video.data.tracks[scene.id];
  const layout = scene.avatar_layout ?? video.data.kit.avatar.layout ?? 'full';
  if (!track?.face.length || (layout !== 'full' && layout !== 'background')) return null;
  const i = Math.max(0, Math.min(track.face.length - 1, Math.round(sceneFrame)));
  const r = coverRect({width: WIDTH, height: HEIGHT}, video.data.meta.clips?.[track.clip] ?? {width: WIDTH, height: HEIGHT}, video.data.kit.avatar);
  const [x, y, w] = track.face[i];
  const face = {x: r.left + x * r.width, y: r.top + y * r.height, w: w * r.width};
  const top = track.top[i] !== undefined ? r.top + track.top[i] * r.height : face.y - face.w * 0.95;
  return {...face, top, chin: face.y + face.w * 0.75};
};

export const averageFace = (video: VideoCtx, scene: Scene, from: number, to: number): Face | null => {
  const list: Face[] = [];
  for (let i = from; i < to; i += 3) {
    const f = faceAt(video, scene, i);
    if (f) list.push(f);
  }
  if (!list.length) return null;
  const avg = (k: keyof Face) => list.reduce((s, f) => s + f[k], 0) / list.length;
  return {x: avg('x'), y: avg('y'), w: avg('w'), top: avg('top'), chin: avg('chin')};
};

let ctx2d: CanvasRenderingContext2D | null = null;
// Width of a line at 100 px. Brand fonts are loaded before anything is mounted (lib/fonts.ts).
export const width100 = (text: string, font: string, weight: number): number => {
  ctx2d = ctx2d ?? document.createElement('canvas').getContext('2d');
  if (!ctx2d) return text.length * 50;
  ctx2d.font = `${weight} 100px ${font}`;
  return ctx2d.measureText(text).width;
};

// Height of the capitals as a share of the font size.
export const capHeight = (text: string, font: string, weight: number): number => {
  width100(text, font, weight);
  return ctx2d ? ctx2d.measureText('Н').actualBoundingBoxAscent / 100 : 0.72;
};
