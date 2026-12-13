"""Planning only. These values never enter device commands or provisioning hashes."""
import math
import re
from pathlib import Path

FIELDS = {
    "maxtime_open": ("Max. Öffnungszeit", "s"),
    "maxtime_close": ("Max. Schließzeit", "s"),
    "power_limit": ("Leistungsgrenze", "W"),
    "obstruction_detection.enable": ("Hinderniserkennung", [(True,"Ein"),(False,"Aus")]),
    "obstruction_detection.direction": ("Überwachte Richtung", [("both","Beide"),("open","Öffnen"),("close","Schließen")]),
    "obstruction_detection.action": ("Reaktion", [("stop","Stoppen"),("reverse","Richtung wechseln")]),
    "obstruction_detection.power_thr": ("Erkennungsschwelle", "W"),
    "obstruction_detection.holdoff": ("Anlaufzeit", "s"),
}


def page(path):
    fragment = Path(__file__).with_name("cover_editor.html").read_text(encoding="utf-8")
    return path.read_text(encoding="utf-8").replace("<!--cover-editor-->", fragment)


def check(ok):
    if not ok:
        raise ValueError("Ungültige technische Vorgaben für diesen Gerätetyp.")


def validate_fields(values, family="shelly2pmg4"):
    check(family in MODELS)
    fields = MODELS[family]
    check(isinstance(values, dict) and values.keys() <= fields.keys())
    for key, value in values.items():
        if value is None:
            continue  # explicit keep, unlike inheritance by omission
        name, spec = fields[key]
        if spec == "HH:MM-HH:MM":
            t = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
            check(isinstance(value, str) and re.fullmatch(t+"-"+t,value) and value[:5] != value[-5:])
        elif isinstance(spec, list):
            check(any(type(v) is type(value) and v == value for v,_ in spec))
        else:
            check(type(value) in (float, int) and 0 <= value <= 2**53-1 and math.isfinite(value))
            if spec == "%":
                check(value <= 100)
            if spec == "h":
                check(type(value) is int and 24 <= value <= 168)
            if key.endswith(".auto_off_delay"):
                check(value > 0)
            if family == ROLLER and spec == "s" and not 0.1 <= value <= 300:
                raise ValueError(name + " muss zwischen 0,1 und 300 Sekunden liegen.")


def bucket(family):
    check(family in MODELS)
    return "coverProfiles" if family == ROLLER else "standards_" + family


def current(data, customer, family="shelly2pmg4"):
    profiles = data.get(bucket(family), {})
    return {level: profiles.get(key, {"version":0, "fields":{}})
            for level,key in (("global","global"), ("customer",customer))}


def save(data, customer, fields, family="shelly2pmg4"):
    check(customer == "" or customer in data["customers"])
    validate_fields(fields, family)
    profiles = data.setdefault(bucket(family), {})
    key = customer or "global"
    old = profiles.get(key, {"version":0,"fields":{}})
    if old["fields"] != fields:
        profiles[key] = {"version":old["version"]+1, "fields":fields}


def pilot(device):
    return device.get("family") == "shelly2pmg4" and device.get("profile") == "cover"


def validate_layer(layer, family):
    check(isinstance(layer, dict) and set(layer) == {"version","fields"})
    check(type(layer["version"]) is int and 0 <= layer["version"] <= 2**53-1)
    validate_fields(layer["fields"], family)


def resolve(plan):
    base = plan["coverBase"]
    check(isinstance(base, dict) and set(base) == {"global","customer"})
    for layer in base.values():
        validate_layer(layer, ROLLER)
    result = {}
    for key, device in plan["devices"].items():
        if not pilot(device):
            continue
        overrides = device.get("coverOverrides", {})
        validate_fields(overrides)
        result[key] = {**base["global"]["fields"], **base["customer"]["fields"], **overrides}
    return result


ROLLER = "shelly2pmg4"
SMOKE = "shellyplussmoke"
ON_OFF = [(True, "Ein"), (False, "Aus")]
LIGHT = {
    "initial_state": ("Nach Stromausfall", [("off","Aus"),("on","Ein"),("restore_last","Letzter Zustand"),("toggle","Umschalten")]),
    "in_mode": ("Eingangsmodus", [("follow","Schalter folgen"),("flip","Bei Wechsel umschalten"),
                                 ("activate","Aktivieren"),("detached","Entkoppelt"),("dim","Dimmtaster"),("dual_dim","Zwei Dimmtaster")]),
    "transition_duration": ("Übergangsdauer", "s"),
    "min_brightness_on_toggle": ("Mindesthelligkeit beim Einschalten", "%"),
    "button_fade_rate": ("Dimmgeschwindigkeit", [(i,str(i)) for i in range(1,6)]),
    "button_presets.button_doublepush.brightness": ("Doppelklick-Helligkeit", "%"),
    "auto_off": ("Automatisch ausschalten", ON_OFF),
    "auto_off_delay": ("Ausschaltverzögerung", "s"),
    "night_mode.enable": ("Nachtmodus", ON_OFF),
    "night_mode.brightness": ("Helligkeitsgrenze nachts", "%"),
    "night_mode.active_between": ("Nachtzeit von – bis", "HH:MM-HH:MM"),
    "power_limit": ("Leistungsgrenze", "W"),
}


def dimmer(count):
    return {f"light:{i}.{field}": (f"Kanal {i+1} · {name}", spec)
            for i in range(count) for field,(name,spec) in LIGHT.items()}


MODELS = {
    ROLLER: FIELDS,
    "shellyprodm1pm": dimmer(1),
    "shellyprodm2pm": dimmer(2),
    SMOKE: {
        "sensor_name": ("Name des Rauchsensors", [("device","Gerätename"), ("room","Raumname")]),
        "ha_expiry": ("HA-Meldefrist", "h"),
    },
}


def all_bases(data, customer):
    return {kind: current(data, customer, kind) for kind in MODELS}


def resolve_extra(plan):
    bases = plan["technicalBases"]
    check(isinstance(bases,dict) and bases.keys() <= MODELS.keys() and ROLLER not in bases)
    result = {}
    for family, base in bases.items():
        check(isinstance(base,dict) and set(base) == {"global","customer"})
        for layer in base.values():
            validate_layer(layer, family)
    for key, d in plan["devices"].items():
        family = d["family"]
        if "technicalOverrides" in d:
            check(family in bases)
        if family not in bases:
            continue
        base = bases[family]
        overrides = d.get("technicalOverrides", {})
        validate_fields(overrides, family)
        values = {**base["global"]["fields"], **base["customer"]["fields"], **overrides}
        if family == SMOKE and values.get("sensor_name"):
            name = d["name"] if values["sensor_name"] == "device" else plan["rooms"][d["room"]]["name"]
            check(len(name) <= 64)
            values["sensor_name"] = name
        result[key] = values
    return result
