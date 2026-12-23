# The two-phone cyberdeck: what to do first

Two used phones on an ordinary hinge. Leave both phones unopened: opening them saves about 4 mm and adds the risk of a damaged battery.
Nothing here has been built. Without a link between the screens this is only two phones on a hinge, so the link comes first.

## Test 1: do the two screens work as one? (NT$0, about an hour)

**Link them by cable, not Wi-Fi.** It is faster, needs no pairing, and comes back after a restart. In 2025 a user [played 3DS games across a OnePlus 8T and a Pixel 3](https://github.com/azahar-emu/azahar/issues/351#issuecomment-2809708957) this way, with some crashes. Sources, other apps, delay figures and phone models: [LINK.md](LINK.md).

The **main** phone runs everything. The **second** phone shows and touches an extra screen of it. Use shop phones with **no personal accounts**: the app gets full control of the main phone.

**You need:** two phones, a USB-C OTG adapter, and a USB-A to USB-C cable that carries data. The main phone should have Android 13, 14 or 16 (10 to 12, and a Pixel on 15, are known to be trouble).

1. **Main phone:** Settings, About, tap **Build number** seven times (Xiaomi: the OS version). In Developer options turn on **USB debugging**. Samsung: also turn **Auto Blocker** off. Xiaomi: also turn on **USB debugging (Security settings)** and restart. Set the screen timeout to its longest.
2. **Second phone:** install [ScrcpyForAndroid](https://github.com/Miuzarte/ScrcpyForAndroid/releases), the `arm64-v8a` file. Set its battery use to **Unrestricted**.
3. Put the OTG adapter in the **second** phone and run the cable to the **main** one. On the second phone tap the entry under **USB Connection**. Allow it on both phones, ticking "always".
4. Tap **Start**. You should see the main phone's screen and be able to touch it.
5. Stop. Open **All parameters** and set `--new-display` to `1920x1080` and `--start-app` to an app such as VLC. Start again: now the second phone shows its own app while the main phone shows something else.
6. Use both for 30 minutes, then restart the main phone and see what it takes to get the link back.

- **Go on:** its own app on the second screen, touch works, no drop in 30 minutes, and the delay does not bother you.
- **If the delay bothers you, or for DS and 3DS games:** try [Pantalla Dual](https://github.com/ISoledadSS/pantalla-dual), made for exactly this. It is only weeks old, in Spanish, and almost nobody has used it. The steps are in LINK.md.
- **Stop:** it keeps dropping on two different pairs of phones. A better hinge will not help.

Write down the two models, their Android versions, battery before and after, which one gets hot, and the delay (film both screens in slow motion with a third phone while tapping).

**The cost of a cable:** the second phone feeds the main one through its only port, so charging both needs a USB-C hub with pass-through charging, or phones with wireless charging. That has not been tried either.

## Test 2: does the glue hold?

Glue a strip of the bracket steel to a spare hard case. After the full cure, hang 0.6 kg on it, 50 mm out from the edge, for a day. **Go on** if it has not moved.

## Test 3: card brackets

Print the templates (below) at 100 % and check the 50 mm line with a ruler. Cut the brackets from stiff card, fold them and tape them on. **Go on** if the hole sits 5 mm from the case's side, every key and socket is free, and the signal is no weaker. Correct the measurements before paying for steel.

## Templates, parts and steps

    PYTHONPATH=src python -m hardware_splicer.fold_deck --spec examples/two_phone_fold/xiaomi_mi_11_lite_5g.unopened.json --out deck

The brackets are 1 mm stainless: send the SVG to a laser or sheet-metal shop. Red lines are cut, blue lines are bent. Other phones need their own measurements in the JSON file.

## In use

- Touch the lower screen. A push of about 0.4 N on the upper one tips the deck over at 140 degrees.
- Do not push the lid past its stop: about 10 N at mid-screen then reaches the glue's limit. A cord between the halves, just shorter than the full opening, prevents it.
- Each phone needs its own charger.
