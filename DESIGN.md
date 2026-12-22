# Hardware Splicer Workbench design system

This document describes the workbench design system as shipped in `apps/splice-ui/src/bench/` (`.hs-bench`). The older screens outside `bench/` still use `apps/splice-ui/src/styles.css` and are not covered here.

## 1. Direction

The workbench is a light "Studio" engineering tool in the manner of Onshape or Fusion's web app. The owner rejected an earlier dark theme as "dark and gaudy" because it hid the layout's structure behind dark panels and bright decoration.

Colour and weight encode structure:

- Neutral greys carry regions, dividers, and groups.
- The cobalt accent (`--b-accent`) marks only the current selection, the active tab or step, the current subject in 3D, the primary action, and keyboard focus.
- Status colours mark only status (`--b-clean`, `--b-failed`, `--b-unknown`, `--b-notrun`, `--b-recorded`).
- Hierarchy comes from the type scale and spacing, not from boxed cards.

## 2. Tokens

Every `--b-*` custom property defined on `.hs-bench` in `apps/splice-ui/src/bench/bench.css`:

| Token | Value | Role |
| --- | --- | --- |
| `--b-ground` | `#e7e9ed` | Shell background behind docked panes |
| `--b-panel` | `#fbfbfc` | Docked panels, tab strip, rails, Measured/Result pages, floating surfaces (95%) |
| `--b-raised` | `#f1f2f5` | Stepped controls: jump box, search input, chips, active segment, iteration blocks |
| `--b-hover` | `#eaecf0` | Hover fill for rows, buttons, chips, and top-bar links |
| `--b-line` | `#e0e3e8` | 1px hairlines inside panels, tables, and borders |
| `--b-line-strong` | `#cdd2d9` | Stronger 1px rules: top bar, splitters, table heads, floating borders, rail connectors |
| `--b-text` | `#121418` | Primary text |
| `--b-text-2` | `#474e58` | Secondary text: descriptions, inactive tabs and steps, notes |
| `--b-text-3` | `#5f6670` | Tertiary text: region heads, eyebrows, table heads, units, timestamps, record paths |
| `--b-accent` | `#2550f5` | Cobalt accent: selection bar, active underline, Run button, focus, 3D subject |
| `--b-accent-ink` | `#ffffff` | Text on solid accent fills (`.wb-mark`, `.wb-btn.is-primary`) |
| `--b-accent-soft` | `rgba(37, 80, 245, 0.08)` | Accent wash: selected rows, active revision column, pressed toggles, active palette row |
| `--b-accent-line` | `rgba(37, 80, 245, 0.45)` | Accent border: splitter hover, focused inputs, pressed toggles, selected iteration |
| `--b-clean` | `#0f7d52` | Status: clean, ok, connected, integrated, checked |
| `--b-failed` | `#cf2f35` | Status: failed, fails, error, offline, bad table cells |
| `--b-unknown` | `#9a6200` | Status: unknown, stale, problems, candidate |
| `--b-notrun` | `#5f6670` | Status: not run, idle dot |
| `--b-recorded` | `#3d444d` | Status: recorded outcome |
| `--b-flow-data` | `#2550f5` | Board tour data flow colour |
| `--b-flow-power` | `#c27c00` | Board tour power flow colour |
| `--b-flow-usb` | `#0e7490` | Board tour USB flow colour |
| `--b-fs-6` | `30px` | The Build page's one question; nowhere else |
| `--b-pad` | `#c9a24b` | The contact edge of a controller in the wiring picture |
| `--b-radius` | `6px` | Default radius for buttons, inputs, and inner blocks |
| `--b-gap` | `0px` | Gutter between docked panes (splitters clamp to `max(1px, var(--b-gap))`) |
| `--b-font` | `"IBM Plex Sans", system-ui, sans-serif` | Interface sans-serif stack |
| `--b-mono` | `"IBM Plex Mono", ui-monospace, monospace` | Monospace stack |
| `--b-scene` | `#eceef1` | 3D canvas clear colour, fog, and viewport background |
| `--b-scene-floor` | `#e4e7eb` | 3D ground plane colour |
| `--b-scene-grid` | `#cfd4da` | 3D grid major lines and 2D board-stage dot grid |
| `--b-scene-grid-2` | `#dadee3` | 3D grid minor lines |
| `--b-scene-sky` | `#ffffff` | 3D hemisphere light sky colour |
| `--b-scene-edge` | `#2b3038` | 3D arm crease edge lines |
| `--b-scene-part` | `#b4ada0` | 3D printed arm part colour |
| `--b-scene-servo` | `#2b2f35` | 3D servo housing colour |
| `--b-fs-1` | `12px` | Floor size: eyebrows, metadata, table heads, units, mono text, chips, tags, region heads |
| `--b-fs-2` | `13px` | Base body (`line-height: 1.45`), tabs, rail steps, table cells, descriptions |
| `--b-fs-3` | `14px` | Fact values, tour descriptions, command palette input, summary text |
| `--b-fs-4` | `16px` | Inspector heading, Result heading, Measured section headings |
| `--b-fs-5` | `20px` | Measured page heading and headline figure, floating 3D card title |
| `--b-shadow-float` | `0 1px 2px rgba(16, 18, 24, 0.06), 0 8px 24px rgba(16, 18, 24, 0.08)` | Shadow for floating cards, tooltips, 3D tags, and command palette |

