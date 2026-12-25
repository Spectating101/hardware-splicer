# A device drawn inside and out (what the screen shows under "Inside")

For the model a person looks at: covers turn to glass, every part can be clicked, leads run from contact to contact. Do it for the old device a design starts from and for the finished thing. `inside_model/` beside this file holds the pieces; the slim deck (two phones, 103 bodies, 4.6 MB, 45 seconds to build) in HS's `examples/inside_models/slim_deck/` was made this way.

```python
import sys; sys.path.insert(0, "/hs/skills/hs/inside_model")     # run with cad-python; nothing else is needed
from kit import *; import art, parts
```
Copy `inside_model/` into `design/cad/` so that the design can be drawn again without HS.

## The way

1. **Look first.** Find teardown photographs of the very model (iFixit, eWiseTech, repair videos), or the shop's own pictures of a bought part, and open them. Note for each what it is of: a sister model is not the model. Read published figures (outline, thickness, battery size). Photographs are for looking: copy no picture and no logo into the model.
2. **Straighten and measure.** Correct the photograph to the published outline (`ImageTransform.QuadTransform` over the four corners), lay a 10 mm grid over it, and write places down in millimetres. Say how good they are ("1 mm near the middle, 2 mm at the rims"). Heights are rarely seen: take measured ones, and make the rest add up to the real thickness.
3. **List the bodies before drawing.** One body for each thing a person could take out or point at. `unit(name, says, source, layer, module, cover)`:
   - `name`: what a repairer calls it. `says`: what it does, one sentence.
   - `source`: "seen on ...'s photographs", "taken from the sister model", "measured by ...", "the shop's page", "from the design" or "assumed". Never leave it out and never raise it: a chip that must be there but is not seen is "that it is there: published; its place: assumed", and the print on it says so too.
   - `layer`: 0 comes off first (back cover), then 1, 2 ... as a repairer takes it apart. Pull apart uses it.
   - `cover=True`: it hides others, and turns to glass. `module`: the id in the device's map, so that a click opens needs and gives.
4. **Draw with real heights.** A board looks printed when everything on it is flat. Lids 1 to 1.5 mm proud with a folded edge (`parts.shield`), plugs with their clamps (`parts.plug`), chips on balls or legs (`parts.chip`), the small parts strewn (`parts.small_parts`), pin rows, terminals, capacitors, screws with their slots, flat cables with round corners (`kit.band`), round leads with slack (`kit.cable`). Edges that catch light need a small bevel (`top=` of box, cyl and poly).
5. **Materials and surfaces.** Take names from `kit.MAT`; add one rather than bend one. Pictures on faces are drawn by `art`: `board` (tracks, screw seats, print), `flex`, `battery`, `chip`, `etched` and `brushed` metal, `foil`, `sheet`, `label`, `cover`. Print only what is known of the part, or that it is drawn.
6. **Leads, only from what is known.** Where a cable really lies, give its unit `runs=[{"is": "battery", "from": module, "to": module, "at": p.way((x, y, z), ...)}]`, first point at the giving contact. Volts, amps and kind come from the device's map and the joins in `splice.json`, not from the model. A cable that must exist but was not seen gets no `runs`: `contact=True, way="picture: its way is not known"`. The screen then draws it dashed. A thing that sends by radio gets `radio=True`, and the join in `splice.json` says `"kind": "radio"`.
7. **Write it out.** `export(path, groups, pictures, title, extras=...)`; the same body in two places is stored once. `step(path, groups)` for the STEP. If it lies open to be looked into, say how in `extras["inside"]` (`deck.py` shows a hinge: `turn`, `over`, `from`).
8. **Look, beside the photograph.** Same size, same side, then once very near. Write down what gives yours away and mend the first three. What it was for the deck: corners of cables too sharp, colours too pure, print too large and too sparse, parts flat, holes cut through screw seats. Then look at it in HS: Inside, a click on a chip, a cable and the battery, Pull apart, the cut, and a phone's width.

## Follow the photograph, do not strew

What made the first board look false was not the drawing of its parts but where they lay: scattered evenly, by chance. On a real board they stand in rows and clusters round the chip they serve, with bare board between.
- Count on the photograph how many parts lie on a square centimetre, at three places, and draw as many there.
- Read the places of everything above 1 mm off the straightened photograph (`lot(..., down=...)`), and strew only what is smaller, inside the outlines where it is seen.
- Tracks run from a contact to a contact. A surface that mirrors (graphite, foil) gets fine lines, not wide waves: waves mirror as clouds.

## Limits

- At most 6 MB and 300,000 triangles; `export` says when it is more. First fewer small parts, then a larger `tol`, then smaller pictures (10 to 30 points for a millimetre is enough).
- An hour is enough for a device: half of it looking and measuring. The outside, the board, the battery, the plugs and cables first; the rest only if they are good.
- Do not invent the inside of a thing nobody has opened. Draw its outside, and say that the inside is not known.
- The model is a picture of what is known. It is no proof that a thing fits: that is measured on the STEP by HS.

To show the finished thing working, go on with `running-view.md`.
