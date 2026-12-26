# Hardware Splicer design system

One product, in `apps/splice-ui/src/bench/` (`.hs-bench`): a start page, one page for a project or an example, and the expert tools inside it. The reference designs, the projects saved by the older workspace, a scene or device on its own screen and the list of scenes (`/library`, `/projects/<id>`, `/scenes/<id>`, `/devices/<id>`, `/advanced`) still use `apps/splice-ui/src/styles.css`; they carry the same top bar (`.hs-bar`) and accent and are otherwise not covered here.

## 1. Direction

Hardware Splicer is a workbench: one screen that a person never leaves, for somebody who builds and mends things and is not an engineer. The work lies on it like a drawing on a table, the tools and lists stand round it, and words are few. No place of it may look like a shop or a web page: a list is rows, not cards, and everything one does to a thing happens beside the thing. (The owner on the version before, 26 Dec 2026: some pages "look like catalogue".) An earlier theme that was dark all over was rejected as "dark and gaudy"; here only the frame is dark.

Three planes, told apart by their ground:

- **The frame** (`--b-chrome`, ink): title bar, rail and status bar. It holds still on every page.
- **The panels** (`--b-side`, `--b-panel`, warm grey): lists, inspector, dock.
- **The work** (`--b-paper`): the 3D view, drawings, tables and papers. The brightest thing on the screen.

Colour:

- **Marker yellow** says "this one", as one marks a drawing: solid (`--b-mark`) in the frame, thin (`--b-accent-soft`) in a list or a control, as a body in 3D (`--b-chosen`). The words on it stay black.
- **Ink** (`--b-accent`) is the primary action, of which there is one at a time.
- **Status colours** mark only status (`--b-clean`, `--b-failed`, `--b-unknown`, `--b-notrun`, `--b-recorded`), and every one can be read as text on `--b-side`.
- **All other colour belongs to the devices**: what a part is made of, which old device it came from, which wire carries what.

## 2. Tokens

Every `--b-*` custom property defined on `.hs-bench` in `apps/splice-ui/src/bench/bench.css`:

| Token | Value | Role |
| --- | --- | --- |
| `--b-ground` | `#d3d6d0` | Behind docked panes |
| `--b-paper` | `#fefefb` | The work itself: 3D, drawings, tables opened over it. The brightest thing on the screen |
| `--b-side` | `#dcdeda` | Lists at the side, the inspector, tab rows |
| `--b-chrome` | `#17191c` | The frame: title bar, rail, status bar |
| `--b-chrome-line` | `#0c0d0f` | Lines inside the frame |
| `--b-chrome-on` | `#2a2e34` | What is open, in the frame |
| `--b-chrome-ink` | `#f4f4f1` | Text in the frame |
| `--b-chrome-2` | `#a3a7ab` | Quiet text in the frame |
| `--b-mark` | `#ffcf33` | Marker yellow: the mark of HS, New, and what is open in the frame. Nowhere else |
| `--b-mark-ink` | `#17191c` | Text on marker yellow |
| `--b-link` | `#1f4fa8` | Links in running text |
| `--b-chosen` | `#e6ac00` | A chosen part in the 3D view |
| `--b-alarm` | `#e5484d` | A fault, in the frame |
| `--b-alarm-ink` | `#ff8f8f` | A fault as words, in the frame |
| `--b-panel` | `#f1f2ee` | The dock, forms and pages that are read |
| `--b-raised` | `#e6e8e3` | Stepped controls: jump box, search input, chips, active segment, iteration blocks |
| `--b-hover` | `#cfd2cc` | Hover fill for rows, buttons, chips, and top-bar links |
| `--b-line` | `#d2d5cf` | 1px hairlines inside panels, tables, and borders |
| `--b-line-strong` | `#b9bdb6` | Stronger 1px rules: top bar, splitters, table heads, floating borders, rail connectors |
| `--b-text` | `#15171a` | Primary text |
| `--b-text-2` | `#40454a` | Secondary text: descriptions, inactive tabs and steps, notes |
| `--b-text-3` | `#575c61` | Tertiary text: region heads, eyebrows, table heads, units, timestamps, record paths |
| `--b-accent` | `#16181b` | Ink: the primary action, the bar beside a chosen row, focus |
| `--b-accent-ink` | `#ffffff` | Text on ink |
| `--b-accent-soft` | `#ffe58a` | Marker yellow, thin: what is chosen. The words on it stay black |
| `--b-accent-line` | `#8a6d00` | The border of a chosen or focused field |
| `--b-clean` | `#0b6b45` | Status: clean, ok, connected, integrated, checked |
| `--b-failed` | `#b8232b` | Status: failed, fails, error, offline, bad table cells |
| `--b-unknown` | `#7f5000` | Status: unknown, stale, problems, candidate |
| `--b-notrun` | `#575c61` | Status: not run, idle dot |
| `--b-recorded` | `#3d444d` | Status: recorded outcome |
| `--b-flow-data` | `#2550f5` | Board tour data flow colour |
| `--b-flow-power` | `#c27c00` | Board tour power flow colour |
| `--b-flow-usb` | `#0e7490` | Board tour USB flow colour |
| `--b-radius` | `6px` | Default radius for buttons, inputs, and inner blocks |
| `--b-gap` | `0px` | Gutter between docked panes (splitters clamp to `max(1px, var(--b-gap))`) |
| `--b-font` | `"IBM Plex Sans", system-ui, sans-serif` | Interface sans-serif stack |
| `--b-mono` | `"IBM Plex Mono", ui-monospace, monospace` | Monospace stack |
| `--b-scene` | `#f6f7f3` | 3D canvas clear colour, fog, and viewport background |
| `--b-scene-floor` | `#ecede8` | 3D ground plane colour |
| `--b-scene-grid` | `#d3d6cf` | 3D grid major lines and 2D board-stage dot grid |
| `--b-scene-grid-2` | `#e0e2dc` | 3D grid minor lines |
| `--b-scene-sky` | `#ffffff` | 3D hemisphere light sky colour |
| `--b-scene-edge` | `#2b3038` | 3D arm crease edge lines |
| `--b-scene-part` | `#b4ada0` | 3D printed arm part colour |
| `--b-scene-servo` | `#2b2f35` | 3D servo housing colour |
| `--b-pad` | `#c9a24b` | The contact edge of a controller in the wiring picture |
| `--b-fs-1` | `12px` | Floor size: eyebrows, metadata, table heads, units, mono text, chips, tags, region heads |
| `--b-fs-2` | `13px` | Base body (`line-height: 1.45`), tabs, rail steps, table cells, descriptions |
| `--b-fs-3` | `14px` | Fact values, tour descriptions, command palette input, summary text |
| `--b-fs-4` | `16px` | Tool heading, Result heading, the project page's one sentence, Measured section headings |
| `--b-fs-5` | `20px` | Measured page heading and headline figure, floating 3D card title |
| `--b-fs-6` | `30px` | The start page's question and the Examples title; nowhere else |
| `--b-shadow-float` | `0 1px 2px rgba(16, 18, 24, 0.06), 0 8px 24px rgba(16, 18, 24, 0.08)` | Shadow for floating cards, tooltips, 3D tags, and command palette |

## 3. Typography

Interface prose, labels, and headings use IBM Plex Sans (`--b-font`). IBM Plex Mono (`--b-mono`, applied via `.mono`, `code`, `kbd`, and mono rules) is reserved for machine-facing text: figures and numeric cells, record paths, step numbers, tool and part ids, schema field names, timestamps, durations, and JSON.

Tabular numerals (`font-variant-numeric: tabular-nums`) are enabled across `.hs-bench`. The scale runs from `--b-fs-1` (12px) to `--b-fs-5` (20px), with `--b-fs-6` (30px) for the start page's question. The pages of the product are set at 14px (`--b-fs-3`); the expert tools at 13px (`--b-fs-2`), with nothing below 12px. Labels, eyebrows, table headers, and region heads stay in sentence case with no uppercase (`text-transform: none`).

## 4. Layout

From 1180px on, `.hs-bench.ide` is the workbench (`ide.jsx`, `ide.css`). A place puts its own things into the frame through `InTitle`, `InSide` and `InStatus`, and lays out the rest with `Bay`.

