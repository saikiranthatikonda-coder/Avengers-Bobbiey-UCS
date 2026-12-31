"""SMART DEVICES (v11): every family of smart devices, and the true way each of them reaches BUCS.

  /api/smartgear               what is connected, each with its state, last value and the time of that value
  /api/smartgear/catalog       the list: works now, one key, through the phone, through Home Assistant, DEVICES, just plug in, or not, and why
  /glance, /api/glance/…       a very light page for headsets, glasses and any small screen; it only reads, and only the cards the operator chose for that device

The catalogue says only what was read in the maker's or the standard's own pages on 30 Dec 2026 (`src`); what only users report is marked `sure="reported"`.
None of the entries was tried by BUCS's makers on the real model. Never write "tried" or "works with <model>" there without having done it.
Readings of the body belong to healthlink.py."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

import healthlink
import nethttp
import pagefiles
import rights
from atomicio import atomic_write_text

STORE = Path(__file__).resolve().parent / ".update" / "smartgear.json"
READ_ON = "30 December 2026"
WAYS = {"now": "DIRECTLY", "key": "ONE KEY", "phone": "THROUGH YOUR PHONE", "home": "THROUGH HOME ASSISTANT", "driver": "IN DEVICES", "plug": "JUST PLUG IN", "no": "CANNOT BE CONNECTED"}
FAMILIES = {"heart": "Heart rate straps", "ring": "Health rings", "watch": "Watches", "band": "Bands", "headset": "AR and VR headsets", "glasses": "Smart glasses", "ear": "Earbuds", "speaker": "Smart speakers",
            "scale": "Scales", "medical": "Blood pressure and medical", "sleep": "Sleep", "home": "Smart home", "screen": "TVs and screens", "car": "Cars", "sport": "Bikes and gym", "other": "Trackers and more"}

HC = "Switch on Health Connect in the maker's app, then press CONNECT AN ANDROID PHONE and follow the page on the phone."
AH = "Let the maker's app write into Apple Health, then press CONNECT AN IPHONE and follow the page on the iPhone."
BOTH = [HC, "On an iPhone: " + AH[0].lower() + AH[1:]]
HA = "Add it in Home Assistant, connect Home Assistant under DEVICES, then tick or press it here."
BLE = "Wake the device, press CONNECT BY BLUETOOTH and choose it. Chrome or Edge is needed."
XR = ["Press OPEN GLANCE ON A DEVICE and type the short address into the headset's own browser.", "Allow it here when its four digits show up.", "FLOAT puts the cards into your room where the browser can do that."]
_SIG = "https://www.bluetooth.com/specifications/assigned-numbers/"
_HCG = "https://developer.android.com/health-and-fitness/health-connect/get-started"
_HAI = "https://www.home-assistant.io/integrations/"


def G(key, name, fam, way, gives, steps, words="", src="", do="", late="", why="", sure="doc"):
    return {"key": key, "name": name, "family": fam, "way": way, "gives": gives, "steps": [steps] if isinstance(steps, str) else steps, "words": words, "src": src, "do": do, "late": late, "why": why, "sure": sure}


LATE = "Arrives after the maker's app has synced, often minutes to hours later. The card shows when it was measured."
CATALOG: list[dict] = [
    # ── heart ──
    G("strap", "Heart rate strap or armband", "heart", "now", "Heart rate, live; battery", BLE, "polar h10 h9 verity garmin hrm coospo wahoo tickr magene decathlon chest strap armband heart rate monitor", _SIG, "bluetooth"),
    G("ble_any", "Any device with a standard Bluetooth health service", "heart", "now", "Heart rate, blood oxygen, temperature, weight, body fat, blood pressure, glucose, battery", BLE, "ble gatt bluetooth low energy sensor", _SIG, "bluetooth"),
    # ── rings ──
    G("oura", "Oura Ring", "ring", "phone", "Sleep, heart rate, HRV, steps", BOTH, "oura ring gen 3 4", "https://support.ouraring.com/hc/en-us/articles/10786105824531", "android,iphone", LATE, "Oura's own interface needs a registered app and a membership, and its terms forbid giving its data to AI models. Through Health Connect it is your phone's data."),
    G("ultrahuman", "Ultrahuman Ring", "ring", "key", "Heart rate, HRV, resting heart rate, blood oxygen, skin temperature, steps, sleep, recovery", ["Open vision.ultrahuman.com/developer and make a token.", "Paste it here."], "ultrahuman ring air rare m1", "https://www.ultrahuman.com/developers/api/", "ultrahuman", LATE),
    G("galaxyring", "Samsung Galaxy Ring", "ring", "phone", "Steps, sleep, heart rate, blood oxygen", HC, "samsung galaxy ring", "https://developer.samsung.com/health/data/guide/app-verification.html", "android", LATE, "Samsung opens its own interface to approved partners only. Samsung Health hands these figures to Health Connect."),
    G("ringconn", "RingConn", "ring", "phone", "Steps, sleep, heart rate; no HRV", BOTH, "ringconn gen 2", "https://ringconn.com/blogs/news/ringconn-will-migrate-from-google-fit-to-health-connect", "android,iphone", LATE, "It has no public interface of its own.", "reported"),
    G("colmi", "Colmi and other low-cost rings", "ring", "phone", "What its app writes into Health Connect", HC, "colmi r02 r06 r10 yawell cheap ring", "https://gadgetbridge.org/gadgets/rings/", "android", LATE, "Its Bluetooth language is not published. The free Android app Gadgetbridge reads some of these rings and writes to Health Connect.", "reported"),
    # ── watches ──
    G("applewatch", "Apple Watch", "watch", "phone", "Heart rate, HRV, blood oxygen, steps, sleep, weight and more", ["Press CONNECT AN IPHONE and follow the page on the iPhone.", "Free: with the Shortcuts app, or with the Home Assistant app. There are also paid apps."], "apple watch series ultra se iphone apple health", "https://support.apple.com/guide/shortcuts/apd58d46713f/ios", "iphone", "iOS decides when it sends, and not while the iPhone is locked.", "A web page cannot read Apple Health. For live heart rate an app from the App Store has to pass it on as a Bluetooth sensor."),
    G("pixelwatch", "Google Pixel Watch", "watch", "now", "Heart rate, live, from Pixel Watch 2; the rest through Health Connect", ["On the watch start the heart rate broadcast.", BLE, "For sleep, steps and the rest: " + HC[0].lower() + HC[1:]], "google pixel watch 2 3 4 fitbit", "https://support.google.com/product-documentation/answer/16923066", "bluetooth,android"),
    G("galaxywatch", "Samsung Galaxy Watch", "watch", "phone", "Steps, sleep, heart rate, blood pressure, blood oxygen", HC, "samsung galaxy watch ultra wear os", _HCG, "android", LATE, "By what users report it does not send a standard live heart rate by itself.", "reported"),
    G("garmin", "Garmin watch", "watch", "now", "Heart rate, live; with a key also steps, sleep, HRV, stress, resting heart rate, VO2 max, weight", ["Live: switch on Broadcast Heart Rate on the watch, then press CONNECT BY BLUETOOTH.", "The rest: connect.garmin.com, Settings, Personal API key. Paste it here. It is shown once and ends after a year at the latest."], "garmin forerunner fenix venu vivoactive instinct epix enduro", "https://developer.garmin.com/gc-developer-program/personal/personal-faq/", "bluetooth,garmin", LATE),
    G("amazfit", "Amazfit watch", "watch", "now", "Heart rate, live, on models with Heart Rate Push", ["In the watch's settings switch on Heart Rate Push.", BLE, "For sleep and steps: " + HC[0].lower() + HC[1:]], "amazfit zepp gtr gts t-rex balance cheetah bip", "https://blog.hyperate.io/post/amazfit-heart-rate-push-live-bluetooth-heart-rate-streaming-with-zepp-os-hyperate-compatible/", "bluetooth,android", "", "", "reported"),
    G("polar", "Polar watch", "watch", "phone", "What Polar Flow writes into Health Connect or Apple Health", BOTH, "polar vantage grit x ignite pacer flow loop", "https://www.polar.com/accesslink-api/", "android,iphone", LATE),
    G("suunto", "Suunto, COROS, Huawei and other watches", "watch", "phone", "What the maker's app writes into Health Connect or Apple Health", BOTH + ["If the watch has a setting like “broadcast heart rate”, CONNECT BY BLUETOOTH works as well."], "suunto coros huawei honor oneplus oppo fossil withings scanwatch hybrid cmf nothing noise boat fire-boltt titan smart watch", _HCG, "android,iphone,bluetooth", LATE, "", "reported"),
    # ── bands ──
    G("charge", "Fitbit Charge 6", "band", "now", "Heart rate, live; the rest through Health Connect", ["Start HR on equipment on the band.", BLE], "fitbit charge 6", "https://support.google.com/googlehealth/answer/14236705", "bluetooth"),
    G("fitbit", "Other Fitbit devices", "band", "phone", "Steps, sleep, heart rate, HRV", HC, "fitbit inspire versa sense luxe charge 5 google health", "https://developers.google.com/health/about", "android", LATE, "Fitbit's old interface was switched off on 2 November 2026. Home Assistant can also read the new one (Google Health)."),
    G("whoop", "WHOOP", "band", "now", "Heart rate, live, on 5.0 and MG", ["WHOOP app: Device Settings, HR Broadcast on.", BLE, "For recovery and sleep: " + HC[0].lower() + HC[1:]], "whoop 4 5 mg strap", "https://developer.whoop.com/docs/developing/app-approval", "bluetooth,android", "", "", "reported"),
    G("miband", "Xiaomi Smart Band", "band", "now", "Heart rate, live, on Smart Band 10", ["On the band switch on heart rate broadcast.", BLE], "xiaomi mi band smart band redmi band 9 10 pro", "https://www.mi.com/sa-en/product/xiaomi-smart-band-10/", "bluetooth", "", "", "reported"),
    # ── headsets ──
    G("quest", "Meta Quest", "headset", "now", "BUCS cards in the headset, also floating in your room", XR, "meta quest 2 3 3s pro oculus vr mixed reality horizon", "https://developers.meta.com/horizon/documentation/web/webxr-mixed-reality/", "glance"),
    G("visionpro", "Apple Vision Pro", "headset", "now", "BUCS cards in a Safari window", XR[:2] + ["Place the window where you like. FLOAT opens a dark room there, because Safari shows no cards over the real one."], "apple vision pro visionos safari", "https://developer.apple.com/forums/thread/826845", "glance", "", "", "reported"),
    G("galaxyxr", "Samsung Galaxy XR and other Android XR headsets", "headset", "now", "BUCS cards in Chrome, also floating in your room", XR, "galaxy xr android xr moohan", "https://vr.org/articles/webxr-interop-2026-cross-browser-standard", "glance", "", "", "reported"),
    G("pcvr", "Headsets on a PC: Steam, Pico, HTC Vive, Valve Index", "headset", "now", "BUCS in any browser window of the headset", XR[:2], "steam frame pico htc vive valve index bigscreen varjo pimax pcvr", "https://developer.mozilla.org/en-US/docs/Web/API/WebXR_Device_API", "glance"),
    # ── glasses ──
    G("xreal", "XREAL, RayNeo, Viture and other display glasses", "glasses", "plug", "Everything on your screen", ["Plug the glasses into a USB-C port that can carry a picture.", "They are a screen for the PC. SCREEN LINK can put a view of its own on them, and GLANCE fits well: black is see-through."], "xreal one air rayneo viture rokid max display glasses usb-c", "https://tutorials.xreal.com/docs/glasses/one-series/first-use/connect-device", "glance,screens"),
    G("evenreal", "Even Realities G2", "glasses", "now", "GLANCE as a test page in the Even app", ["The app opens a page of your own network from a code (Even Hub, local testing).", "That way is not encrypted, so GLANCE leaves out health there, and BUCS has to be open to your network."], "even realities g1 g2 hub", "https://hub.evenrealities.com/docs/test/local-testing", "glance", "", "It stops when the phone app goes to the background."),
    G("halo", "Brilliant Labs Halo", "glasses", "now", "Short texts from BUCS on the display", ["Press SEND A TEXT TO HALO, choose the glasses, type.", "One connection at a time: close the maker's app first."], "brilliant labs halo frame monocle", "https://docs.brilliant.xyz/halo/halo-sdk-bluetooth-specs/", "halo"),
    G("raybandisplay", "Meta Ray-Ban Display", "glasses", "no", "", "GLANCE cannot open there without putting your PC on the internet, and BUCS does not do that.", "meta ray-ban display neural band", "https://wearables.developer.meta.com/docs/develop/webapps/", "", "", "Its web apps have to come from an address the whole internet can reach, and since 9 December 2026 from a verified developer account."),
    G("rayban", "Ray-Ban Meta and Oakley Meta without a display", "glasses", "no", "", "Use them as a headset: their microphone and speaker work with your phone or PC, and AUDIO LINK shows them.", "ray-ban meta gen 2 oakley hstn vanguard camera glasses wayfarer", "https://wearables.developer.meta.com/docs/develop/", "audio", "", "Meta opens them to apps in its own toolkit for phones only. There is no way in for a web page or a PC."),
    G("rokid", "Rokid AI glasses, Solos, Snap Spectacles", "glasses", "no", "", "Display models with USB-C work like a screen.", "rokid ai glasses solos snap spectacles", "https://github.com/Anezium/awesome-rokid", "", "", "Their interfaces are for registered developers and phone apps.", "reported"),
    # ── ears and speakers ──
    G("earbuds", "Earbuds and headphones, AirPods too", "ear", "now", "BUCS speaks and listens through them", ["Pair them with this PC in Windows.", "Choose them in AUDIO LINK."], "airpods earbuds galaxy buds sony wf wh bose jbl headphones headset pixel buds", "", "audio", "", "They are a sound device. I know of no open interface for their other data."),
    G("powerbeats", "Powerbeats Pro 2", "ear", "now", "Heart rate, live", ["Switch on the heart rate broadcast.", BLE], "powerbeats pro 2 beats heart rate earbuds", "https://www.dcrainmaker.com/2025/09/airpods-pro-3-in-depth-sports-fitness-review.html", "bluetooth", "", "Music and heart rate at the same time may not work.", "reported"),
    G("airpods3", "Heart rate of AirPods Pro 3", "ear", "phone", "Heart rate of workouts, through Apple Health", AH, "airpods pro 3 heart rate sensor", "https://support.apple.com/guide/airpods/dev1b40fb47d", "iphone", LATE, "They do not send a standard live heart rate."),
    G("cast", "Google Nest and Chromecast speakers", "speaker", "driver", "Volume, play, stop, sound files", "Press OPEN DEVICES, then SCAN LAN or ADD DEVICE: Chromecast, Google TV or Nest.", "google nest mini audio home hub chromecast speaker", "", "devices"),
    G("echo", "Amazon Echo", "speaker", "home", "Announcements and state", HA, "amazon alexa echo dot show studio", _HAI + "alexa_devices/", "home", "", "Amazon has no open local way in. Home Assistant signs in with your Amazon account."),
    G("homepod", "Apple HomePod", "speaker", "home", "Play, pause, volume", HA, "apple homepod mini siri", _HAI + "apple_tv/", "home", "", "Apple has no open way in for a PC."),
    G("sonos", "Sonos", "speaker", "driver", "Volume, play, pause", "Press OPEN DEVICES, then SCAN LAN. Sonos speaks the open UPnP language; Home Assistant offers more.", "sonos era beam arc move roam", _HAI + "sonos/", "devices"),
    G("dlna", "Other network speakers and receivers", "speaker", "driver", "Volume, play, pause", "Press OPEN DEVICES, then SCAN LAN. HEOS, Denon, Marantz, Bose and Bang & Olufsen also work through Home Assistant.", "denon marantz heos yamaha bose soundtouch bang olufsen kef receiver dlna upnp", _HAI + "heos/", "devices,home"),
    # ── scales and medical ──
    G("blescale", "Scale with the standard Bluetooth weight service", "scale", "now", "Weight, body fat", ["Step on it so that it wakes, press CONNECT BY BLUETOOTH and choose it.", "If it is not in the list, it speaks a language of its own: use the phone."], "smart scale weight bluetooth a&d beurer", _SIG, "bluetooth"),
    G("withings", "Withings scale, cuff, ScanWatch", "scale", "home", "Weight, blood pressure, sleep and more", [HA, "Or through the phone: " + HC[0].lower() + HC[1:]], "withings body scan scale bpm scanwatch sleep analyzer", _HAI + "withings/", "home,android", LATE, "Accounts made after 11 October 2026 need Withings+ for it."),
    G("eufy", "eufy, Xiaomi, Renpho and other scales", "scale", "home", "Weight", [HA, "Or through the phone: " + HC[0].lower() + HC[1:]], "eufy smart scale p2 p3 xiaomi mi scale renpho fitdays body composition", _HAI + "eufylife_ble/", "home,android"),
    G("bp", "Blood pressure monitor", "medical", "now", "Upper and lower pressure, pulse", ["Works with monitors that speak the standard Bluetooth service.", "Take a reading, then press CONNECT BY BLUETOOTH while it still shows Bluetooth.", "Others: let their app write into Health Connect or Apple Health."], "omron blood pressure monitor cuff a&d beurer bpm hypertension", _SIG, "bluetooth,android"),
    G("oximeter", "Pulse oximeter", "medical", "now", "Blood oxygen and pulse, live", BLE, "pulse oximeter spo2 nonin masimo finger", _SIG, "bluetooth"),
    G("thermometer", "Health thermometer", "medical", "now", "Body temperature", BLE, "thermometer fever temperature", _SIG, "bluetooth"),
    G("glucose", "Blood glucose meter", "medical", "now", "The meter's stored values", ["Switch Bluetooth on at the meter, press CONNECT BY BLUETOOTH.", "Most meters want to be paired with the code on their screen."], "glucose meter contour accu-chek guide blood sugar", _SIG, "bluetooth"),
    G("cgm", "Dexcom", "medical", "home", "Glucose", HA, "dexcom g6 g7 cgm continuous glucose", _HAI + "dexcom/", "home", "", "Never use this for a decision about insulin: it comes late and can fail without a sound."),
    G("libre", "FreeStyle Libre", "medical", "phone", "What its app or a companion app writes into Apple Health or Health Connect", BOTH, "freestyle libre 2 3 abbott cgm", "", "android,iphone", LATE, "Abbott has no open interface.", "reported"),
    # ── sleep ──
    G("sleepandroid", "Sleep as Android", "sleep", "home", "Sleep phases and alarms", HA, "sleep as android app", _HAI + "sleep_as_android/", "home"),
    G("bed", "Smart mattress and sleep pad", "sleep", "phone", "What its app writes into Apple Health or Health Connect", BOTH, "eight sleep pod mattress sleep number emfit", "", "android,iphone", LATE, "", "reported"),
    # ── home ──
    G("ha", "Everything Home Assistant knows", "home", "home", "Lights, sensors, locks, climate, thousands of devices", ["Press OPEN DEVICES, ADD DEVICE, Home Assistant.", "It wants its address and one token from its profile page."], "home assistant hub zigbee z-wave thread", "https://www.home-assistant.io/integrations/", "devices"),
    G("matter", "Matter and Thread devices", "home", "home", "Lights, plugs, sensors, locks", ["Add it in the Home Assistant phone app; for Thread a border router is needed.", "A device that is already in Apple Home or Google Home can be shared with a code."], "matter thread aqara eve nanoleaf border router", _HAI + "matter/", "home"),
    G("hue", "Philips Hue", "home", "driver", "Lights", "Press OPEN DEVICES, SCAN LAN, then press the button on the bridge.", "philips hue bridge light bulb", "", "devices"),
    G("shelly", "Shelly, Tasmota, ESPHome, WLED", "home", "driver", "Switches, lights, power", "Press OPEN DEVICES, SCAN LAN or ADD DEVICE. No cloud.", "shelly tasmota esphome wled plug relay led strip sonoff", "", "devices"),
    G("tuya", "Tuya, Smart Life, TP-Link, Wiz, SwitchBot", "home", "home", "Plugs, lights, curtains, sensors", HA, "tuya smart life tp-link tapo kasa wiz switchbot havells wipro syska qubo", _HAI + "tuya/", "home"),
    G("smartthings", "Samsung SmartThings and LG ThinQ appliances", "home", "home", "Washers, fridges, air conditioners", HA, "samsung smartthings lg thinq washing machine fridge air conditioner ac home connect bosch siemens", _HAI + "smartthings/", "home"),
    G("vacuum", "Robot vacuums and mowers", "home", "home", "Start, dock, state", HA, "roborock roomba irobot ecovacs dreame robot vacuum mower husqvarna", _HAI + "roborock/", "home"),
    G("lock", "Smart locks", "home", "home", "Lock and unlock, with a question every time", HA, "nuki yale august smart lock door", _HAI + "nuki/", "home"),
    G("cam", "Cameras and doorbells", "home", "driver", "Picture and motion", "DEVICE MESH connects IP cameras (RTSP, ONVIF). Ring and Nest go through Home Assistant.", "camera doorbell ring nest reolink tapo hikvision cp plus onvif rtsp", _HAI + "ring/", "mesh,home"),
    G("climate", "Air quality, weather and plant sensors", "home", "home", "Temperature, humidity, air", [HA, "Sensors with the standard Bluetooth environment service connect here directly in DEVICE MESH."], "xiaomi thermometer govee inkbird airthings netatmo sensor humidity plant", _HAI + "xiaomi_ble/", "home,mesh"),
    G("toothbrush", "Oral-B toothbrush", "home", "home", "Brushing time and mode", HA, "oral-b io toothbrush braun", _HAI + "oralb/", "home"),
    G("pet", "Pet collars, feeders and litter boxes", "home", "home", "Position, food, state", HA, "tractive petlibro litter robot pet collar dog cat", _HAI + "tractive/", "home"),
    # ── screens ──
    G("tv", "Smart TV", "screen", "driver", "Power, sound, input, apps, pictures", "Press OPEN DEVICES, SCAN LAN: Samsung, LG, Sony, Google TV and Android TV, Chromecast, and TVs with DLNA.", "samsung lg sony tcl hisense mi tv oneplus android tv google tv television webos tizen bravia", "", "devices"),
    G("firetv", "Fire TV, Roku, Apple TV", "screen", "home", "Play, pause, apps", HA, "fire tv stick roku apple tv", _HAI + "apple_tv/", "home", "", "Roku's terms do not allow control by programs like BUCS."),
    G("console", "PlayStation, Xbox, Steam", "screen", "home", "Who is online, what runs", [HA, "Your own game figures also come through CONNECTIONS HUB."], "playstation ps5 xbox series steam deck nintendo switch console", _HAI + "playstation_network/", "home,connections"),
    G("printer", "Printers", "screen", "driver", "Print, ink, state", "Press OPEN DEVICES, SCAN LAN.", "printer hp canon epson brother ipp airprint", "", "devices"),
    # ── cars ──
    G("tesla", "Tesla", "car", "home", "Battery, charging, climate, doors", [HA, "Without own developer details the paid service Teslemetry or Tessie does it."], "tesla model 3 y s x cybertruck", _HAI + "tesla_fleet/", "home", "", "Tesla's own interface wants a registered developer with a public web address."),
    G("volvo", "Volvo, Renault, Dacia, Subaru", "car", "home", "Battery or fuel, range, doors", HA, "volvo ex30 xc40 polestar renault dacia megane subaru", _HAI + "volvo/", "home", "", "Subaru only in the USA and Canada."),
    G("carplay", "CarPlay and Android Auto", "car", "no", "", "The BUCS app on your phone keeps working beside it.", "carplay android auto infotainment", "https://developer.apple.com/carplay/", "", "", "Only phone apps that Apple or Google admitted appear there. A web page cannot.", "reported"),
    G("othercar", "BMW, Mercedes, Hyundai, Kia, Tata, Mahindra, MG and others", "car", "no", "", "If your car has a Home Assistant integration made by its community, it shows up through Home Assistant.", "bmw mercedes audi volkswagen hyundai kia tata nexon ev mahindra mg zs byd toyota ford maruti suzuki honda", _HAI, "home", "", "Their makers offer private owners no open interface that BUCS or Home Assistant itself can use today."),
    G("wallbox", "EV chargers", "car", "home", "Charging state and power", HA, "wallbox pulsar ohme zappi charger ev", _HAI + "wallbox/", "home"),
    # ── sport ──
    G("bike", "Bike trainers, power meters, speed and cadence sensors", "sport", "no", "", "Your heart rate strap connects all the same.", "zwift wahoo kickr tacx peloton power meter cadence ftms treadmill rowing concept2", _SIG, "", "", "They do speak a standard language, but BUCS does not read these services yet."),
    G("strava", "Hevy and Intervals.icu workouts", "sport", "driver", "Workouts", "CONNECTIONS HUB connects both with a key of your own.", "hevy intervals.icu training workout", "", "connections"),
    # ── other ──
    G("tag", "AirTag, SmartTag, Tile", "other", "no", "", "Use the maker's own app. BUCS does not follow people or things in secret.", "airtag smarttag tile tracker find my", "", "", "", "Their positions are encrypted for the owner's phone, and no maker opens them."),
    G("gamepad", "Game controllers, serial boards", "other", "now", "State in this browser", "DEVICE MESH connects them.", "gamepad joystick arduino esp32 raspberry serial usb", "", "mesh"),
    G("drone", "Drones and action cameras", "other", "no", "", "Copy the pictures to this PC with the maker's app or a cable.", "dji gopro insta360 drone action camera", "", "", "", "Their makers only support own phone apps for control.", "reported"),
]
BY = {g["key"]: g for g in CATALOG}
_STOPWORDS = {"my", "the", "a", "an", "smart", "device", "and", "of", "with", "to", "in", "other", "new", "gen", "series", "pro"}


# alone these name no product: "how do I connect my monitor" got the blood pressure monitor
_PLAIN = {"camera", "cameras", "speaker", "speakers", "glasses", "headset", "headphones", "headphone", "earphones", "earbuds", "airpods", "watch", "ring", "band", "google", "apple", "samsung", "xiaomi", "sony",
          "weather", "display", "monitor", "sensor", "light", "plug", "hub", "app", "door", "power", "heart", "sleep",
          "android", "iphone", "pixel", "galaxy", "oneplus", "oppo", "honor", "huawei", "redmi", "nothing", "home", "network", "router", "meter", "meters", "switch", "charge", "charger", "game", "model", "machine", "health", "energy", "air",
          "cat", "dog", "pet", "one", "max", "ultra", "auto", "action", "any", "even", "everything", "find", "others", "service", "show", "standard", "stick", "too", "without"}


def terms(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", str(s or "").lower().replace("-", "")) if w not in _STOPWORDS]


def search(q: str) -> list[dict]:
    """Every word has to be found; the name counts more than the words behind it."""
    ws = terms(q)
    if not ws:
        return []
    out = []
    for g in CATALOG:
        name, more = terms(g["name"]), terms(g["words"]) + terms(FAMILIES[g["family"]])
        score = 0
        for w in ws:
            s = 6 if w in name else 4 if w in more else 3 if len(w) > 2 and any(x.startswith(w) for x in name) else 2 if len(w) > 2 and any(x.startswith(w) for x in more) else 0
            if not s:
                break
            score += s
        else:
            out.append((-score, CATALOG.index(g), g))
    return [g for _, _, g in sorted(out, key=lambda x: x[:2])]


def one(q: str) -> dict | None:
    """The entry a spoken name clearly means, or None: every word has to be a whole word of it, never a beginning."""
    ws = terms(q)
    rest = [w for w in ws if w not in ("bluetooth", "usb", "wireless")]
    if not rest or len(rest) == 1 and rest[0] in _PLAIN or set(rest) <= {"samsung", "galaxy", "google", "pixel", "android"}:      # a phone is no watch and no ring
        return None
    hits = [g for g in search(q) if all(w in terms(g["name"]) + terms(g["words"]) for w in ws)]
    return hits[0] if hits and any(len(w) > 2 for w in ws) else None


# ═══ GLANCE ═══
CARDS = {"now": "NOW", "next": "NEXT", "alerts": "ALERTS", "news": "NEWS", "devices": "DEVICES", "heart": "HEART"}
USUAL = ["now", "next", "alerts", "news"]
ASK_SEC, KEEP_SEC, MOST = 300, 90 * 86400, 12
COOKIE = "bucs_glance"


def _h(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()


class Glance:
    """Devices that may read a few cards. Their pass opens nothing else."""

    def __init__(self, store: Path | None = None, now=time.time) -> None:
        self.store, self.now = Path(store or STORE), now
        self.items: list[dict] = []
        self.waiting: dict[str, dict] = {}
        self.link: dict | None = None
        self.cache: dict[str, tuple] = {}
        try:
            d = json.loads(self.store.read_text(encoding="utf-8"))
            self.items = [x for x in d.get("glances", []) if isinstance(x, dict) and x.get("id") and x.get("hash")][:MOST]
        except (OSError, ValueError, AttributeError):
            pass

    def save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"glances": self.items}, ensure_ascii=False, indent=1))

    def fresh(self) -> dict:
        self.waiting = {k: w for k, w in self.waiting.items() if self.now() - w["ts"] <= ASK_SEC}
        return self.waiting

    def hello(self, name: str) -> dict:
        if len(self.fresh()) >= 3:
            return {"ok": False, "error": "Three devices wait already. Answer them in SMART DEVICES first."}
        i = secrets.token_hex(6)
        w = self.waiting[i] = {"ts": self.now(), "name": " ".join(str(name or "").split())[:32] or "Glasses", "code": f"{secrets.randbelow(10000):04d}", "key": secrets.token_hex(24), "allow": None}
        return {"ok": True, "id": i, "key": w["key"], "code": w["code"]}

    def new_link(self) -> str:
        """For a code that a device scans: it works once and for five minutes, and only the operator can make it."""
        raw = secrets.token_urlsafe(18)
        self.link = {"hash": _h(raw), "ts": self.now()}
        return raw

    def by_link(self, raw: str, name: str) -> str | None:
        li = self.link
        if not li or self.now() - li["ts"] > ASK_SEC or not secrets.compare_digest(li["hash"], _h(raw or "")):
            return None
        self.link = None
        return self.let(" ".join(str(name or "").split())[:32] or "Glasses")

    def let(self, name: str) -> str:
        raw, i = secrets.token_urlsafe(24), secrets.token_hex(4)
        self.items = self.items[-(MOST - 1):] + [{"id": i, "name": name, "hash": _h(raw), "made": self.now(), "cards": list(USUAL), "seen": None}]
        self.save()
        return f"{i}.{raw}"

    def claim(self, i: str, key: str) -> dict:
        w = self.fresh().get(i)
        if w is None or not secrets.compare_digest(w["key"].encode(), str(key or "").encode("utf-8", "replace")):
            return {"ok": False, "over": True, "error": "That request has ended."}
        if w["allow"] is None:
            return {"ok": True, "waiting": True}
        self.waiting.pop(i)
        return {"ok": True, "pass": self.let(w["name"])} if w["allow"] else {"ok": False, "over": True, "error": "Not allowed at the PC."}

    def who(self, cookie: str) -> dict | None:
        i, _, raw = (cookie or "").partition(".")
        x = next((x for x in self.items if x["id"] == i), None)
        if x is None or not secrets.compare_digest(x["hash"], _h(raw)) or self.now() - x["made"] > KEEP_SEC:
            return None
        x["seen"] = self.now()                                        # in memory; written with the next change
        return x


def _events(d: dict) -> list[dict]:
    out = []
    for e in (d.get("events") or [])[:4]:
        m = e.get("minutes_until")
        far = "" if m is None else "now" if -1 < m < 1 else f"since {round(-m)} min" if m < 0 else f"in {round(m)} min" if m < 90 else f"in {m / 60:.1f} h" if m < 1440 else ""
        out.append({"text": e.get("title") or "Event", "small": " · ".join(x for x in ((e.get("start") or "").replace("T", " ")[-5:], far, e.get("location")) if x)})
    return out


async def card(state: dict, key: str, commander: bool, read=None) -> dict:
    """One card from the same readers the agents use. A silent source says so."""
    if read is None:
        import dashboard_context as dc
        read = lambda s: dc.read_section(state, s, "", commander, budget=4)                          # noqa: E731
    out = {"key": key, "title": CARDS[key], "lines": [], "source": "", "as_of": ""}
    if key == "heart":
        h = healthlink.get(state)
        v = h.now_values()
        for k in ("heart_rate", "spo2"):
            if k in v:
                out["lines"].append({"big": healthlink.show(k, v[k]["v"]), "text": healthlink.TYPES[k][1], "small": "live"})
        if not out["lines"]:
            l = await asyncio.to_thread(h.last, "heart_rate")
            out["lines"] = [{"big": healthlink.show("heart_rate", l["v"]), "text": "bpm", "small": healthlink.ago(l["t"], h.now())}] if l else []
        return {**out, "source": "your own devices", "empty": "No heart rate kept."}
    d = await read({"now": "weather", "next": "agenda", "alerts": "incidents", "news": "news", "devices": "together"}[key])
    out.update(source=str(d.get("source") or "")[:80], as_of=str(d.get("as_of") or "")[-8:])
    if not d.get("ok"):
        return {**out, "gap": str(d.get("unavailable") or "the source is silent")}
    if key == "now" and d.get("temp_c") is not None:
        hi, lo = d.get("high_c"), d.get("low_c")
        out["lines"] = [{"big": f"{round(d['temp_c'])}°", "text": d.get("label") or "", "small": " · ".join(x for x in (d.get("city"), f"{round(lo)}° to {round(hi)}° today" if hi is not None and lo is not None else "") if x)}]
    elif key == "next":
        out["lines"], out["empty"] = _events(d), "Nothing in your calendar." if d.get("connected") else "No calendar is connected."
    elif key == "alerts":
        out["lines"] = [{"text": x.get("title"), "small": f"since {x['since']}" if x.get("since") else "", "warn": True} for x in (d.get("open_incidents") or [])[:4]] + [{"text": x, "small": "", "warn": True} for x in (d.get("zone_alerts_24h") or [])[:3]]
        out["empty"] = "No open incident." if not d.get("not_covered") else f"No open incident in what answers. {str(d['not_covered'])[:140]}"
    elif key == "news":
        out["lines"], out["empty"] = [{"text": x.get("title"), "small": x.get("source")} for x in (d.get("headlines") or [])[:5]], "No headlines yet."
    elif key == "devices":
        out["lines"] = [{"text": x.get("name"), "small": " · ".join(str(y) for y in (x.get("state"), f"{x['battery']}%" if x.get("battery") is not None else "") if y)} for x in (d.get("devices") or [])[:8]]
        out["empty"] = "No other device is known."
    return out


# ═══ what is connected ═══
def get(state: dict) -> Glance:
    if "glance" not in state:
        state["glance"] = Glance()
    return state["glance"]


def cards(state: dict, home=None) -> list[dict]:
    """Each connected device: state, last value, when it was measured. Names and values: only for the commander."""
    h, out = healthlink.get(state), []
    now = h.now()
    for name, d in list(h.live.items()):
        vals = sorted(list(d["values"].items()), key=lambda x: -x[1]["t"])[:3]
        old = now - d.get("at", 0) > 40
        st = "lost" if d["state"] == "lost" else "off" if d["state"] == "off" or old else "live"
        out.append({"id": "bt:" + name, "kind": "bluetooth", "name": name, "way": "Bluetooth, in a page of this PC", "state": st, "says": {"live": "live", "lost": "signal lost", "off": "not connected now"}[st], "battery": d["battery"],
                    "values": [{"label": healthlink.TYPES[k][0], "text": healthlink.show(k, x["v"]), "unit": healthlink.TYPES[k][1], "t": x["t"], "ago": healthlink.ago(x["t"], now)} for k, x in vals]})
    newest = {s["key"]: s for s in h.sources()}

    def last(src):
        rows = [(k, l) for k in h.kinds() if (l := h.last(k, {src}))]
        return [{"label": healthlink.TYPES[k][0], "text": healthlink.show(k, l["v"]), "unit": "" if healthlink.TYPES[k][4] == "sleep" else healthlink.TYPES[k][1], "t": l["t"], "ago": healthlink._when_said(l, now)}
                for k, l in sorted(rows, key=lambda x: -x[1]["t"])[:3]]
    for src in healthlink.MAKERS:
        if src in h.set["keys"]:
            s = h.status.get(src) or {}
            out.append({"id": src, "kind": "key", "name": healthlink.SOURCES[src], "way": "your own key", "state": "trouble" if s.get("error") else "ok" if s.get("came") or src in newest else "waiting",
                        "says": s.get("error") or s.get("said") or "not asked yet", "asked": healthlink.ago(s["asked"], now) if s.get("asked") else "", "values": last(src)})
    for x in h.set["inbox"]:
        out.append({"id": "in:" + x["id"], "kind": "inbox", "name": x["name"], "way": "write-only address for " + healthlink.SOURCES[x["kind"]], "state": "ok" if x["last"] and now - x["last"] < 2 * 86400 else "waiting",
                    "says": f"{x['said']}, {healthlink.ago(x['last'], now)}" if x["last"] else "nothing has arrived yet", "values": last(x["kind"]) if x["n"] else []})
    if "app" in newest:
        out.append({"id": "app", "kind": "app", "name": "BUCS app on the phone", "way": "the paired phone", "state": "ok", "says": f"last reading {newest['app']['ago']}", "values": last("app")})
    if home is not None:
        n = len(list(home.states))
        out.append({"id": "home", "kind": "home", "name": "Home Assistant", "way": "its address and token in DEVICES", "state": "ok", "says": f"connected, {n} things known, {len(h.set['home'])} ticked as health readings", "values": last("home")})
    g = get(state)
    for x in g.items:
        up = x["seen"] and now - x["seen"] < 60
        out.append({"id": "gl:" + x["id"], "kind": "glance", "name": x["name"], "way": "GLANCE, it only reads", "state": "live" if up else "off", "says": "looks at BUCS now" if up else f"last seen {healthlink.ago(x['seen'], now)}" if x["seen"] else "not open since BUCS started",
                    "cards": x["cards"], "values": []})
    return out


def owner(state: dict, commander: bool | None = None) -> bool:
    """The commander, at this PC or on a phone with FULL CONTROL. An observer, or a phone that may only see and ask, hears nothing of the body."""
    boss = (state.get("rbac") or {}).get("role") == "commander" if commander is None else commander
    return bool(boss and rights.origin()["full"] and not rights.guest())


async def read(state: dict, q: str, commander: bool) -> dict:
    """For the agents, the phone's section and the lens. Figures of the body only when the question is about them AND the operator allowed that source."""
    import homelink
    h = healthlink.get(state)
    xs = await asyncio.to_thread(cards, state, homelink.first())
    out = {"source": "SMART DEVICES (/api/smartgear)", "connected": len([x for x in xs if x["state"] in ("live", "ok")]), "known": len(xs)}
    if not owner(state, commander):
        return {**out, "note": "Names and readings are shown to the commander only."}
    rights.mark(state)
    out["devices"] = [{"name": x["name"] if x["kind"] not in ("bluetooth", "glance") else {"bluetooth": "Bluetooth health device", "glance": "GLANCE device"}[x["kind"]], "way": x["way"], "state": x["says"] if x["kind"] != "inbox" else x["state"]} for x in xs]
    if not xs:
        out["note"] = "Nothing is connected yet. SMART DEVICES lists what can be connected and how."
    if HEALTH.search(q or ""):
        got = await asyncio.to_thread(h.for_agents)
        if got:
            out["readings"] = got
            out["rule"] = "Arithmetic of what the devices sent. No diagnosis and no medical advice; say when it was measured."
        elif h.rows():
            out["readings_note"] = "There are readings, but the operator has not allowed agents to read them (SMART DEVICES, PRIVACY)."
    return out