## 3. Typography

Interface prose, labels, and headings use IBM Plex Sans (`--b-font`). IBM Plex Mono (`--b-mono`, applied via `.mono`, `code`, `kbd`, and mono rules) is reserved for machine-facing text: figures and numeric cells, record paths, eyebrows, step numbers, tool and part ids, schema field names and types, timestamps, durations, and JSON.

Tabular numerals (`font-variant-numeric: tabular-nums`) are enabled across `.hs-bench`. The scale runs from `--b-fs-1` (12px) to `--b-fs-5` (20px), with `--b-fs-6` (30px) for the Build page's question, with nothing below 12px. Labels, eyebrows, table headers, and region heads stay in sentence case with no uppercase (`text-transform: none`).

## 4. Layout

The shell (`.hs-bench`) is a full-viewport grid: a 44px white top bar (`.wb-top`) with a 1px `--b-line-strong` bottom border, an optional phone pane switcher (`.wb-panes`), and the docked body (`.wb-body`).

The Build tab is the exception (`data-calm` on `.hs-bench`): it is for somebody with a question and a drawer of broken things, so the Explorer, tab strip, jump box, Inspector, Console and pane switcher are hidden and one `Engineering workbench` button brings them back. Opening the Inspector or the AI panel on it brings them back too.

On other tabs, on desktop, `.wb-body` docks four regions with `--b-gap: 0px` and zero panel radius:

- **Explorer** (`.wb-explorer`, default 248px, resizable 200–460px): filter input and collapsible trees for client jobs, design-loop boards, HS tools, and outside tools.
- **View** (`.wb-viewport`, minimum 360px): tab strip over the active view (`Jobs`, the opening view, then `Preflight`, `Board`, `Machine`, `Layers`, `Measured`, and `Result` when live or a run exists), with `container-name: wbview` for responsive rails.
- **Inspector** (`.wb-inspector`, default 340px, resizable 280–560px): collapsible via the top-bar `Inspector` toggle (`data-inspector="open" | "closed"`); starts closed on `Jobs`/`Preflight` and auto-opens when selecting a tool, outside tool, or spine step.
- **Console** (`.wb-console`): docked beneath the viewport as a 34px collapsed strip showing the latest line, or an open log (default 180px, resizable 96–480px).

Regions are separated by 1px `--b-line-strong` rules inside `.wb-split` drag handles (no gutters). Handles expand their pointer target by 4px on each side and highlight in `--b-accent-line` on hover or keyboard focus. Pane sizes persist in `localStorage`.

