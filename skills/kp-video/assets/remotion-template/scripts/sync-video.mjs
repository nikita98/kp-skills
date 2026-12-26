#!/usr/bin/env node
// Copies one video folder into public/<video_id>/ and registers it in videos.json.
//
//   node scripts/sync-video.mjs <video_dir>
//
// <video_dir>  ../topics/<topic>/videos/2026-12-01_slug  -> video_id <topic>_2026-12-01_slug
//
// Copies (same relative paths): audio/voice.wav, audio/words.json, audio/captions.json,
// avatar/segments.json + clips, storyboard/storyboard.json, assets/ (all files), mask/ of scenes with effects.
// Storyboard "voice": "none" (music and on-screen text only): no audio/ needed.
// Brand: the nearest brand.json (topic folder, then <project>/user/), its logo and kit sounds -> public/_brand/
// (paths rewritten to file names).
// Writes public/<video_id>/meta.json: voice duration, clip sizes, loudness (LUFS) of audio files.
// Writes src/lib/fonts.generated.ts: imports of the brand fonts (checks cyrillic subset).
// Safe to run again after any change in the video folder: unchanged files are skipped, files that are no longer
// in the video folder leave public/<video_id>/ too.
// Run by render.py of the skill, which checks the approved files and links the shared packages first.
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {ROOT, die, ffprobe, readJson} from './util.mjs';

const PUBLIC = path.join(ROOT, 'public');
const BRAND_DIR = '_brand';
const AUDIO_EXT = /\.(wav|mp3|m4a|aac|ogg|opus|flac)$/i;

let copied = 0;
let skipped = 0;
const kept = new Set();
const copy = (src, dst) => {
  if (!fs.existsSync(src)) die(`not found: ${src}`);
  kept.add(path.resolve(dst));
  const s = fs.statSync(src);
  if (fs.existsSync(dst)) {
    const d = fs.statSync(dst);
    // 2 ms tolerance: copied mtime loses sub-millisecond precision.
    if (d.size === s.size && Math.abs(d.mtimeMs - s.mtimeMs) <= 2) {
      skipped++;
      return;
    }
  }
  fs.mkdirSync(path.dirname(dst), {recursive: true});
  fs.copyFileSync(src, dst);
  fs.utimesSync(dst, s.atime, s.mtime);
  copied++;
};

// assets/sources/ holds whole downloaded videos (scripts/footage.py) - only the cut clips go to the render
const SKIP_DIRS = new Set(['sources']);
const copyDir = (src, dst) => {
  for (const e of fs.readdirSync(src, {withFileTypes: true})) {
    const s = path.join(src, e.name);
    const d = path.join(dst, e.name);
    if (e.isDirectory() && SKIP_DIRS.has(e.name)) continue;
    if (e.isDirectory()) copyDir(s, d);
    else if (e.isFile()) copy(s, d);
  }
};

const probe = (file) =>
  JSON.parse(ffprobe(['-show_entries', 'format=duration:stream=codec_type,codec_name,width,height,pix_fmt:stream_tags=alpha_mode', '-of', 'json', file]));

// Integrated loudness (LUFS) via loudnorm analysis; null for silence, very short files and footage without a sound track:
// the last is an error of ffmpeg, so not ffmpeg() of util.mjs, which stops the script.
const measureLufs = (file) => {
  const args = ['-hide_banner', '-nostats', '-i', file, '-vn', '-af', 'loudnorm=print_format=json', '-f', 'null', '-'];
  const {stderr} = spawnSync('ffmpeg', args, {encoding: 'utf8', windowsHide: true, maxBuffer: 64 * 1024 * 1024});
  const v = parseFloat(stderr?.match(/"input_i"\s*:\s*"([^"]+)"/)?.[1]);
  return v > -70 ? Math.round(v * 10) / 10 : null;
};

const videoDir = path.resolve(process.argv[2]);
// <project>/topics/<topic>/videos/<folder>: the topic goes into the id, so videos of different
// topics with the same date and slug do not collide in the one Remotion project.
const folder = path.basename(videoDir);
const parent = path.dirname(videoDir);
const topicDir = path.dirname(parent);
const topic =
  path.basename(parent) === 'videos' && path.basename(path.dirname(topicDir)) === 'topics' ? path.basename(topicDir) : null;
const videoId = topic ? `${topic}_${folder}` : folder;
if (!/^[A-Za-z0-9_-]+$/.test(videoId)) die(`topic and video folder names must be latin letters, digits, "-" or "_": ${videoId}`);
const compId = videoId.replace(/[^a-zA-Z0-9-]/g, '-');
const out = path.join(PUBLIC, videoId);