| Part | File | Holds |
| --- | --- | --- |
| Title bar, 42px | `TitleBar` | the mark, what is open and its version, the five steps of a project, `Go to` (Ctrl K), `New` |
| Rail, 62px | `Explorer: Rail` | Projects, Repairs, Devices, Examples, Tools, Help |
| List, 190 to 460px | `Explorer: Side`, `FileTree` | the list of that place; for a project also its parts, joins or steps, and its papers |
| Work | `Bay` `work` | the thing itself; its tables and papers open as tabs over it |
| Dock | `Bay` `dock` | tables one keeps an eye on: problems, tests; for a device its parts; for a repair what works and what can be at fault |
| Inspector, 260 to 620px | `Bay` `side` | what is chosen, else what the thing is; for a repair the next step |
| Strip | `Bay` `strip` | the line to whoever works on it |
| Status bar, 25px | `InStatus` | where it stands, what is open, the price, and whether the engine runs |

**Functions before words** (the owner, 26 Dec 2026: "the text is way too much exposition when functions and features would do wonders"). The inspector opens with figures (`Figures`), each the way to what it counts, and with what one can do (`Do`); prose stands folded under `About it`. A fact nobody knows is not a row of its own: what is not known is said once, in one line. A problem has a button that acts on it. The model has tools over it (`Toolbar`, `tools3d.js`), each with a key, and every tool gives a true figure or changes what is seen; nothing there is decoration.

**A board is a circuit, not a shape** (the owner, 26 Dec 2026). `Circuit.jsx` shows what `circuit_explain` works out: components grouped by what they do together, wires by what they carry. Wires have the colours of what runs in them everywhere: power orange, signal blue, ground slate. A chosen component is ringed and named in the 3D view even where another part hides it; a chosen wire is drawn along its copper, pale where it runs on the far side. In the outlined look a board is drawn by its own figures (`ink.small`): finer lines, fills that keep their depth, a dark edge, and a shadow of every part on the board, or small parts look flat and the board thick though every size is right. A part whose shape nobody published stands there as a plain grey block, and the caption says so.

Every edge (`Edge`) moves with the mouse and the arrow keys and is kept in `localStorage` under `hs.ide.*`. Ctrl B puts the list away. `/` opens the project one was in.

Below 1180px, and on a phone, there is no frame: `.hs-bench` is a 48px bar over one scrolling place (`.hs-main`, container `wbview`, which every responsive rule asks). `address.js` says which place an address means and rewrites addresses from when the workbench was a second app. These are its places:

- **Bar** (`TopBar`, `.hs-bar`): the mark, `My projects`, `Examples`, `Help` (the text of `docs/HOW_TO_USE.md`, at `/?view=help`), `+ New`. Nothing else goes in it. It says something about the engine only when HS is not running.
- **Start** (`Home`): the question at 30px over one white box with two halves, what it should do and what the person has; one line high until somebody goes to it once there are projects to show, so that eight of them stand on the first screen; then what is being designed or waits for an answer (`Now`), `My projects` as 16:10 picture cards, four across (two on a phone, without their summary), drafts that are not finished as a list with small pictures (older ones folded), and four examples. This is the only place a project is described.
- **Project** (`Frame`): name and standing on one line; the look on the left, about two thirds; on the right five tabs (`Overview`, `Parts and cost`, `Build steps`, `Tests`, `Files`), and `Expert tools` standing under them. An example uses the same frame.
- **Expert tools** (`ExpertTools`): a trail back to the project, then one tool over the whole width. The list offers only what can be opened on the project at hand, and names the file it opens on.

Below 900px the frame is one column: the tabs come first and stay at the top, the look belongs to the overview, and every other tab has the whole width to itself. A design that was never drawn puts what it is before its wiring or how far it got. Below 560px the segmented controls fill the width and inputs are 16px.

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

The newest test on sealed boards comes first (`SealedCheckers`), with what a row is and what weakens it in plain words. The method, the record's own terms and its file name stand under `How it was measured` (`Behind`).

Starts with a sticky section index rail (`.wb-measures-rail`, `.wb-measures-rail-step.is-current`) jumping to `#measure-checkers`, `#measure-routers`, and `#measure-predictions`. Inside `.wb-measures-body` (`max-width: 960px`), `.wb-measures-head` carries a mono eyebrow, 20px `h1`, and description. Each `.wb-measure` section pairs a 16px `h2` with its mono `.wb-record` path, question, optional 20px mono HS headline figure (`.wb-measure-headline`), `.wb-table` (with `.wb-bars` share bars and `.is-bad` for nonzero errors), `.wb-says`, and optional `.wb-boundary`. Rows starting with `HS` or `Hardware Splicer` get `tr.is-hs`: medium weight and `--b-accent` bar fill.

