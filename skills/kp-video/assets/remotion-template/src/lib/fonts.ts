// Loads brand fonts by name from brand.json through @remotion/google-fonts.
// scripts/sync-video.mjs resolves the names in brand.json "fonts" (any Google Fonts family,
// must have a cyrillic subset) and writes their imports to fonts.generated.ts.
// Font files come from fonts.gstatic.com: internet is needed for studio and render.
import {useEffect, useState} from 'react';
import {cancelRender, continueRender, delayRender} from 'remotion';
import {brandFile} from './paths';
import type {Brand, FontRole} from '../types';
import {FONT_LOADERS} from './fonts.generated';

const DEFAULT_WEIGHTS: Record<FontRole, string[]> = {
  display: ['400', '500', '700'],
  hand: ['400', '700'],
  body: ['400', '600', '800'],
  mono: ['400', '700'],
};

const FALLBACK: Record<FontRole, string> = {
  display: 'Arial Narrow, Arial, sans-serif',
  hand: 'cursive',
  body: 'Arial, sans-serif',
  mono: 'Consolas, monospace',
};

export type FontStack = Record<FontRole, string>;

const norm = (s: string) => s.toLowerCase().replace(/[\s_-]+/g, '');

const cache = new Map<string, Promise<string>>();

export const loadGoogleFont = (name: string, weights: string[]): Promise<string> => {
  const key = `${name}|${weights.join(',')}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const p = (async () => {
    const family = Object.keys(FONT_LOADERS).find((k) => norm(k) === norm(name));
    if (!family) {
      throw new Error(`Font "${name}" from brand.json is not in src/lib/fonts.generated.ts. Run render.py sync of the skill`);
    }
    const font = await FONT_LOADERS[family]();
    const info = font.getInfo();
    if (!info.subsets.includes('cyrillic')) {
      throw new Error(`Font "${info.fontFamily}" has no cyrillic subset (subsets: ${info.subsets.join(', ')}). Pick another font in brand.json.`);
    }
    const available = Object.keys(info.fonts.normal ?? {});
    let use = weights.filter((w) => available.includes(w));
    if (use.length === 0) use = available.slice(0, 1);
    const subsets = ['cyrillic', 'latin', 'latin-ext'].filter((s) => info.subsets.includes(s));
    // latin-ext: the ruble sign
    const loaded = font.loadFont('normal', {weights: use, subsets, ignoreTooManyRequestsWarning: true});
    await loaded.waitUntilDone();
    return loaded.fontFamily;
  })();
  cache.set(key, p);
  return p;
};

// Own font file from brand.json "font_files" (copied to public/_brand/ by sync).
export const loadFontFile = (name: string, file: string): Promise<string> => {
  const key = `file|${name}|${file}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const p = (async () => {
    const face = new FontFace(name, `url("${brandFile(file)}")`);
    await face.load();
    document.fonts.add(face);
    return name;
  })();
  cache.set(key, p);
  return p;
};

// `families`: names the fonts are registered under; the package names a few differently from Google
// ("M PLUS Rounded 1c" is "M PLUS Rounded Onec"), so the name from brand.json is not enough.
const stackFor = (families: Partial<Record<FontRole, string>>): FontStack => {
  const out = {} as FontStack;
  for (const role of Object.keys(FALLBACK) as FontRole[]) {
    const name = families[role];
    out[role] = name ? `"${name}", ${FALLBACK[role]}` : FALLBACK[role];
  }
  return out;
};

// Blocks rendering until all brand fonts are loaded; returns CSS font-family stacks, null while loading
// (text is measured during render, so nothing may be mounted with a fallback font).
export const useBrandFonts = (brand: Brand | undefined): FontStack | null => {
  const [stack, setStack] = useState<FontStack | null>(null);
  const [handle] = useState(() => delayRender('Loading brand fonts', {timeoutInMilliseconds: 60000}));
  useEffect(() => {
    if (!brand) {
      setStack(stackFor({}));
      return;
    }
    const jobs = (Object.keys(FALLBACK) as FontRole[])
      .filter((role) => brand.fonts?.[role])
      .map(async (role) => [
        role,
        await (brand.font_files?.[role]
          ? loadFontFile(brand.fonts[role], brand.font_files[role] as string)
          : loadGoogleFont(brand.fonts[role], brand.font_weights?.[role] ?? DEFAULT_WEIGHTS[role])),
      ] as const);
    Promise.all(jobs)
      .then((loaded) => setStack(stackFor(Object.fromEntries(loaded))))
      .catch((err) => cancelRender(err));
  }, [brand]);
  // Released after the tree with the loaded fonts is mounted.
  useEffect(() => {
    if (stack) continueRender(handle);
  }, [stack, handle]);
  return stack;
};
