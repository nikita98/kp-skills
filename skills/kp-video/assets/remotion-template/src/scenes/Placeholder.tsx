// Example / placeholder scene: brand background and the scene's on_screen
// texts popping in at the spoken word. Replace with real scene designs.
// OnScreen: the same texts without a background, over the person (avatar scenes with on_screen).
// The scene label (id and time) is shown only in studio, never in a render.
import React from 'react';
import {AbsoluteFill, getRemotionEnvironment, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {useVideo} from '../lib/context';
import {fitWords} from '../lib/fit';
import {SAFE, SAFE_BOX} from '../lib/kit';
import type {SceneProps} from './index';

const Texts: React.FC<SceneProps & {bare: boolean}> = ({scene, bare}) => {
  const {data, fonts, c, f} = useVideo();
  const frame = useCurrentFrame(); // from scene start
  const {fps} = useVideoConfig();
  const items = (scene.on_screen ?? []).map((o) => {
    const at = o.at_word !== undefined ? data.words[o.at_word]?.start ?? scene.start : o.at ?? scene.start;
    return {text: o.text, from: f(at - scene.start)};
  });
  return (
    <AbsoluteFill
      style={{
        // overlay scene: drawn over the person in the background (Front), so no background of its own
        background: bare || scene.shot === 'overlay' ? undefined : `linear-gradient(160deg, ${c('primary')} 0%, ${c('bg')} 70%)`,
      }}
    >
      {getRemotionEnvironment().isStudio && !bare && <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          top: SAFE.top + 20,
          fontFamily: fonts.mono,
          fontSize: 28,
          letterSpacing: 2,
          color: c('light'),
          opacity: 0.6,
        }}
      >
        {`${scene.id.toUpperCase()} / ${scene.start.toFixed(2)}–${scene.end.toFixed(2)} С`}
      </div>}
      <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          top: SAFE.top + 120,
          width: SAFE_BOX.width,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 24,
        }}
      >
        {items.map((it, i) => {
          const s = spring({frame: frame - it.from, fps, config: {damping: 14, stiffness: 160}});
          return (
            <div
              key={i}
              style={{
                fontFamily: fonts.display,
                fontWeight: 700,
                fontSize: fitWords(it.text, {family: fonts.display, size: 150, room: SAFE_BOX.width - (bare ? 8 : 0)}),
                lineHeight: 1,
                color: i % 2 ? c('light') : c('accent'),
                transform: `scale(${s})`,
                opacity: frame >= it.from ? 1 : 0,
                textAlign: 'center',
                // over a person: dark outline and shadow keep the text readable on any frame
                ...(bare ? {WebkitTextStroke: `8px ${c('bg')}`, paintOrder: 'stroke fill', textShadow: '0 6px 24px rgba(0,0,0,.55)'} : {}),
              }}
            >
              {it.text}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

export const Placeholder: React.FC<SceneProps> = ({scene}) => <Texts scene={scene} bare={false} />;
export const OnScreen: React.FC<SceneProps> = ({scene}) => <Texts scene={scene} bare />;
