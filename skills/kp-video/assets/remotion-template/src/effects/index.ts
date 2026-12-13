// Library of ready-made effects: storyboard scene "effects": [{"name": "punch-in", "at_word": 4}].
// Parameters and when to use which: kp-video references/effects.md.
// To add one: a file here, a line in EFFECTS, a section in effects.md, a line in EFFECTS of scripts/effects.py; with Behind -
// also BEHIND there and the check in scripts/sync-video.mjs.
import type {EffectDef} from './core';
import {Checklist} from './Checklist';
import {Comment} from './Comment';
import {Graph} from './Graph';
import {Orbit} from './Orbit';
import {Phone} from './Phone';
import {PunchIn} from './PunchIn';
import {TextBehind} from './TextBehind';
import {Title} from './Title';

export const EFFECTS: Record<string, EffectDef> = {
  'punch-in': PunchIn,
  'text-behind': TextBehind,
  title: Title,
  graph: Graph,
  checklist: Checklist,
  phone: Phone,
  orbit: Orbit,
  comment: Comment,
};
