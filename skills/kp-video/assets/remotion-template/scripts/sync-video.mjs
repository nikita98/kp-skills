#!/usr/bin/env node
// Copies one video folder into public/<video_id>/ and registers it in videos.json.
//
//   node scripts/sync-video.mjs <video_dir> [--brand <brand.json>] [--no-measure]
//
// <video_dir>  ../topics/<topic>/videos/2026-12-01_slug  -> video_id <topic>_2026-12-01_slug
// --brand      brand.json (default: the nearest one above <video_dir>: topic folder, then <project>/user/)
// --no-measure skip ffmpeg loudness measurement
//
// Copies (same relative paths): audio/voice.wav, audio/words.json, audio/captions.json,
// avatar/segments.json + clips, storyboard/storyboard.json, assets/ (all files), mask/ of scenes with effects.
// Storyboard "voice": "none" (music and on-screen text only): no audio/voice.wav and words.json needed.
// Brand: brand.json, its logo and kit sounds -> public/_brand/ (paths rewritten to file names).
// Writes public/<video_id>/meta.json: voice duration, clip sizes, loudness (LUFS) of audio files.
// Writes src/lib/fonts.generated.ts: imports of the brand fonts (checks cyrillic subset).
// Safe to run again after any change in the video folder: unchanged files are skipped, files that are no longer
// in the video folder leave public/<video_id>/ too.
// Stops (exit 6) if a file approved at a checkpoint changed since (progress.json -> checkpoints.*.files, guard.py).
import {spawnSync} from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PUBLIC = path.join(ROOT, 'public');
const BRAND_DIR = '_brand';
const AUDIO_EXT = /\.(wav|mp3|m4a|aac|ogg|opus|flac)$/i;

const die = (msg) => {
  console.error(`ERROR: ${msg}`);
  process.exit(1);
};

const parseArgs = (argv) => {
  const out = {positional: [], brand: null, measure: true};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--brand') out.brand = argv[++i];
    else if (a.startsWith('--brand=')) out.brand = a.slice(8);
    else if (a === '--no-measure') out.measure = false;
    else if (a === '-h' || a === '--help') out.help = true;
    else out.positional.push(a);
  }
  return out;
};

const readJson = (file, optional = false) => {
  if (!fs.existsSync(file)) {
    if (optional) return null;
    die(`not found: ${file}`);
  }
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^﻿/, ''));
  } catch (err) {
    die(`invalid JSON in ${file}: ${err.message}`);
  }
};

// Remotion is installed once per computer (skill: scripts/shared.py); a project's own node_modules is ~300 MB extra.
try {
  const nm = path.join(ROOT, 'node_modules');
  if (fs.existsSync(nm) && !fs.lstatSync(nm).isSymbolicLink()) {
    console.log('NOTE: this project has its own node_modules (~300 MB). Link the shared install instead: ' +
      'python <skill>/scripts/shared.py remotion ' + JSON.stringify(ROOT));
  }
} catch {}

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
  if (!fs.existsSync(src)) return;
  for (const e of fs.readdirSync(src, {withFileTypes: true})) {
    const s = path.join(src, e.name);
    const d = path.join(dst, e.name);
    if (e.isDirectory() && SKIP_DIRS.has(e.name)) continue;
    if (e.isDirectory()) copyDir(s, d);
    else if (e.isFile()) copy(s, d);
  }
};

const run = (cmd, args) => {
  const r = spawnSync(cmd, args, {encoding: 'utf8', windowsHide: true, maxBuffer: 64 * 1024 * 1024});
  if (r.error) return {ok: false, out: '', err: String(r.error)};
  return {ok: r.status === 0, out: r.stdout ?? '', err: r.stderr ?? ''};
};

const hasFfmpeg = () => run('ffmpeg', ['-version']).ok && run('ffprobe', ['-version']).ok;

