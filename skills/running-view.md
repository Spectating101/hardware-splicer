# A design that runs (the "Running" view and the moving card)

The whole window shows the finished thing working: light runs in its leads, contacts close, the picture flies. Make it when the thing does something worth seeing and HS holds a run of it, or can be asked while it runs. First draw the model after `device-inside-model.md`; this file is about what comes after.

## Two kinds of scene

| | Staged | Acts by itself |
|---|---|---|
| For | a thing with a program HS has simulated (`playback.json`) | a thing whose use is the show: typing on it, aiming it |
| Model file | `..._running.glb`, what moves in bodies of its own | `..._live.glb` |
| Written as | `stages/<name>.js`: `about` and `build(ctx)` | `stages/<name>/scene.js`: `mount(el, {model, extras, ask})` gives `{alone: true, dispose}` |
| Example | the test box, `stages/testBox.js` | the slim deck and the flying-picture light |

The model says which scene is its own: `asset.extras.stage`, listed in `STAGES` in `apps/splice-ui/src/running/show.js`. A design with a run and no staging gets the plain one: its parts light up as HS switched them. Look at that first; often it is enough.

## The common pieces (`apps/splice-ui/src/running/kit/`)

Use them. Write a new one only when two scenes need it.
- `stage.js`: dark room, lamp, mat, dust, camera flights, red alarm light, and the way without a graphics card.
- `picture.js`: from the scene to the screen. Glow, tones, and pictures gathered over time so that no edge has steps, moving or still. It never draws fewer points than the screen has; do not make it faster that way.
- `light.js`: light that runs in a lead. It lies on the line the model drew (`runs.at`), moves with that body and is hidden with it. Never draw a light beside its cable.
- `acrylic.js`: clear casings. No lamp is asked for them, because glass fills the picture.
- `forms.js`: rounded frames and panes. `story.js`: what a signal is at a moment, and how fast the clock runs: about a twentieth at an order of the program, fast where nothing happens.
- `ask.js`: `contactOf` asks HS about a voltage at a contact while the scene runs; `figuresOf` reads the figures the model carries.

The staging itself is free-hand and belongs to one device: which places the eye visits, what moves, what a hand does.

## What may be shown

- A value or a moment comes from HS: its run, its answer now, or `extras.figures`, where each figure is `{"is": ..., "from": ...}`. A project folder cannot bring a run of its own; HS carries on only the one it holds.
- An order of the program is simulated. That a relay followed, a wire grew warm or a lamp lit is drawn after the order: say so.
- One line at the foot says what is computed, what is assumed, what is only look, and that nothing is built.
- What was not simulated stays dark.

## The way

1. Write the story in six lines or fewer, and which one second is worth coming for. Give that second a close view that fills a third of the picture with the one part it is about.
2. Draw the model finer where the eye comes close: `cable.turn`, `cable.sides`, and `tol` and `ang` of `export`. No straight piece may show at the closest view, and no edge without a small bevel. About 9 MB is the most.
3. Put it on the stage. Look at it still and in flight, at 1920 and at 390 wide, and without a graphics card.
4. Measure on the machine it is for, with its own browser. When it is slow, look first at clear surfaces (each point is drawn again for every layer), then at point lights (each is reckoned for every point), then at shadows.
5. The moving card: 4 to 8 seconds, 540 wide, at most 2 MB, as `pictures/running.webp`. It starts and ends on something that can be recognised. It moves only while one points at it, and not for who asked for less motion.
6. `dispose()` takes everything away: after closing, one canvas fewer than before.
