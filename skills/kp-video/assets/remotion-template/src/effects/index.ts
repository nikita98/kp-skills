// Library of ready-made effects: storyboard scene "effects": [{"name": "punch-in", "at_word": 4}].
// Parameters, when to use which and the marks (on the person / in graphics): kp-video references/effects.md.
// An effect that works without the person asks core.ts personIn / freeBand where to stand.
// To add one: a file here, a line in EFFECTS, a section in effects.md, a line in EFFECTS of scripts/effects.py with its marks; with
// Behind - also BEHIND there and the check in scripts/sync-video.mjs. scripts/test_effects.py compares the lists.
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
