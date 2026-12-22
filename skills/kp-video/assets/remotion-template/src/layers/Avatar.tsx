// Avatar clips from avatar/segments.json, each on its own timecode.
// WebM with alpha -> <OffthreadVideo transparent> over the graphics;
// MP4 -> <Video> from @remotion/media, framed by layout (full, bottom, circle, card, background).
// background: full frame behind the scene graphics, darkened (kit.avatar.background_dim) and optionally blurred.
// segment.trim: start inside the clip (own recording - one long take cut into segments).
// Avatar audio is always muted: the only voice is audio/voice.wav.
import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence} from 'remotion';
import {Video} from '@remotion/media';
import {useVideo} from '../lib/context';
import {SAFE, SAFE_BOX, WIDTH, HEIGHT} from '../lib/kit';
import type {AvatarLayout, KitAvatar, Segment} from '../types';

type Box = {left: number; top: number; width: number; height: number; radius: number | string};

export const layoutBox = (layout: AvatarLayout, kit: KitAvatar): Box => {
  const d = kit.circle_px ?? 560;
  switch (layout) {
    case 'bottom':
      return {left: 0, top: HEIGHT * 0.45, width: WIDTH, height: HEIGHT * 0.55, radius: 0};
    case 'circle':
      // Upper part of the safe zone, centered horizontally in it.
      return {left: SAFE.left + (SAFE_BOX.width - d) / 2, top: SAFE.top + 40, width: d, height: d, radius: '50%'};
    case 'card':
      return {left: SAFE.left, top: SAFE.top, width: SAFE_BOX.width, height: 700, radius: 36};
    default:
      return {left: 0, top: 0, width: WIDTH, height: HEIGHT, radius: 0};
  }
};

// Cover the box with the clip, keep (focus_x, focus_y) of the clip near the box center.
export const coverRect = (
  box: {width: number; height: number},
  clip: {width: number; height: number},
  kit: KitAvatar,
) => {
  const zoom = kit.zoom ?? 1;
  const s = Math.max(box.width / clip.width, box.height / clip.height) * zoom;
  const w = clip.width * s;
  const h = clip.height * s;
  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
  const left = clamp(box.width / 2 - (kit.focus_x ?? 0.5) * w, box.width - w, 0);
  const top = clamp(box.height / 2 - (kit.focus_y ?? 0.35) * h, box.height - h, 0);
  return {left, top, width: w, height: h};
};

export const isAlphaClip = (clip: string) => /\.webm$/i.test(clip);

export const AvatarClip: React.FC<{
  segment: Segment;
  layout: AvatarLayout;
  trimBefore?: number;
}> = ({segment, layout, trimBefore}) => {
  const {data, file, c} = useVideo();
  const kit = data.kit.avatar;
  if (layout === 'hidden') return null;
  const box = layoutBox(layout, kit);
  const size = data.meta.clips?.[segment.clip] ?? {width: 1080, height: 1920};
  const rect = coverRect(box, size, kit);
  const src = file(segment.clip);
  const style: React.CSSProperties = {position: 'absolute', ...rect};
  const framed = layout === 'circle' || layout === 'card';
  const bg = layout === 'background';
  const blur = bg ? kit.background_blur ?? 0 : 0;
  if (blur > 0) style.filter = `blur(${blur}px)`;
  return (
    <AbsoluteFill>
      <div
        style={{
          position: 'absolute',
          left: box.left,
          top: box.top,
          width: box.width,
          height: box.height,
          borderRadius: box.radius,
          overflow: 'hidden',
          boxSizing: 'border-box',
          border: framed ? `6px solid ${c(kit.border, 'light')}` : undefined,
        }}
      >
        {(data.meta.clips?.[segment.clip]?.alpha ?? isAlphaClip(segment.clip)) ? (
          <OffthreadVideo src={src} transparent muted trimBefore={trimBefore} style={style} />
        ) : (
          <Video src={src} muted trimBefore={trimBefore} objectFit="fill" style={style} />
        )}
        {bg ? <div style={{position: 'absolute', inset: 0, background: '#000', opacity: kit.background_dim ?? 0.45}} /> : null}
      </div>
    </AbsoluteFill>
  );
};

export const AvatarLayer: React.FC = () => {
  const {data, f} = useVideo();
  return (
    <>
      {data.segments.map((seg) => {
        const trim = seg.trim != null ? f(seg.trim) : undefined;
        const scene = data.storyboard.scenes.find((s) => s.avatar === seg.id);
        // left from an earlier storyboard: no scene shows it
        if (!scene && data.storyboard.scenes.length) return null;
        const layout = scene?.avatar_layout ?? data.kit.avatar.layout ?? 'full';
        return (
          <Sequence
            key={seg.id}
            name={`avatar ${seg.id}`}
            from={f(seg.start)}
            durationInFrames={Math.max(1, f(seg.end) - f(seg.start))}
            premountFor={data.fps}
          >
            <AvatarClip segment={seg} layout={layout} trimBefore={trim} />
          </Sequence>
        );
      })}
    </>
  );
};
