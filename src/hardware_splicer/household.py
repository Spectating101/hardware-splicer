"""What ordinary household things are, in English and in Chinese, and what is true of all of them.

The donor catalogue (``data/junk_devices.json``) knows 36 devices worth taking apart. People own other things, and call them by other names:
on 24 December 2026 "old desk fan" was matched with server rack fans, and a design that passed every test ran its mains motor from 12 V;
"old printer" became a 3D printer, "old vacuum" a robot one, and no Chinese name matched anything. This module gives the English for a
Chinese name, says which catalogue entries need which word before they may be matched, and holds the few facts that decide a design for
things the catalogue does not have. They are general facts about the kind of thing; nothing here was checked on the one a person has.
"""
from __future__ import annotations

import re

CHINESE = (("3D列印|3D打印|三維列印", "3d printer"), ("掃地機|掃拖機", "robot vacuum"), ("手機|智慧型手機", "android phone"), ("筆電|筆記型電腦|笔记本", "laptop"),
           ("電風扇|電扇|風扇|立扇|桌扇|风扇", "desk fan"), ("印表機|打印机|噴墨", "inkjet printer"), ("影印機|複合機", "office copier laser"), ("洗衣機|洗衣机", "washing machine"), ("吸塵器|吸尘器", "vacuum cleaner"),
           ("吹風機|吹风机", "hair dryer"), ("微波爐|微波炉", "microwave oven"), ("電鍋|電子鍋|電飯煲", "rice cooker"), ("熱水瓶|開飲機|飲水機", "hot water dispenser"), ("快煮壺|電熱水壺|電水壺", "electric kettle"),
           ("路由器|分享器", "wifi router"), ("行動電源|充電寶", "power bank"), ("電鑽|起子機", "cordless drill"), ("除濕機", "dehumidifier"), ("小烤箱|烤箱", "toaster oven"), ("鍵盤", "usb keyboard"),
           ("掃描器|掃描機", "flatbed scanner"), ("(?:電動)?工具.{0,3}電池|電鑽電池|牧田.{0,12}電池", "tool battery pack"), ("滑板車|電動車|電動自行車", "electric scooter ebike"), ("平衡車", "hoverboard"), ("遙控車|玩具車", "rc toy car"), ("沉水馬達|水族.{0,2}馬達|魚缸.{0,2}(?:馬達|幫浦)", "aquarium pump"),
           ("雨刷", "car wiper motor"), ("光碟機", "optical drive"), ("電源供應器", "pc power supply"), ("空拍機|無人機", "drone"), ("檯燈|桌燈|電燈", "desk lamp"), ("電視", "tv"), ("螢幕|顯示器", "monitor"),
           ("喇叭|音箱|音響", "speaker"), ("電暖器|暖爐", "electric heater"), ("果汁機", "blender"), ("鬧鐘", "alarm clock"), ("不斷電", "ups"))
# A catalogue entry that may be matched only when the name has the word that sets it apart from its everyday namesake.
NEEDS = {"tool-battery-pack": r"(?:tool|drill|makita|bosch|dewalt|milwaukee|ryobi|1[0-9](?:\.\d)? ?v|20 ?v)\b.*\b(?:battery|batteries|pack)", "laptop-battery-pack": r"battery|batteries|pack", "server-rack-fans": r"server|rack|blower|computer|\bpc\b|case fan|cooling fan|\b(?:80|92|120|140) ?mm", "printer-3d-broken": r"\b3-?d\b|ender|prusa|creality|bambu",
         "robot-vacuum": r"robot|roomba|robo", "robot-vacuum-lidar-xiaomi-roborock": r"robot|robo|xiaomi|mi vac", "robot-vacuum-lidar-neato": r"neato|botvac", "robot-vacuum-mop-crl200s": r"crl|conga|viomi",
         "server-psu-12v": r"server|rack", "industrial-surplus-plc-vfd": r"plc|vfd|inverter|industrial", "office-copier-laser": r"copier|laser|office", "boat-bilge-pump": r"bilge|boat", "usb-keyboard": r"keyboard|keypad",
         "aquarium-fountain-pump": r"\b(?:3|5|6|9|12|24) ?v\b|\busb\b|low.?voltage|solar"}

# A wire from a pin to a smart plug does not exist: designers wrote "relay module, triggers the smart plug" and left it at that (24 Dec 2026).
_REACH = (" A controller reaches such a plug without touching mains in one of two ways: by radio, a bought "
          "remote-controlled socket set whose hand-held remote has its ON and OFF buttons pressed by the controller through two optocouplers (HS can run that program: `on_by` and `off_by`); or over Wi-Fi, an ESP32 "
          "and a plug that takes commands on the home network (a Shelly plug, or one with Tasmota), which HS cannot run, so nothing of it would be tested. A plain schedule needs no controller: the plug's own timer does it.")
