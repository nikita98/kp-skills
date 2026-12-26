// Word-by-word captions from audio/captions.json (@remotion/captions),
// the spoken word in the highlight color, inside the safe zone.
// A storyboard scene with "captions": false hides them for its time range.
// "captions_plate": true puts a plate under them: bright or busy pictures behind the text.
// Avatar layout "bottom": captions sit on the seam between the graphics and the avatar
// window (kit.captions.bottom_layout: seam | above | inside), not over the face.
import React, {useMemo} from 'react';
import {AbsoluteFill, useCurrentFrame} from 'remotion';
import {createTikTokStyleCaptions} from '@remotion/captions';
import type {Caption} from '@remotion/captions';
import {useVideo} from '../lib/context';
import {fitWords} from '../lib/fit';
import {SAFE, SAFE_BOX, HEIGHT, withAlpha} from '../lib/kit';
import {endsSentence, glueWords, lineText, startFrames} from '../lib/captions';
import {layoutBox} from './Avatar';

export const CaptionsLayer: React.FC = () => {
  const {data, fonts, c, f} = useVideo();
  const frame = useCurrentFrame(); // relative to voice.wav
  const k = data.kit.captions;

  const pages = useMemo(
    () =>
      createTikTokStyleCaptions({
        // A new page after the end of a sentence; never inside a number ("1 миллиард 400 миллионов") or a name ("Liquid Death").
        captions: glueWords(data.captions as Caption[]).map((cap) =>
          endsSentence(cap.text) ? {...cap, pageBreakAfter: true} : cap,
        ),
        combineTokensWithinMilliseconds: k.combine_ms ?? 800,
        breakOnSilenceAfterMilliseconds: 500,
      }).pages,
    [data.captions, k.combine_ms],
  );
  const starts = useMemo(
    () => startFrames(pages, data.storyboard.scenes.map((s) => Math.round(s.start * data.fps)), data.fps),
    [pages, data.storyboard, data.fps],
  );

  if (k.enabled === false) return null;
  const t = (frame / data.fps) * 1000;
  // On the same frames as the scenes themselves: no caption frame of the neighbour at a cut.
  const scene = data.storyboard.scenes.find((s) => frame >= f(s.start) && frame < f(s.end));
  if (scene?.captions === false) return null;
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

  const page = pages[starts.findLastIndex((from) => frame >= from)];
  if (!page || page.tokens.length === 0) return null;
  const last = page.tokens[page.tokens.length - 1];
  if (t > last.toMs + (k.hold_ms ?? 600)) return null;
  let activeIndex = 0;
  page.tokens.forEach((tok, i) => {
    if (t >= tok.fromMs) activeIndex = i;
  });

  // Shrink long pages so they stay within the 830 px safe width.
  const chars = page.text.length;
  const base = k.size ?? 84;
  let size = Math.round(base * Math.max(0.6, Math.min(1, 22 / Math.max(chars, 1))));
  // The words of a number or a name joined by a non-breaking space count as one word.
  const texts = lineText(page.tokens);
  const room = SAFE_BOX.width - 2 * (k.stroke_px ?? 10);
  size = fitWords(texts.join(''), {family: fonts[k.font ?? 'display'], weight: k.weight ?? 700, size, room, uppercase: k.uppercase});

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
            boxSizing: 'content-box', // Remotion sets border-box for the whole page
            flexShrink: 0,
            // Its padding goes beyond the text: the lines break as without a plate.
            ...(scene?.captions_plate ? {background: withAlpha(c(k.stroke, 'bg'), 0.78), borderRadius: 20, padding: '6px 26px 12px'} : {}),
          }}
        >
          {page.tokens.map((tok, i) => {
            // The current word stays highlighted until the next one starts.
            const active = i === activeIndex;
            return (
              <span key={`${tok.fromMs}-${i}`} style={{color: active ? c(k.highlight, 'accent') : undefined}}>
                {texts[i]}
              </span>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
