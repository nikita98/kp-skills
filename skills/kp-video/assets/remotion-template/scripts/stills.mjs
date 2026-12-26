#!/usr/bin/env node
// Chosen frames of a composition as pictures: one bundle and one browser for all of them, `remotion still` starts both
// again for every frame. On the GPU, once more without it if the browser fails, as util.mjs does for `remotion render`.
//
//   node scripts/stills.mjs <composition-id> <folder> --frames=12,96,180 [--scale=0.5] [--grid]        used by render.py look
//   -> <folder>/12.png, … and the line "LAST <number of the last frame>"; frames after it are left out
//   --grid: with the zones of text
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import {ROOT, parseArgs} from './util.mjs';

// require, not import: the CLI gets the same copy of the renderer and recognises its errors
const require = createRequire(import.meta.url);
const {bundle} = require('@remotion/bundler');
const {CliInternals} = require('@remotion/cli');
const {ensureBrowser, openBrowser, RenderInternals, renderStill, selectComposition} = require('@remotion/renderer');

const TABS = 2; // more of them did not make 12 frames faster on 4 cores, and each one takes memory
const {opts, positional} = parseArgs(process.argv.slice(2), ['grid']);
const [id, dir] = positional;
const inputProps = opts.grid ? {showSafeZone: true} : {};

const draw = async (serveUrl, gl) => {
  const chromiumOptions = {gl};
  const browser = await openBrowser('chrome', {chromiumOptions});
  try {
    const common = {serveUrl, inputProps, chromiumOptions, puppeteerInstance: browser, logLevel: 'warn'};
    const composition = await selectComposition({...common, id});
    const last = composition.durationInFrames - 1;
    const queue = [...new Set(opts.frames.split(',').map(Number))].filter((n) => n >= 0 && n <= last);
    const tab = async () => {
      for (let frame = queue.shift(); frame !== undefined; frame = queue.shift()) {
        await renderStill({...common, composition, frame, scale: Number(opts.scale ?? 1), imageFormat: 'png', output: path.join(dir, `${frame}.png`)});
      }
    };
    await Promise.all(Array.from({length: TABS}, tab));
    console.log(`LAST ${last}`);
  } finally {
    await browser.close({silent: true});
  }
};

let folder;
let server;
let code = 0;
try {
  await ensureBrowser({logLevel: 'warn'});
  folder = await bundle({entryPoint: path.join(ROOT, 'src', 'index.ts'), publicDir: path.join(ROOT, 'public'), rootDir: ROOT});
  // One server for all frames, alive until the error is printed: the source map in it leads to the line of the scene.
  server = await RenderInternals.prepareServer({
    webpackConfigOrServeUrl: folder, remotionRoot: ROOT, port: null, forceIPv4: false, logLevel: 'warn', indent: false, sampleRate: 48000,
    offthreadVideoThreads: RenderInternals.DEFAULT_RENDER_FRAMES_OFFTHREAD_VIDEO_THREADS, offthreadVideoCacheSizeInBytes: null, binariesDirectory: null,
  });
  try {
    await draw(server.serveUrl, 'angle');
  } catch (err) {
    if (err instanceof RenderInternals.SymbolicateableError) throw err; // the code of a scene, not the GPU
    console.log('NOTE: the frames with the GPU (--gl=angle) failed, trying once more without it.');
    await draw(server.serveUrl, null);
  }
} catch (err) {
  await CliInternals.printError(err, 'info');
  code = 1;
}
await server?.closeServer(true);
if (folder) fs.rmSync(folder, {recursive: true, force: true}); // made by bundle() in the temporary folder
process.exit(code);
