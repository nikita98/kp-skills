// Text size by the real width of the brand font. Fonts are loaded before render, so measureText sees them.
let ctx2d: CanvasRenderingContext2D | null = null;
/** @brief Width of a line, px; font: `700 84px ${fonts.display}` */
export const measure = (text: string, font: string): number => {
  ctx2d = ctx2d ?? document.createElement('canvas').getContext('2d');
  if (!ctx2d) return 0;
  ctx2d.font = font;
  return ctx2d.measureText(text).width;
};

/** @brief `size`, or less when the widest word is wider than `room` px: a word is never broken or cut by the frame edge. */
export const fitWords = (text: string, o: {family: string; size: number; room: number; weight?: number; uppercase?: boolean}): number => {
  const font = `${o.weight ?? 700} ${o.size}px ${o.family}`;
  const widest = Math.max(0, ...(o.uppercase ? text.toUpperCase() : text).split(/[ \n]+/).map((w) => measure(w, font)));
  return widest > o.room ? Math.floor((o.size * o.room) / widest) : o.size;
};
