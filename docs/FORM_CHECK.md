# Form check

HS tests that a design works and fits. Until 22 Dec 2026 nothing asked whether anyone would want to hold it, and a
169 x 143 x 36 mm brick passed every test as "a 3DS-like machine or foldable phone". `form_check` sets a design beside
real products and published guidance, and makes the designer start from one.

## What it does

- `data/form_references.json` holds 85 products of 17 kinds, each with its size and the page it was read from, what the
  good ones of a kind share (`lessons`, each shown by at least two products), where they disagree and what each choice
  gives up, and guidance on hands, lifting, worktops and walls. A figure that was not found on the pages read is null.
- The request decides the kind (`kinds_for`). It can be more than one. When none fits, the brief says so, gives the
  general guidance and nothing is compared.
- The brief (`brief_section`) puts form before CAD: `design/form.md` names one product the design follows, answers for
  each lesson, and weighs two or three different forms.
- The generated suite (section 8) then runs `check`. Against all products of the kind a line is `in line`, an
  `outlier` or `unknown`. Against the one product followed it is `matched`, `different` or `unknown`. An outlier or a
  difference needs a sentence in `machine.json` `form.reasons`, or it is a failure. Reasons are shown to the client.
- A product HS has no page for, or whose construction cannot hold the parts, is refused and no reason changes that.
- Parts inside count only from the parts list, with a size, a believable density and a solid of that size in the model.

`hs_form_check` gives the same to an agent, before drawing (request and contents) or after (a design folder).

## What it cannot do

It cannot judge beauty. Numbers catch a thing that is too big, too heavy, sharp or out of reach. They say nothing about
proportion, colour, how surfaces meet, or whether anyone would want it. A design with every line in line can still be
ugly, so a person has to look at the pictures. There is no score, on purpose.

It also does not check:

- how well a reason holds up, only that there is one and that it is shown;
- how far an edge is rounded, only that the outline has no sharp crease;
- hinge, finish and control layout against the product followed: those are the designer's word, and say so;
- how easily a machine tips over (the standard that sets a tilt test could not be read), noise, where a cable leaves,
  and access for refilling and repair;
- kinds with no products here: lamps, motorised curtains and vents, robot vacuums and other small robots, handheld
  kitchen tools, fans and air dryers, vehicles, furniture, toys, and large or floor-standing machines.

The limits (1.2 times the largest product, 3 times the volume of the contents, 1.5 times their mass, 10 % for a match)
are HS's rules of thumb. The kinds are small samples of four to eight products chosen for being well known and having a
readable page, not a survey, and nothing here shows how well any of them sold. The countertop and
outdoor kinds have one mass each, so mass is not compared there.

## How it did on products it had not seen

First run, 20 hand-held, desk and worn products: 14 not flagged, 6 flagged. After one rule was changed, 15 of 20. First
run, 5 machines and desk devices of kinds added later: 3 not flagged, 2 flagged. So about one real product in four is
asked for a reason; those flagged are the big ones of their kind. The 42 recorded requests, first run: 28 given a kind (24
sensible, 3 wrong, 1 right with a wrong one beside it), 14 none (3 of which should have had one). Details are in
`tests/test_form_check.py`.
