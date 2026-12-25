# How to use Hardware Splicer

Hardware Splicer (HS) turns something you want, plus things you own, broken or not, into a design you can build: parts with prices, steps, program, 3D model and tests. Everything here was made and tested on a computer. Nothing has been built.

## Look at a design

Open one under **My projects**.

- **The words at the top** say where it stands. "Reviewed, not built" means that a reader other than its designer went through it. It does not mean that it works in your hands.
- **Overview**: what it is, and what must be settled before you build.
- **Parts and cost**: what comes out of old things, what to buy, where, and what kind of price it is.
- **Build steps**: one step at a time, each with how to know it is right. The steps you have done are remembered on this device.
- **Tests**: what checks out, what does not, and what nobody has tested.
- **Files**: documents to read here, and everything in one download.
- **3D** and **Pull apart**, under the picture: turn it, take it apart, and press a part to see its name.

## Make a new one

1. Type what you want on the first page. One rough sentence is enough, in any language.
2. Add what you have, by the name on it ("Xiaomi 11 Lite 5G", "Epson L3110"), and what is wrong with it. HS says what it takes it for; where the name leaves that open it asks. Put it right there if it is wrong.
3. Press **Design it**. HS writes down what it understood. Change any line that is wrong; the design then starts again with your words. Sometimes it asks a question first.
4. You can leave the page. A design takes about an hour, and longer when the free accounts are busy. What is being made, and what waits for you, stands on the first page.
5. "It passes HS's tests" is a good sign, not a promise. Before you buy anything, read what is **not tested** and what the second reader found.

A design that does not pass yet stands under the drafts. **Go on with this one** lets a designer work on it further.

## Start from an old device

HS has maps of some devices: what is inside, what each part needs to work elsewhere, what it runs without, and what others made of it, each with where that comes from. They are listed on the first page and at the foot of this one. **Start from this**, on a map or on one of the things it can become, fills in the form for you.

A device without a map can be looked up: name it with its model number under what you have, and press **Have it looked up**. Claude reads the maker's papers, teardowns and forums for ten to forty minutes on your own plan, and only when you press it. Such a map says wherever it is used that HS made it and that nobody checked it.

## Let a strong agent do it

This has given the best designs so far.

- On a request that waits, was stopped, or does not pass yet, choose **Hand it to my own agent** and paste the line it gives you into a terminal with Claude Code. When the agent is done, choose **Bring the design back**; HS then tests it.
- Or tell Claude Code: *Read docs/AGENT_WORKSHOP.md in Hardware Splicer and design ... with hs-job.*
- **Let Claude Code design too, on my own plan** is in the settings beside the budget. HS then calls Claude itself. It uses your Claude plan's allowance and never a paid key. It is off until you turn it on.

## Check a circuit

Open the **Expert tools** on a project, or the link at the foot of the first page, and choose **Check a circuit**. Drop a KiCad schematic in. HS and the open checkers installed on this computer (up to four) read it and give one short list that says who found what, and which of them did not run. **Have Claude read the circuit** finds far more. The button is there only when Claude is let in.

## Bring in a design made elsewhere

Put a `project.json` in its folder and run `hs-project keep FOLDER`. `hs-project check FOLDER` says what is missing.

3D stage: parts after [Teardown](https://github.com/elvarofficial/teardown), MIT, elvarofficial and whaleyxbt.