Explorer, Inspector, and Console each start with a 32px `.wb-region-head` (`12px` semibold `--b-text-3`, 1px `--b-line` bottom border). The viewport starts with `.wb-tabs`: 32px borderless buttons where `.is-active` gets `--b-text`, weight 500, and a 2px `--b-accent` bottom border; a pulsing 6px `--b-accent` dot (`.wb-tab-busy`) marks `Result` during a run.

Below 1360px, `.wb-links` hides in the top bar (and `.wb-links` is also omitted in static showcase mode). At `max-width: 860px` (phone), the top bar grows to 48px, keeping the `Learn / Build / Audit` mode switcher visible in compact form while hiding the brand name, crumb, Inspector toggle, and jump-box label (shrinking `.wb-jump` to a 32px icon button), splitters hide, and `.wb-panes` provides a four-button pane switcher (`Browse`, `View`, `Inspector`, `Console`) driven by `data-pane` on `.hs-bench` so one panel shows at a time. On phones or without WebGL, 3D views fall back to text (`BoardTourText`, `MachineStoryText`) or KiCad render images (`BoardView`).

## 5. Patterns

### Step rail (`.wb-machine-rail`, `.wb-tour-rail`)

A 40px-minimum strip on `--b-panel` with a 1px `--b-line` bottom border. Ordered steps (`.wb-machine-rail-steps`, `.wb-tour-rail-steps`) scroll horizontally without scrollbars and connect with 14px `--b-line-strong` hairlines. Each step button (`.wb-machine-rail-step`, `.wb-tour-rail-step`) shows a marker, a mono index, and the step title.

Markers encode status or flow: `.wb-machine-rail-mark` reflects the stage's worst status for the active revision (neutral dot, red square `.is-fails`, dashed hollow circle `.is-not-run`, or amber dot `.is-stale`); `.wb-tour-flow` is an 8px circle in `--b-flow-data`, `--b-flow-power`, `--b-flow-usb`, or `--b-line-strong`. The active step (`.is-current`) is bold and underlined in 2px `--b-accent`. The right edge holds a segmented control for revision (`.wb-machine-rail-rev`, with `.wb-machine-rev-caption`) or tour mode (`.wb-tour-rail-mode`). Under `@container wbview (max-width: 1280px)`, non-current titles hide and connectors shrink to 10px.

### Floating card over 3D (`.wb-tour-card`, `.wb-machine-card`)

Anchored at `left: 14px; top: 14px; max-height: calc(100% - 48px)` (`400px` wide in the tour, `420px` in the machine view), using 95% `--b-panel`, `backdrop-filter: blur(8px)`, 8px corners, a 1px `--b-line-strong` border, and `--b-shadow-float`. Inside the scrollable body (`.wb-tour-body`, `.wb-machine-body`) sit a 12px mono eyebrow (`.wb-tour-eyebrow`, `.wb-machine-eyebrow`), a 20px (`--b-fs-5`) title (`h3`), description copy (`.wb-tour-what`/`.wb-tour-why` or `.wb-machine-shows`/`.wb-machine-note`), facts or checks (`.wb-machine-facts`, `.wb-tour-checks`, `.wb-tour-turn`), and collapsible or sectioned details (`<details class="wb-machine-more">`, `.wb-machine-section`). A pinned `.wb-tour-nav` footer holds `Prev`, `Play`/`Pause`, and `Next` (`.wb-flow-btn`).

### Facts tables (`.wb-machine-facts`)

Three-column tables comparing `Rev A` and `Rev B` per check, divided by 1px `--b-line` rules. Values (`.wb-machine-val.mono`) render in 14px mono and tint by status (`.is-given`, `.is-checked`, `.is-fails`, `.is-not-run`). Units (`.wb-machine-unit`) sit after a non-breaking space in 12px sans `--b-text-3`. Status chips (`.wb-machine-chip`) appear only for `fails`, `not run`, and `stale`; `given` and `checked` remain plain text with status and source in the cell tooltip. The active revision column (`.is-active-rev`) receives a `--b-accent-soft` fill (and `--b-accent` header text) unless both revisions are active together.

