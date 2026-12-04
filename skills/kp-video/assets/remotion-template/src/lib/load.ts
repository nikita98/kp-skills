// Loads video data from public/<video_id>/ (copied there by `npm run sync`)
// and computes the composition duration from audio/words.json.
import type {CalculateMetadataFunction} from 'remotion';
import registry from '../../videos.json';
import type {
  Asset,
  Brand,
  CaptionItem,
  Meta,
  RegistryEntry,
  Segment,
  Storyboard,
  VideoData,
  VideoProps,
  WordsFile,
} from '../types';
import {mergeKit} from './kit';
import {BRAND_DIR, videoFile, brandFile} from './paths';

const SYNC_HINT = (id: string) => `Run: npm run sync -- ../videos/${id}`;

const fetchJson = async <T>(url: string, label: string, hint: string, optional = false): Promise<T | null> => {
  const res = await fetch(url);
  if (!res.ok) {
    if (optional) return null;
    throw new Error(`${label}: not found (HTTP ${res.status}). ${hint}`);
  }
  try {
    return (await res.json()) as T;
  } catch (err) {
    throw new Error(`${label}: invalid JSON (${(err as Error).message})`);
  }
};

// words.json -> captions.json format, used when captions.json is missing.
const wordsToCaptions = (words: WordsFile['words']): CaptionItem[] =>
  words.map((w, i) => ({
    text: (i ? ' ' : '') + w.text,
    startMs: Math.round(w.start * 1000),
    endMs: Math.round(w.end * 1000),
    timestampMs: Math.round((w.start + w.end) * 500),
    confidence: null,
  }));

export const loadVideoData = async (videoId: string): Promise<VideoData> => {
  const hint = SYNC_HINT(videoId);
  const entry = (registry as RegistryEntry[]).find((e) => e.id === videoId);
  const v = (rel: string) => videoFile(videoId, rel);

  const [wordsFile, captionsFile, segmentsFile, storyboardFile, assetsFile, brandJson, metaFile] =
    await Promise.all([
      fetchJson<WordsFile>(v('audio/words.json'), `${videoId}/audio/words.json`, hint),
      fetchJson<CaptionItem[]>(v('audio/captions.json'), 'captions.json', hint, true),
      fetchJson<Segment[]>(v('avatar/segments.json'), 'segments.json', hint, true),
      fetchJson<Storyboard>(v('storyboard/storyboard.json'), 'storyboard.json', hint, true),
      fetchJson<Asset[]>(v('assets/assets.json'), 'assets.json', hint, true),
      fetchJson<Brand>(brandFile('brand.json'), `${BRAND_DIR}/brand.json`, hint),
      fetchJson<Meta>(v('meta.json'), 'meta.json', hint, true),
    ]);

  const words = wordsFile!.words ?? [];
  if (words.length === 0) {
    throw new Error(`${videoId}/audio/words.json has no words`);
  }
  const brand = brandJson!;
  const storyboard: Storyboard = storyboardFile ?? {scenes: []};
  const fps = storyboard.fps ?? 30;
  const kit = mergeKit(brand.kit, entry?.kit);
  const meta = metaFile ?? {};

  const lastEnd = words[words.length - 1].end;
  const voiceDuration = Math.max(wordsFile!.duration ?? 0, meta.voice_duration ?? 0, lastEnd + 0.3);

  return {
    videoId,
    fps,
    words,
    captions: captionsFile ?? wordsToCaptions(words),
    segments: segmentsFile ?? [],
    storyboard: {...storyboard, scenes: storyboard.scenes ?? []},
    assets: assetsFile ?? [],
    brand,
    kit,
    meta,
    voiceDuration,
    introFrames: kit.intro.enabled ? Math.round((kit.intro.duration ?? 0) * fps) : 0,
    outroFrames: kit.outro.enabled ? Math.round((kit.outro.duration ?? 0) * fps) : 0,
  };
};

export const calculateVideoMetadata: CalculateMetadataFunction<VideoProps> = async ({props}) => {
  const data = await loadVideoData(props.videoId);
  return {
    durationInFrames: data.introFrames + Math.ceil(data.voiceDuration * data.fps) + data.outroFrames,
    fps: data.fps,
    width: 1080,
    height: 1920,
    props: {...props, data},
  };
};

export const calculateCoverMetadata: CalculateMetadataFunction<VideoProps> = async ({props}) => {
  const data = await loadVideoData(props.videoId);
  return {width: 1080, height: 1920, props: {...props, data}};
};

// Asset id ("a03") or relative path ("assets/music.mp3") -> relative path in the video folder.
export const assetPath = (data: VideoData, idOrFile: string | undefined): string | null => {
  if (!idOrFile) return null;
  const asset = data.assets.find((a) => a.id === idOrFile);
  if (asset) return asset.file;
  if (idOrFile.includes('/') || idOrFile.includes('.')) return idOrFile;
  throw new Error(`Asset "${idOrFile}" is not in ${data.videoId}/assets/assets.json`);
};