// ---------- video data ----------
const storyboardFile = path.join(videoDir, 'storyboard', 'storyboard.json');
const storyboard = readJson(storyboardFile);
copy(storyboardFile, path.join(out, 'storyboard', 'storyboard.json'));
const noVoice = storyboard.voice === 'none';
let words = {words: []};
if (noVoice) {
  console.log('NOTE: storyboard "voice": "none" - music and on-screen text only, no voice-over');
} else {
  words = readJson(path.join(videoDir, 'audio', 'words.json'));
  if (!Array.isArray(words.words) || words.words.length === 0) die('audio/words.json: no "words"');
  copy(path.join(videoDir, 'audio', 'voice.wav'), path.join(out, 'audio', 'voice.wav'));
  copy(path.join(videoDir, 'audio', 'words.json'), path.join(out, 'audio', 'words.json'));
  copy(path.join(videoDir, 'audio', 'captions.json'), path.join(out, 'audio', 'captions.json'));
}

const segments = readJson(path.join(videoDir, 'avatar', 'segments.json'), true) ?? [];
if (segments.length) copy(path.join(videoDir, 'avatar', 'segments.json'), path.join(out, 'avatar', 'segments.json'));
for (const s of segments) {
  if (!s.clip) die(`avatar/segments.json: segment ${s.id} has no "clip"`);
  copy(path.join(videoDir, s.clip), path.join(out, s.clip));
}

const assetsFile = path.join(videoDir, 'assets', 'assets.json');
if (!fs.existsSync(assetsFile)) { // the player asks for it anyway and reports a red 404
  fs.mkdirSync(path.dirname(assetsFile), {recursive: true});
  fs.writeFileSync(assetsFile, '[]\n');
}
const assets = readJson(assetsFile);
copyDir(path.join(videoDir, 'assets'), path.join(out, 'assets'));
const assetFile = (idOrFile) => assets.find((a) => a.id === idOrFile)?.file ?? idOrFile;

// Check that every file the composition will request exists.
const needed = new Set();
if (storyboard.music) needed.add(assetFile(storyboard.music.asset ?? storyboard.music.file));
for (const sc of storyboard.scenes ?? []) {
  for (const sfx of sc.sfx ?? []) needed.add(assetFile(sfx.asset ?? sfx.file));
  for (const a of sc.assets ?? []) needed.add(assetFile(a));
  if (sc.media) {
    const m = sc.media.asset ?? sc.media.file;
    if (!m) die(`scene ${sc.id}: "media" without "asset" or "file"`);
    needed.add(assetFile(m));
  }
}
for (const fx of (storyboard.scenes ?? []).flatMap((sc) => sc.effects ?? [])) {
  for (const a of [fx.asset, ...(fx.images ?? [])]) if (a) needed.add(assetFile(a));
}
if (storyboard.cover?.image) needed.add(assetFile(storyboard.cover.image));
for (const rel of needed) {
  if (!rel) continue;
  if (!fs.existsSync(path.join(videoDir, rel))) die(`storyboard refers to "${rel}", not found in ${videoDir}`);
  copy(path.join(videoDir, rel), path.join(out, rel));
}

// Footage shorter than its scene leaves an empty frame at the end of the scene.
for (const sc of storyboard.scenes ?? []) {
  const file = sc.media && assetFile(sc.media.asset ?? sc.media.file);
  if (!file || !/\.(mp4|mov|webm|m4v|mkv)$/i.test(file)) continue;
  const has = parseFloat(probe(path.join(videoDir, file)).format.duration) - (sc.media.trim ?? 0);
  if (has < sc.end - sc.start - 0.05) {
    console.log(`WARNING: scene ${sc.id} is ${(sc.end - sc.start).toFixed(2)} s, ${file} from "trim" lasts ${Math.max(0, has).toFixed(2)} s - ` +
      'the end of the scene is empty: take a longer piece, an earlier trim or a shorter scene');
  }
}
const idle = segments.filter((s) => storyboard.scenes?.length && !storyboard.scenes.some((sc) => sc.avatar === s.id));
if (idle.length) console.log(`WARNING: no scene has "avatar": ${idle.map((s) => s.id).join(', ')} - these clips are not shown`);