HEALTH = re.compile(r"\b(?:heart|pulse|sleep|slept|steps?|walk(?:ed)?|weigh[ts]?|blood|oxygen|spo2|glucose|sugar|temperature|fever|hrv|recovery|stress|vo2|health|breath\w*|calories|energy|fit(?:ness)?|rested|tired)\b", re.I)
_LEAD = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|bucs)[, ]+|please |tell me |show me |read me )+", re.I)
_NOW = r"(?: (?:now|right now|today|at the moment|at present|currently))?"
_READ = [(re.compile(f"(?:{p})$", re.I), k) for p, k in (
    (rf"(?:what(?:'s| is) )?my (?:current |latest |last )?(?:heart ?rate|pulse){_NOW}", "heart_rate"), (rf"(?:what(?:'s| is) )?my (?:latest |last )?resting (?:heart ?rate|pulse){_NOW}", "resting_heart_rate"),
    (rf"(?:what(?:'s| is) )?my (?:current |latest |last )?(?:blood oxygen|oxygen level|oxygen saturation|spo2){_NOW}", "spo2"), (rf"(?:what(?:'s| is|'s| was) )?my (?:current |latest |last )?blood pressure{_NOW}", "bp_sys"),
    (rf"(?:what(?:'s| is) )?my (?:current |latest |last )?weight{_NOW}|(?:how much|what) do i weigh{_NOW}", "weight"), (rf"(?:what(?:'s| is) )?my (?:current |latest |last )?(?:blood sugar|(?:blood )?glucose)(?: level)?{_NOW}", "glucose"),
    (r"how many steps (?:have i (?:taken|walked|done|made)|did i (?:take|walk|do|make)|today)(?: so far)?(?: today)?|(?:what(?:'s| is) )?my steps today", "steps"), (r"how far (?:have i walked|did i walk)(?: so far)? today", "distance"),
    (r"how (?:long|much|many hours) did i sleep(?: last night)?|how did i sleep(?: last night)?", "sleep"), (rf"(?:what(?:'s| is) )?my (?:latest |last )?(?:hrv|heart ?rate variability){_NOW}", "hrv"))]
