// What can stand behind the person: storyboard scene "effects": [{"name": "text-behind", "text": "СЛОВО", "at_word": 4}].
// Parameters and when to use: kp-video references/effects.md; the check of a storyboard: scripts/effects.py.
import type {BehindEffect} from './core';
import {Picture} from './Picture';
import {TextBehind} from './TextBehind';

export const EFFECTS: Record<string, BehindEffect> = {
  'text-behind': TextBehind,
  picture: Picture,
};