// ---------- effects: face path and cut-out of the person (made by mask.py of the skill) ----------
const tracks = [];
for (const sc of (storyboard.scenes ?? []).filter((s) => s.effects?.length)) {
  const seg = segments.find((s) => s.id === sc.avatar);
  const file = path.join(videoDir, 'mask', `${sc.id}.json`);
  const hint = `run: ${process.env.KP_MASK}`;  // render.py gives the whole command
  if (!seg) die(`scene ${sc.id} has effects, but no person: "avatar" is not in avatar/segments.json`);
  if (!fs.existsSync(file)) die(`scene ${sc.id} has effects, but mask/${sc.id}.json is missing - ${hint}`);
  const t = readJson(file);
  // the same numbers as in mask.py: a moved scene or another take needs a new mask
  const fps = storyboard.fps ?? 30;
  const fr = (s) => Math.round(s * fps);
  const first = fr(seg.trim ?? 0) + fr(sc.start) - fr(seg.start);
  const frames = Math.min(fr(sc.end), Math.max(fr(seg.start) + 1, fr(seg.end))) - fr(sc.start);
  const mtime = Math.floor(fs.statSync(path.join(videoDir, seg.clip)).mtimeMs / 1000);
  if (t.clip !== seg.clip || t.first !== first || t.frames !== frames || t.fps !== fps || t.clip_mtime !== mtime) {
    die(`mask/${sc.id}.json is out of date (the scene or the clip changed) - ${hint}`);
  }
  if (!t.cutout && probe(path.join(videoDir, seg.clip)).streams[0]?.tags?.alpha_mode !== '1') {
    die(`scene ${sc.id}: the effect needs the person without background - ${hint}`);
  }
  copy(file, path.join(out, 'mask', `${sc.id}.json`));
  if (t.cutout) copy(path.join(videoDir, t.cutout), path.join(out, t.cutout));
  tracks.push(sc.id);
}

// ---------- brand ----------
// Nearest brand.json above the video folder: <topic>/brand.json (if a topic has its own), then <project>/user/brand.json.
const findBrand = () => {
  for (const up of [['..', '..'], ['..', '..', '..', '..', 'user']]) {
    const p = path.join(videoDir, ...up, 'brand.json');
    if (fs.existsSync(p)) return p;
  }
  die(`no brand.json in ${topicDir} or in user/ of the project`);
};
const brandSrc = findBrand();
const brand = readJson(brandSrc);
const brandRoot = path.dirname(brandSrc);
const brandOut = path.join(PUBLIC, BRAND_DIR);
const brandSounds = [];
const takeBrandFile = (rel) => {
  if (!rel) return rel;
  const src = path.resolve(brandRoot, rel);
  const name = path.basename(src);
  copy(src, path.join(brandOut, name));
  if (AUDIO_EXT.test(name)) brandSounds.push(name);
  return name;
};
if (brand.logo) brand.logo = takeBrandFile(brand.logo);
// Own font files (brand.json "font_files": {"display": "fonts/MyFont.ttf"}) -> public/_brand/.
const FONT_EXT = /\.(ttf|otf|woff2?)$/i;
for (const [role, rel] of Object.entries(brand.font_files ?? {})) {
  if (!rel) continue;
  if (!FONT_EXT.test(rel)) die(`brand.json font_files.${role}: "${rel}" is not a .ttf, .otf, .woff or .woff2 file`);
  if (!fs.existsSync(path.resolve(brandRoot, rel))) die(`brand.json font_files.${role}: file not found: ${path.resolve(brandRoot, rel)}`);
  brand.font_files[role] = takeBrandFile(rel);
}
for (const key of ['intro', 'outro', 'transition']) {
  if (brand.kit?.[key]?.sfx) brand.kit[key].sfx = takeBrandFile(brand.kit[key].sfx);
}
// ---------- fonts: brand.json names -> src/lib/fonts.generated.ts ----------
const norm = (s) => String(s).toLowerCase().replace(/[\s_-]+/g, '');
let available;
try {
  available = (await import('@remotion/google-fonts')).getAvailableFonts();
} catch (err) {
  die(`@remotion/google-fonts not installed - see render.py of the skill (${err.message})`);
}
const fontLines = [];
const fontNotes = [];
for (const [role, name] of Object.entries(brand.fonts ?? {})) {
  if (!name) continue;
  if (brand.font_files?.[role]) {
    // own file: no Google lookup; cyrillic is checked on the setup page and on rendered frames
    fontNotes.push(`${role}=${name} (файл ${brand.font_files[role]})`);
    continue;
  }
  const entry = available.find((f) => norm(f.fontFamily) === norm(name) || norm(f.importName) === norm(name));
  if (!entry) die(`brand.json fonts.${role}: "${name}" is not a Google Fonts family in @remotion/google-fonts`);
  const info = (await import(`@remotion/google-fonts/${entry.importName}`)).getInfo();
  if (!info.subsets.includes('cyrillic')) {
    die(`brand.json fonts.${role}: "${info.fontFamily}" has no cyrillic subset (${info.subsets.join(', ')})`);
  }
  brand.fonts[role] = entry.fontFamily; // the CSS name: "JetBrainsMono" in brand.json is "JetBrains Mono" here
  const line = `  '${entry.fontFamily}': () => import('@remotion/google-fonts/${entry.importName}') as Promise<GoogleFont>,`;
  if (!fontLines.includes(line)) fontLines.push(line);
  fontNotes.push(`${role}=${entry.fontFamily} (${Object.keys(info.fonts.normal ?? {}).join('/')})`);
}
// One brand folder for all videos: load.ts stops a render if another topic's brand was synced after this video.
brand.synced_from = path.relative(ROOT, brandSrc).split(path.sep).join('/');
fs.mkdirSync(brandOut, {recursive: true});
// Written only when changed: render.py final compares the time of the files with the time of the finished render.
const writeChanged = (file, text) => {
  if (fs.existsSync(file) && fs.readFileSync(file, 'utf8') === text) return false;
  fs.writeFileSync(file, text, 'utf8');
  return true;
};
writeChanged(path.join(brandOut, 'brand.json'), JSON.stringify(brand, null, 2) + '\n');
const fontsTs = `// Generated by scripts/sync-video.mjs from brand.json "fonts". Do not edit by hand.
// Only these font modules get into the bundle (importing every Google font by name
// through getAvailableFonts() makes each render bundle 1800+ chunks and run minutes longer).
import type {GoogleFont} from '@remotion/google-fonts';

export const FONT_LOADERS: Record<string, () => Promise<GoogleFont>> = {
${fontLines.join('\n')}
};
`;
if (writeChanged(path.join(ROOT, 'src', 'lib', 'fonts.generated.ts'), fontsTs)) console.log('Updated src/lib/fonts.generated.ts');