### Result page (`.wb-result`)

Opens with `.wb-result-head.wb-runbar`: mono eyebrow (`Result · <tool>`), 16px summary heading, `.wb-status` chip (`running`, `ok`, `problems reported`, `request failed`), mono duration, and an inline `JsonTree` when the summary is structured. `.wb-result-body` (`max-width: 960px`) stacks `.wb-block` sections with 12px `--b-text-3` `h3` labels and mono `.wb-count` totals for `Problems` (`.wb-problems`), auto-extracted `Result` tables (`.wb-result-tables`, up to 8 columns and 60 rows), `Sources` (`.wb-sources`), `Claim boundary` (`.wb-boundary`), and a collapsible `<details class="wb-raw">` containing the collapsible JSON `.wb-tree` and `.wb-args`.

### Where a thing stands (`.bd-standing`)

A mark and the words of `outcome()`. "Passed" is not used for a design anywhere, because a pass only ever meant that HS's own tests found nothing.

| Words | Means | Mark |
| --- | --- | --- |
| `Not finished` | its tests failed, it was stopped, or it broke; the panel says which | amber square |
| `Worked in simulation` | the tests ran clean; nobody else read it, or was asked and did not | see below |
| `Worked in simulation and reviewed` | and a second model read it and found nothing that blocks | see below |
| `Reviewed: problems found` | the tests ran clean and the reader disagrees | amber square |
| `Not tested` | HS had no test for what this machine does | hollow ring |
| `Built and tested` | a person's to give; not built yet | reserved |
| a kept project's own words (`Reviewed, not built`) | what its `project.json` says; HS adds no verdict | dark dot when reviewed, hollow ring when only designed, amber square when unfinished |

Green only where nothing that was asked for was left untested. Where something was, the mark is a half ring in grey and `, N not tested` follows. An example's record does not say what was left out, so an example is never green.

### What stands in the way (`InTheWay`, `.bd-way`, `obstacles.js`)

An unfinished design never shows HS's failure lines as they are. `obstacles()` sorts them into at most six groups (prices and parts list, the program, shape and 3D model, circuit and power, your own things, other checks), each a row with its count that opens on its points. A price says why it does not hold in one short sentence; instructions meant for the designer are left off; the same fault in five places is said once. The lines as HS wrote them are one fold further, under Tests. A new kind of failure lands in `Other checks` until it has a group.

### Tests (`Tests`, `.bd-counts`)

Three counts first: ran and worked, not tested, figures assumed (and `did not work` before them when there is any). Then what is wrong, `Not tested` with why, `Check with your own hands before you power it` as folds, and what the second reader said. Everything that ran, one by one, is folded last.

### A request before there is a design (`Between`, `Questions`, `Understood`, `Actions` in `Idea.jsx`)

One column of 680px. The engine's own sentence first (`status.says`, then `status.next`), never words made here from its state. The buttons are those in `status.do`; one of them is primary, or none while HS only waits. A question shows its suggested answer chosen, the others under it, and a place for the person's own. `Understood` keeps the person's lines (medium weight) apart from what HS assumed (each with its reason and `Change`). A changed line says `Yours now` or `Left out`, and starts a new version where the design is already on its way. The start page lists the same requests above the projects: what waits for the person first, then what is being made, then what waits by itself.

### A design being made (`Making`, `.bd-must`)

The frame of a finished project, holding only what has happened: the rules under the person's own words with `Works` or `Not yet` from the last test run, the round, the parts so far, what it looked up, and the draft's 3D model once there is one (`build_draft.py`). No percentage, no end time. Stopping asks once and says it can take a few minutes.

### A kept project (`KeptPage`, `Gallery`, `Guide`, `Reader`)

A design made outside HS's own designers. The same frame, filled from its `project.json`:

- **Pictures** (`Gallery`): one large, whole, never cropped (they carry words and sizes); its caption and a strip of the others under it; arrows, swipe, and a view over the whole window with `Full size` for drawings. `3D` and `Pull apart` stand beside it where there is a model.
- **Overview**: what it is, why it stands where it does, `Settle before you build`, then `Not known yet, and can wait` (a long point is its first sentence, the rest on `More`), one row for each other tab, what was asked. A version that is not the newest says so and offers `Go back to this one`.
- **Build steps** (`Guide`): one step open at a time, its picture, its text, `It is right when`, one button. What is done is kept on the device under the project's slug, so a new version goes on from there. A step carries the name its own guide gives it (`step_labels` in `kept_projects.py`: 0, 7, A), so "step 6" in a text is the step it means, and pressing it goes there (`projectLinks.js`). On a wide screen the large view follows the step; on a phone the picture is in the step and the button is 48px high.
- **Tests**: `check out`, `do not`, `not tested`, counted first and listed with failures first and what checks out last, each with how it was found (calculated, simulated, read, by hand). Then who read it, what they found and what is still open of that.
- **Documents** are read in the app at `?build=ID&doc=PATH`: text about 80 letters wide, tables at full width, the sections beside it. A link or a file name in the text opens when the project has that file.

### Parts and cost (`Parts`)

`From your own things`, `To find second-hand`, `To buy`. A reused part has no price, it has a test: `yours, test it first`. Under each price stands what it rests on (`priceSays`): found at a shop on a day, an estimate, or not checked.

### Versions (`versions.js`)

Designs of one request share a card: those made from one another (`after`) and those that ask for the same thing in the same words (`asks`). The card shows the newest of those that got furthest; the page has a menu of all of them.

### The look (`Look`, `.bd-view`, `.bd-view-bar`)

`Picture`, `3D` and `Pull apart` are three ways to see the same model; the parts travel apart in 0.7s and a slider then sets how far. The picture is drawn by Blender from the design's own geometry the first time somebody looks (`usePicture`, `product_render.py`), and the 3D view stands in until it comes. `FittedPicture` finds the thing in the picture and draws it to fill the space, never cropped (`fit.js`). The line beside the control says it is a computer picture and that nothing has been built. A design without a model shows its wiring there instead, and one that ended before anything was drawn shows how far it got (`HowFar`). In 3D, parts with colours of their own (`hs-part-*` materials) get `NeutralToneMapping`, a soft floor shadow and the picture's viewpoint; plain CAD and boards keep the grid and edges.

### Overview (`.bd-says`, `.bd-wrong`, `.bd-goes`)

One sentence at 16px on what was shown and what was not (`meaning`), what is wrong if it is not finished (`whatIsWrong`), one row for each other tab with its key figure (`glance`), and what the person asked for. No jargon and no "evidence" or "authority" wording at this level.

### Pulled apart (`parts3d.js`, `.bd-names`)

A part is the unit, not the pieces it is drawn from: a display of 36 boxes moves as one. Large parts that lie in one another come apart along the stack's thin side, in their order; a small part stands off the face it sits on; what is printed on a part stays on it. The names stand beside the model, large first, copies counted, many alike as one line (`Key 75`), all fasteners last; pressing a name lights those parts up, and a part names itself under the pointer or a finger. On a phone the list opens with `Names`. A model that was drawn pulled apart is used as it is. While a CAD file is being converted the view says so and counts the seconds; a kept project's files are converted when its page is opened, before anybody asks for them.

### Wiring (`Wiring.jsx`)

A table drawn as a board. The dark column is the controller with its pin numbers, `--b-pad` its contact at each pin, and each wire leaves at its pin: `--b-flow-data` for what the board reads, `--b-flow-power` for what it switches, or the wire's real colour where the design has a wire list. Rows are grouped by what the pin does. It says only what the design declares, and is absent where it declares nothing.

### Circuit check (`PreflightView`)

Opens on the project's own circuit files. A `.kicad_sch` names its parts but not what each wire joins, so finding nothing in one reads `Wires not checked`, never a pass.

### The full record of an example (`.wb-job`)

An expert tool: one make-it-work job from its records (`/v1/bench/jobs/{name}`). The view opens with `.wb-job-head`: the record path as a mono eyebrow, a 20px title, the brief's opening paragraph, and facts (suite verdict as a `.wb-status` chip with its round, quote, parts). `.wb-suite-age` under the chip says when the verdict came from an older version of the suite (amber) or predates suite fingerprints (grey). A five-step `.wb-job-rail` follows (`Request`, `Design rounds`, `Process`, `Checks`, `Kit`), styled like the view tabs; it opens on `Process` when traces are recorded, otherwise on `Checks`.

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
- Check every change at 1440 and 390 px wide, on a project with a picture, one without, and one that is not finished.
