import { prefs } from './prefs.js'

const IDS = {
  lightPatch: 'ds-comfytv-light-patch',
  fontScale: 'ds-comfytv-font-scale-patch',
  hideBadges: 'ds-comfytv-hide-badges-patch',
  drawerUi: 'ds-drawer-ui-styles',
}

const COMFYTV_LIGHT_PATCH_CSS = `
/* ComfyUI-Director-Studio: Standalone Light Mode fix for upstream ComfyTV (zero source edits) */
html[style*="color-scheme: light"],
:root:has(body.litegraph):not(.dark-theme)[style*="light"] {
  --interface-menu-surface: #ffffff;
  --interface-panel-surface: #f6f7fa;
  --modal-card-background: #ffffff;
  --interface-menu-stroke: rgba(15, 23, 42, 0.12);
  --interface-menu-component-surface-hovered: rgba(15, 23, 42, 0.06);
  --interface-menu-component-surface-selected: rgba(109, 74, 232, 0.14);
  --node-component-border: rgba(15, 23, 42, 0.22);
  --border-default: rgba(15, 23, 42, 0.16);
  --border-subtle: rgba(15, 23, 42, 0.10);
  --muted-foreground: #52525b;
  --muted-background: #eceef3;
  --secondary-background: #f1f3f7;
  --secondary-background-hover: #e4e7ee;
  --secondary-background-selected: rgba(109, 74, 232, 0.16);
  --base-foreground: #18181b;
  --base-background: #ffffff;
  --secondary-foreground: #27272a;
}

html[style*="color-scheme: light"] .comfytv-root,
html[style*="color-scheme: light"] .comfytv-dialog {
  --p-primary-color: #6d4ae8;
  --p-primary-contrast-color: #ffffff;
  --p-primary-hover-color: #5b3fc4;
  --p-primary-active-color: #4c32ab;
  --p-surface-0: #ffffff;
  --p-surface-50: #f7f8fa;
  --p-surface-100: #eff1f5;
  --p-surface-200: #e2e5ec;
  --p-surface-300: #cfd4df;
  --p-surface-400: #9ea6b5;
  --p-surface-500: #6e7787;
  --p-surface-600: #525967;
  --p-surface-700: #373d48;
  --p-surface-800: #1f2328;
  --p-surface-900: #111317;
  --p-surface-950: #090a0d;
  --p-mask-background: rgba(15, 23, 42, 0.35);
}

html[style*="color-scheme: light"] body .lg-node[data-v2-shell],
html[style*="color-scheme: light"] body .v2-lact__backdrop,
html[style*="color-scheme: light"] body .v2-pop {
  --v2-slot-halo: rgba(15, 23, 42, 0.15);
  --v2-slab-bg: #ffffff;
  --v2-slab-border: rgba(15, 23, 42, 0.11);
  --v2-slab-shadow: 0 4px 14px rgba(15, 23, 42, 0.08), 0 1px 3px rgba(15, 23, 42, 0.05);
  --v2-media-bg: linear-gradient(160deg, #eff0f4 0%, #e5e7ee 100%);
  --v2-media-border: rgba(15, 23, 42, 0.11);
  --v2-checker: #f0f1f5 repeating-conic-gradient(#e4e6ec 0% 25%, #f0f1f5 0% 50%);
  --v2-text-strong: #18181b;
  --v2-text-mid: #27272a;
  --v2-text-muted: #52525b;
  --v2-text-faint: #71717a;
  --v2-chip-bg: rgba(15, 23, 42, 0.05);
  --v2-chip-border: rgba(15, 23, 42, 0.15);
  --v2-hover-bg: rgba(15, 23, 42, 0.07);
  --v2-card-bg: #f6f7fa;
  --v2-card-border: rgba(15, 23, 42, 0.10);
  --v2-socket-bg: #ffffff;
  --v2-socket-border: #71717a;
  --v2-accent: #6d4ae8;
  --v2-accent-soft: rgba(109, 74, 232, 0.12);
  --v2-accent-border: rgba(109, 74, 232, 0.55);
  --v2-accent-text: #4c2ec2;
  --v2-run-bg: #18181b;
  --v2-run-fg: #ffffff;
  --v2-run-hover: #27272a;
  --v2-run-border: rgba(15, 23, 42, 0.18);
  --v2-scrollbar: rgba(15, 23, 42, 0.28);
}

html[style*="color-scheme: light"] .v2-pop {
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.07) !important;
}

html[style*="color-scheme: light"] .v2-refs-warns,
html[style*="color-scheme: light"] .v2-warn {
  background: #fef3c7 !important;
  border-color: #f59e0b !important;
  color: #92400e !important;
}

html[style*="color-scheme: light"] .v2-error {
  background: #fee2e2 !important;
  border-color: #ef4444 !important;
  color: #991b1b !important;
}

html[style*="color-scheme: light"] .tippy-box[data-theme~='comfytv-tooltip'] {
  background: #ffffff !important;
  border-color: rgba(15, 23, 42, 0.16) !important;
  color: #18181b !important;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14) !important;
}

html[style*="color-scheme: light"] .comfytv-dialog.p-dialog {
  box-shadow: 0 18px 42px rgba(15, 23, 42, 0.18) !important;
}

/* Primary action buttons inside ComfyTV popovers need readable white text in light mode */
html[style*="color-scheme: light"] .ctv\\:bg-primary-background.ctv\\:text-base-foreground {
  color: #ffffff !important;
}

/* Ensure Combobox/Select dropdowns stay opaque white with clean border in light mode */
html[style*="color-scheme: light"] [data-reka-popper-content-wrapper] .ctv\\:bg-base-background,
html[style*="color-scheme: light"] [data-reka-popper-content-wrapper] .ctv\\:bg-interface-menu-surface {
  background-color: #ffffff !important;
  color: #18181b !important;
  border-color: rgba(15, 23, 42, 0.16) !important;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.14) !important;
}

/* Balanced scrollbars in light mode */
html[style*="color-scheme: light"] :is(.ctv-scroll-thin, .comfytv-prompt-prosemirror, .comfytv-root [class*="overflow-y-auto"]) {
  scrollbar-width: thin;
  scrollbar-color: #71717a transparent;
}
`

