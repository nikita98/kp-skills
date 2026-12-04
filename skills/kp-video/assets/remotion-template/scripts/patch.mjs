#!/usr/bin/env node
// Re-renders one scene (or a time range) and splices it into an already rendered video.
// Only frames between the nearest keyframes around the range are drawn again; the rest
// of the picture and the sound are copied without re-encoding.
//
//   node scripts/patch.mjs <composition-id> <video.mp4> <output.mp4> --scene <id> [--scene <id2>,...]
//   node scripts/patch.mjs <composition-id> <video.mp4> <output.mp4> --from <sec> --to <sec>
//   options: [--crf 18] (must match the base render), [--margin 15] frames around the range, [--concurrency N]
//
// Times (--from/--to and scene start/end) are on the voice timeline, as in storyboard.json;
// a brand intro, if enabled, is added automatically.
// Use it when the timeline is unchanged: scene code, texts, positions, colors inside a range.
// Changed scene times, words or kit -> full render. Changed sound -> remix.mjs afterwards.
import fs from 'node:fs';
import path from 'node:path';
import {ROOT, countFrames, die, ffmpeg, ffprobe, parseArgs, remotion, tmpDirNear} from './util.mjs';

const {opts, positional} = parseArgs(process.argv.slice(2), ['help']);
const usage =
  'Usage: node scripts/patch.mjs <composition-id> <video.mp4> <output.mp4> (--scene <id>[,<id>] | --from <sec> --to <sec>) [--crf 18] [--margin 15]';
if (opts.help || positional.length !== 3 || (!opts.scene && (opts.from === undefined || opts.to === undefined))) {
  console.log(usage);
  process.exit(opts.help ? 0 : 1);
}
const [comp, videoArg, outArg] = positional;
const video = path.resolve(videoArg);
const output = path.resolve(outArg);
if (!fs.existsSync(video)) die(`not found: ${video}`);
if (video === output) die('output must differ from the input video');
const crf = opts.crf ?? '18';
const margin = parseInt(opts.margin ?? '15', 10);

// Composition id -> video id (registered by sync in videos.json).
const readJson = (p) => JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, ''));
const videos = readJson(path.join(ROOT, 'videos.json'));
const entry = videos.find((v) => v.id.replace(/_/g, '-') === comp || v.id === comp);
if (!entry) die(`composition "${comp}" not in videos.json; run npm run sync first`);
const pub = path.join(ROOT, 'public', entry.id);
const storyboard = readJson(path.join(pub, 'storyboard', 'storyboard.json'));
const fps = storyboard.fps ?? 30;
const brandFile = path.join(ROOT, 'public', '_brand', 'brand.json');
const intro = fs.existsSync(brandFile) ? readJson(brandFile).kit?.intro ?? {} : {};
const introFrames = intro.enabled ? Math.round((intro.duration ?? 1.0) * fps) : 0;

let fromSec;
let toSec;
if (opts.scene) {
  const ids = String(opts.scene).split(',').map((s) => s.trim());
  const scenes = ids.map((id) => storyboard.scenes.find((s) => s.id === id) ?? die(`scene "${id}" not in storyboard`));
  fromSec = Math.min(...scenes.map((s) => s.start));
  toSec = Math.max(...scenes.map((s) => s.end));
} else {
  fromSec = parseFloat(opts.from);
  toSec = parseFloat(opts.to);
}
if (!(toSec > fromSec)) die('empty range');

const total = countFrames(video);
const a = Math.max(0, introFrames + Math.round(fromSec * fps) - margin);
const b = Math.min(total, introFrames + Math.round(toSec * fps) + margin); // exclusive

// Keyframes of the base video, as frame numbers.
const keys = ffprobe(['-select_streams', 'v:0', '-skip_frame', 'nokey', '-show_entries', 'frame=pts_time', '-of', 'csv=p=0', video])
  .split(/\r?\n/)
  .filter(Boolean)
  .map((t) => Math.round(parseFloat(t) * fps));
const k1 = Math.max(...keys.filter((k) => k <= a));
const k2 = keys.find((k) => k >= b) ?? total;
console.log(`Range ${fromSec}-${toSec} s -> frames ${a}-${b - 1}; re-rendering frames ${k1}-${k2 - 1} (${k2 - k1} of ${total})`);

const t0 = Date.now();
const tmp = tmpDirNear(output, 'patch');
process.on('exit', () => fs.rmSync(tmp, {recursive: true, force: true}));

// 1. New picture for [k1, k2).
const mid = path.join(tmp, 'mid.mp4');
remotion(['render', comp, mid, `--frames=${k1}-${k2 - 1}`, '--codec=h264', `--crf=${crf}`, '--muted', '--log=warn', ...(opts.concurrency ? [`--concurrency=${opts.concurrency}`] : [])]);
if (countFrames(mid) !== k2 - k1) die(`rendered ${countFrames(mid)} frames, expected ${k2 - k1}`);

// 2. Cut the base picture at the keyframes (stream copy, exact because cuts are on keyframes).
const cuts = [k1, k2].filter((k) => k > 0 && k < total);
if (cuts.length) {
  ffmpeg([
    '-i', video, '-map', '0:v:0', '-c', 'copy',
    '-f', 'segment', '-segment_frames', cuts.join(','), '-reset_timestamps', '1',
    path.join(tmp, 'seg%02d.mp4'),
  ]);
}
// Segments: [0,k1) if k1 > 0, [k1,k2), [k2,end) if k2 < total; the last one is seg<cuts.length>.
const seg = (i) => path.join(tmp, `seg${String(i).padStart(2, '0')}.mp4`);
const parts = [];
if (k1 > 0) parts.push(seg(0));
parts.push(mid);
if (k2 < total) parts.push(seg(cuts.length));

// 3. Concatenate and put the original sound back.
const list = path.join(tmp, 'list.txt');
fs.writeFileSync(list, parts.map((p) => `file '${p.replace(/\\/g, '/').replace(/'/g, "'\\''")}'`).join('\n') + '\n');
fs.mkdirSync(path.dirname(output), {recursive: true});
ffmpeg([
  '-y', '-f', 'concat', '-safe', '0', '-i', list, '-i', video,
  '-map', '0:v:0', '-map', '1:a?', '-c', 'copy', '-movflags', '+faststart', output,
]);

// 4. Checks: same frame count, decodes without errors.
const outFrames = countFrames(output);
if (outFrames !== total) die(`frame count ${outFrames}, expected ${total}`);
const errs = ffmpeg(['-v', 'error', '-i', output, '-map', '0:v:0', '-f', 'null', '-']).trim();
if (errs) die(`decode errors in the output:\n${errs.split('\n').slice(0, 10).join('\n')}`);
console.log(`Saved:  ${output}`);
console.log(`Patch done in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
