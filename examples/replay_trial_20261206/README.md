# Replay trial, 6 December 2026: HS on four builds other people made

Nothing here was built or measured by HS or its maintainers. Four publicly documented builds were split by a separate
worker into what the builder knew beforehand (`cases/<id>/intake.json`) and what happened (`sealed/<id>/`). HS was run
on the intakes only (`run/run_cases.py`, which records every input the operating agent chose), its outputs were hashed
(`run/outputs.sha256`), and only then were the sealed files opened and scored against `run/RUBRIC.md`, which was
written first. This is replay evidence about whether the tools fit real joints. It is not physical proof of anything.

Scored after the outputs were frozen. The frozen outputs are in `run/frozen/`; the runner wrote them to a folder named `outputs`, a name this
repository ignores, so the folder was renamed when the record was filed. The files and their digests are unchanged.

HS at 625669e7. Four documented builds by other people; the tool saw only cases/*/intake.json.
Selection was not fully blind on the worker's side (it read outcomes before keeping cases; see sealed/selection_log.md).

| | case01 fan to duct | case02 three fans on a GPU heatsink | case03 D-shaft to hex hub | case04 two 40 mm fans in a 1U supply |
|---|---|---|---|---|
| A. Joint expressible in hs_adapter_bracket | no: a duct end has no hole pattern, and there is no collar | no: one plate carries four patterns; the tool joins two | no: a coaxial hub is not a hole pattern | no: a spacer shares one pattern through both fans; the tool sees a collision |
| A. Wiring expressible in hs_harness_check | none | yes | none | yes |
| B. Measurements that mattered, named by HS with an instruction | 1 of 3 (fan pitch and hole diameter; not the duct diameter, not the opening against the fan bore) | 1 of 4 (fan pitches; not the 0.5 mm error in a 310 mm hole spacing, not print shrinkage, not the screw-to-screw distance as a quantity) | 0 of 4 (shaft numbers were taken as known because a seller listing was entered as datasheet; no entry for hex socket, hole depths or printed screw clearance) | 3 of 4 (fan pitch, the supply connector's pinout, fan current against what the supply gives; not the spacer height) |
| C. Documented problem flagged by name | no problem documented | partly: bed_fit failed on a 320 mm plate (the builder split it in two for the bed) and hole_web failed between a rail screw and a fan screw (the builder: these "sit very close together at the corners"); the hole-spacing error and shrinkage were not flagged | no: first print failed on 3.2 mm holes for M3 and on the bore fit; HS built nothing here | yes, with the cause unproven: HS blocked the harness for two tach outputs driving one pin, the topology the builder used; the supply shut down and the builder suspected the PWM/TACH wiring |
| D. Geometry match | no solid | no solid (refused on fail) | no solid | no solid |

Nothing HS asserted was contradicted by an outcome: it passed nothing.
In case02 the harness block (three tach outputs on one pin) came from the topology the agent drew from the intake;
the builder's header had a separate sense pin per fan, so that is HS catching the agent, not the builder.

## What this says
* The bracket generator could not take any of the four real joints. Two measured hole patterns on a plate or an L is
  narrower than what people build: several patterns on one plate, a shared pattern (spacer), a round collar, a hub.
* The harness check was usable on both cases with wiring and gave one specific, relevant block.
* The measurement list names what it has entries for. It has none for a round duct, a bore, a hex socket or a depth,
  and it does not question a seller listing entered as a datasheet for an off-brand part.
* Two things that decided real builds are absent from HS: the allowance a printed hole needs over the ISO clearance
  (3.2 mm failed for M3, 3.6 mm was used; 4.3 to 4.4 mm for fan screws), and what a 0.2 mm reading error or 0.5 to 0.7 %
  print shrinkage does to a hole spacing over 300 mm (the builder used a 1:1 paper template to find it).

These four cases are now development cases and cannot be reported as blind again.