### 3D labels (`.wb-machine-tag`)

Projected from 3D world points into `.wb-machine-tags` on each frame. Each tag uses the same floating surface as the card (`max-width: 240px`, 12px text, `.wb-machine-tag-main` and `.wb-machine-tag-sub.mono`) with a status border (`.is-neutral`, `.is-given`, `.is-checked`, `.is-fails`, `.is-stale`, `.is-not-run`). By default a tag sits above its anchor with a 12px downward stem (`::after`); `.is-below` places it 12px below with no stem when sibling anchors would overlap. Tags hide (`opacity: 0`) when behind the camera, before an animation delay, or when their left edge would overlap the floating card (`x - offsetWidth / 2 < card + 14`).

### Measured page (`.wb-measures`)

Starts with a sticky section index rail (`.wb-measures-rail`, `.wb-measures-rail-step.is-current`) jumping to `#measure-checkers`, `#measure-routers`, and `#measure-predictions`. Inside `.wb-measures-body` (`max-width: 960px`), `.wb-measures-head` carries a mono eyebrow, 20px `h1`, and description. Each `.wb-measure` section pairs a 16px `h2` with its mono `.wb-record` path, question, optional 20px mono HS headline figure (`.wb-measure-headline`), `.wb-table` (with `.wb-bars` share bars and `.is-bad` for nonzero errors), `.wb-says`, and optional `.wb-boundary`. Rows starting with `HS` or `Hardware Splicer` get `tr.is-hs`: medium weight, a 2px inset `--b-accent` bar on the first cell, and `--b-accent` bar fill.

### Result page (`.wb-result`)

Opens with `.wb-result-head.wb-runbar`: mono eyebrow (`Result · <tool>`), 16px summary heading, `.wb-status` chip (`running`, `ok`, `problems reported`, `request failed`), mono duration, and an inline `JsonTree` when the summary is structured. `.wb-result-body` (`max-width: 960px`) stacks `.wb-block` sections with 12px `--b-text-3` `h3` labels and mono `.wb-count` totals for `Problems` (`.wb-problems`), auto-extracted `Result` tables (`.wb-result-tables`, up to 8 columns and 60 rows), `Sources` (`.wb-sources`), `Claim boundary` (`.wb-boundary`), and a collapsible `<details class="wb-raw">` containing the collapsible JSON `.wb-tree` and `.wb-args`.

### Build page (`.bd-*`, `builds.css`)

The opening tab when the engine is live (`/?tab=build`, one build at `&build=<id>`); hidden in the static showcase. Three states:

- **First screen**: the question at 30px over one white box (what it should do, `What do you have?`, budget, `Design it`), four example requests beside it that each start from something people throw away, and the finished builds below as picture cards. An example is a request, never a result, and what was typed before one can be put back. A card shows the design's picture, or its first pins where there is none; builds that ended early are plain rows under `Did not finish`. Each named thing is looked up in the donor catalogue and answered beneath its row: what it usually gives, what to test first, and in `--b-failed` what can hurt someone. A thing that must not be opened says so before anything else.
- **Working**: the two stages and one plain sentence per designer turn (`didWhat`), never a percentage.
- **Finished**: the picture or the 3D model on the left (or `CadEditor` holding SolidCraft; no left side at all for a design with no model), and `Parts`, `Put it together`, `Tests`, `Files` on the right. A build that did not pass opens on `Tests`. The sentence under the title (`meaning`) says what a pass covers; `Passed HS's tests` is the strongest label used. An edit saved from SolidCraft is a new file beside the design, and the page says the tests did not run on it.
- **Picture and 3D** (`usePicture`, `product_render.py`): a picture is drawn by Blender from the design's own geometry the first time somebody looks, and the 3D view stands in until it comes or where there is no Blender. It is captioned as a computer picture of something not built. In 3D, parts with colours of their own (`hs-part-*` materials) get `NeutralToneMapping`, a soft floor shadow and the picture's viewpoint; plain CAD and boards keep the grid and edges.
- **Wiring** (`Wiring.jsx`): a table drawn as a board. The dark column is the controller with its pin numbers, `--b-pad` its contact at each pin, and each wire leaves at its pin: `--b-flow-data` for what the board reads, `--b-flow-power` for what it switches, or the wire's real colour where the design has a wire list. Rows are grouped by what the pin does. It says only what the design declares, and is absent where it declares nothing.

