import { V2_CSS_PANELS } from '@/v2/shellCssPanels'

const V2_CSS_CHROME = `
.lg-node[data-v2-shell],
.v2-lact__backdrop,
.v2-pop {
  --v2-slab-bg: #232327;
  --v2-slab-border: rgba(255,255,255,.05);
  --v2-slab-shadow: 0 3px 10px rgba(0,0,0,.38);
  --v2-media-bg: linear-gradient(160deg, #23232a 0%, #1a1a20 100%);
  --v2-media-border: rgba(255,255,255,.07);
  --v2-checker: #1d1d22 repeating-conic-gradient(#25252b 0% 25%, #1d1d22 0% 50%);
  --v2-text-strong: #ececf1;
  --v2-text-mid: #b9b9c0;
  --v2-text-muted: #8f8f98;
  --v2-text-faint: #6b6b74;
  --v2-chip-bg: rgba(255,255,255,.05);
  --v2-chip-border: rgba(255,255,255,.09);
  --v2-hover-bg: rgba(255,255,255,.08);
  --v2-card-bg: #1e1e23;
  --v2-card-border: rgba(255,255,255,.06);
  --v2-socket-bg: #1e1e21;
  --v2-socket-border: #7a7a82;
  --v2-accent: #A78BFA;
  --v2-accent-soft: rgba(167,139,250,.16);
  --v2-accent-border: rgba(167,139,250,.55);
  --v2-accent-text: #cdbdfc;
  --v2-run-bg: #ececf1;
  --v2-run-fg: #17171b;
  --v2-run-hover: #ffffff;
  --v2-scrollbar: rgba(255,255,255,.18);
  --v2-slot-halo: rgba(255,255,255,.14);
  --color-datatype-COMFYTV_TEXT: #A78BFA;
  --color-datatype-COMFYTV_IMAGE: #4ADE80;
  --color-datatype-COMFYTV_IMAGES: #60A5FA;
  --color-datatype-COMFYTV_VIDEO: #F472B6;
  --color-datatype-COMFYTV_AUDIO: #FBBF24;
  --color-datatype-COMFYTV_MODEL: #22D3EE;
  --color-datatype-COMFYTV_MATERIAL: #FB923C;
  --color-datatype-COMFYTV_PANORAMA: #2DD4BF;
  --color-datatype-COMFYTV_STORYBOARD: #E879F9;
  --color-datatype-COMFYTV_TIMELINE: #818CF8;
  --color-datatype-COMFYTV_FXSPEC: #94A3B8;
}
html[style*="color-scheme: light"] .lg-node[data-v2-shell],
html[style*="color-scheme: light"] .v2-lact__backdrop,
html[style*="color-scheme: light"] .v2-pop {
  --v2-slot-halo: rgba(15,23,42,.15);
  --v2-slab-bg: #ffffff;
  --v2-slab-border: rgba(15,23,42,.11);
  --v2-slab-shadow: 0 4px 14px rgba(15,23,42,.08), 0 1px 3px rgba(15,23,42,.05);
  --v2-media-bg: linear-gradient(160deg, #eff0f4 0%, #e5e7ee 100%);
  --v2-media-border: rgba(15,23,42,.11);
  --v2-checker: #f0f1f5 repeating-conic-gradient(#e4e6ec 0% 25%, #f0f1f5 0% 50%);
  --v2-text-strong: #18181b;
  --v2-text-mid: #27272a;
  --v2-text-muted: #52525b;
  --v2-text-faint: #71717a;
  --v2-chip-bg: rgba(15,23,42,.05);
  --v2-chip-border: rgba(15,23,42,.15);
  --v2-hover-bg: rgba(15,23,42,.07);
  --v2-card-bg: #f6f7fa;
  --v2-card-border: rgba(15,23,42,.10);
  --v2-socket-bg: #ffffff;
  --v2-socket-border: #71717a;
  --v2-accent: #6d4ae8;
  --v2-accent-soft: rgba(109,74,232,.12);
  --v2-accent-border: rgba(109,74,232,.55);
  --v2-accent-text: #4c2ec2;
  --v2-run-bg: #18181b;
  --v2-run-fg: #ffffff;
  --v2-run-hover: #27272a;
  --v2-run-border: rgba(15,23,42,.18);
  --v2-scrollbar: rgba(15,23,42,.28);
}

@property --v2-p { syntax: '<number>'; initial-value: 0; inherits: false; }
@property --v2-a { syntax: '<angle>'; initial-value: 0deg; inherits: false; }

.lg-node[data-v2-shell].outline-node-stroke-executing,
.lg-node[data-v2-shell].te-man-concurrent-running-outline { outline: none !important; }

.lg-node[data-v2-shell] {
  --primary-background: rgba(167, 139, 250, 0.8);
  --primary-background-hover: rgba(167, 139, 250, 0.95);
  --accent-background: #A78BFA;
  --secondary-background-selected: rgba(167, 139, 250, 0.22);
  --interface-menu-component-surface-selected: rgba(167, 139, 250, 0.18);
  accent-color: var(--v2-accent);
  contain: layout style !important;
  overflow: visible !important;
}
.lg-node[data-v2-shell]:not([data-collapsed]) {
  height: var(--node-height, auto);
}
.lg-node[data-v2-shell] .ctv\\:text-success-background { color: #a78bfa; }
html[style*="color-scheme: light"] .lg-node[data-v2-shell] {
  --primary-background: rgba(124, 92, 230, 0.8);
  --primary-background-hover: rgba(124, 92, 230, 0.95);
  --accent-background: #7C5CE6;
  --secondary-background-selected: rgba(124, 92, 230, 0.22);
  --interface-menu-component-surface-selected: rgba(124, 92, 230, 0.18);
}
html[style*="color-scheme: light"] .lg-node[data-v2-shell] .ctv\\:text-success-background { color: #7c5ce6; }
.lg-node[data-v2-shell] .lg-node-header { display: none !important; }
.lg-node[data-v2-shell] .lg-node-content { display: none !important; }
.lg-node[data-v2-shell] .mt-auto { display: none !important; }
.lg-node[data-v2-shell] > .isolate { display: none !important; }
.lg-node[data-v2-shell] > :not([data-testid="node-inner-wrapper"]):not(:has([data-testid="node-inner-wrapper"])):not([data-corner]),
.lg-node[data-v2-shell] > :has([data-testid="node-inner-wrapper"]) > :not([data-testid="node-inner-wrapper"]):not([data-corner]) {
  display: none !important;
}
.lg-node[data-v2-shell] > :has([data-testid="node-inner-wrapper"]) {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-height: 0;
  clip-path: none !important;
  transform: none !important;
  overflow: visible !important;
}
.lg-node[data-v2-shell] { filter: none; }
.lg-node[data-v2-shell] [data-testid="node-state-outline-overlay"] { display: none !important; }
.lg-node[data-v2-shell] [data-testid^="node-body-"] > img,
.lg-node[data-v2-shell] [data-testid^="node-body-"] > img + div { display: none !important; }
.lg-node[data-v2-shell] [data-testid^="node-body-"] > :not(:first-child):not([data-testid="node-widgets"]) { display: none !important; }
.lg-node[data-v2-shell] .h-2.bg-primary-500,
.lg-node[data-v2-shell] .h-2.bg-primary { display: none !important; }
.lg-node[data-v2-shell] [class~="ctv:bg-black"]:has([class~="ctv:text-white/50"]) {
  background: var(--v2-media-bg);
}
.lg-node[data-v2-shell] [class~="ctv:bg-black"] [class~="ctv:text-white/50"] {
  color: var(--v2-text-faint);
}
body[data-v2-toolbar] [data-testid="selection-toolbox"] { display: none; }
.lg-node[data-v2-shell] [data-testid="node-inner-wrapper"] {
  background: transparent !important;
  border-radius: 0;
  box-shadow: none;
  min-height: 0;
  overflow: visible;
}
.lg-node[data-v2-shell]:not([data-collapsed]) [data-testid="node-inner-wrapper"] > :not([data-testid^="node-body-"]) {
  display: none !important;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] {
  padding: 0 !important;
  gap: 0 !important;
  background: transparent !important;
  min-height: 0;
  overflow: visible;
}

.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child {
  position: absolute;
  inset: 0;
  margin: 0;
  padding: 0;
  pointer-events: none;
  z-index: 30;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div {
  position: absolute;
  top: var(--v2-socket-y, 150px);
  transform: translateY(-50%);
  display: grid;
  place-items: center;
  pointer-events: auto;
  min-width: 22px;
  min-height: 22px;
  padding: 2px;
  border-radius: 999px;
  background: var(--v2-socket-bg);
  border: 1.5px solid var(--v2-socket-border);
  box-shadow: 0 2px 8px rgba(0,0,0,.55);
  opacity: 0;
  transition: opacity .15s ease;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div > .lg-slot {
  grid-area: 1 / 1;
}
.lg-node[data-v2-shell]:hover [data-testid^="node-body-"] > div:first-child > div,
.lg-node[data-v2-shell][data-v2-selected] [data-testid^="node-body-"] > div:first-child > div,
.lg-node[data-v2-shell][data-v2-link-hover] [data-testid^="node-body-"] > div:first-child > div {
  opacity: 1;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div:not(.ml-auto) { left: -11px; }
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.ml-auto { right: -11px; left: auto; }
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div::after {
  content: '+';
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font: 400 15px/1 system-ui, sans-serif;
  color: var(--v2-text-mid);
  pointer-events: none;
}
.lg-node[data-v2-shell] .lg-slot--input,
.lg-node[data-v2-shell] .lg-slot--output {
  height: 6px;
  padding: 0;
  margin: 0;
  opacity: 0;
  transition: height .12s ease;
}
.lg-node[data-v2-shell] .lg-slot span { display: none; }
.lg-node[data-v2-shell] .lg-slot [class*="translate-x"] { transform: none; }

.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.v2-open {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 6px;
  border-radius: 12px;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.ml-auto.v2-open { align-items: flex-end; }
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div:not(.ml-auto).v2-open { align-items: flex-start; }
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.v2-open > .lg-slot {
  grid-area: auto;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.v2-open::after {
  content: '';
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.v2-open .lg-slot {
  height: 16px;
  opacity: 1;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 5px;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.v2-open .lg-slot span {
  display: inline-block;
  font: 500 10px/1 system-ui, sans-serif;
  color: var(--v2-text-mid);
  padding: 2px 6px;
  border-radius: 999px;
  background: var(--v2-hover-bg);
  white-space: nowrap;
}
.lg-node[data-v2-shell] [data-testid^="node-body-"] > div:first-child > div.v2-open [data-slot-key] {
  width: 9px;
  height: 9px;
  border-radius: 999px;
  flex: none;
  background: none;
  box-shadow: 0 0 0 2px var(--v2-slot-halo);
}
.lg-node[data-v2-shell] div.v2-open [data-slot-key] circle,
.lg-node[data-v2-shell] div.v2-open [data-slot-key] g { clip-path: none; }
body[data-v2-slot-hover] .p-tooltip { display: none !important; }

.lg-node[data-v2-shell] [data-testid="node-widgets"] {
  display: flex !important;
  flex-direction: column !important;
  padding: 0 !important;
  margin: 0 !important;
  gap: 0 !important;
  flex: 1 1 auto !important;
  min-height: 0;
  overflow: visible;
}
.lg-node[data-v2-shell] [data-testid="node-widgets"] > :not(:has(.v2-card)) {
  display: none !important;
}
.lg-node[data-v2-shell] [data-testid="node-widgets"] > :has(.v2-card),
.lg-node[data-v2-shell] .lg-node-widget:has(.v2-card),
.lg-node[data-v2-shell] [data-widget-name]:has(.v2-card),
.lg-node[data-v2-shell] [data-testid="node-widgets"] :has(.v2-card) {
  display: flex !important;
  flex-direction: column !important;
  flex: 1 1 auto !important;
  margin: 0 !important;
  padding: 0 !important;
  min-width: 0;
  min-height: 0;
  height: auto !important;
  max-height: none !important;
  overflow: visible;
}
.lg-node[data-v2-shell] .lg-node-widget { display: flex; padding: 0; }
.lg-node[data-v2-shell] .lg-node-widget > div:first-child,
.lg-node[data-v2-shell] [data-widget-name] > [data-part="row-slot"],
.lg-node[data-v2-shell] [data-widget-name]:has(.v2-card) > :not(:has(.v2-card)) {
  display: none !important;
}
.lg-node[data-v2-shell] .lg-node-widget > *:last-child { flex: 1; min-width: 0; }
.lg-node[data-v2-shell] .lg-node-widget:not(:has(.v2-card)),
.lg-node[data-v2-shell] [data-widget-name]:not(:has(.v2-card)) {
  display: none !important;
}

.v2-card {
  position: relative;
  display: flex;
  flex-direction: column;
  width: 100%;
  flex: 1;
  min-height: 0;
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
}

.v2-ring {
  position: absolute;
  inset: -6px;
  border-radius: 20px;
  padding: 3px;
  pointer-events: none;
  z-index: 60;
  opacity: 0;
  transition: opacity .3s ease, --v2-p .4s ease;
  background: conic-gradient(from 0turn,
    #60A5FA 0turn,
    #A78BFA calc(var(--v2-p) * .55turn),
    #F472B6 calc(var(--v2-p) * 1turn),
    transparent calc(var(--v2-p) * 1turn + .002turn));
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor;
          mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
          mask-composite: exclude;
  filter: drop-shadow(0 0 7px color-mix(in srgb, var(--v2-accent) 55%, transparent));
}
.v2-ring[data-on="1"] { opacity: 1; }
.v2-ring[data-indeterminate="1"] {
  background: conic-gradient(from var(--v2-a),
    transparent 0turn, #60A5FA .07turn, #A78BFA .14turn, transparent .22turn);
  animation: v2ringsweep 1.2s linear infinite;
}
@keyframes v2ringsweep { to { --v2-a: 360deg; } }
.v2-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font: 600 calc(13px * var(--ctv-font-scale, 1.2))/1.2 system-ui, sans-serif;
  color: var(--v2-text-mid);
  user-select: none;
}
.v2-label svg { width: 15px; height: 15px; opacity: .85; }
.v2-handle {
  height: 30px;
  flex: none;
  width: 100%;
  padding: 0 6px;
  margin-bottom: 3px;
  border-radius: 8px;
  cursor: grab;
  box-sizing: border-box;
}
.v2-handle:hover { background: var(--v2-hover-bg); }
.v2-handle:active { cursor: grabbing; }
.v2-handle .v2-grip { width: 12px; height: 12px; opacity: .55; flex: none; }
.v2-handle span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}
.v2-handle span[contenteditable] {
  outline: 1px solid var(--v2-accent-border);
  border-radius: 4px;
  padding: 1px 5px;
  cursor: text;
  color: var(--v2-text-strong);
  min-width: 60px;
}

.v2-toolbar {
  position: absolute;
  top: -56px;
  left: 50%;
  transform: translateX(-50%);
  display: none;
  align-items: center;
  gap: 3px;
  padding: 7px 10px;
  border-radius: 14px;
  background: var(--v2-slab-bg);
  border: 1px solid var(--v2-slab-border);
  box-shadow: var(--v2-slab-shadow);
  white-space: nowrap;
  z-index: 40;
}
.lg-node[data-v2-shell][data-v2-selected] .v2-toolbar { display: flex; }
.v2-toolbar:empty { display: none !important; }
.v2-toolbar__btn {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 7px 10px;
  border: none;
  border-radius: 9px;
  background: transparent;
  appearance: none;
  color: var(--v2-text-mid);
  font: 500 calc(13px * var(--ctv-font-scale, 1.2))/1 system-ui, sans-serif;
  cursor: pointer;
  user-select: none;
}
.v2-toolbar__btn:hover { background: var(--v2-hover-bg); }
.v2-toolbar__btn--accent {
  color: #c7d2fe;
  background: rgba(99, 102, 241, 0.18);
}
.v2-toolbar__btn--accent:hover {
  color: #ffffff;
  background: rgba(99, 102, 241, 0.34);
}
html[style*="color-scheme: light"] .v2-toolbar__btn--accent {
  color: #4338ca;
  background: rgba(79, 70, 229, 0.11);
}
html[style*="color-scheme: light"] .v2-toolbar__btn--accent:hover {
  color: #312e81;
  background: rgba(79, 70, 229, 0.22);
}
.v2-toolbar__btn svg { width: 15px; height: 15px; opacity: .9; }
.v2-toolbar__sep {
  width: 1px;
  height: 18px;
  margin: 0 5px;
  background: var(--v2-chip-border);
  flex: none;
}
.v2-toolbar__btn--icononly { padding: 6px 7px; }
.v2-toolbar__btn--icononly svg { width: 15px; height: 15px; }

.v2-card[data-v2-height] .v2-preview { min-height: 92px; }
.v2-preview {
  position: relative;
  flex: 1 1 auto;
  min-height: 92px;
  border-radius: 12px;
  overflow: visible;
  cursor: grab;
}
.v2-preview[data-fit="exact"] .v2-preview__img,
.v2-preview[data-fit="exact"] .v2-mp__img,
.v2-preview[data-fit="exact"] .v2-mp video,
.v2-al__preview[data-fit="exact"] .v2-mp__img,
.v2-al__preview[data-fit="exact"] .v2-mp video {
  object-fit: cover;
}
.v2-preview::before,
.v2-preview::after {
  content: '';
  display: none;
  position: absolute;
  inset: 0;
  border-radius: 12px;
  background: var(--v2-slab-bg);
  border: 1px solid var(--v2-media-border);
  z-index: -1;
}
.v2-preview::before { transform: translate(7px, 4px) rotate(1.6deg); opacity: .8; }
.v2-preview::after  { transform: translate(13px, 9px) rotate(3deg); opacity: .45; }
.v2-preview[data-stack="1"]::before,
.v2-preview[data-stack="2"]::before,
.v2-preview[data-stack="2"]::after { display: block; }
.v2-checker {
  background: var(--v2-checker);
  background-size: 18px 18px;
}
.v2-preview__media {
  position: absolute;
  inset: 0;
  border-radius: 12px;
  overflow: hidden;
  background: var(--v2-checker);
  background-size: 18px 18px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.v2-preview__img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: none;
}
.v2-preview__img[data-live="1"] { display: block; }
.v2-preview__hint {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  color: var(--v2-text-faint);
  font: 500 12px/1.5 system-ui, sans-serif;
}
.v2-preview__hint svg { width: 26px; height: 26px; opacity: .55; }
.v2-preview__img[data-live="1"] ~ .v2-preview__hint { display: none; }
.v2-preview__busy {
  position: absolute;
  inset: 0;
  z-index: 3;
  display: none;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  background: rgba(16,16,20,.6);
  border-radius: 12px;
}
.v2-preview__busy[data-show="1"] { display: flex; }
.v2-preview__live {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: none;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #101014;
  border-radius: 12px;
}
.v2-preview__live[data-on="1"] { display: block; }
.v2-preview__busy[data-live="1"] {
  align-items: flex-start;
  justify-content: flex-end;
  padding: 10px 12px;
  background: linear-gradient(to top, rgba(16,16,20,.55), transparent 40%);
}
.v2-preview__busy[data-live="1"] .v2-preview__spinner { display: none; }
.v2-preview__busy[data-live="1"] .v2-preview__busytext { align-items: flex-start; }
.v2-preview__note {
  color: #a9a9b2;
  font: 500 11px/1.3 system-ui, sans-serif;
  text-align: center;
  text-shadow: 0 1px 4px rgba(0,0,0,.6);
}
.v2-preview__busytext {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  color: #e2e2e8;
  font: 600 13px/1 system-ui, sans-serif;
  text-shadow: 0 1px 4px rgba(0,0,0,.6);
}
.v2-preview__busytext small {
  color: #a9a9b2;
  font: 500 10px/1.3 system-ui, sans-serif;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.v2-preview__spinner {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  border: 3px solid rgba(255,255,255,.25);
  border-top-color: #fff;
  animation: v2spin .8s linear infinite;
}
@keyframes v2spin { to { transform: rotate(360deg); } }
.v2-chip {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 2;
  display: none;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border-radius: 999px;
  background: rgba(20,20,24,.85);
  color: #e6e6ea;
  font: 500 11px/1 system-ui, sans-serif;
}
.v2-chip[data-show="1"] { display: flex; }
.v2-chip[data-multi="1"] { cursor: pointer; }
.v2-chip[data-multi="1"]:hover { background: rgba(35,35,42,.9); }

.v2-nav {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 2;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 999px;
  background: rgba(20,20,24,.82);
  color: #ececf1;
  display: none;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  opacity: 0;
  transition: opacity .15s ease;
}
.v2-nav svg { width: 13px; height: 13px; }
.v2-nav--prev { left: 8px; }
.v2-nav--next { right: 8px; }
.v2-preview[data-multi="1"] .v2-nav { display: flex; }
.v2-preview[data-multi="1"]:hover .v2-nav { opacity: 1; }
@media (hover: none) {
  .v2-preview[data-multi="1"] .v2-nav { opacity: 1; }
}
.v2-nav:hover { background: rgba(20,20,24,.9); }
`

let cssInstalled = false
export function installV2ShellCss() {
  if (cssInstalled) return
  cssInstalled = true
  const style = document.createElement('style')
  style.textContent = V2_CSS_CHROME + V2_CSS_PANELS
  document.head.appendChild(style)
}