_CAN = re.compile(r"^(?:(?:can|could) (?:i|we|you|bucs|jarvis) (?:connect|link|pair)(?: to)?|(?:can|could) (?:i|we|bucs) (?:use|read)|how (?:do|can|could) (?:i|we) (?:connect|link|pair)|does (?:bucs|this) (?:work|connect) with|is it possible to connect) (?:to )?(?:my |an? |the |our )?(?P<x>.+?)(?: (?:to|with|and|here|in) (?:bucs|you|this pc|the dashboard|here))?$", re.I)


def said(h: healthlink.Health, kind: str) -> str:
    """One reading in one sentence, with its age and its source. Nothing kept: that, and where to connect."""
    now, kinds = h.now(), ("hrv_rmssd", "hrv_sdnn", "hrv") if kind == "hrv" else (kind,)
    how, label = healthlink.TYPES[kinds[0]][4], "heart rate variability" if kind == "hrv" else {"bp_sys": "blood pressure"}.get(kind) or healthlink.TYPES[kind][0].lower()
    live = h.now_values().get(kind)
    if live and how == "mean":
        return f"Your {label} is {healthlink.show(kind, live['v'])} {_loud(kind)} right now, from {live['dev']}."
    if how in ("sum", "sleep"):
        d, l = h.today(kind, h.days(kind))
        if d and l:
            return f"{healthlink.show(kind, d['v'])}{'' if how == 'sleep' else ' ' + _loud(kind)} {'of sleep' if how == 'sleep' else 'today'}, as {healthlink.SOURCES[l['src']]} reported {healthlink.ago(l['got'], now)}."
        old = h.last(kind)
        if old:
            return f"I have nothing for today. The last {label} reading is {healthlink._when_said(old, now)}."
    else:
        l = max((x for k in kinds if (x := h.last(k))), key=lambda x: x["t"], default=None)
        if l:
            v = healthlink.show(kinds[0], l["v"])
            if kind == "bp_sys":
                low = h.last("bp_dia")
                v = f"{v} over {healthlink.show('bp_dia', low['v'])}" if low and abs(low["t"] - l["t"]) < 1 else v + " for the upper value"
            return f"Your last {label} is {v} {_loud(kind)}, {healthlink._when_said(l, now)}, from {healthlink.SOURCES[l['src']]}."
    return f"I have no {label} reading. SMART DEVICES shows how to connect a watch, a ring, a scale or your phone."


