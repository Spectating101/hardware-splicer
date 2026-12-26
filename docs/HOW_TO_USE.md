# How to use Hardware Splicer

Hardware Splicer (HS) helps you mend a thing, understand it, use its good parts for something new, or build a machine from cheap parts. Everything here was worked out and tested on a computer. Nothing has been built.

## Find your way

HS is one workbench. On a computer screen everything stays in its place:

- **Far left**: Projects, Repairs, Devices, Examples, Tools and Help. Press one to see its list; press it again to put the list away.
- **The top**: what is open, its version, and for a project its five steps. **New** begins something. **Go to** (Ctrl K) finds any project, part, page or device by a few letters.
- **The middle** is the thing itself, with tabs for its pictures, wiring, parts, cost and files. **Under it** stand its problems and tests. **Beside it** is whatever you chose.
- **The line under the work** is for whoever works on it: say what should be different, or ask.

**Tools for the model** stand over it, each with a key:

| Tool | Key | What it does |
| --- | --- | --- |
| Measure | M | press two points; a corner near the pointer is taken exactly |
| Sizes | S | how wide, deep and high the whole is, or the part you chose |
| Cut | C | cuts it open across, deep or high, from either side |
| Pull apart | X | moves the parts away from each other |
| Hide, Only this, Zoom | H, I, Z | for the part you chose; A shows all again |
| Front, Side, Top, Corner | 1, 2, 3, 0 | looks at it square on, or as it began |
| The camera | | saves the picture with what was measured in it |

What is measured is the model, not a thing in your hands: before you cut, hold a caliper to the real part.

**Circuit**, beside Problems and Tests, says how a circuit works: how the power runs from the socket to each part, what every component does there, and what every wire carries. Press a component to see where each of its pins goes; press a wire and it lights up on the board, along its real copper. It works for circuit boards and for things wired by hand. HS works this out from the connections alone, so it says nothing where they do not settle it, and it can be wrong: of 100 statements drawn at random from 148 circuits of other people, 2 were wrong and 2 said little. An AI judged them, and each fault it named was looked up in the circuit. It does not show that a built board works.

**What you can do** beside a project: take the shopping list as a table, check before you buy, compare two versions, edit the shape, change a size, build step by step, take all files. **Settle it** beside a problem gives it to whoever works on the project; that uses your own plan.

Every edge can be moved, and HS remembers it. It opens on the project you were in. On a phone or in a narrow window the same things stand under each other, and the first page asks what you want to do.

## You have a circuit board file

Let a KiCad board (.kicad_pcb) go anywhere on HS, or press **Open a file**. It stands there in 3D with how its power runs and what each part is for. Beside it: walk through it, check it for faults, save it as one page that opens anywhere, see what is not explained, or say that yours does not work. HS works the sentences out of the connections by rules; in a blind test 1 of 113 was wrong. The board stays on this computer. Where the 3D shape of one of KiCad's own standard parts is not here yet, HS fetches that shape by its library name.

## Something is broken, or you want to understand it

1. Press **New**, then **Mend or understand something**. Say what it is and what it does not do any more; one of the two is enough. Photographs help and are not needed.
2. **Begin** keeps everything on this computer. On the page of the thing HS asks who may look at it; nothing goes to an AI before you have said so there.
3. The device stands in the middle, with what is in doubt marked on it. HS names what may be at fault and gives you one thing to try or measure at a time: where to hold the probes, what should be there, and who says so. It never leads you to the mains, into a battery cell, or to more than 60 V.
4. It ends in a part, in "cannot tell", or at a workshop. Then it says what mending costs, and whether that is worth it against a used one.
5. **Build something out of it** takes the thing and its fault into a new project, without the part that is dead.

HS narrows a fault down; it does not replace somebody who repairs such things. In three trials that counted, it was right once, had the right part first without being sure once, and named the wrong part once.

## Build something

1. Press **New**, then **Build something**. One rough sentence is enough, in any language. Add what you have by the name on it, broken or not.
2. For devices HS knows you can look inside, take parts out and feed them from something else you own. A supply that would destroy a part is refused, with the reason.
3. Choose who works on it. **Work on it here, with me** opens the project at once: you see each change and can say something at any time. It takes from a quarter of an hour to an hour. The line at the foot says what is being done, and you may leave the page.
4. **Keep as a new version** keeps what is there, finished or not. What is missing is listed.

## Read a project

- **The words at the foot of the workbench** (on a phone, under the name) say where it stands. "Reviewed, not built" means that somebody other than its designer read it as it is now. It does not mean that it works in your hands.
- **Parts and cost**: what comes out of old things, what to buy and where, with delivery.
- **Worth**: what making one costs you in money and hours, what a finished one costs, and what HS advises: build it, buy it, mend it, or do not.
- **Checks** and **Tests**: what holds, what does not, and what nobody has tested. Read this before you buy anything.
- **Before I buy**, under Checks: an AI reads every bought part's shop page, and you see our 3D model beside the shop's photo, from the same angle, with what differs. It takes about fifteen to twenty minutes on your own plan, and only when you press it.
- **Build and change**: one step at a time, each with how to know that it is right.
- **3D** is drawn with outlines, each part in its own colour; **As it looks** shows it lit, **Inside** opens it, **By source** colours it by the old device each part comes from. **Pull apart** and, for some, **How it came together**: only what HS worked out moves.

## Devices HS knows from the inside

They are listed below, and on a computer screen also under **Devices**. For any other, name it with its model number and press **Have it looked up**. An AI reads the maker's papers, teardowns and forums on your own plan, only when you press it, and such a map always says that nobody checked it.

## Check a circuit

Open **Tools** at the far left (on a phone, the link at the foot of the first page) and choose **Check a circuit**. HS and the open checkers on this computer read a KiCad schematic and say who found what. Hold every finding against the data sheet of the part before you change anything: some are wrong.

## Use your own agent, or bring in a design

- **My own agent does** writes a folder that an agent in your terminal can work from; HS tests what comes back. See docs/AGENT_WORKSHOP.md.
- A design made elsewhere: put a `project.json` in its folder and run `hs-project keep FOLDER`. `hs-project check FOLDER` says what is missing.

3D stage: parts after [Teardown](https://github.com/elvarofficial/teardown), MIT, elvarofficial and whaleyxbt.
