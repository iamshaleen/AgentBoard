# Figma Make wireframes (design reference, NOT BUILT)

## Source
- https://www.figma.com/make/znRBhsJJGAucQKdMOdIbcX/Build-wireframes (file key `znRBhsJJGAucQKdMOdIbcX`).
- Fetched 2026-10-20 through the claude.ai Figma MCP connector, as file resources (not screenshots).
- Copied unmodified into [`figma-make/`](./figma-make/). No headers were added; this file holds the provenance.

## Status
Design reference only. It is not built, not served and not buildable. The stack is React 19, Tailwind 4, Vite 8 and TypeScript, which the console forbids (UI_SPEC §4, DESIGN_ADDENDUM Amendment U-1). Nothing in this repo runs vite, tsc or npm against `docs/`. The screen-by-screen mapping, the gaps and the conflicts are in [`MAPPING.md`](./MAPPING.md).

## Files (sha256 from the copied files)
Check with: `cd docs/wireframes/figma-make && find . -type f | sort | xargs shasum -a 256`

| Path | Bytes | sha256 |
|---|---|---|
| `index.html` | 440 | `768eac67e6271681de61c23f1c94a6bf688607bbad2d0bccafd8f4bfe789a079` |
| `package.json` | 585 | `2e6f3ba99dbd8a4d567d2f058699451326aa73e3d95fb6a9e555654a99d4f7f2` |
| `public/favicon.svg` | 3235 | `84856b1fa530b1ef445f1ea2c8eba3fe6518f6f90f8ef21f15177644ddeaeac5` |
| `src/App.tsx` | 1905 | `f5e40f9c78253a6808c648da61306c139092e4fc39d1d72ad2ba333b89e3f501` |
| `src/data.ts` | 3203 | `5e1e28c50412c53f40bd786a41742295e298d7172aaa222c78183ed050a1ac00` |
| `src/index.css` | 1321 | `ced00e35b7d7f5a9cf3be8be8c6f1c1db9722114772a5cdce45ed78da5955c73` |
| `src/main.tsx` | 232 | `5f49dce6e6cc4b5d678cf529ef892af0ab7dfa6afb300b11ad559224019b8b05` |
| `src/pages.tsx` | 19744 | `8e8a1dba3bb644098e64a6eda60dbf93c8b886a79024f4403840335108150fe5` |
| `src/ui.tsx` | 4452 | `3b52e43406ff68794acd4e41c401b8ebe23a21b6e12fc39e2e558318a2671ff0` |
| `src/vite-env.d.ts` | 38 | `65996936fbb042915f7b74a200fcdde7e410f32a669b1ab9597cfaa4b0faddb5` |
| `tsconfig.json` | 556 | `9a1e96d63eaccd5416b2f78ecaccf2b3a27ca71e213fa5859cf5349c66123bf9` |
| `vite.config.ts` | 12839 | `be29e610d47a493ebda54af8f700087d390c73bd07c81a652120bc443365c9f2` |

Total: 48,550 bytes. There is no `node_modules`, no lockfile and no `.figma/`.

## Missing
- The two PNG resources (`1c81fa8a….png`, `c675509a….png`). Nothing in `src/` refers to them: `ImgBox` is a hatched placeholder. They can be fetched later with the Figma connector.
- `.figma/make/site.json`. `vite.config.ts` imports it at line 6, so the folder cannot build on purpose.

## Inert config note
`vite.config.ts` can inject a Google Analytics tag and custom head/body scripts from `site.json`: the `googleAnalyticsId` and `customScripts` types are at lines 63-71, and the injection of `googletagmanager.com/gtag/js` is at lines 156-177. Here this is inert, because `site.json` is absent and nothing builds the folder.

## Screens
Hash routes from `src/App.tsx`:
- 01 `/`, 02 `/trends`, 03 `/trends/shopping`, 04 `/trends/finance`
- 05 `/asset`, 06 `/product`, 07 `/price-history`, 08 `/task`
- stubs `/about` and `/mcp`
- plus a "Travel · coming soon" tab

## Viewing it (optional, outside the repo only)
- Copy the folder to a throwaway directory or sandbox. Never run it inside the repo.
- Remove the `site.json` import (line 6) and the `figmaSiteConfiguration(siteConfiguration)` plugin line.
- Supply-chain risk: `npm i` without a lockfile resolves the latest versions the caret ranges in `package.json` allow.
- By default the dev server listens on `0.0.0.0:8443` (`vite.config.ts:34-35`). Run `npm run dev -- --host 127.0.0.1` instead.

## See also
[`MAPPING.md`](./MAPPING.md), [`../PLAN_T238_figma_wireframes.md`](../PLAN_T238_figma_wireframes.md).