def _loud(kind: str) -> str:
    return {"bpm": "beats per minute", "%": "percent", "kg": "kilograms", "mg/dL": "milligrams per decilitre", "mmHg": "millimetres of mercury", "km": "kilometres", "ms": "milliseconds"}.get(healthlink.TYPES["hrv_rmssd" if kind == "hrv" else kind][1], healthlink.TYPES[kind][1])


def way_said(g: dict) -> str:
    lead = {"now": "Yes, it connects here.", "key": "Yes, with one key.", "phone": "Yes, through your phone.", "home": "Yes, through Home Assistant.", "driver": "Yes, BUCS has a driver for it.", "plug": "Yes, just plug it in.", "no": "No, not directly."}[g["way"]]
    return f"{g['name']}: {lead} {g['why'] + ' ' if g['why'] and g['way'] == 'no' else ''}{' '.join(s for i, s in enumerate(g['steps']) if i == 0 or s.startswith('On an iPhone'))}"


async def intent(ctx: dict, text: str, low: str) -> dict | None:
    """ "What's my heart rate?" and "can I connect my Oura ring?", only as whole sentences. Reading changes nothing."""
    s = _LEAD.sub("", re.sub(r"\s+", " ", text.replace("\u2019", "'")).strip(" .!?"))
    ui = [{"type": "dash-cmd", "target": "smartgear"}]
    for rx, kind in _READ:
        if rx.match(s):
            if not owner(ctx):
                return {"say": "Readings of the body are told to the commander only, at this PC or on a phone with FULL CONTROL.", "agent": None, "ui": ui, "action": {"name": "health.read", "target": kind}, "intent": "smartgear"}
            return {"say": await asyncio.to_thread(said, healthlink.get(ctx), kind), "agent": None, "ui": ui, "action": {"name": "health.read", "target": kind}, "intent": "smartgear", "private": rights.OWN, "no_ai": True}
    m = _CAN.match(s)
    g = one(m["x"]) if m and len(terms(m["x"])) <= 5 else None
    if g:
        return {"say": way_said(g), "agent": None, "ui": ui, "action": {"name": "smartgear.way", "target": g["key"]}, "intent": "smartgear"}
    return None


