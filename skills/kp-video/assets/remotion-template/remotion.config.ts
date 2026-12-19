// Remotion CLI config: applies to `remotion studio`, `render` and `still`.
// https://www.remotion.dev/docs/config
import {Config} from '@remotion/cli/config';

Config.setEntryPoint('./src/index.ts');
// JPEG frames are faster than PNG; PNG is only needed for transparent output.
Config.setVideoImageFormat('jpeg');
Config.setJpegQuality(90);
Config.setOverwriteOutput(true);
Config.setPixelFormat('yuv420p');
// Without it the H.264 stream is flagged full range (ffprobe: yuvj420p, color_range=pc);
// bt709 gives yuv420p, tv range, bt709 tags.
Config.setColorSpace('bt709');
// A keyframe at least every 2 s at 30 fps: scripts/patch.mjs re-renders only the frames
// between keyframes around an edited scene, so shorter GOPs mean shorter patches.
Config.setGopSize(60);
// The GPU (--gl=angle) is switched on in scripts/util.mjs, not here: a flag can be dropped for a second
// try when angle does not start, and --gl overrides this file anyway.
