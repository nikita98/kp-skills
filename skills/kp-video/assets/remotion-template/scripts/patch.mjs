#!/usr/bin/env node
// Re-renders scenes (or a time range) and splices it into an already rendered video.
// Only frames between the nearest keyframes around each scene are drawn again; the rest
// of the picture and the sound are copied without re-encoding.
//
//   node scripts/patch.mjs <composition-id> <video.mp4> <output.mp4> --scene <id> [--scene <id2>,...]
//   node scripts/patch.mjs <composition-id> <video.mp4> <output.mp4> --from <sec> --to <sec>
//   options: [--crf 18] (must match the base render), [--margin 15] frames around the range, [--concurrency N]
//
// Times (--from/--to and scene start/end) are on the voice timeline, as in storyboard.json;
// a brand intro, if enabled, is added automatically.
// The pieces are drawn in the mode of the last full render (GPU or not, .render-modes.json); --gl=<mode> sets it by hand.
// Use it when the timeline is unchanged: scene code, texts, positions, colors inside a range.
// Changed scene times, words, captions or brand -> full render (checked against .render-modes.json). Changed sound -> remix.mjs afterwards.
import fs from 'node:fs';
import path from 'node:path';
import {ROOT, countFrames, die, ffmpeg, ffprobe, parseArgs, registryEntry, remotion, renderRecord, timelineHash, tmpDirNear} from './util.mjs';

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
const entry = registryEntry(comp);
if (!entry) die(`composition "${comp}" not in videos.json; run npm run sync first`);
const pub = path.join(ROOT, 'public', entry.id);
const storyboard = readJson(path.join(pub, 'storyboard', 'storyboard.json'));
const fps = storyboard.fps ?? 30;
const brandFile = path.join(ROOT, 'public', '_brand', 'brand.json');
const intro = {...(fs.existsSync(brandFile) ? readJson(brandFile).kit?.intro : {}), ...entry.kit?.intro};
const last = renderRecord(comp);
if (last.timeline && last.timeline !== timelineHash(comp)) {
  die('scene times, words, captions or the brand changed since the last full render - use a full render');
}
const introFrames = intro.enabled ? Math.round((intro.duration ?? 1.0) * fps) : 0;

let spans; // [[from, to]] in seconds, one per scene
if (opts.scene) {
  const ids = String(opts.scene).split(',').map((s) => s.trim());
  const scenes = ids.map((id) => storyboard.scenes.find((s) => s.id === id) ?? die(`scene "${id}" not in storyboard`));
  spans = scenes.map((s) => [s.start, s.end]);
} else {
  spans = [[parseFloat(opts.from), parseFloat(opts.to)]];
}
if (!spans.every(([x, y]) => y > x)) die('empty range');

const total = countFrames(video);
{
  const [w, h, rate] = ffprobe(['-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate', '-of', 'csv=p=0', video]).trim().split(',');
  const [n, d] = rate.split('/').map(Number);
  if (w !== '1080' || h !== '1920' || Math.abs(n / (d || 1) - fps) > 0.01) {
    die(`${path.basename(video)} is ${w}x${h}, ${rate} fps - patch needs a full-size render of this composition (1080x1920, ${fps} fps)`);
  }
}

// Keyframes of the base video, as frame numbers.
const keys = ffprobe(['-select_streams', 'v:0', '-skip_frame', 'nokey', '-show_entries', 'frame=pts_time', '-of', 'csv=p=0', video])
  .split(/\r?\n/)
  .filter(Boolean)
  .map((t) => Math.round(parseFloat(t) * fps));
const ranges = []; // [k1, k2) on keyframes; touching ranges are merged
for (const [x, y] of spans.sort((p, q) => p[0] - q[0])) {
  const a = Math.max(0, introFrames + Math.round(x * fps) - margin);
  const b = Math.min(total, introFrames + Math.round(y * fps) + margin); // exclusive
  const k1 = Math.max(...keys.filter((k) => k <= a));
  const k2 = keys.find((k) => k >= b) ?? total;
  const prev = ranges[ranges.length - 1];
  if (prev && k1 <= prev[1]) prev[1] = Math.max(prev[1], k2);
  else ranges.push([k1, k2]);
}
const drawn = ranges.reduce((s, [x, y]) => s + y - x, 0);
console.log(`Re-rendering frames ${ranges.map(([x, y]) => `${x}-${y - 1}`).join(', ')} (${drawn} of ${total})`);

const t0 = Date.now();
const tmp = tmpDirNear(output, 'patch');
process.on('exit', () => fs.rmSync(tmp, {recursive: true, force: true}));

// 1. New picture for every range, in the mode of the base render.
const base = last.gl ?? 'default';
let gl = opts.gl ?? base;
const mids = ranges.map(([k1, k2], i) => {
  const mid = path.join(tmp, `mid${i}.mp4`);
  const args = ['render', comp, mid, `--frames=${k1}-${k2 - 1}`, '--codec=h264', `--crf=${crf}`, '--muted', '--log=warn', ...(opts.concurrency ? [`--concurrency=${opts.concurrency}`] : []), ...(opts.gl ? [`--gl=${opts.gl}`] : [])];
  gl = remotion(args, {gl});
  if (countFrames(mid) !== k2 - k1) die(`rendered ${countFrames(mid)} frames, expected ${k2 - k1}`);
  return mid;
});
if (!opts.gl && gl !== base) console.log('WARNING: the base was drawn on the GPU, the patch was not - look at the joins; visible - full render.');

// 2. Cut the base picture at the keyframes (stream copy, exact because cuts are on keyframes).
const cuts = ranges.flat().filter((k) => k > 0 && k < total);
if (cuts.length) {
  ffmpeg([
    '-i', video, '-map', '0:v:0', '-c', 'copy',
    '-f', 'segment', '-segment_frames', cuts.join(','), '-reset_timestamps', '1',
    path.join(tmp, 'seg%02d.mp4'),
  ]);
}
// seg<i> starts at bounds[i]; a piece that starts a range is replaced with its new picture.
const seg = (i) => path.join(tmp, `seg${String(i).padStart(2, '0')}.mp4`);
const parts = [0, ...cuts].map((start, i) => {
  const r = ranges.findIndex(([k1]) => k1 === start);
  return r >= 0 ? mids[r] : seg(i);
});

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
