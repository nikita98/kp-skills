import {staticFile} from 'remotion';

// public/ layout written by scripts/sync-video.mjs:
//   public/_brand/brand.json (+ logo and kit sounds)
//   public/<video_id>/...   same relative paths as in ../topics/<topic>/videos/<folder>/
export const BRAND_DIR = '_brand';

export const videoFile = (videoId: string, rel: string): string =>
  staticFile(`${videoId}/${rel.replace(/\\/g, '/').replace(/^\.?\//, '')}`);

export const brandFile = (rel: string): string =>
  staticFile(`${BRAND_DIR}/${rel.replace(/\\/g, '/').replace(/^\.?\//, '')}`);

// Composition ids allow only a-z, A-Z, 0-9 and "-": "2026-12-01_slug" -> "2026-12-01-slug".
export const compositionId = (videoId: string): string => videoId.replace(/[^a-zA-Z0-9-]/g, '-');
