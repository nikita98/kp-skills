#!/usr/bin/env node
// `remotion render` / `remotion still` on the GPU, with a fallback to the default mode (util.mjs, remotion()).
// A full render also records its mode and timeline for patch.mjs.
//
//   node scripts/render.mjs render|still <remotion arguments>        used by the npm scripts
//   own mode instead of angle: --gl=<mode>, no fallback then
import {parseArgs, remotion, saveRenderRecord} from './util.mjs';

const args = process.argv.slice(2);
const gl = remotion(args);
const {opts, positional} = parseArgs(args, ['muted', 'overwrite', 'quiet']);
const full = args[0] === 'render' && opts.frames === undefined && opts.scale === undefined;
if (full && positional[1]) saveRenderRecord(positional[1], gl);