// ---------- meta: durations, clip sizes, loudness ----------
const meta = {voice_duration: null, clips: {}, lufs: {}, tracks, brand: brand.synced_from};
if (!noVoice) meta.voice_duration = Math.round(parseFloat(probe(path.join(out, 'audio', 'voice.wav')).format.duration) * 1000) / 1000;
for (const s of segments) {
  const p = probe(path.join(out, s.clip));
  const v = p.streams.find((x) => x.codec_type === 'video');
  if (v) {
    meta.clips[s.clip] = {
      width: v.width,
      height: v.height,
      duration: Math.round(parseFloat(p.format.duration) * 1000) / 1000,
      alpha: v.pix_fmt?.includes('yuva') || v.tags?.alpha_mode === '1' || false,
    };
  }
}
const audioFiles = new Set(noVoice ? [] : ['audio/voice.wav']);
// Footage with its own sound (media.volume_db): measured too, so the level is relative to the voice.
for (const sc of storyboard.scenes ?? []) {
  if (sc.media && sc.media.volume_db !== undefined && sc.media.volume_db !== null) audioFiles.add(assetFile(sc.media.asset ?? sc.media.file));
}
if (storyboard.music) audioFiles.add(assetFile(storyboard.music.asset ?? storyboard.music.file));
for (const sc of storyboard.scenes ?? []) for (const sfx of sc.sfx ?? []) audioFiles.add(assetFile(sfx.asset ?? sfx.file));
for (const rel of audioFiles) {
  if (!rel) continue;
  const v = measureLufs(path.join(out, rel));
  if (v !== null) meta.lufs[rel] = v;
}
for (const name of brandSounds) {
  const v = measureLufs(path.join(brandOut, name));
  if (v !== null) meta.lufs[`${BRAND_DIR}/${name}`] = v;
}
fs.writeFileSync(path.join(out, 'meta.json'), JSON.stringify(meta, null, 2) + '\n', 'utf8');
kept.add(path.join(out, 'meta.json'));

// ---------- files that left the video folder ----------
let removed = 0;
for (const e of fs.readdirSync(out, {withFileTypes: true, recursive: true})) {
  const p = path.join(e.parentPath ?? e.path, e.name);
  if (!e.isFile() || kept.has(path.resolve(p))) continue;
  try {
    fs.rmSync(p);
    removed++;
  } catch (err) {
    console.log(`NOTE: stale copy not removed (${err.code}): ${p}`);
  }
}

// ---------- registry ----------
const regFile = path.join(ROOT, 'videos.json');
const registry = readJson(regFile);
if (!registry.some((e) => e.id === videoId)) {
  registry.push(topic ? {id: videoId, topic} : {id: videoId});
  fs.writeFileSync(regFile, JSON.stringify(registry, null, 2) + '\n', 'utf8');
  console.log(`Registered in videos.json: ${videoId}`);
}

console.log(`Synced ${videoId}: ${copied} copied, ${skipped} unchanged, ${removed} stale removed.`);
console.log(`Voice ${meta.voice_duration ?? '?'} s, words ${words.words.length}, avatar clips ${segments.length}, scenes ${storyboard.scenes?.length ?? 0}.`);
console.log(`Fonts (cyrillic OK, weights): ${fontNotes.join(', ')}`);
if (Object.keys(meta.lufs).length) console.log(`Loudness, LUFS: ${JSON.stringify(meta.lufs)}`);
console.log(`Composition: ${compId}, cover: ${compId}-cover`);
