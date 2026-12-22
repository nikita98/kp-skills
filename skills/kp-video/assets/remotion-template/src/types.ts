// Data formats of the video folder (see kp-video references/formats.md).
// Times are seconds from the start of audio/voice.wav.

export type Word = {i: number; text: string; start: number; end: number};

export type WordsFile = {
  source?: string;
  duration?: number | null;
  words: Word[];
};

// Caption from @remotion/captions (audio/captions.json).
export type CaptionItem = {
  text: string;
  startMs: number;
  endMs: number;
  timestampMs: number | null;
  confidence: number | null;
};

// background: person full frame behind the scene graphics (scene Front on top), dimmed by kit.avatar.background_dim
export type AvatarLayout = 'full' | 'bottom' | 'circle' | 'card' | 'background' | 'hidden';

export type Segment = {
  id: string;
  start: number;
  end: number;
  duration: number;
  clip: string; // relative to the video folder, e.g. "avatar/v1.webm" or "self/take_v1.mp4"
  trim?: number; // seconds into the clip where the segment starts (own recording: = start); absent - from 0
  clip_duration?: number;
  text?: string;
};

export type OnScreen = {text: string; at_word?: number; at?: number};

export type Sfx = {asset?: string; file?: string; at: number; gain_db?: number};

// Real photo or video of a scene (scenes/Footage.tsx): user's shots, photos and video fragments from the internet.
export type Media = {
  asset?: string;
  file?: string;
  trim?: number;
  fit?: 'cover' | 'contain';
  focus_x?: number;
  focus_y?: number;
  zoom?: number;
  volume_db?: number | null;
};

// A word or a picture behind the person (src/effects, kp-video references/effects.md). Starts at a word or a second
// (default: scene start) and lasts until to_word / to (default: scene end). Other fields are its own parameters.
export type Effect = {
  name: string;
  at_word?: number;
  at?: number;
  to_word?: number;
  to?: number;
  [param: string]: unknown;
};

// mask/<scene id>.json (scripts/mask.py): face and head top per frame from the scene start, shares of the clip frame.
export type Track = {
  clip: string;
  frames: number;
  cutout: string | null; // the person with alpha, "mask/<scene id>.webm"; null - not needed
  face: [number, number, number][]; // center x, center y (share of height), width (share of width)
  top: number[];
};

export type Scene = {
  id: string;
  start: number;
  end: number;
  phrase?: string;
  shot?: string;
  avatar?: string | null;
  avatar_layout?: AvatarLayout;
  media?: Media;
  effects?: Effect[];
  layout?: string;
  assets?: string[];
  // for the editor, not rendered: what the scene means, what is in the frame, what happens on which word
  idea?: string;
  composition?: string;
  beats?: {at_word?: number; at?: number; do: string}[];
  transition_in?: string;
  on_screen?: OnScreen[];
  sfx?: Sfx[];
  captions?: boolean;
  captions_plate?: boolean;
  notes?: string;
};

export type MusicSpec = {
  asset?: string;
  file?: string;
  under_speech_db?: number;
  pause_db?: number;
  fade_ms?: number;
  loop?: boolean;
};

export type CoverSpec = {
  text?: string;
  avatar?: string;
  at?: number;
  image?: string;
  zoom?: number;
  shade?: number;
};

export type Storyboard = {
  fps?: number;
  // "none": no voice-over, music and on-screen text only (no audio/voice.wav, no words.json);
  // the video lasts until the end of the last scene.
  voice?: 'none' | null;
  size?: [number, number];
  scenes: Scene[];
  music?: MusicSpec | null;
  cover?: CoverSpec | null;
};

export type Asset = {
  id: string;
  file: string;
  kind?: string;
  source?: string;
};

// ---------- brand.json ----------

export type FontRole = 'display' | 'hand' | 'body' | 'mono';

export type Palette = Record<string, string> & {
  bg: string;
  primary: string;
  secondary: string;
  light: string;
  accent: string;
};

// Colors in the kit are palette role names ("accent") or CSS colors ("#FF496C").
export type KitCaptions = {
  enabled?: boolean;
  font?: FontRole;
  weight?: number;
  size?: number;
  uppercase?: boolean;
  color?: string;
  highlight?: string;
  stroke?: string;
  stroke_px?: number;
  bottom_px?: number; // distance from the bottom edge of the safe zone
  // avatar layout "bottom": seam - centered on the top edge of the avatar window (default),
  // above - right above the window, inside - as in other layouts (bottom_px)
  bottom_layout?: 'seam' | 'above' | 'inside';
  combine_ms?: number;
  hold_ms?: number;
};

export type KitIntro = {
  enabled?: boolean;
  duration?: number;
  title?: string;
  subtitle?: string;
  logo?: boolean;
  bg?: string;
  color?: string;
  sfx?: string | null;
};

export type KitOutro = KitIntro;

export type KitAuthorTag = {
  enabled?: boolean;
  name?: string;
  role?: string;
  from?: number;
  duration?: number;
  position?: 'top' | 'bottom';
  bg?: string;
  color?: string;
  accent?: string;
};

export type KitTransition = {
  enabled?: boolean;
  duration?: number;
  colors?: string[];
  sfx?: string | null;
  gain_db?: number;
};

export type KitAvatar = {
  zoom?: number;
  focus_x?: number;
  focus_y?: number;
  layout?: AvatarLayout;
  circle_px?: number;
  border?: string;
  background_dim?: number; // layout "background": 0..1 darkening over the person, default 0.45
  background_blur?: number; // layout "background": blur in px, default 0
};

export type Kit = {
  captions?: KitCaptions;
  intro?: KitIntro;
  outro?: KitOutro;
  author_tag?: KitAuthorTag;
  transition?: KitTransition;
  avatar?: KitAvatar;
};

export type Brand = {
  palette: Palette;
  accent_approved?: boolean;
  fonts: Record<FontRole, string>;
  font_weights?: Partial<Record<FontRole, string[]>>;
  // own font files, relative to brand.json: {"display": "fonts/MyFont.ttf"}; the name stays in "fonts"
  font_files?: Partial<Record<FontRole, string>>;
  logo?: string | null;
  kit?: Kit;
  synced_from?: string; // written by sync: which brand.json is in public/_brand
};

// ---------- registry and props ----------

export type RegistryEntry = {
  id: string; // <topic>_<video folder>, e.g. "neuro-content_2026-12-01_skolko-stoit-rolik"
  topic?: string; // topic folder; studio groups compositions by it
  kit?: Kit; // per-video overrides of brand.kit
};

// Written by scripts/sync-video.mjs: voice duration (ffprobe) and loudness of
// copied audio files in LUFS (ffmpeg loudnorm), keyed by path in the video folder.
export type Meta = {
  voice_duration?: number;
  lufs?: Record<string, number>;
  clips?: Record<string, {width: number; height: number; duration?: number; alpha?: boolean}>;
  tracks?: string[]; // scenes with mask/<id>.json
  brand?: string; // brand.json this video was synced with
};

export type VideoData = {
  videoId: string;
  words: Word[];
  captions: CaptionItem[];
  segments: Segment[];
  storyboard: Storyboard;
  assets: Asset[];
  tracks: Record<string, Track>; // by scene id
  brand: Brand;
  kit: Required<Kit>;
  meta: Meta;
  fps: number;
  voiceDuration: number;
  introFrames: number;
  outroFrames: number;
};

export type VideoProps = {
  videoId: string;
  showSafeZone?: boolean;
  // Sound-only pass (scripts/remix.mjs): scenes, avatar and captions are not mounted.
  audioOnly?: boolean;
  data?: VideoData;
};