_MAINS_MOTOR = ("Its motor is made for the wall socket (110 V AC). It does not run from 12 V, a battery or any DC supply, and a transistor or PWM cannot switch it. Keep it whole and "
                "closed and switch its plug with a bought, approved smart plug or boxed relay; or take only the parts that carry no current ({parts}). A design that needs a low-voltage motor has to buy one." + _REACH.replace("{", "{{").replace("}", "}}"))
_MAINS_HEAT = ("Its heater is made for the wall socket (110 V AC, several hundred watts and more). It does not run from 12 V or a battery. Keep it whole and closed and switch its plug with a bought, "
               "approved smart plug rated for its watts; its own thermostat and fuse stay in place." + _REACH)
_MAINS_PUMP = ("Most pumps for fish tanks and fountains plug into the wall (110 V AC) and are sealed. Such a pump does not run from 12 V or 5 V, and nobody opens it or switches its mains by hand near water. "
               "Keep it whole and switch its plug with a bought, approved smart plug or remote socket that stays dry, or leave it unused and buy a 5 V pump (about NT$50 to 100). Only one whose label says "
               "5 V or 12 V may be driven by a controller." + _REACH)
FACTS = ((r"^(?!.*(?:\b(?:3|5|6|9|12|24) ?v\b|\busb\b|low.?voltage|solar)).*(?:\b(?:aquarium|fish ?tank|fountain|pond)\b.*\bpump\b|\bpump\b.*\b(?:aquarium|fish ?tank|fountain|pond)\b)", _MAINS_PUMP),
         (r"\busb (?:desk |mini |table )?fan\b", "It runs from 5 V DC: its small motor, blades and guard can be driven through a transistor."),
         (r"\b(?:desk|table|standing|stand|floor|box|tower|ceiling|electric|pedestal|wall|bathroom|exhaust)\b.{0,12}\bfan\b|^(?:an? |my |old |broken |dead )*fan\b", _MAINS_MOTOR.format(parts="the guard, the blades, the stand")),
         (r"^(?!.*\b(?:robot|cordless)\b).*\bvacuum\b", _MAINS_MOTOR.format(parts="the hose, the bin, the wheels")),
         (r"\b(?:blender|juicer|mixer|sewing machine)\b", _MAINS_MOTOR.format(parts="the bowl, the base, the gears")),
         (r"\b(?:kettle|heater|iron|toaster|griddle|hot ?plate|coffee (?:maker|machine))\b", _MAINS_HEAT),
         (r"\b(?:lamp|light)\b", "If it plugs into the wall, keep it whole and switch its plug with a bought, approved smart plug; for light inside a new machine buy 5 V or 12 V LEDs. Its shade, arm and base can be reused."),
         (r"\b(?:tv|television|monitor)\b", "Use it whole, through its own video socket. Its power supply holds a dangerous charge after it is unplugged, so nobody opens it; the bare panel does not light from a microcontroller."),
         (r"\b(?:drone|quadcopter)\b", "Its motors are brushless: each needs an electronic speed controller, and most makes lock theirs to their own flight board. What usually still serves: the propeller motors with bought speed "
                                       "controllers, the frame, the charger. A lithium battery that is swollen or was in a crash goes to recycling."),
         (r"\bspeaker\b", "A Bluetooth or active speaker is best used whole, through its line input or over Bluetooth: it has the amplifier and battery already."))


# A battery named by what it belongs to is the battery, not that thing: "laptop battery" is no laptop, "laptop with a dead battery" is one.
_BATTERIES = ((r"\b(?:laptop|notebook)(?:'s)?(?: computer)? (?:battery|batteries|pack)\b", "laptop-battery-pack"),
              (r"\b(?:power ?tool|tool|drill|makita|bosch|dewalt|milwaukee|ryobi)(?:'s)?(?: 1[0-9](?:\.\d)? ?v| 20 ?v)? (?:battery|batteries|pack)\b", "tool-battery-pack"))


def battery(name: str) -> str | None:
    """The catalogue id of a battery that is named by itself."""
    said = english(name)
    return next((i for pattern, i in _BATTERIES if re.search(pattern, said, re.I)), None)


def english(name: str) -> str:
    """The name with the English for what it says in Chinese put behind it."""
    said = [en for zh, en in CHINESE if re.search(zh, name)]
    if "3d printer" in said:
        said = [s for s in said if s != "inkjet printer"]
    if "robot vacuum" in said:
        said = [s for s in said if s != "vacuum cleaner"]
    return " ".join([name, *said])


def may_be(device_id: str, name: str) -> bool:
    """Whether a name says enough to be this catalogue entry."""
    return device_id not in NEEDS or bool(re.search(NEEDS[device_id], english(name), re.I))


def fact(name: str) -> str | None:
    """What decides a design about a thing of this kind, or None where HS has nothing to say."""
    said = english(name)
    return next((text for pattern, text in FACTS if re.search(pattern, said, re.I)), None)