const COMFYTV_FONT_SCALE_CSS = `
/* ComfyUI-Director-Studio: Eye-friendly scalable typography for ComfyTV & Drawer */
.comfytv-root { font-size: calc(12.5px * var(--ctv-font-scale, 1.2)); }
.comfytv-dialog .p-dialog-title { font-size: calc(14px * var(--ctv-font-scale, 1.2)); }
.v2-label { font-size: calc(12px * var(--ctv-font-scale, 1.2)) !important; }
.v2-panel__prompt,
.v2-panel__prompthost .comfytv-prompt-editor,
.v2-panel__prompthost .comfytv-prompt-prosemirror {
  font-size: calc(13px * var(--ctv-font-scale, 1.2)) !important;
  line-height: 1.55 !important;
}
.v2-panel__footer,
.v2-select,
.v2-toolbar__btn {
  font-size: calc(12px * var(--ctv-font-scale, 1.2)) !important;
}
.v2-ctl__label { font-size: calc(11px * var(--ctv-font-scale, 1.2)) !important; }
.v2-ctl textarea,
.v2-ctl input[type="text"],
.v2-ctl input[type="number"],
.v2-fsel button,
.v2-ctl button:not(.ctv-toggle) {
  font-size: calc(11.5px * var(--ctv-font-scale, 1.2)) !important;
}
`

const COMFYTV_HIDE_BADGES_CSS = `
/* ComfyUI-Director-Studio: Hide residual native ComfyUI header/badge chrome on ComfyTV V2 shells */
.lg-node[data-v2-shell] .lg-node-header,
.lg-node[data-v2-shell] .lg-node-content,
.lg-node[data-v2-shell] > .isolate,
.lg-node[data-v2-shell] [data-testid="node-state-outline-overlay"] {
  display: none !important;
}
`