# ═══ routes ═══
class Hello(BaseModel):
    name: str = ""


class Claim(BaseModel):
    id: str = ""
    key: str = ""
    link: str = ""
    name: str = ""


class Decide(BaseModel):
    id: str
    allow: bool = False


class Edit(BaseModel):
    id: str
    cards: list | None = None
    name: str | None = None
    forget: bool = False


def build_router(ctx) -> APIRouter:
    r, st = APIRouter(), ctx["state"]
    hands = ctx.get("hands") or ctx["host_only"]
    mine = lambda request: bool(ctx["commander"]() and hands(request))                                 # noqa: E731
    locks: dict[str, asyncio.Lock] = {}
    tries: list[float] = []

    def here(request: Request):
        if not ctx["commander"]() or not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "This is done at the PC itself, by the commander."}, status_code=403)
        return None

    async def news():
        if st.get("hub"):
            await st["hub"].broadcast({"type": "gear"})

    def home():
        fn = ctx.get("home")
        if fn:
            return fn()
        import homelink
        return homelink.first()

    @r.get("/api/smartgear")
    async def show(request: Request):
        if not mine(request):
            return JSONResponse(healthlink.PRIVATE, status_code=403)
        g, ho = get(st), home()
        return nethttp.quick_json({"ok": True, "here": ctx["host_only"](request), "keep": healthlink.get(st).keep, "home": ho is not None, "cards": await asyncio.to_thread(cards, st, ho),
                                   "waiting": [{"id": k, "name": w["name"], "code": w["code"]} for k, w in g.fresh().items() if w["allow"] is None], "glance_cards": CARDS})

    @r.get("/api/smartgear/catalog")
    async def catalog(q: str = ""):
        return nethttp.quick_json({"ok": True, "read": READ_ON, "ways": WAYS, "families": FAMILIES, "items": search(q) if q else CATALOG})

    @r.get("/api/smartgear/home")
    async def offers(request: Request):
        if not mine(request):
            return JSONResponse(healthlink.PRIVATE, status_code=403)
        ho = home()
        return {"ok": True, "connected": ho is not None, "items": await asyncio.to_thread(healthlink.get(st).home_offers, ho) if ho is not None else []}

    # ── glance ──
    @r.get("/glance")
    def page():
        return HTMLResponse(pagefiles.page("glance.html"), headers={"Referrer-Policy": "no-referrer", "X-Frame-Options": "SAMEORIGIN"})

    def shown(request: Request) -> tuple[dict | None, list]:
        """Who looks, and at which cards. The body's figures never go over an open connection, and to nobody while an observer has the PC."""
        x = get(st).who(request.cookies.get(COOKIE, ""))
        own = mine(request)
        ks = x["cards"] if x else list(CARDS) if own else []
        safe = request.url.scheme == "https" or ctx["host_only"](request)
        return x or ({"name": "this device"} if own else None), [k for k in ks if k in CARDS and (k != "heart" or safe and ctx["commander"]())]

    @r.get("/api/glance/feed")
    async def feed(request: Request):
        x, ks = shown(request)
        if x is None:
            return JSONResponse({"ok": False, "pair": True, "error": "This device is not allowed yet."}, status_code=403)
        g, boss = get(st), ctx["commander"]()

        async def got(k):
            async with locks.setdefault(k, asyncio.Lock()):                      # several glasses, one question
                c = g.cache.get((k, boss))                                       # an observer never gets what was read for the commander
                if c is None or time.monotonic() - c[0] > (2 if k == "heart" else 20):
                    c = g.cache[k, boss] = (time.monotonic(), await card(st, k, boss, ctx.get("read")))
                return c[1]
        return nethttp.quick_json({"ok": True, "name": x["name"], "time": time.time(), "cards": await asyncio.gather(*(got(k) for k in ks))})

    @r.post("/api/glance/hello")
    async def hello(req: Hello):
        now = time.monotonic()
        tries[:] = [t for t in tries if now - t < 60]
        if len(tries) >= 10:
            return JSONResponse({"ok": False, "error": "Too many requests. Wait a minute."}, status_code=429)
        tries.append(now)
        d = get(st).hello(req.name)
        await news()
        return d

    @r.post("/api/glance/claim")
    async def claim(req: Claim, request: Request):
        g = get(st)
        if req.link:
            now = time.monotonic()
            tries[:] = [t for t in tries if now - t < 60]
            tries.append(now)
            p = g.by_link(req.link, req.name) if len(tries) <= 10 else None
            d = {"ok": True, "pass": p} if p else {"ok": False, "over": True, "error": "That code has ended. Make a new one in SMART DEVICES."}
        else:
            d = g.claim(req.id, req.key)
        raw = d.pop("pass", None)
        resp = JSONResponse(d, headers={"Cache-Control": "no-store"})
        if raw:
            resp.set_cookie(COOKIE, raw, max_age=KEEP_SEC, httponly=True, samesite="lax", secure=request.url.scheme == "https", path="/")
            await ctx["audit"]("glance.allow", "a device may read GLANCE")
            await news()
        return resp

    @r.post("/api/smartgear/glance/link")
    async def link(request: Request):
        if g := here(request):
            return g
        import qr
        fn = ctx.get("links")
        if fn is None:
            import mobile
            fn = mobile.links
        best = next(iter((await fn())["links"]), None)
        if best is None:
            return {"ok": False, "need": "mobile", "error": "This PC has no address another device can open yet. MOBILE COMMAND shows the two steps with Tailscale."}
        base = best["url"][:-2]
        full = f"{base}/glance#{get(st).new_link()}"
        return JSONResponse({"ok": True, "url": f"{base}/glance", "secure": bool(best.get("secure")), "qr": qr.svg(full), "minutes": ASK_SEC // 60}, headers={"Cache-Control": "no-store"})

    @r.post("/api/smartgear/glance/decide")
    async def decide(req: Decide, request: Request):
        if g := here(request):
            return g
        w = get(st).fresh().get(req.id)
        if w is None:
            return {"ok": False, "error": "that request has ended"}
        w["allow"] = req.allow
        await ctx["audit"]("glance.decide", "yes" if req.allow else "no")
        await news()
        return {"ok": True}

    @r.post("/api/smartgear/glance/edit")
    async def edit(req: Edit, request: Request):
        if g := here(request):
            return g
        g = get(st)
        x = next((x for x in g.items if x["id"] == req.id), None)
        if x is None:
            return {"ok": False, "error": "no such device"}
        if req.forget:
            g.items.remove(x)
        if req.cards is not None:
            x["cards"] = [k for k in CARDS if k in req.cards]
        if req.name:
            x["name"] = " ".join(req.name.split())[:32]
        await asyncio.to_thread(g.save)
        await ctx["audit"]("glance.edit", "removed" if req.forget else "a device was changed")
        await news()
        return {"ok": True}

    return r
