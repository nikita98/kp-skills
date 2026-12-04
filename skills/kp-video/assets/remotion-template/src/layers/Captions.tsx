// Word-by-word captions from audio/captions.json (@remotion/captions),
// the spoken word in the highlight color, inside the safe zone.
// A storyboard scene with "captions": false hides them for its time range.
// Avatar layout "bottom": captions sit on the seam between the graphics and the avatar
// window (kit.captions.bottom_layout: seam | above | inside), not over the face.
import React, {useMemo} from 'react';
import {AbsoluteFill, useCurrentFrame} from 'remotion';
import {createTikTokStyleCaptions} from '@remotion/captions';
import type {Caption} from '@remotion/captions';
import {useVideo} from '../lib/context';
import {SAFE, SAFE_BOX, HEIGHT} from '../lib/kit';
import {layoutBox} from './Avatar';

let ctx2d: CanvasRenderingContext2D | null = null;
const measure = (text: string, font: string): number => {
  ctx2d = ctx2d ?? document.createElement('canvas').getContext('2d');
  if (!ctx2d) return 0;
  ctx2d.font = font;
  return ctx2d.measureText(text).width;
};

export const CaptionsLayer: React.FC = () => {
  const {data, fonts, c} = useVideo();
  const frame = useCurrentFrame(); // relative to voice.wav
  const k = data.kit.captions;

  const pages = useMemo(
    () =>
      createTikTokStyleCaptions({
        // A new page after the end of a sentence.
        captions: (data.captions as Caption[]).map((cap) =>
          /[.!?…]["»”)]*$/.test(cap.text.trim()) ? {...cap, pageBreakAfter: true} : cap,
        ),
        combineTokensWithinMilliseconds: k.combine_ms ?? 800,
        breakOnSilenceAfterMilliseconds: 500,
      }).pages,
    [data.captions, k.combine_ms],
  );

  if (k.enabled === false) return null;
  const t = (frame / data.fps) * 1000;
  const sec = t / 1000;
  const hidden = data.storyboard.scenes.some((s) => s.captions === false && sec >= s.start && sec < s.end);
  if (hidden) return null;
  const scene = data.storyboard.scenes.find((s) => sec >= s.start && sec < s.end);
  const layout = scene?.avatar_layout ?? data.kit.avatar.layout ?? 'full';
  const mode = k.bottom_layout ?? 'seam';
  // Vertical place: default - above the bottom of the safe zone; "bottom" layout - at the window's top edge.
  const seam = layoutBox('bottom', data.kit.avatar).top;
  const place: React.CSSProperties =
    layout === 'bottom' && mode === 'seam'
      ? {top: seam, transform: 'translateY(-50%)'}
      : layout === 'bottom' && mode === 'above'
        ? {bottom: HEIGHT - seam + 20}
        : {bottom: SAFE.bottom + (k.bottom_px ?? 40)};

  const page = pages.find((p) => t >= p.startMs && t < p.startMs + p.durationMs);
  if (!page || page.tokens.length === 0) return null;
  const last = page.tokens[page.tokens.length - 1];
  if (t > last.toMs + (k.hold_ms ?? 600)) return null;
  let activeIndex = -1;
  page.tokens.forEach((tok, i) => {
    if (t >= tok.fromMs) activeIndex = i;
  });

  // Shrink long pages so they stay within the 830 px safe width.
  const chars = page.text.length;
  const base = k.size ?? 84;
  let size = Math.round(base * Math.max(0.6, Math.min(1, 22 / Math.max(chars, 1))));
  // A word is never broken: shrink until the longest word fits the safe width in the brand font
  // (wide fonts, own font files). Fonts are loaded before render, so measureText sees them.
  const longest = page.text
    .split(/\s+/)
    .reduce((a, b) => (b.length > a.length ? b : a), '');
  const w = measure(k.uppercase ? longest.toUpperCase() : longest, `${k.weight ?? 700} ${size}px ${fonts[k.font ?? 'display']}`);
  const room = SAFE_BOX.width - 2 * (k.stroke_px ?? 10);
  if (w > room) size = Math.floor((size * room) / w);

  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          width: SAFE_BOX.width,
          ...place,
          display: 'flex',
          justifyContent: 'center',
          textAlign: 'center',
        }}
      >
        <div
          style={{
            fontFamily: fonts[k.font ?? 'display'],
            fontWeight: k.weight ?? 700,
            fontSize: size,
            lineHeight: 1.12,
            textTransform: k.uppercase ? 'uppercase' : 'none',
            color: c(k.color, 'light'),
            WebkitTextStroke: `${k.stroke_px ?? 10}px ${c(k.stroke, 'bg')}`,
            paintOrder: 'stroke fill',
            whiteSpace: 'pre-wrap',
            overflowWrap: 'normal',
            maxWidth: SAFE_BOX.width,
          }}
        >
          {page.tokens.map((tok, i) => {
            // The current word stays highlighted until the next one starts.
            const active = i === activeIndex;
            return (
              <span key={`${tok.fromMs}-${i}`} style={{color: active ? c(k.highlight, 'accent') : undefined}}>
                {tok.text}
              </span>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
