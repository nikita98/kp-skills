// Sound: one voice track (audio/voice.wav), music ducked under speech by
// words.json, sound effects from storyboard.json "sfx" and kit sounds.
// Gains in dB are relative to the voice: scripts/sync-video.mjs measures the
// loudness (LUFS) of each file into meta.json, so "-22" means 22 dB under the voice.
import React, {useMemo} from 'react';
import {Sequence, useCurrentFrame} from 'remotion';
import {Audio} from '@remotion/media';
import {useVideo} from '../lib/context';
import {assetPath} from '../lib/load';
import {dbToGain} from '../lib/kit';
import {brandFile} from '../lib/paths';
import type {VideoData} from '../types';

// Linear gain for a file so that it sits `db` dB relative to the voice.
// No voice-over (storyboard "voice": "none"): relative to -14 LUFS, the target loudness of the video.
export const relGain = (data: VideoData, rel: string, db: number): number => {
  const lufs = data.meta.lufs ?? {};
  const voice = data.storyboard.voice === 'none' ? -14 : lufs['audio/voice.wav'];
  const own = lufs[rel];
  const offset = voice !== undefined && own !== undefined ? voice - own : 0;
  // Volume > 1 is allowed in renders (samples are clipped at 16 bit); cap at +12 dB.
  return Math.min(4, dbToGain(db + offset));
};

export const VoiceTrack: React.FC = () => {
  const {file} = useVideo();
  return <Audio src={file('audio/voice.wav')} name="voice" />;
};

// Music level per composition frame, in dB relative to the voice:
// under speech `under`, in pauses longer than 1 s and outside speech `pause`,
// ramps of `fade_ms` placed inside the pauses; fade in 0.3 s, fade out 1 s.
export const duckingCurve = (data: VideoData, totalFrames: number): number[] => {
  const m = data.storyboard.music ?? {};
  const under = m.under_speech_db ?? -22;
  // Music only (no words): the music is the soundtrack, at the video loudness unless pause_db says otherwise.
  const pause = m.pause_db ?? (data.words.length ? -9 : 0);
  const fadeFrames = Math.max(1, Math.round(((m.fade_ms ?? 400) / 1000) * data.fps));
  const slope = Math.abs(pause - under) / fadeFrames;
  const fps = data.fps;
  const off = data.introFrames;
  const target = new Array<number>(totalFrames).fill(pause);

  // Merge words into speech blocks separated by pauses > 1 s.
  const blocks: [number, number][] = [];
  for (const w of data.words) {
    const s = w.start - 0.15;
    const e = w.end + 0.3;
    const lastBlock = blocks[blocks.length - 1];
    if (lastBlock && w.start - (lastBlock[1] - 0.3) <= 1.0) lastBlock[1] = Math.max(lastBlock[1], e);
    else blocks.push([s, e]);
  }
  for (const [s, e] of blocks) {
    const a = Math.max(0, off + Math.floor(s * fps));
    const b = Math.min(totalFrames, off + Math.ceil(e * fps));
    for (let i = a; i < b; i++) target[i] = under;
  }
  // Limit the slope both ways; dips start before speech, rises start after it.
  const v = target.slice();
  for (let i = v.length - 2; i >= 0; i--) v[i] = Math.min(v[i], v[i + 1] + slope);
  for (let i = 1; i < v.length; i++) v[i] = Math.min(v[i], v[i - 1] + slope);
  // Fade in / fade out (in dB, down to -60).
  const fin = Math.round(0.3 * fps);
  const fout = Math.round(1.0 * fps);
  for (let i = 0; i < v.length; i++) {
    if (i < fin) v[i] = Math.min(v[i], -60 + ((pause + 60) * i) / fin);
    const left = v.length - 1 - i;
    if (left < fout) v[i] = Math.min(v[i], -60 + ((v[i] + 60) * left) / fout);
  }
  return v;
};

export const MusicTrack: React.FC<{totalFrames: number}> = ({totalFrames}) => {
  const {data, file} = useVideo();
  const frame = useCurrentFrame();
  const music = data.storyboard.music;
  const rel = assetPath(data, music?.asset ?? music?.file);
  const curve = useMemo(() => duckingCurve(data, totalFrames), [data, totalFrames]);
  if (!music || !rel) return null;
  const db = curve[Math.min(frame, curve.length - 1)] ?? -60;
  return <Audio src={file(rel)} name="music" loop={music.loop !== false} volume={relGain(data, rel, db)} />;
};

// Effects from storyboard scenes: {"asset": "a10", "at": 3.6, "gain_db": -10}.
export const SfxTracks: React.FC = () => {
  const {data, file, f} = useVideo();
  const items = data.storyboard.scenes.flatMap((s) => s.sfx ?? []);
  return (
    <>
      {items.map((sfx, i) => {
        const rel = assetPath(data, sfx.asset ?? sfx.file);
        if (!rel) return null;
        return (
          <Sequence key={`sfx-${i}`} name={`sfx ${sfx.asset ?? rel}`} from={f(sfx.at)} layout="none">
            <Audio src={file(rel)} volume={relGain(data, rel, sfx.gain_db ?? -10)} />
          </Sequence>
        );
      })}
    </>
  );
};

// Kit sound (path inside public/_brand/), gain relative to the voice.
export const KitSound: React.FC<{rel: string | null | undefined; gainDb?: number}> = ({rel, gainDb = -10}) => {
  const {data} = useVideo();
  if (!rel) return null;
  return <Audio src={brandFile(rel)} volume={relGain(data, `_brand/${rel}`, gainDb)} />;
};