const probe = (file) => {
  const r = run('ffprobe', ['-v', 'error', '-show_entries', 'format=duration:stream=codec_type,codec_name,width,height,pix_fmt:stream_tags=alpha_mode', '-of', 'json', file]);
  if (!r.ok) return null;
  try {
    return JSON.parse(r.out);
  } catch {
    return null;
  }
};

// Integrated loudness (LUFS) via loudnorm analysis; null for silence or very short files.
const measureLufs = (file) => {
  const r = run('ffmpeg', ['-hide_banner', '-nostats', '-i', file, '-vn', '-af', 'loudnorm=print_format=json', '-f', 'null', '-']);
  const a = r.err.lastIndexOf('{');
  const b = r.err.lastIndexOf('}');
  if (a < 0 || b < a) return null;
  try {
    const v = parseFloat(JSON.parse(r.err.slice(a, b + 1)).input_i);
    return Number.isFinite(v) && v > -70 ? Math.round(v * 10) / 10 : null;
  } catch {
    return null;
  }
};

const args = parseArgs(process.argv.slice(2));
if (args.help || args.positional.length !== 1) {
  console.log('Usage: node scripts/sync-video.mjs <video_dir> [--brand <brand.json>] [--no-measure]');
  process.exit(args.help ? 0 : 1);
}

const videoDir = path.resolve(args.positional[0]);
if (!fs.existsSync(videoDir) || !fs.statSync(videoDir).isDirectory()) die(`not a folder: ${videoDir}`);

