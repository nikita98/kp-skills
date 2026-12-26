#!/usr/bin/env node
// `remotion render` / `remotion still` on the GPU, with a fallback to the default mode (util.mjs, remotion()).
// A full render also records its mode and timeline for patch.mjs.
//
//   node scripts/render.mjs render|still <remotion arguments>        used by render.py of the skill
import {remotion, saveRenderRecord} from './util.mjs';

const args = process.argv.slice(2);
const gl = remotion(args);
const full = args[0] === 'render' && !args.some((a) => /^--(frames|scale)=/.test(a));
if (full) saveRenderRecord(args[1], gl);
