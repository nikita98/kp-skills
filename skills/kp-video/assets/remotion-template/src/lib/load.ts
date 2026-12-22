// Loads video data from public/<video_id>/ (copied there by `npm run sync`)
// and computes the composition duration from audio/words.json
// (storyboard "voice": "none" - music only: from the end of the last scene).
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
  Track,
  VideoData,
  VideoProps,
  WordsFile,
} from '../types';
import {mergeKit} from './kit';
import {BRAND_DIR, videoFile, brandFile} from './paths';

// video id = <topic>_<folder>; the topic is separate in videos.json, a folder name may hold "_" too
const SYNC_HINT = (id: string) => {
  const topic = (registry as RegistryEntry[]).find((e) => e.id === id)?.topic;
  return `Run: npm run sync -- ${topic ? `../topics/${topic}/videos/${id.slice(topic.length + 1)}` : '<video folder>'}`;
};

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

  const storyboardFile = await fetchJson<Storyboard>(v('storyboard/storyboard.json'), 'storyboard.json', hint, true);
  const noVoice = storyboardFile?.voice === 'none';
  const [wordsFile, captionsFile, segmentsFile, assetsFile, brandJson, metaFile] =
    await Promise.all([
      noVoice
        ? Promise.resolve<WordsFile>({words: [], duration: 0})
        : fetchJson<WordsFile>(v('audio/words.json'), `${videoId}/audio/words.json`, hint),
      fetchJson<CaptionItem[]>(v('audio/captions.json'), 'captions.json', hint, true),
      fetchJson<Segment[]>(v('avatar/segments.json'), 'segments.json', hint, true),
      fetchJson<Asset[]>(v('assets/assets.json'), 'assets.json', hint, true),
      fetchJson<Brand>(brandFile('brand.json'), `${BRAND_DIR}/brand.json`, hint),
      fetchJson<Meta>(v('meta.json'), 'meta.json', hint, true),
    ]);

  const words = wordsFile!.words ?? [];
  if (words.length === 0 && !noVoice) {
    throw new Error(`${videoId}/audio/words.json has no words`);
  }
  const brand = brandJson!;
  if (metaFile?.brand && brand.synced_from !== metaFile.brand) {
    throw new Error(`public/_brand holds the brand of another topic (${brand.synced_from}), this video needs ${metaFile.brand}. ${hint}`);
  }
  const storyboard: Storyboard = storyboardFile ?? {scenes: []};
  const fps = storyboard.fps ?? 30;
  const kit = mergeKit(brand.kit, entry?.kit);
  const meta = metaFile ?? {};

  // Face path and cut-out of the scenes with effects (scripts/mask.py); sync checks that the needed ones exist.
  const tracks: Record<string, Track> = {};
  await Promise.all(
    (storyboard.scenes ?? [])
      .filter((s) => s.effects?.length && meta.tracks?.includes(s.id))
      .map(async (s) => {
        tracks[s.id] = (await fetchJson<Track>(v(`mask/${s.id}.json`), `mask/${s.id}.json`, hint))!;
      }),
  );

  const lastScene = Math.max(0, ...(storyboard.scenes ?? []).map((s) => s.end));
  const voiceDuration = noVoice
    ? lastScene
    : Math.max(wordsFile!.duration ?? 0, meta.voice_duration ?? 0, words[words.length - 1].end + 0.3);
  if (noVoice && voiceDuration <= 0) throw new Error(`${videoId}: "voice": "none" and no scenes with "end"`);

  return {
    videoId,
    fps,
    words,
    captions: noVoice ? [] : captionsFile ?? wordsToCaptions(words),
    segments: segmentsFile ?? [],
    storyboard: {...storyboard, scenes: storyboard.scenes ?? []},
    assets: assetsFile ?? [],
    tracks,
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
  return {fps: data.fps, width: 1080, height: 1920, props: {...props, data}};
};

// Asset id ("a03") or relative path ("assets/music.mp3") -> relative path in the video folder.
export const assetPath = (data: VideoData, idOrFile: string | undefined): string | null => {
  if (!idOrFile) return null;
  const asset = data.assets.find((a) => a.id === idOrFile);
  if (asset) return asset.file;
  if (idOrFile.includes('/') || idOrFile.includes('.')) return idOrFile;
  throw new Error(`Asset "${idOrFile}" is not in ${data.videoId}/assets/assets.json`);
};
