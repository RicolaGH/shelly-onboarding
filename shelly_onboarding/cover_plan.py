"""Planning only. These values never enter device commands or provisioning hashes."""
import math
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
        raise ValueError("Ungültige technische Vorgaben für Shelly 2PM Gen4 im Rollobetrieb.")


def validate_fields(values):
    check(isinstance(values, dict) and values.keys() <= FIELDS.keys())
    for key, value in values.items():
        if value is None:
            continue  # explicit keep, unlike inheritance by omission
        name, spec = FIELDS[key]
        if isinstance(spec, list):
            check(any(type(v) is type(value) and v == value for v,_ in spec))
        else:
            check(type(value) in (float, int) and 0 <= value <= 2**53-1 and math.isfinite(value))
            if spec == "s" and not 0.1 <= value <= 300:
                raise ValueError(name + " muss zwischen 0,1 und 300 Sekunden liegen.")


def current(data, customer):
    profiles = data.get("coverProfiles", {})
    return {level: profiles.get(key, {"version":0, "fields":{}})
            for level,key in (("global","global"), ("customer",customer))}


def save(data, customer, fields):
    check(customer == "" or customer in data["customers"])
    validate_fields(fields)
    profiles = data.setdefault("coverProfiles", {})
    key = customer or "global"
    old = profiles.get(key, {"version":0,"fields":{}})
    if old["fields"] != fields:
        profiles[key] = {"version":old["version"]+1, "fields":fields}


def pilot(device):
    return device.get("family") == "shelly2pmg4" and device.get("profile") == "cover"


def resolve(plan):
    base = plan["coverBase"]
    check(isinstance(base, dict) and set(base) == {"global","customer"})
    for layer in base.values():
        check(isinstance(layer, dict) and set(layer) == {"version","fields"})
        check(type(layer["version"]) is int and 0 <= layer["version"] <= 2**53-1)
        validate_fields(layer["fields"])
    result = {}
    for key, device in plan["devices"].items():
        if not pilot(device):
            continue
        overrides = device.get("coverOverrides", {})
        validate_fields(overrides)
        result[key] = {**base["global"]["fields"], **base["customer"]["fields"], **overrides}
    return result