const DRAWER_UI_CSS = `
/* ComfyUI-Director-Studio Right-Side Collapsible Non-Modal Drawer */
:root {
  --ds-bg: #18181f;
  --ds-surface: #22222c;
  --ds-surface-hover: #2c2c38;
  --ds-border: rgba(255, 255, 255, 0.13);
  --ds-border-subtle: rgba(255, 255, 255, 0.08);
  --ds-text: #f1f1f5;
  --ds-text-mid: #c8c8d4;
  --ds-text-muted: #9494a6;
  --ds-accent: #7c5ce6;
  --ds-accent-hover: #6d4ae8;
  --ds-accent-soft: rgba(124, 92, 230, 0.22);
  --ds-accent-text: #d8ccff;
  --ds-success-bg: rgba(16, 185, 129, 0.15);
  --ds-success-bd: rgba(16, 185, 129, 0.42);
  --ds-success-fg: #6ee7b7;
  --ds-warn-bg: rgba(245, 158, 11, 0.15);
  --ds-warn-bd: rgba(245, 158, 11, 0.42);
  --ds-warn-fg: #fcd34d;
  --ds-speech-bg: rgba(56, 189, 248, 0.15);
  --ds-speech-bd: rgba(56, 189, 248, 0.42);
  --ds-speech-fg: #7dd3fc;
  --ds-danger-bg: rgba(239, 68, 68, 0.16);
  --ds-danger-bd: rgba(239, 68, 68, 0.45);
  --ds-danger-fg: #fca5a5;
  --ds-shadow: -10px 0 36px rgba(0, 0, 0, 0.48);
  --ds-sb-thumb: #6b6b7e;
  --ds-sb-track: transparent;
}

html[style*="color-scheme: light"] {
  --ds-bg: #ffffff;
  --ds-surface: #f4f5f9;
  --ds-surface-hover: #e9ecf4;
  --ds-border: rgba(15, 23, 42, 0.15);
  --ds-border-subtle: rgba(15, 23, 42, 0.09);
  --ds-text: #18181b;
  --ds-text-mid: #334155;
  --ds-text-muted: #64748b;
  --ds-accent: #6d4ae8;
  --ds-accent-hover: #5b3fc4;
  --ds-accent-soft: rgba(109, 74, 232, 0.12);
  --ds-accent-text: #4c2ec2;
  --ds-success-bg: #d1fae5;
  --ds-success-bd: #10b981;
  --ds-success-fg: #065f46;
  --ds-warn-bg: #fef3c7;
  --ds-warn-bd: #f59e0b;
  --ds-warn-fg: #92400e;
  --ds-speech-bg: #e0f2fe;
  --ds-speech-bd: #0ea5e9;
  --ds-speech-fg: #075985;
  --ds-danger-bg: #fee2e2;
  --ds-danger-bd: #ef4444;
  --ds-danger-fg: #991b1b;
  --ds-shadow: -8px 0 30px rgba(15, 23, 42, 0.14);
  --ds-sb-thumb: #94a3b8;
  --ds-sb-track: transparent;
}

.ds-drawer {
  position: fixed;
  top: 102px;
  right: 12px;
  bottom: 64px;
  width: var(--ds-drawer-w, 440px);
  max-width: calc(100vw - 24px);
  z-index: 900;
  display: flex;
  flex-direction: column;
  border-radius: 14px;
  background: var(--ds-bg);
  color: var(--ds-text);
  border: 1px solid var(--ds-border);
  box-shadow: var(--ds-shadow);
  font-family: system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-size: calc(12.5px * var(--ctv-font-scale, 1.2));
  line-height: 1.5;
  overflow: hidden;
  transition: transform 0.18s ease, opacity 0.18s ease;
}

.ds-drawer[data-open="0"] {
  transform: translateX(calc(100% + 24px));
  opacity: 0;
  pointer-events: none;
}

.ds-resizer {
  position: absolute;
  top: 0;
  left: 0;
  bottom: 0;
  width: 6px;
  cursor: ew-resize;
  z-index: 4;
}
.ds-resizer:hover {
  background: var(--ds-accent-soft);
}

.ds-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px 8px 14px;
  border-bottom: 1px solid var(--ds-border-subtle);
  background: var(--ds-surface);
  flex: none;
}

.ds-title-wrap {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.ds-title {
  font-weight: 700;
  font-size: calc(13.5px * var(--ctv-font-scale, 1.2));
  white-space: nowrap;
}

.ds-header-actions {
  display: flex;
  align-items: center;
  gap: 5px;
  flex: none;
}

.ds-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 28px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--ds-border);
  background: var(--ds-bg);
  color: var(--ds-text-mid);
  font: 600 calc(11.5px * var(--ctv-font-scale, 1.2))/1 inherit;
  cursor: pointer;
}
.ds-icon-btn:hover {
  background: var(--ds-surface-hover);
  color: var(--ds-text);
  border-color: var(--ds-accent);
}
.ds-icon-btn[data-active="1"] {
  background: var(--ds-accent-soft);
  color: var(--ds-accent-text);
  border-color: var(--ds-accent);
}

.ds-node-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 14px;
  border-bottom: 1px solid var(--ds-border-subtle);
  background: var(--ds-bg);
  font-size: calc(11.5px * var(--ctv-font-scale, 1.2));
  flex: none;
}

.ds-node-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--ds-border);
  background: var(--ds-surface);
  color: var(--ds-text);
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ds-node-pill[data-scope="image"] { background: var(--ds-success-bg); border-color: var(--ds-success-bd); color: var(--ds-success-fg); }
.ds-node-pill[data-scope="video"] { background: var(--ds-warn-bg); border-color: var(--ds-warn-bd); color: var(--ds-warn-fg); }
.ds-node-pill[data-scope="speech"] { background: var(--ds-speech-bg); border-color: var(--ds-speech-bd); color: var(--ds-speech-fg); }

.ds-tablist {
  display: flex;
  flex-wrap: nowrap;
  gap: 2px;
  padding: 0 10px;
  border-bottom: 1px solid var(--ds-border-subtle);
  background: var(--ds-surface);
  overflow-x: auto;
  flex: none;
}

.ds-tab {
  position: relative;
  flex: 1 0 auto;
  padding: 9px 10px;
  border: none;
  background: transparent;
  color: var(--ds-text-muted);
  font: 600 calc(12px * var(--ctv-font-scale, 1.2))/1.2 inherit;
  cursor: pointer;
  white-space: nowrap;
}
.ds-tab:hover {
  color: var(--ds-text);
}
.ds-tab[aria-selected="true"] {
  color: var(--ds-accent-text);
}
.ds-tab[aria-selected="true"]::after {
  content: "";
  position: absolute;
  inset: auto 8px 0;
  border-block-end: 3px solid var(--ds-accent);
  border-radius: 3px 3px 0 0;
}

.ds-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: var(--ds-sb-thumb) var(--ds-sb-track);
}

@supports not (scrollbar-color: auto) {
  .ds-body { scrollbar-width: auto; }
  .ds-body::-webkit-scrollbar { width: 9px; height: 9px; }
  .ds-body::-webkit-scrollbar-thumb { background: var(--ds-sb-thumb); border-radius: 5px; }
  .ds-body::-webkit-scrollbar-track { background: var(--ds-sb-track); }
}

.ds-panel-inner {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 13px 14px 20px;
}

.ds-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--ds-surface);
  border: 1px solid var(--ds-border-subtle);
}

.ds-banner {
  padding: 9px 11px;
  border-radius: 10px;
  background: var(--ds-accent-soft);
  border: 1px solid var(--ds-accent);
  font-size: calc(11.5px * var(--ctv-font-scale, 1.2));
  line-height: 1.5;
}
.ds-banner strong { color: var(--ds-accent-text); display: block; margin-bottom: 2px; }

.ds-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: calc(11.5px * var(--ctv-font-scale, 1.2));
  font-weight: 600;
  color: var(--ds-text-mid);
}

.ds-textarea,
.ds-input,
.ds-select {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--ds-border);
  background: var(--ds-bg);
  color: var(--ds-text);
  font: 400 calc(12px * var(--ctv-font-scale, 1.2))/1.5 inherit;
  outline: none;
}
.ds-textarea { resize: vertical; min-height: 82px; }
.ds-textarea:focus,
.ds-input:focus,
.ds-select:focus {
  border-color: var(--ds-accent);
}
.ds-drawer :is(button, input, select, textarea):focus-visible {
  outline: 2px solid var(--ds-accent);
  outline-offset: 2px;
}
.ds-select option {
  background: var(--ds-bg);
  color: var(--ds-text);
}

.ds-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.ds-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.ds-scope-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}

.ds-tts-mode-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}

.ds-link-box {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--ds-speech-bg);
  border: 1px solid var(--ds-speech-bd);
}

.ds-scope-btn {
  padding: 7px 6px;
  border-radius: 9px;
  border: 1px solid var(--ds-border);
  background: var(--ds-surface);
  color: var(--ds-text-mid);
  font: 600 calc(11.5px * var(--ctv-font-scale, 1.2))/1.1 inherit;
  cursor: pointer;
  text-align: center;
}
.ds-scope-btn:hover { background: var(--ds-surface-hover); color: var(--ds-text); }
.ds-scope-btn[data-active="1"][data-scope="image"] { background: var(--ds-success-bg); border-color: var(--ds-success-bd); color: var(--ds-success-fg); }
.ds-scope-btn[data-active="1"][data-scope="video"] { background: var(--ds-warn-bg); border-color: var(--ds-warn-bd); color: var(--ds-warn-fg); }
.ds-scope-btn[data-active="1"][data-scope="speech"] { background: var(--ds-speech-bg); border-color: var(--ds-speech-bd); color: var(--ds-speech-fg); }

.ds-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--ds-border);
  background: var(--ds-bg);
  color: var(--ds-text-mid);
  font: 500 calc(11.5px * var(--ctv-font-scale, 1.2))/1.3 inherit;
  cursor: pointer;
  text-align: left;
}
.ds-chip:hover {
  background: var(--ds-surface-hover);
  color: var(--ds-text);
  border-color: var(--ds-accent);
}
.ds-chip[data-active="1"] {
  background: var(--ds-accent-soft);
  border-color: var(--ds-accent);
  color: var(--ds-accent-text);
  font-weight: 600;
}

.ds-tpl {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--ds-border);
  background: var(--ds-bg);
  color: var(--ds-text);
  font: 500 calc(11.5px * var(--ctv-font-scale, 1.2))/1.3 inherit;
  cursor: pointer;
  text-align: left;
}
.ds-tpl:hover {
  background: var(--ds-accent-soft);
  border-color: var(--ds-accent);
}

.ds-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 13px;
  border-radius: 8px;
  border: 1px solid var(--ds-border);
  background: var(--ds-surface);
  color: var(--ds-text);
  font: 600 calc(12px * var(--ctv-font-scale, 1.2))/1.2 inherit;
  cursor: pointer;
  white-space: nowrap;
}
.ds-btn:hover { background: var(--ds-surface-hover); border-color: var(--ds-accent); }
.ds-btn:disabled { opacity: 0.55; cursor: not-allowed; }

.ds-btn--primary {
  background: var(--ds-accent);
  border-color: transparent;
  color: #ffffff;
}
.ds-btn--primary:hover {
  background: var(--ds-accent-hover);
  color: #ffffff;
}

.ds-msg {
  padding: 8px 10px;
  border-radius: 8px;
  font-size: calc(11.5px * var(--ctv-font-scale, 1.2));
  line-height: 1.45;
  word-break: break-word;
}
.ds-msg--err { background: var(--ds-danger-bg); border: 1px solid var(--ds-danger-bd); color: var(--ds-danger-fg); }
.ds-msg--ok { background: var(--ds-success-bg); border: 1px solid var(--ds-success-bd); color: var(--ds-success-fg); }
.ds-msg--info { background: var(--ds-speech-bg); border: 1px solid var(--ds-speech-bd); color: var(--ds-speech-fg); }

.ds-guide-card {
  padding: 9px 11px;
  border-radius: 9px;
  border: 1px solid var(--ds-border);
  background: var(--ds-bg);
  font-size: calc(11.5px * var(--ctv-font-scale, 1.2));
  line-height: 1.5;
}
.ds-guide-card[data-active="1"] {
  border-color: var(--ds-speech-bd);
  background: var(--ds-speech-bg);
}
.ds-guide-card__title {
  font-weight: 700;
  margin-bottom: 4px;
  color: var(--ds-text);
}
.ds-guide-card__row { color: var(--ds-text-mid); margin-top: 2px; }
.ds-guide-card__row b { color: var(--ds-text); }

.ds-toggle-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 11px;
  border-radius: 9px;
  background: var(--ds-bg);
  border: 1px solid var(--ds-border-subtle);
}
.ds-toggle-row__info { min-width: 0; }
.ds-toggle-row__title { font-weight: 600; color: var(--ds-text); }
.ds-toggle-row__desc { font-size: calc(11px * var(--ctv-font-scale, 1.2)); color: var(--ds-text-muted); margin-top: 2px; }
.ds-toggle-row input[type="checkbox"] {
  width: 17px;
  height: 17px;
  margin-top: 2px;
  accent-color: var(--ds-accent);
  cursor: pointer;
  flex: none;
}

.ds-status-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: calc(10.5px * var(--ctv-font-scale, 1.2));
  font-weight: 600;
  white-space: nowrap;
  flex: none;
}
.ds-status-tag--on { background: var(--ds-success-bg); color: var(--ds-success-fg); }
.ds-status-tag--off { background: var(--ds-surface-hover); color: var(--ds-text-muted); }
.ds-status-tag--warn { background: var(--ds-warn-bg); color: var(--ds-warn-fg); }
`

function upsertStyle(id, css, enabled) {
  let el = document.getElementById(id)
  if (!enabled) {
    if (el) el.remove()
    return
  }
  if (!el) {
    el = document.createElement('style')
    el.id = id
    document.head.appendChild(el)
  }
  if (el.textContent !== css) el.textContent = css
}

export function applyAllThemePatches() {
  document.documentElement.style.setProperty('--ctv-font-scale', String(prefs.fontScaleSpec.value))
  upsertStyle(IDS.drawerUi, DRAWER_UI_CSS, true)
  upsertStyle(IDS.lightPatch, COMFYTV_LIGHT_PATCH_CSS, prefs.lightModePatch)
  upsertStyle(IDS.fontScale, COMFYTV_FONT_SCALE_CSS, true)
  upsertStyle(IDS.hideBadges, COMFYTV_HIDE_BADGES_CSS, prefs.hideNativeBadges)
}
