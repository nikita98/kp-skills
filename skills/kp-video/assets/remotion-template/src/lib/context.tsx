// Shared access to video data for layers, kit components and scenes.
// A doc comment with @brief before an export: render.py brief prints its signature and that line to the editor of the scenes.
import React, {createContext, useContext} from 'react';
import type {VideoData} from '../types';
import type {FontStack} from './fonts';
import {color} from './kit';
import {videoFile} from './paths';

/** @brief */
export type VideoCtx = {
  data: VideoData;
  fonts: FontStack;
  // Palette role name or CSS color -> CSS color.
  c: (value: string | undefined, fallback?: string) => string;
  // Relative path in the video folder -> staticFile URL.
  file: (rel: string) => string;
  // Seconds -> frames (rounded).
  f: (seconds: number) => number;
};

const Ctx = createContext<VideoCtx | null>(null);

export const VideoProvider: React.FC<{data: VideoData; fonts: FontStack; children: React.ReactNode}> = ({
  data,
  fonts,
  children,
}) => {
  const value: VideoCtx = {
    data,
    fonts,
    c: (v, fb) => color(data.brand, v, fb),
    file: (rel) => videoFile(data.videoId, rel),
    f: (s) => Math.round(s * data.fps),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
};

/** @brief */
export const useVideo = (): VideoCtx => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useVideo() must be used inside <VideoProvider>');
  return v;
};

// Frame (relative to the voice track, i.e. inside the main sequence) when word i starts.
/** @brief */
export const useWordFrame = (): ((i: number) => number) => {
  const {data, f} = useVideo();
  return (i: number) => {
    const w = data.words[Math.max(0, Math.min(i, data.words.length - 1))];
    return f(w.start);
  };
};
