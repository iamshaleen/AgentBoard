// @ts-check
import { svg } from '../dom.js';

// Static constant path table (UI_SPEC 3.4). Never built from data.
const PATHS = Object.freeze({
  check: 'M3 8.5l3 3 7-7',
  clock: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM8 4.5V8l2.5 1.5',
  hourglass: 'M4 2h8M4 14h8M5 2v1.5L8 8l3-4.5V2M5 14v-1.5L8 8l3 4.5V14',
  alert: 'M8 2L1.5 13.5h13zM8 6.5v3.2M8 11.6v.1',
  x: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM5.8 5.8l4.4 4.4M10.2 5.8l-4.4 4.4',
  info: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM8 7.2v4M8 4.9v.1',
  user: 'M8 7a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 14c0-2.8 2.2-4.5 5-4.5s5 1.7 5 4.5',
  pause: 'M6 4v8M10 4v8',
  dash: 'M4 8h8',
  eye: 'M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8zM8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  'box-x': 'M2 5l6-3 6 3v6l-6 3-6-3zM6 6.5l4 4M10 6.5l-4 4',
  star: 'M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6z',
  refresh: 'M13 8a5 5 0 1 1-1.5-3.5M13 2.5V5h-2.5',
  copy: 'M5.5 5.5h7v8h-7zM3.5 10.5v-8h7',
  chevron: 'M6 4l4 4-4 4',
  logo: 'M8 1.5L14.5 8 8 14.5 1.5 8z',
});

export const ICON_NAMES = Object.keys(PATHS);

/** @param {string} name @param {{size?:number, className?:string}} [opts] */
export function icon(name, { size = 14, className = '' } = {}) {
  const d = /** @type {Record<string,string>} */ (PATHS)[name];
  if (!d) throw new Error(`icon: unknown icon "${name}"`);
  return svg(
    'svg',
    {
      class: ('icon ' + className).trim(),
      viewBox: '0 0 16 16',
      width: size,
      height: size,
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '1.5',
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
      'aria-hidden': 'true',
      focusable: 'false',
    },
    svg('path', { d }),
  );
}