// Approved files (guard.py approve) must be unchanged: another chat may have overwritten them.
{
  const prog = (() => { try { return JSON.parse(fs.readFileSync(path.join(videoDir, 'progress.json'), 'utf8')); } catch { return null; } })();
  const bad = [];
  for (const [point, cp] of Object.entries(prog?.checkpoints ?? {})) {
    if (!cp || cp.status === 'pending' || cp.status === 'skipped') continue;
    for (const [rel, want] of Object.entries(cp.files ?? {})) {
      const f = path.join(videoDir, rel);
      if (!fs.existsSync(f)) bad.push(`${point}: ${rel} — файла нет`);
      else if (crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex') !== want) bad.push(`${point}: ${rel} — изменён после утверждения`);
    }
  }
  if (bad.length) {
    console.error(`Стоп перед sync: утверждённые файлы изменились:\n  ${bad.join('\n  ')}\n` +
      'Дальше не иди: скажи пользователю. Пользователь сам просил переделать — guard.py reset --point <точка>, затем утверждение заново.');
    process.exit(6);
  }
}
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
const noVoice = readJson(path.join(videoDir, 'storyboard', 'storyboard.json'), true)?.voice === 'none';
let words = {words: []};
if (noVoice) {
  console.log('NOTE: storyboard "voice": "none" - music and on-screen text only, no voice-over');
} else {
  words = readJson(path.join(videoDir, 'audio', 'words.json'));
  if (!Array.isArray(words.words) || words.words.length === 0) die('audio/words.json: no "words"');
  copy(path.join(videoDir, 'audio', 'voice.wav'), path.join(out, 'audio', 'voice.wav'));
  copy(path.join(videoDir, 'audio', 'words.json'), path.join(out, 'audio', 'words.json'));
  const captionsSrc = path.join(videoDir, 'audio', 'captions.json');
  if (fs.existsSync(captionsSrc)) copy(captionsSrc, path.join(out, 'audio', 'captions.json'));
  else console.log('NOTE: audio/captions.json missing - captions are built from words.json');
}

const segments = readJson(path.join(videoDir, 'avatar', 'segments.json'), true) ?? [];
if (segments.length) copy(path.join(videoDir, 'avatar', 'segments.json'), path.join(out, 'avatar', 'segments.json'));
for (const s of segments) {
  if (!s.clip) die(`avatar/segments.json: segment ${s.id} has no "clip"`);
  copy(path.join(videoDir, s.clip), path.join(out, s.clip));
}

const storyboard = readJson(path.join(videoDir, 'storyboard', 'storyboard.json'), true);
if (storyboard) copy(path.join(videoDir, 'storyboard', 'storyboard.json'), path.join(out, 'storyboard', 'storyboard.json'));
else console.log('NOTE: storyboard/storyboard.json missing - no scenes, music or sfx');

copyDir(path.join(videoDir, 'assets'), path.join(out, 'assets'));
const assets = readJson(path.join(videoDir, 'assets', 'assets.json'), true) ?? [];
const assetFile = (idOrFile) => assets.find((a) => a.id === idOrFile)?.file ?? idOrFile;

// Check that every file the composition will request exists.
const needed = new Set();
if (storyboard?.music) needed.add(assetFile(storyboard.music.asset ?? storyboard.music.file));
for (const sc of storyboard?.scenes ?? []) {
  for (const sfx of sc.sfx ?? []) needed.add(assetFile(sfx.asset ?? sfx.file));
  for (const a of sc.assets ?? []) needed.add(assetFile(a));
  if (sc.media) {
    const m = sc.media.asset ?? sc.media.file;
    if (!m) die(`scene ${sc.id}: "media" without "asset" or "file"`);
    needed.add(assetFile(m));
  }
}
for (const fx of (storyboard?.scenes ?? []).flatMap((sc) => sc.effects ?? [])) {
  for (const a of [fx.asset, ...(fx.images ?? [])]) if (a) needed.add(assetFile(a));
}
if (storyboard?.cover?.image) needed.add(assetFile(storyboard.cover.image));
for (const rel of needed) {
  if (!rel) continue;
  if (!fs.existsSync(path.join(videoDir, rel))) die(`storyboard refers to "${rel}", not found in ${videoDir}`);
  copy(path.join(videoDir, rel), path.join(out, rel));
}

// Footage shorter than its scene leaves an empty frame at the end of the scene.
for (const sc of storyboard?.scenes ?? []) {
  const file = sc.media && assetFile(sc.media.asset ?? sc.media.file);
  if (!file || !/\.(mp4|mov|webm|m4v|mkv)$/i.test(file)) continue;
  const has = parseFloat(probe(path.join(videoDir, file))?.format?.duration) - (sc.media.trim ?? 0);
  if (has < sc.end - sc.start - 0.05) {
    console.log(`WARNING: scene ${sc.id} is ${(sc.end - sc.start).toFixed(2)} s, ${file} from "trim" lasts ${Math.max(0, has).toFixed(2)} s - ` +
      'the end of the scene is empty: take a longer piece, an earlier trim or a shorter scene');
  }
}
const idle = segments.filter((s) => storyboard?.scenes?.length && !storyboard.scenes.some((sc) => sc.avatar === s.id));
if (idle.length) console.log(`WARNING: no scene has "avatar": ${idle.map((s) => s.id).join(', ')} - these clips are not shown`);

// ---------- effects: face path and cut-out of the person (skill: scripts/mask.py) ----------
const tracks = [];
for (const sc of (storyboard?.scenes ?? []).filter((s) => s.effects?.length)) {
  const seg = segments.find((s) => s.id === sc.avatar);
  const file = path.join(videoDir, 'mask', `${sc.id}.json`);
  const hint = `run: python <skill>/scripts/mask.py --folder ${JSON.stringify(videoDir)}`;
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
  if (!t.cutout && probe(path.join(videoDir, seg.clip))?.streams?.[0]?.tags?.alpha_mode !== '1') {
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
  die(`brand.json not found above ${videoDir}; pass --brand <path>`);
};
const brandSrc = path.resolve(args.brand ?? findBrand());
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
  die(`@remotion/google-fonts not installed - run npm install first (${err.message})`);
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
fs.writeFileSync(path.join(brandOut, 'brand.json'), JSON.stringify(brand, null, 2) + '\n', 'utf8');
const fontsTs = `// Generated by scripts/sync-video.mjs from brand.json "fonts". Do not edit by hand.
// Only these font modules get into the bundle (importing every Google font by name
// through getAvailableFonts() makes each render bundle 1800+ chunks and run minutes longer).
import type {GoogleFont} from '@remotion/google-fonts';

export const FONT_LOADERS: Record<string, () => Promise<GoogleFont>> = {
${fontLines.join('\n')}
};
`;
const fontsFile = path.join(ROOT, 'src', 'lib', 'fonts.generated.ts');
if (!fs.existsSync(fontsFile) || fs.readFileSync(fontsFile, 'utf8') !== fontsTs) {
  fs.writeFileSync(fontsFile, fontsTs, 'utf8');
  console.log('Updated src/lib/fonts.generated.ts');
}

// ---------- meta: durations, clip sizes, loudness ----------
const meta = {voice_duration: null, clips: {}, lufs: {}, tracks, brand: brand.synced_from};
if (args.measure && hasFfmpeg()) {
  const pv = noVoice ? null : probe(path.join(out, 'audio', 'voice.wav'));
  meta.voice_duration = pv ? Math.round(parseFloat(pv.format.duration) * 1000) / 1000 : null;
  for (const s of segments) {
    const p = probe(path.join(out, s.clip));
    const v = p?.streams?.find((x) => x.codec_type === 'video');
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
  for (const sc of storyboard?.scenes ?? []) {
    if (sc.media && sc.media.volume_db !== undefined && sc.media.volume_db !== null) audioFiles.add(assetFile(sc.media.asset ?? sc.media.file));
  }
  if (storyboard?.music) audioFiles.add(assetFile(storyboard.music.asset ?? storyboard.music.file));
  for (const sc of storyboard?.scenes ?? []) for (const sfx of sc.sfx ?? []) audioFiles.add(assetFile(sfx.asset ?? sfx.file));
  for (const rel of audioFiles) {
    if (!rel) continue;
    const v = measureLufs(path.join(out, rel));
    if (v !== null) meta.lufs[rel] = v;
  }
  for (const name of brandSounds) {
    const v = measureLufs(path.join(brandOut, name));
    if (v !== null) meta.lufs[`${BRAND_DIR}/${name}`] = v;
  }
} else if (args.measure) {
  console.log('NOTE: ffmpeg/ffprobe not found - meta.json without loudness and clip sizes');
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
const registry = readJson(regFile, true) ?? [];
if (!registry.some((e) => e.id === videoId)) {
  registry.push(topic ? {id: videoId, topic} : {id: videoId});
  fs.writeFileSync(regFile, JSON.stringify(registry, null, 2) + '\n', 'utf8');
  console.log(`Registered in videos.json: ${videoId}`);
}

const rel = path.relative(ROOT, videoDir).split(path.sep).join('/');
console.log(`Synced ${videoId}: ${copied} copied, ${skipped} unchanged, ${removed} stale removed.`);
console.log(`Voice ${meta.voice_duration ?? '?'} s, words ${words.words.length}, avatar clips ${segments.length}, scenes ${storyboard?.scenes?.length ?? 0}.`);
console.log(`Fonts (cyrillic OK, weights): ${fontNotes.join(', ')}`);
if (Object.keys(meta.lufs).length) console.log(`Loudness, LUFS: ${JSON.stringify(meta.lufs)}`);
console.log(`
Composition: ${compId}   cover: ${compId}-cover
  npm run studio
  npm run render:test  -- ${compId} "${rel}/out/test_v1.mp4"
  npm run render       -- ${compId} "${rel}/out/render_v1.mp4"
  npm run render:draft -- ${compId} "${rel}/out/draft_v1.mp4"
  npm run cover        -- ${compId}-cover "${rel}/out/cover_v1.png"
  npm run loudnorm     -- "${rel}/out/render_v1.mp4" "${rel}/out/final_v1.mp4"`);
