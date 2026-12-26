# How to use Hardware Splicer

Hardware Splicer (HS) helps you mend a thing, understand it, use its good parts for something new, or build a machine from cheap parts. Everything here was worked out and tested on a computer. Nothing has been built.

## Something is broken, or you want to understand it

1. On the first page, choose **What is broken, or what do you want to understand?** Say what it does and what it does not do any more. Photographs help and are not needed.
2. Choose who looks at it. **Nobody** keeps everything on this computer, and HS asks before anything goes to an AI later.
3. HS names what may be at fault and gives you one thing to try or measure at a time: where to hold the probes, what should be there, and who says so. It never leads you to the mains, into a battery cell, or to more than 60 V.
4. It ends in a part, in "cannot tell", or at a workshop. Then it says what mending costs, and whether that is worth it against a used one.
5. **Build something out of it** takes the thing and its fault into a new project, without the part that is dead.

HS narrows a fault down; it does not replace somebody who repairs such things. In three trials that counted, it was right once, had the right part first without being sure once, and named the wrong part once.

## Build something

1. Choose **What do you want to build?** One rough sentence is enough, in any language. Add what you have by the name on it, broken or not.
2. For devices HS knows you can look inside, take parts out and feed them from something else you own. A supply that would destroy a part is refused, with the reason.
3. Choose who works on it. **Work on it here, with me** opens the project at once: you see each change and can say something at any time. It takes from a quarter of an hour to an hour. The line at the foot says what is being done, and you may leave the page.
4. **Keep as a new version** keeps what is there, finished or not. What is missing is listed.

## Read a project

- **The words at the top** say where it stands. "Reviewed, not built" means that somebody other than its designer read it as it is now. It does not mean that it works in your hands.
- **Parts and cost**: what comes out of old things, what to buy and where, with delivery.
- **Worth**: what making one costs you in money and hours, what a finished one costs, and what HS advises: build it, buy it, mend it, or do not.
- **Checks** and **Tests**: what holds, what does not, and what nobody has tested. Read this before you buy anything.
- **Before I buy**, under Checks: an AI reads every bought part's shop page, and you see our 3D model beside the shop's photo, from the same angle, with what differs. It takes about fifteen to twenty minutes on your own plan, and only when you press it.
- **Build and change**: one step at a time, each with how to know that it is right.
- **3D** is drawn with outlines, each part in its own colour; **As it looks** shows it lit, **Inside** opens it, **By source** colours it by the old device each part comes from. **Pull apart** and, for some, **How it came together**: only what HS worked out moves.

## Devices HS knows from the inside

They are listed below. For any other, name it with its model number and press **Have it looked up**. An AI reads the maker's papers, teardowns and forums on your own plan, only when you press it, and such a map always says that nobody checked it.

## Check a circuit

Open the **Expert tools** on a project, or the link at the foot of the first page, and choose **Check a circuit**. HS and the open checkers on this computer read a KiCad schematic and say who found what. Hold every finding against the data sheet of the part before you change anything: some are wrong.

## Use your own agent, or bring in a design

- **My own agent does** writes a folder that an agent in your terminal can work from; HS tests what comes back. See docs/AGENT_WORKSHOP.md.
- A design made elsewhere: put a `project.json` in its folder and run `hs-project keep FOLDER`. `hs-project check FOLDER` says what is missing.

3D stage: parts after [Teardown](https://github.com/elvarofficial/teardown), MIT, elvarofficial and whaleyxbt.
