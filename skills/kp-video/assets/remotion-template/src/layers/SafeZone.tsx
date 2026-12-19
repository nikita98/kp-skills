// Safe zone guides for text, 1080x1920 (objects and photos may lie in the red): left 70, right 180, top 250, bottom 670 px.
// Shown in Studio by default, hidden in renders unless --props=props/safezone.json.
import React from 'react';
import {AbsoluteFill} from 'remotion';
import {SAFE, SAFE_BOX, WIDTH, HEIGHT} from '../lib/kit';

const RED = 'rgba(255, 40, 40, 0.28)';
const LINE = 'rgba(0, 255, 200, 0.9)';
const GRID = 'rgba(255, 255, 255, 0.18)';

export const SafeZoneOverlay: React.FC = () => {
  const label: React.CSSProperties = {
    position: 'absolute',
    fontFamily: 'Consolas, monospace',
    fontSize: 26,
    color: '#fff',
    background: 'rgba(0,0,0,0.55)',
    padding: '2px 8px',
  };
  const lines: React.ReactNode[] = [];
  for (let x = 100; x < WIDTH; x += 100) {
    lines.push(<div key={`x${x}`} style={{position: 'absolute', left: x, top: 0, width: 1, height: HEIGHT, background: GRID}} />);
  }
  for (let y = 100; y < HEIGHT; y += 100) {
    lines.push(<div key={`y${y}`} style={{position: 'absolute', top: y, left: 0, height: 1, width: WIDTH, background: GRID}} />);
  }
  return (
    <AbsoluteFill style={{pointerEvents: 'none', zIndex: 1000}}>
      {lines}
      <div style={{position: 'absolute', left: 0, top: 0, width: WIDTH, height: SAFE.top, background: RED}} />
      <div style={{position: 'absolute', left: 0, bottom: 0, width: WIDTH, height: SAFE.bottom, background: RED}} />
      <div style={{position: 'absolute', left: 0, top: SAFE.top, width: SAFE.left, height: SAFE_BOX.height, background: RED}} />
      <div style={{position: 'absolute', right: 0, top: SAFE.top, width: SAFE.right, height: SAFE_BOX.height, background: RED}} />
      <div
        style={{
          position: 'absolute',
          left: SAFE.left,
          top: SAFE.top,
          width: SAFE_BOX.width,
          height: SAFE_BOX.height,
          boxSizing: 'border-box',
          border: `3px dashed ${LINE}`,
        }}
      />
      <div style={{position: 'absolute', left: SAFE.left + SAFE_BOX.width / 2, top: SAFE.top, width: 2, height: SAFE_BOX.height, background: LINE, opacity: 0.5}} />
      <div style={{position: 'absolute', top: SAFE.top + SAFE_BOX.height / 2, left: SAFE.left, height: 2, width: SAFE_BOX.width, background: LINE, opacity: 0.5}} />
      <div style={{...label, left: SAFE.left + 8, top: SAFE.top + 8}}>текст 830×1000</div>
      <div style={{...label, left: 8, top: SAFE.top - 44}}>top {SAFE.top}</div>
      <div style={{...label, left: 8, top: HEIGHT - SAFE.bottom + 8}}>bottom {SAFE.bottom}</div>
      <div style={{...label, right: 8, top: SAFE.top + 60}}>right {SAFE.right}</div>
    </AbsoluteFill>
  );
};
