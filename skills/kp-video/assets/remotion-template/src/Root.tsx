// One composition and one cover per entry of videos.json (filled by scripts/sync-video.mjs).
// Adding a video = a registry entry + data in public/<video_id>/, no code changes.
import React from 'react';
import {Composition, Folder, Still} from 'remotion';
import registry from '../videos.json';
import {VideoComposition} from './Video';
import {CoverComposition} from './Cover';
import {calculateCoverMetadata, calculateVideoMetadata} from './lib/load';
import {compositionId} from './lib/paths';
import type {RegistryEntry} from './types';

// Studio folder name: latin letters, digits and "-" only.
const folderName = (topic: string): string => topic.replace(/[^a-zA-Z0-9-]/g, '-');

export const Root: React.FC = () => {
  const videos = registry as RegistryEntry[];
  const topics = [...new Set(videos.map((v) => v.topic ?? ''))];
  const list = (items: RegistryEntry[]) => (
    <>
      {items.map((v) => (
        <React.Fragment key={v.id}>
          <Composition
            id={compositionId(v.id)}
            component={VideoComposition}
            width={1080}
            height={1920}
            fps={30}
            durationInFrames={300}
            defaultProps={{videoId: v.id}}
            calculateMetadata={calculateVideoMetadata}
          />
          <Still
            id={`${compositionId(v.id)}-cover`}
            component={CoverComposition}
            width={1080}
            height={1920}
            defaultProps={{videoId: v.id}}
            calculateMetadata={calculateCoverMetadata}
          />
        </React.Fragment>
      ))}
    </>
  );
  return (
    <>
      {topics.map((t) =>
        t ? (
          <Folder key={t} name={folderName(t)}>
            {list(videos.filter((v) => v.topic === t))}
          </Folder>
        ) : (
          <React.Fragment key="_">{list(videos.filter((v) => !v.topic))}</React.Fragment>
        ),
      )}
    </>
  );
};
