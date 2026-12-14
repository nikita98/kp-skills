// Library of ready-made effects: storyboard scene "effects": [{"name": "punch-in", "at_word": 4}].
// Parameters, when to use which and the marks (on the person / in graphics): kp-video assets/effects/library.json.
// An effect that works without the person asks core.ts personIn / freeBand where to stand.
// To add one to the skill: a file here, a line in BUILT_IN, a card in library.json, a preview; with Behind or cut - also
// "cutout" in the card and BEHIND in scripts/sync-video.mjs. scripts/test_effects.py compares the lists.
// The user's own: references/effects-add.md.
import type {EffectDef} from './core';
import {Checklist} from './Checklist';
import {Comment} from './Comment';
import {Frame} from './Frame';
import {Graph} from './Graph';
import {Orbit} from './Orbit';
import {Phone} from './Phone';
import {Picture, Sticker} from './Picture';
import {PunchIn} from './PunchIn';
import {Screenshot} from './Screenshot';
import {TextBehind} from './TextBehind';
import {Title} from './Title';
import {USER_EFFECTS} from './user';

export const BUILT_IN: Record<string, EffectDef> = {
  'punch-in': PunchIn,
  'text-behind': TextBehind,
  title: Title,
  graph: Graph,
  checklist: Checklist,
  phone: Phone,
  orbit: Orbit,
  comment: Comment,
  frame: Frame,
  sticker: Sticker,
  picture: Picture,
  screenshot: Screenshot,
};

// The user's own effects of this computer (~/.kp-video/effects), copied here by `npm run sync` when a storyboard uses them.
export const EFFECTS: Record<string, EffectDef> = {...BUILT_IN, ...USER_EFFECTS};
