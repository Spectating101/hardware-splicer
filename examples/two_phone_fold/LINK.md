# Two used phones as one two-screen device: how to link them

Checked 23 Dec 2026. Nothing was run on a phone. Every claim is marked:
**[source]** read in source code or official docs, **[user]** reported first-hand by someone, **[author]** claimed by an app's own author, **[inferred]** my conclusion.

## Answer

- **Use a cable, not Wi-Fi.** The second phone is the USB host and draws a virtual display that runs on the main phone. This removes the hotspot, the pairing and most of the restart problem.
- **Primary: USB cable + [Pantalla Dual](https://github.com/ISoledadSS/pantalla-dual)** (Apache-2.0, installed on the second phone only). It was written for exactly this device.
- **Fallback: Wi-Fi + [ScrcpyForAndroid](https://github.com/Miuzarte/ScrcpyForAndroid)**. It changes both the link and the app, so it does not share the primary's likely faults. It also works over the cable since v0.6.0, so try it there first if only Pantalla Dual misbehaves.
- **Phones: two Galaxy S22 on Android 16.** Any shop phone will do for the first test if the main one runs Android 13, 14 or 16.

**Correction to BUILD.md:** "the link has never been tried" is wrong. Phone-to-phone reports exist:

| Who | Main -> second | Link | Result |
|---|---|---|---|
| [nhobson99, Apr-May 2025](https://github.com/azahar-emu/azahar/issues/351#issuecomment-2809708957) **[user]** | OnePlus 8T -> Pixel 3 | USB, [Tango](https://app.tangoapp.dev/) web app in the browser, Android's "Simulate secondary display" | 3DS games on two screens, "latency is minimal", [full speed](https://github.com/azahar-emu/azahar/issues/351#issuecomment-2847365531). Crashes were per game, cured by switching OpenGL/Vulkan. Touch on the second phone did not work then; Azahar's [current code](https://github.com/azahar-emu/azahar/blob/master/src/android/app/src/main/java/org/citra/citra_emu/display/SecondaryDisplay.kt) handles it **[source]** |
| [Pantalla Dual's author, Dec 2026](https://github.com/igawa6/peanuts-native/issues/2165) **[author]** | Galaxy S24 -> Moto Z2 Play (Android 8) | USB or Wi-Fi | Azahar and melonDS show their bottom screen on the second phone, with touch |
| [Ufoex, Jul 2026](https://github.com/azahar-emu/azahar/pull/2343) **[user]** | AYN Odin 2 handheld -> Poco phone | Wi-Fi, modified Azahar | Bottom screen and touch worked in two games |
| [aaxianyu, Aug 2026](https://github.com/Miuzarte/ScrcpyForAndroid/pull/85) **[user]** | Xiaomi 10 (Android 15) -> OPPO Find X9 | USB OTG, ScrcpyForAndroid | Connect, mirror, unplug and reconnect all worked. Mirroring; a virtual display is not mentioned |

What nobody has reported: a measured phone-to-phone delay, a long session, or both phones charging during one.

## 1. Does it work phone to phone?

### Android version of the MAIN phone decides it

Android's shell user needs the permission `ADD_TRUSTED_DISPLAY` to make a full virtual display. I read `packages/Shell/AndroidManifest.xml` in [AOSP](https://android.googlesource.com/platform/frameworks/base/) for each release **[source]**:

| Main phone | Permission | What to expect |
|---|---|---|
| Android 10 | no | Apps open on the main screen instead. ["Not usable"](https://github.com/Genymobile/scrcpy/issues/5541) **[user]** |
| 11, 12 | no | An app started by the link runs, but [windows it opens jump to the main screen](https://github.com/Genymobile/scrcpy/issues/5932), and the [keyboard cannot be moved](https://github.com/Genymobile/scrcpy/issues/5997) **[user]**. Emulator mode may still work **[inferred]** |
| **13, 14** | yes | **Good** |
| 15, first release | yes | Good. Samsung on One UI 7 [makes virtual displays](https://github.com/Genymobile/scrcpy/issues/6433) **[user]** |
| 15 QPR2 | **removed** | ["Could not create display"](https://github.com/Genymobile/scrcpy/issues/5523) on Pixels from the March 2025 update, and on Android 15 custom ROMs. No fix without root **[user]** |
| **16** | restored | **Good.** Update such a Pixel to 16 |
| 17 | yes | The permission is there, but Pixels and HyperOS needed [special handling](https://github.com/Genymobile/scrcpy/issues/7208) in scrcpy 5.0-5.2. Avoid for now |

scrcpy itself refuses below Android 10 ([Server.java](https://github.com/Genymobile/scrcpy/blob/master/server/src/main/java/com/genymobile/scrcpy/Server.java)) **[source]**. The second phone needs Android 7 (Pantalla Dual) or 8 (ScrcpyForAndroid), USB OTG and hardware H.264 decoding.

Emulators see the display as a real second screen because scrcpy has set the PRESENTATION flag [since Sept 2025](https://github.com/Genymobile/scrcpy/pull/6344); its author tested a Galaxy S23 with Azahar **[user]**. Azahar and [melonDS](https://github.com/rafaelvcaetano/melonDS-android/blob/master/app/src/main/java/me/magnum/melonds/impl/layout/SecondaryDisplaySelector.kt) pick up any such display **[source]**. melonDS has supported two screens in its stable release since [2.0.0](https://github.com/rafaelvcaetano/melonDS-android/releases).

### By brand

- **Xiaomi, Redmi, POCO:** touch needs ["USB debugging (Security settings)"](https://github.com/Genymobile/scrcpy/blob/master/FAQ.md#control-issues) and a reboot **[source]**. The default launcher shows [white on a virtual display](https://github.com/Genymobile/scrcpy/issues/6834); a third-party launcher (Fossify, Microsoft, Nova) fixes it. HyperOS [freezes the app](https://github.com/Genymobile/scrcpy/issues/6643) on the virtual display unless its battery saving is off **[user]**.
- **Samsung:** turn off [Auto Blocker](https://www.samsung.com/uk/support/mobile-devices/protect-your-galaxy-device-with-the-new-auto-blocker-feature/); it blocks commands over USB. [Taps die once the main phone sleeps](https://github.com/Genymobile/scrcpy/issues/5561) **[user]**. One UI 8 may open DeX on the virtual display. **Avoid the Galaxy A53:** on One UI 8 it [sent no picture at all](https://github.com/hridaya423/phonedriver/issues/22), a fault in its display driver **[user]**.
- **OPPO, realme:** a realme C51 [went black after 10 s](https://github.com/Genymobile/scrcpy/issues/6787) with its own screen off; the `--keep-active` option was the answer **[user]**. I found no OPPO-specific virtual-display failure.
- **Pixel:** only the Android 15 fault above, and black screens after sleep on [some 15/16 builds](https://github.com/Genymobile/scrcpy/issues/6491) **[user]**.

**Rule for all brands:** the main phone's screen must stay on. On a deck it is in use anyway. Turning it off also [halves the frame rate](https://github.com/Genymobile/scrcpy/issues/6178) **[user]**.

### Apps, keyboard, sound

- **Black picture:** banking apps, Netflix and other capture-protected apps **[author]**.
- **Same app on both screens:** opening it on the main phone [pulls it over](https://github.com/Miuzarte/ScrcpyForAndroid/issues/104). Use different apps **[user]**.
- **Keyboard:** Pantalla Dual's extended mode puts it on the second screen; emulator mode leaves it on the main one **[source]**. If Samsung's keyboard misbehaves, [use Gboard](https://github.com/Genymobile/scrcpy/issues/5997) **[user]**.
- **Sound:** Pantalla Dual sends none, so it plays from the main phone, which is what you want **[source]**. ScrcpyForAndroid can forward it (Android 11+), but its author hears [100-200 ms lag in games](https://github.com/Miuzarte/ScrcpyForAndroid#features); leave it off.

## 2. The cable

**Yes, it works.** The second phone (host) speaks adb to the main phone over OTG.

| App | Wired | State | Weak point |
|---|---|---|---|
| **Pantalla Dual 0.16** | yes | First public release 7 Dec 2026, one author, 0 stars, about 30 downloads of this version | Spanish only, barely tested by others |
| **ScrcpyForAndroid 0.8.5** | [since 0.6.0](https://github.com/Miuzarte/ScrcpyForAndroid/blob/main/CHANGELOG.md) | 731 stars, active, English and Chinese | [No USB auto-reconnect](https://github.com/Miuzarte/ScrcpyForAndroid/blob/main/app/src/main/java/io/github/miuzarte/scrcpyforandroid/services/DeviceAdbAutoReconnectManager.kt), asks for USB permission after each reconnect, no low-delay decoder settings **[source]** |
| [Easycontrol](https://github.com/djpallax/Easycontrol) (GPL-3.0) | yes | Fork of a stalled project, updated Dec 2026 | Not checked for the PRESENTATION flag |
| [Tango](https://app.tangoapp.dev/) | yes | Chrome page, nothing to install | Runs inside a browser |

Why Pantalla Dual first **[source]**: it asks the decoder for low delay and drops late frames, keeps the main phone awake, can hold the USB permission permanently, and adds DS/3DS buttons around the lower picture as a real gamepad.

**Trust:** whichever app you use gets full debugging control of the main phone. Use shop phones with no personal accounts. I read Pantalla Dual's manifest, USB and session code, not all of it, and did not check that the APK matches the source.

### Which cable

- **Best: an OTG adapter in the second phone + USB-A to USB-C data cable to the main phone.** The adapter forces the second phone to be host every time **[author; standard USB-C behaviour]**.
- A plain C-to-C cable works, but on the second phone you may have to choose Settings, Connected devices, USB, "USB controlled by: This device". The roles may flip after a reconnect **[inferred]**.
- USB 2.0 is enough: the picture is 8 Mbit/s. So a thin 4-wire cable can pass the hinge. If you solder one, keep the adapter's wiring at the second phone's plug (5.1 kohm from CC to ground) **[inferred]**.
- A wobbling plug [drops the link](https://github.com/Miuzarte/ScrcpyForAndroid/issues/84) **[user]**. Fix both plugs so the hinge never pulls on them.

### Charging: the real cost of the cable

The host powers the other phone. With only the cable, **the second phone drains faster and slowly feeds the main one**, and its only port is taken **[inferred]**. Two ways out:

1. **USB-C hub with PD pass-through** in the second phone; main phone on a hub USB-A port; charger in the PD port. Both should charge. It depends on the second phone, [reported](https://github.com/feelfreelinux/octo4a/discussions/121) **[user]**: works on Galaxy S21 5G (Y-cable), Note 10+, Pixel 2 XL, Xperia XZ1 Compact; fails on OnePlus 3T, Nord N200, Galaxy A01. Expect the link to drop for a moment when the charger is plugged or pulled **[inferred]**.
2. **Wireless charging for the second phone while it is host.** Reported working on Galaxy S7 and Note 8 (same thread) **[user]**. The S22 has Qi. Keep the steel bracket off the coil.

BUILD.md's "each phone needs its own charger" does not work with this link unless one of these is used.

## 3. After a restart

| Route | What must be done again |
|---|---|
| **Cable, Pantalla Dual** | Unlock the main phone. The app opens by itself if you ticked "always" in the USB prompt. **Tap the mode once.** No settings |
| Cable, ScrcpyForAndroid | Unlock, open the app, tap the USB entry, OK in the prompt, Start |
| Wi-Fi, Android 11-16 | Second phone's hotspot on, main phone joined, **Wireless debugging on again**, start |
| Wi-Fi, old style (port 5555) | Plug a cable and prepare it again after every main-phone restart |

Why **[source]**: Android stores the USB-debugging switch permanently, but at boot it turns wireless debugging off if no trusted Wi-Fi is connected yet (`AdbService`, `AdbDebuggingManager`). Pantalla Dual says Android 17 turns it back on in trusted networks **[author]**.

- An authorised phone is forgotten after 7 days unused (`DEFAULT_ADB_ALLOWED_CONNECTION_TIME`) **[source]**. Developer options, **Disable adb authorisation timeout**, stops that.
- Least painful Wi-Fi fix without root: the Wireless debugging quick-settings tile, or [ADB Auto-Enable](https://github.com/mouldybread/adb-auto-enable) (Android 14+).
- The last tap could go too: Pantalla Dual only refreshes its status when the cable appears. Making it start the last mode is a small change, and the licence allows it **[source]**.

## 4. Delay

| Measured | USB | Wi-Fi 5 GHz | Source |
|---|---|---|---|
| Phone screen to PC screen | 45-55 ms | 55-65 ms | [scrcpy #4746](https://github.com/Genymobile/scrcpy/issues/4746), one user, 2024 |
| Touch to seen, phone to PC | **81 ms** typical, 100 ms worst 5 % | **124 ms** typical, 163-215 ms worst 5 % | [scrcpy-next](https://github.com/rianprei/scrcpy-next), POCO, Android 16, in-app probe |
| scrcpy's own claim | 35-70 ms | - | [README](https://github.com/Genymobile/scrcpy), from [2019 tests](https://github.com/Genymobile/scrcpy/pull/646) |

No phone-to-phone figure exists. My estimate, touch on the second phone until you see it there: **90-130 ms by cable, 130-220 ms by Wi-Fi**, before the emulator's own delay **[inferred]**.

What is tolerable:
- People start to notice about [69 ms for a tap and 11 ms for a drag](https://www.academia.edu/71207892/How_Much_Faster_is_Fast_Enough) (search extract, paper not opened). So stylus dragging will feel soft on either link.
- In streamed games every 100 ms cost players [about 25 %](https://web.cs.wpi.edu/~claypool/papers/cloud-games/paper.pdf) of their performance.

| Use | Cable | Wi-Fi |
|---|---|---|
| Turn-based, puzzle, map or inventory below | fine | fine |
| Action game played with **buttons**, main screen on the main phone | fine: that screen has no added delay, and the author puts button delay at a few ms | mostly fine |
| Fast stylus games (rhythm, drawing) | poor | no |
| Reading, video, maps | fine | fine |
| Typing with text on the second screen | acceptable | noticeable |

The last four judgements are **[inferred]**.

## 5. If it fails: alternatives

| Option | Verdict |
|---|---|
| spacedesk, SuperDisplay | Worse: the computer side is Windows only |
| Deskreen | Worse: needs a Windows, Mac or Linux computer |
| Samsung Second Screen | Worse: extends a Windows PC, not a phone |
| Moonlight + an Android host ([connect-screen](https://github.com/taowen/connect-screen.com)) | Worse: a user got [mirroring only](https://github.com/azahar-emu/azahar/issues/1918) in Azahar |
| Casting to the second phone | Simpler, but slower and with no touch back; Azahar's developer found it ["just fine"](https://github.com/azahar-emu/azahar/issues/351#issuecomment-2810186309) for slow games |
| [Azahar fork + viewer](https://github.com/Ufoex/azahar/releases) | **Worth keeping for 3DS:** needs no debugging at all, touch works. Wi-Fi only, unencrypted, [rejected by the main project](https://github.com/azahar-emu/azahar/pull/2343) |
| melonDS's own two-device mode | None. A [browser-streaming attempt](https://github.com/rafaelvcaetano/melonDS-android/pull/1546) was closed unfinished |
| "Simulate secondary display" + any scrcpy app | **Best rescue** if the virtual display fails: this is what nhobson99 used. Leaves a small window on the main screen |
| Own small app | Not needed: Pantalla Dual is that app. Fork it if required |

## 6. Good for on day one

1. **DS and 3DS games on two real screens.** [melonDS 2.0.1](https://github.com/rafaelvcaetano/melonDS-android/releases) or [Azahar 2127.1.1](https://github.com/azahar-emu/azahar/releases) on the main (upper) phone, touch screen and buttons on the lower one. Use dumps of your own games.
2. **Any emulator above, a full gamepad below.** Pantalla Dual's "Modo mando" with PPSSPP or RetroArch. No video crosses the link, so this still works if the picture delay is bad.
3. **Two apps at once.** "Pantalla extendida": VLC or a browser on one phone, notes on the other. Turn the deck around so the phone you type on is the lower one.

## Phones

| Role | Model | Why | Against |
|---|---|---|---|
| **Both** | **Galaxy S22**: 6.1 in, 146 x 70.6 x 7.6 mm, 167 g, [Android 16](https://en.wikipedia.org/wiki/Samsung_Galaxy_S22), [NT$4,900 used](https://www.sogi.com.tw/usedprices/samsung_galaxy_s22-128gb/469) | Restored permission; wireless charging; Snapdragon in the [Taiwan version](https://news.samsung.com/tw/galaxy-s22-launch); the closest models (S21 hub charging, S23 and S24 display) have reports | No report on the S22 itself. 3,700 mAh battery |
| Both, smaller | **Zenfone 9**: 5.9 in, last version [Android 14](https://zentalk.asus.com/t5/zenfone-9/zenfone-9-firmware-update-journey/td-p/499111), about [NT$5,000-7,700](https://biggo.com.tw/s/zenfone9%E4%BA%8C%E6%89%8B) | Ends on a version that has the permission | No reports found for this link or for hub charging |
| Already measured | **Mi 11 Lite 5G**: last official version [Android 13](https://miuirom.org/phones/mi-11-lite-5g) | Brackets are designed | Xiaomi's extra switches; hub charging unknown |
| Second only | Any shop phone with OTG, Android 8+ | The author uses a 2017 Moto | Size will not match |

**Avoid as main:** Android 10-12, a Pixel still on Android 15, Galaxy A53. **Avoid in a glued deck:** Pixel 7a, because of its [battery swelling programme](https://en.wikipedia.org/wiki/Pixel_7a), which covers Taiwan. Check any used battery for swelling first.

Prices are single listings, not sales figures. I found no ranking of the most common used models.

---

# Test 1 (rewritten): do the two screens work as one?

NT$0, about an hour. **Main** = runs everything, becomes the upper half for games. **Second** = shows the extra screen, becomes the lower half. Use phones with no personal data.

**Check first:** on the main phone, Settings, About, Android version. 13, 14 or 16 is good. A Pixel on 15 must be updated. 10-12: choose another phone.

You need a USB-C OTG adapter and a USB-A to USB-C cable that carries data.

## A. Primary: cable + Pantalla Dual

**Main phone (once)**
1. Settings, About phone, tap **Build number** seven times. (Samsung: About phone, Software information. Xiaomi: tap the OS or MIUI version.)
2. Developer options: turn on **USB debugging** and **Disable adb authorisation timeout**.
3. Samsung: Settings, Security and privacy, **Auto Blocker: off**.
   Xiaomi: also turn on **USB debugging (Security settings)**, then restart.
4. Set the screen timeout to its longest.
5. Install [melonDS](https://github.com/rafaelvcaetano/melonDS-android/releases) or [Azahar](https://github.com/azahar-emu/azahar/releases), and VLC.

**Second phone (once)**

6. Connect it to the internet. Install `PantallaDual-v0.16.apk` from [Releases](https://github.com/ISoledadSS/pantalla-dual/releases) and open it.
7. Tap **Descargar el servidor** (download the server). Needed once.
8. Under **Conexión** (connection) leave **Cable**. Under **Avanzado** (advanced) turn on **Estadísticas** (statistics).

**Connect**

9. OTG adapter into the **second** phone, cable from it to the **main** phone.
10. The second phone asks about USB: tick **always**, then OK.
11. Tap **Pantalla extendida** (extended screen). The main phone asks "Allow USB debugging?": tick **Always allow**, then Allow.
12. On the second phone tap **···**, then **Apps**, and open VLC. Tap and scroll. Then open a notes app the same way and type.

**Game**

13. Tap **···**, **Salir** (exit). Choose **Modo emulador** (emulator mode).
14. Open the emulator on the main phone:
    - melonDS: Settings, Input, **Layouts**: top screen on the internal display, bottom screen on the external one.
    - Azahar: Settings, Layout: landscape layout **Single Screen**, secondary display **Bottom Screen**. In the game menu turn off the control overlay.
15. In the emulator's input settings, assign each button by touching it on the second phone.
16. Play for 30 minutes.

**Restart and charging**

17. Restart the main phone. Unlock it, tap **Modo emulador** once. It should come back with nothing else.
18. If you have a PD hub: hub in the second phone, main phone on its USB-A port, charger in its PD port. Do both phones show charging, and does the link survive pulling the charger?

**If something goes wrong**

| You see | Do |
|---|---|
| "No encuentro el teléfono principal" (not found) | The cable has no data wires, or the adapter is on the wrong phone |
| "Conectado, pero sin depuración USB" | USB debugging is off, or Samsung's Auto Blocker is on |
| Picture but no touch | Xiaomi: step 3. Others: the main phone went to sleep |
| White or empty screen | Open an app with ··· , Apps |
| Black in the game | Rotate the main phone once, or leave and start the mode again |
| Game crashes | Switch the emulator between OpenGL and Vulkan |
| "Could not create display" | Wrong Android version; see the table in section 1 |

## B. Fallback: Wi-Fi + ScrcpyForAndroid

If only Pantalla Dual was the problem, install this app and try the cable first: plug in, tap the entry under **USB Connection**, allow, go to step 5.

1. **Second phone:** turn on its hotspot, 5 GHz if offered. Install the `arm64-v8a` file of [v0.8.5](https://github.com/Miuzarte/ScrcpyForAndroid/releases) (if that build misbehaves, v0.7.2). Set its battery use to **Unrestricted**.
2. **Main phone:** join that hotspot. Do steps 1-4 of route A. Then Developer options, **Wireless debugging: on**, and allow it always on this network.
3. **Second phone:** in **Wireless pairing**, open **Pair device using QR code**.
4. **Main phone:** Wireless debugging, **Pair device with QR code**, scan it. Wait for "Paired and connected".
5. **Second phone:** turn **Audio forwarding** off. Open **All parameters** and set:
   - `--new-display`: `1920x1080`
   - `--start-app`: VLC, or a launcher such as [Fossify](https://f-droid.org/en/packages/org.fossify.home/)
   - `--display-ime-policy`: `local`
   - `--keep-active`: on
   - For emulators: also turn on `--no-vd-system-decorations` and leave `--start-app` empty. The screen stays blank until the emulator opens.
6. Tap **Start**, then **Fullscreen**. Test as in steps 12-16 above.
7. After restarting the main phone: rejoin the hotspot, turn Wireless debugging on, start again.

## Write down

- Both models, Android versions, cable or Wi-Fi.
- **Delay:** film both screens in slow motion with a third phone while tapping. Count the frames from the finger landing to the change on the second screen. At 240 frames a second, 1 frame is about 4 ms.
- Battery of both phones at the start and after 30 minutes, and which one gets hot.
- How often the link dropped, and whether bending the cable caused it.

## Go or stop

- **Go:** own app on the second screen, touch works, no drop in 30 minutes, under about 130 ms, and one tap after a restart.
- **Go, gamepad only:** the picture lags but "Modo mando" feels right. Use 2 in section 6 still works.
- **Stop:** routes A and B both keep dropping on two different pairs of phones. A better hinge will not help.

# Only a real test can settle

1. The delay between two phones, and whether it bothers this builder.
2. Whether the chosen second phone charges while it is host, and what happens when the charger is pulled.
3. Heat and battery drain with the phones folded close together.
4. Whether the S22 (or any chosen model) behaves like its neighbours.
5. Whether a cable survives in a moving hinge.
6. Whether Pantalla Dual is stable for hours. It is 16 days old and has almost no outside users.
