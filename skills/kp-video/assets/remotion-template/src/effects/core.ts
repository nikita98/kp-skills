// What every effect gets, and helpers. Effects are pure functions of the frame: Remotion renders frames in any order.
import type React from 'react';
import {Easing, interpolate} from 'remotion';
import {coverRect} from '../layers/Avatar';
import type {VideoCtx} from '../lib/context';
import {HEIGHT, SAFE, WIDTH} from '../lib/kit';
import type {Effect, Scene} from '../types';

// Face on the 1080x1920 frame, px: center, width, top of the head, chin.
export type Face = {x: number; y: number; w: number; top: number; chin: number};

export type FxCtx = {
  fx: Effect;
  scene: Scene;
  video: VideoCtx;
  sceneOffset: number; // effect start, seconds from the scene start
  t: number; // seconds from the effect start
  d: number; // effect length, seconds
  face: Face | null; // at this frame; null - no person full frame in the scene
  faceAvg: Face | null; // over the whole effect: for layout that must not shake with the head
};

export type Camera = {zoom: number; x: number; y: number}; // zoom around a point, px

export type EffectDef = {
  // Zoom of the person layer (room and person together).
  camera?: (c: FxCtx) => Camera;
  // Between the room and the person: the person covers it. Needs scripts/mask.py (BEHIND list there and in sync-video.mjs).
  Behind?: React.FC<{c: FxCtx}>;
  // Over the person, under captions.
  Front?: React.FC<{c: FxCtx}>;
  // Instead of the room: "Under" is drawn below the person layer, "room" is the style of that layer (clip it, move it, hide it),
  // "cut" - of the person without background over it. Needs the cut-out, like Behind. A clip with alpha has no room: it gets "cut".
  Under?: React.FC<{c: FxCtx}>;
  room?: (c: FxCtx) => React.CSSProperties;
  cut?: (c: FxCtx) => React.CSSProperties;
};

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
export const faceAt = (video: VideoCtx, scene: Scene, sceneFrame: number): Face | null => {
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

// Where the person of the scene is: the whole frame, a part of it (bottom, circle, card), or not in the scene.
export const personIn = (c: FxCtx): 'full' | 'part' | null => {
  if (!c.scene.avatar || !c.video.data.segments.some((s) => s.id === c.scene.avatar)) return null;
  const layout = c.scene.avatar_layout ?? c.video.data.kit.avatar.layout ?? 'full';
  return layout === 'hidden' ? null : layout === 'full' || layout === 'background' ? 'full' : 'part';
};

// Room for graphics in a scene without the person around: the safe zone down to the captions.
export const graphicBand = (c: FxCtx): {top: number; height: number} => {
  if (personIn(c) === 'part') return {top: SAFE.top, height: 480}; // over the avatar window (layout "bottom") and its captions
  const captions = c.scene.captions !== false && c.video.data.kit.captions.enabled !== false && c.video.data.storyboard.voice !== 'none';
  return {top: SAFE.top, height: HEIGHT - SAFE.bottom - (captions ? 240 : 0) - SAFE.top};
};

// Free band for a panel. Over the person: above the head if it is tall enough, else under the chin (over the captions).
// "graphic" - no person full frame: the panel is larger and stands in the middle of the band.
export type Band = {top: number; height: number; graphic: boolean};
export const freeBand = (c: FxCtx, need: number): Band => {
  if (personIn(c) !== 'full') return {...graphicBand(c), graphic: true};
  return {...bandAtHead(c, need), graphic: false};
};

const bandAtHead = (c: FxCtx, need: number): {top: number; height: number} => {
  const above = {top: SAFE.top, height: (c.faceAvg?.top ?? SAFE.top + 560) - 30 - SAFE.top};
  const belowTop = (c.faceAvg?.chin ?? 0) + 40;
  const below = {top: belowTop, height: HEIGHT - SAFE.bottom - 240 - belowTop};
  const want = str(c, 'position', 'auto');
  if (want === 'top') return above;
  if (want === 'bottom') return below;
  return above.height >= need || above.height >= below.height ? above : below;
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