### Client jobs (`.wb-job`)

The Jobs view shows one make-it-work job from its records (`/v1/bench/jobs/{name}`). The Explorer lists the jobs under `Client jobs`, each with a status dot (`.wb-mark-dot`: green circle for a passing last round, red square for a failing one); selecting one fills the Inspector with its verdict tallies, quote, controller and record path. The view opens with `.wb-job-head`: the record path as a mono eyebrow, a 20px title, the brief's opening paragraph, and facts (suite verdict as a `.wb-status` chip with its round, quote, parts). `.wb-suite-age` under the chip says when the verdict came from an older version of the suite (amber) or predates suite fingerprints (grey). A five-step `.wb-job-rail` follows (`Request`, `Design rounds`, `Process`, `Checks`, `Kit`), styled like the view tabs; it opens on `Process` when traces are recorded, otherwise on `Checks`.

- **Request**: every brief section as folding Markdown (`<details class="wb-job-section is-fold">`), the client's words and translation open.
- **Design rounds**: `.wb-rounds`, one row per logged round (number, status chip, time, designer and suite seconds), expanding to the grouped failures (`.wb-problems`) and the designer's reply (`.wb-md.is-quoted` on `--b-raised`). A restarted loop is marked with `.wb-round-resumed`.
- **Process**: a scenario list (`.wb-scenarios`, status dot, accent bar on the selected one) beside `TraceLanes`: small multiples on one time axis, one lane per quantity. Analog lanes (88px) draw the value as a 1.5px `--b-text` line over the band the suite holds it to (`.wb-lane-band`, a grey wash), the hard limit dashed in `--b-text-3`, and round gridlines labelled at the right (`gridTicks`, kept clear of lane edges). On/off lanes (18px) draw runs as `--b-text-2` bars. Scenario events are hairlines across every lane with labels in two rows above (`placeEvents`; a label with no room keeps only its tooltip). A `--b-accent` crosshair follows the pointer or the arrow keys and every lane's label column reads its value at that time. The scenario's failures follow as `.wb-problems`, then the trace note with the record path and the word "Simulated".
- **Checks**: the last round's report. Sections of scenario verdicts become `.wb-table.wb-checks` with a pass count; sections of measured values become key/value rows marked `measured`, with no pass count.
- **Kit**: a file list (`.wb-kit-files`) led by `Parts list and quote` (BOM table with line totals, the quote's fields rendered generically), then each design file: Markdown through `markdown.jsx` (React elements only, no HTML injection), SVG drawings as images on white, netlists and firmware as mono code.

## 6. 3D scenes

`sceneTheme(el)` in `sceneTheme.js` locates `.hs-bench` via `closest(".hs-bench")`, reads computed CSS custom properties, and converts them to `THREE.Color` values: `bg` (`--b-scene`), `floor` (`--b-scene-floor`), `grid` (`--b-scene-grid`), `grid2` (`--b-scene-grid-2`), `hemiSky` (`--b-scene-sky`), `edge` (`--b-scene-edge`), `accent` (`--b-accent`), `failed` (`--b-failed`), `power` (`--b-unknown`), `part` (`--b-scene-part`), `servo` (`--b-scene-servo`), `ring` (`--b-text-3`), and `flowData`/`flowPower`/`flowUsb` (`--b-flow-*`).

All three 3D views (`MachineStory3D`, `BoardTour3D`, `BoardViewer3D`) share the same studio render setup:

- `WebGLRenderer({ antialias: true })` with `SRGBColorSpace`, pixel ratio capped at 2, `ACESFilmicToneMapping` (exposure `1.0`), `PCFShadowMap`, and clear colour `theme.bg`.
- `RoomEnvironment` prefiltered through `PMREMGenerator` (`0.04`) as `scene.environment` at intensity `0.5`.
- Four lights: `HemisphereLight(theme.hemiSky, theme.bg, 0.35)`, white directional key (`0xffffff`, `2.0`, 2048×2048 shadows, radius `3`), cool rim (`0xa9bdd1`, `0.9`), and warm fill (`0xffe6cc`, `0.35`).
- A matte ground plane (`theme.floor`, roughness `0.96`, metalness `0`, receiving shadows) and a faint `GridHelper` (`theme.grid`, `theme.grid2`, opacity `0.45`, `depthWrite: false`). `MachineStory3D` adds linear `THREE.Fog(theme.bg, 120, 260)`.
- When a floating card is visible (`w > 900`), `camera.setViewOffset(w, h, -card / 2, 0, w, h)` centres the subject in the space beside the card.

In `prepareArm()` (`machineScene.js`), printed links use `MeshStandardMaterial` with `theme.part` (`roughness: 0.6`, `metalness: 0`), and `servo_*` nodes use `theme.servo` (`roughness: 0.36`, `metalness: 0.55`). Every mesh gets `EdgesGeometry(geometry, 32)` crease lines in `theme.edge` at opacity `0.5`. On the board (`boardBuild.js`), KiCad GLB meshes supply parts, pads, mask, silkscreen, and body while `.kicad_pcb` data supplies copper tracks, vias, and pours; tour highlights dim non-subject parts and translucent mask/body (`0.42`) so bottom copper shows, lighting active nets in the flow token with white instanced pulses.

`tintArmNode()` blends material colour 35% toward the tint and drives emissive intensity: `theme.accent` marks the active subject (passing sizing joints, fit parts, stress links; `theme.accent` also colours the actual-reach ring) and `theme.failed` marks failures. `desaturateArm()` mutes the arm before highlighting stress links.

Motion is driven by `createTweens()` (`machineMotion.js`) with cubic easing: reach-ring growth (0.9s), tint fade-in (0.6s), Rev A/B cross-fade (0.8s), revision split (1.4s), and 1.1s camera flights. `BoardTour3D` plays every 9s; `MachineStory3D` plays every 10s (switching Rev A to B mid-stage when revisions differ); `BoardViewer3D` supports `Spin` auto-rotation. Pointer-down pauses playback. On the `fit` stage, `rigArm()` and `playSweep()` (`machineKinematics.js`) loop joints across their recorded `clear_range` (`home → lo → hi → home` at `1.6 rad/s`, 0.35–1.6s per leg) while updating the live sweep tag.

Under `prefers-reduced-motion: reduce`, CSS disables all animations and transitions, `Play` is disabled in `BoardTour3D` and `MachineStory3D`, `Spin` starts off in `BoardViewer3D`, `MachineStory3D` snaps camera flights, skips tweens and joint sweeps, and freezes board pulses, and `MeasuresView` jumps without smooth scrolling.

## 7. Rules for new work

- Never add "verified", "ready", or "build-ready" badges. Statuses and labels come verbatim from the backend.
- Every figure displayed must come from a record, with its source or record path kept alongside it.
- Any new colour must be added as a `--b-*` token on `.hs-bench` (and mapped in `sceneTheme()` if used in 3D) rather than hardcoded in components.
- Check every change at `1600×1000` (desktop docked layout) and on a phone (`<= 860px`, pane switcher and non-WebGL fallbacks).
