// EXTENSION POINT: motion design scenes from storyboard/storyboard.json.
//
// Each storyboard scene is rendered inside a <Sequence> from scene.start to scene.end,
// so useCurrentFrame() inside a scene component counts from the scene start.
// Lookup order: SCENES["<video_id>/<scene id>"] -> SCENES["<scene id>"] -> SCENES["<shot>"] -> Footage (scene has
// "media": a real photo or video from assets/) -> Backdrop (scene has "effects": the effect is its graphics) -> Placeholder. Avatar scenes without their own
// component: nothing under the person, on_screen texts over it (OnScreen).
//
//   Back  - drawn under the avatar (backgrounds, graphics, B-roll);
//   Front - drawn over the avatar, under captions (big words, numbers, callouts).
//   shot "overlay" - the person (own recording or avatar) fills the frame in the background, dimmed
//   (avatar_layout "background"); the scene's graphics go to Front, with no solid background.
//
// To add a scene: create src/scenes/<video_id>/<Name>.tsx, import it here and add
//   'neuro-content_2026-12-01_skolko-stoit-rolik/s02': {Back: CostChart},  (video_id = <тема>_<папка ролика>)
// Scene props: {scene} (the storyboard entry). Data: useVideo() (words, brand, fonts,
// colors c('accent'), files file('assets/x.png'), seconds->frames f(1.2)), useWordFrame().
// Keep important text inside the safe zone (SAFE, SAFE_BOX from ../lib/kit).
import type React from 'react';
import type {Scene} from '../types';
import {Backdrop} from './Backdrop';
import {Footage} from './Footage';
import {OnScreen, Placeholder} from './Placeholder';

export type SceneProps = {scene: Scene};

export type SceneDef = {
  Back?: React.FC<SceneProps>;
  Front?: React.FC<SceneProps>;
};

export const SCENES: Record<string, SceneDef> = {
  // 'avatar': {},                           // avatar shots: nothing under the clip
  // 'topic_2026-12-01_slug/s01': {Back: Hook},
};

export const FALLBACK_SCENE: SceneDef = {Back: Placeholder};
export const FALLBACK_OVERLAY: SceneDef = {Front: Placeholder};
export const EFFECT_SCENE: SceneDef = {Back: Backdrop};
export const FOOTAGE_SCENE: SceneDef = {Back: Footage};
export const AVATAR_TEXTS: SceneDef = {Front: OnScreen};
const isPerson = (scene: Scene) => scene.shot === 'avatar' && !scene.media;

export const resolveScene = (videoId: string, scene: Scene): SceneDef =>
  SCENES[`${videoId}/${scene.id}`] ?? SCENES[scene.id] ?? (scene.shot ? SCENES[scene.shot] : undefined) ??
  (isPerson(scene) ? ((scene.on_screen ?? []).length ? AVATAR_TEXTS : {}) :
    scene.media && scene.shot !== 'overlay' ? FOOTAGE_SCENE : scene.shot === 'overlay' ? FALLBACK_OVERLAY :
      scene.effects?.length && !scene.on_screen?.length ? EFFECT_SCENE : FALLBACK_SCENE);
