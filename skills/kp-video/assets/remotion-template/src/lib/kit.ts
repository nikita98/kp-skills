// Brand kit defaults and helpers. brand.json "kit" overrides these values,
// a registry entry in videos.json ("kit") overrides brand.json per video.
import type {Brand, Kit} from '../types';

// Two areas. Text, numbers, captions, a logo to read - inside SAFE_BOX: the apps cover the rest with their interface.
// Objects, photos, shapes, large charts, the person's body - FRAME_BOX, the whole frame, and may run past its edges:
// graphics squeezed into SAFE_BOX leave the lower third of the frame empty.
/** @brief */
export const SAFE = {left: 70, right: 180, top: 250, bottom: 670} as const;
export const WIDTH = 1080;
export const HEIGHT = 1920;
/** @brief */
export const SAFE_BOX = {
  left: SAFE.left,
  top: SAFE.top,
  width: WIDTH - SAFE.left - SAFE.right, // 830
  height: HEIGHT - SAFE.top - SAFE.bottom, // 1000
};
/** @brief */
export const FRAME_BOX = {left: 0, top: 0, width: WIDTH, height: HEIGHT};

export const KIT_DEFAULTS: Required<Kit> = {
  captions: {
    enabled: true,
    font: 'display',
    weight: 700,
    size: 84,
    uppercase: true,
    color: 'light',
    highlight: 'accent',
    stroke: 'bg',
    stroke_px: 10,
    bottom_px: 40,
    bottom_layout: 'seam',
    combine_ms: 800,
    hold_ms: 600,
  },
  intro: {
    enabled: false,
    duration: 1.0,
    title: '',
    subtitle: '',
    logo: true,
    bg: 'bg',
    color: 'light',
    sfx: null,
  },
  outro: {
    enabled: false,
    duration: 2.0,
    title: '',
    subtitle: '',
    logo: true,
    bg: 'bg',
    color: 'light',
    sfx: null,
  },
  author_tag: {
    enabled: false,
    name: '',
    role: '',
    from: 0.5,
    duration: 3.5,
    position: 'top',
    bg: 'primary',
    color: 'light',
    accent: 'accent',
  },
  transition: {
    enabled: true,
    duration: 0.5,
    colors: ['accent', 'primary', 'bg'],
    sfx: null,
    gain_db: -10,
  },
  avatar: {
    zoom: 1,
    focus_x: 0.5,
    focus_y: 0.35,
    layout: 'full',
    circle_px: 560,
    border: 'light',
  },
};

type AnyObj = Record<string, unknown>;

const isObj = (v: unknown): v is AnyObj =>
  typeof v === 'object' && v !== null && !Array.isArray(v);

// Merge kit sections one level deep: defaults <- brand.kit <- per-video kit.
export const mergeKit = (...kits: (Kit | undefined)[]): Required<Kit> => {
  const out: AnyObj = {};
  for (const key of Object.keys(KIT_DEFAULTS)) {
    out[key] = {...(KIT_DEFAULTS as AnyObj)[key] as AnyObj};
  }
  for (const kit of kits) {
    if (!isObj(kit)) continue;
    for (const [key, value] of Object.entries(kit)) {
      if (!isObj(value)) continue;
      out[key] = {...(isObj(out[key]) ? out[key] : {}), ...value};
    }
  }
  return out as Required<Kit>;
};

// Palette role name ("accent") or any CSS color.
export const color = (brand: Brand, value: string | undefined, fallback = 'light'): string => {
  const v = value ?? fallback;
  return brand.palette[v] ?? v;
};

/** @brief "#RRGGBB" + opacity -> rgba(); other CSS colors fall back to black with that opacity */
export const withAlpha = (css: string, a: number): string => {
  const m = /^#([0-9a-f]{6})$/i.exec(css.trim());
  if (!m) return `rgba(0, 0, 0, ${a})`;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};

export const dbToGain = (db: number): number => Math.pow(10, db / 20);
