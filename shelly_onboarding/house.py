"""Versioned site plans. Only these declarative fields may leave the installation."""
import base64
import cover_plan
import hashlib
import json
import re
from urllib.parse import quote

from logic import DEVICE_CHANNELS, TOPIC_CATEGORIES, mqtt_topic

from catalog import MODELS, DISPLAYS

EMPTY = {"schema": 1, "site": "", "rooms": {}, "devices": {}}
PLAN = "house/plan.json"
STOCK = "house/inventory.json"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keys(value, allowed):
    require(isinstance(value, dict) and value.keys() <= set(allowed), "Unbekannte oder ungültige Planfelder.")


def label(value, maximum=64):
    require(isinstance(value, str) and 0 < len(value.strip()) <= maximum, "Name fehlt oder ist zu lang.")
    return value.strip()


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value), "Ungültige Kennung.")
    return value


def channels(device):
    family = device["family"]
    if family == "shelly2pmg4" and device["profile"] == "cover":
        return ("cover:0",)
    return DEVICE_CHANNELS.get(family, ("switch:0",))


def effective(plan, device):
    if device["family"] in DISPLAYS:
        return {"topic": ""}
    if device.get("mobile"):
        device = dict(device, topic="shellies/Mobil/Plug/" + device["code"])
    room = plan["rooms"][device["room"]]
    result = dict(name=device["name"], mqtt_floor=room["floor"], mqtt_room=room["name"],
                  area=room.get("area", ""), category=device["category"], topic_mode="auto",
                  initial_state=device.get("initial_state", "off"))
    result["topic"] = mqtt_topic(device) if device.get("topic") else mqtt_topic(
        result, full_floor=device.get("full_floor", False))
    result["topic_mode"] = "manual"
    for key in ("profile", "smoke_expiry"):
        if key in device:
            result[key] = device[key]
    for index, channel in enumerate(device.get("channels", [])):
        result[f"channel_{index}"] = channel["name"]
    return result


COMPAT = "house/compatibility.json"


def validate_position(plan, device, seen):
    display = device["family"] in DISPLAYS
    mobile = device.get("mobile") is True
    if not display and not mobile:
        require("code" not in device and "mobile" not in device, "Unzulässige Gerätekennung.")
        return
    kind = "D" if display else "P"
    code = device.get("code", "")
    require(plan["schema"] in (2, 3, 4) and isinstance(code, str) and re.fullmatch(kind + r"[0-9]{2,7}", code),
            "Ungültige Planposition.")
    n = int(code[1:])
    require(0 < n <= plan["numbers"].get(kind, 0) and code == kind + str(n).zfill(2 if display else 3)
            and code not in seen, "Kennung fehlt oder ist bereits vergeben.")
    seen.add(code)
    if mobile:
        require(device["family"] == "plug" and "topic" not in device, "Mobile Plugs erhalten einen festen automatischen Prefix.")


def validate_display(device, rooms):
    keys(device, ("name", "family", "category", "room", "code", "dashboard", "orientation", "targets", "functions"))
    require(device["category"] == "Bedienung" and (device["room"] == "" or device["room"] in rooms),
            "Montageort oder Kategorie des Displays prüfen.")
    require(device.get("orientation", "") in ("", "portrait", "landscape"), "Ausrichtung prüfen.")
    require(re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*|", device.get("dashboard", ""))
            and len(device.get("dashboard", "")) <= 128, "Nur relativen Dashboard-Pfad ohne Zugangsdaten angeben.")
    targets = device.get("targets", [])
    require(isinstance(targets, list) and all(t in rooms for t in targets) and len(targets)==len(set(targets)),
            "Zielräume prüfen.")
    functions = device.get("functions", {})
    keys(functions, ("dashboard", "sensor", "relay", "mqtt"))
    require(all(v in ("auto", "manual", "unsupported") for v in functions.values()), "Displayfunktionen prüfen.")


def validate_transition(old, plan):
    previous = old.get("numbers", {})
    require(plan["schema"] >= old["schema"] and all(plan.get("numbers", {}).get(k, 0) >= v
            for k, v in previous.items()), "Bereits reservierte Kennungen beibehalten.")
    for key, device in plan["devices"].items():
        code = device.get("code")
        if key in old["devices"]:
            require(code == old["devices"][key].get("code"), "Kennungswechsel erfordert separate Migration.")
        elif code:
            require(int(code[1:]) > previous.get(code[0], 0), "Diese Kennung wurde bereits verwendet.")


def validate(plan):
    allowed = ("schema", "site", "rooms", "devices", "network")
    if plan.get("schema") in (3, 4):
        allowed += ("coverBase", "coverValues")
    if plan.get("schema") == 4:
        allowed += ("technicalBases", "technicalValues")
    if plan.get("schema") in (2, 3, 4):
        allowed += ("numbers",)
        numbers = plan.get("numbers")
        keys(numbers, ("P", "D"))
        require(all(type(v) is int and 0 <= v <= 9999999 for v in numbers.values()), "Zähler prüfen.")
    keys(plan, allowed)
    require(plan.get("schema") in (1, 2, 3, 4), "Unbekannte Hausplan-Version.")
    label(plan["site"])
    network = plan.get("network", {})
    keys(network, ("ssid", "broker", "tls"))
    if network.get("ssid"):
        require(len(label(network["ssid"]).encode()) <= 32, "SSID zu lang.")
    if network.get("broker"):
        require(re.fullmatch(r"[a-zA-Z0-9.-]+:[0-9]{1,5}", network["broker"]) and
                0 < int(network["broker"].rsplit(":", 1)[1]) <= 65535, "Broker mit gültigem Port angeben.")
    if network.get("tls"):
        require(network["tls"] in ("off", "ca.pem", "user_ca.pem"), "TLS-Modus prüfen.")
    rooms, devices = plan["rooms"], plan["devices"]
    require(isinstance(rooms, dict) and isinstance(devices, dict), "Räume und Geräte prüfen.")
    for key, room in rooms.items():
        identifier(key)
        keys(room, ("floor", "name", "area"))
        label(room["name"])
        label(room["floor"])
        if room.get("area"):
            identifier(room["area"])
    topics, seen = [], set()
    for key, device in devices.items():
        identifier(key)
        label(device["name"])
        validate_position(plan, device, seen)
        if device["family"] in DISPLAYS:
            validate_display(device, rooms)
            continue
        if "coverOverrides" in device:
            require(plan["schema"] in (3, 4) and cover_plan.pilot(device), "Vorgaben nur im Rollladenprofil.")
        if "technicalOverrides" in device:
            require(plan["schema"] == 4, "Technische Vorgaben benötigen Planformat 4.")
        keys(device, ("technicalOverrides", "coverOverrides", "code", "mobile", "name", "family", "room", "category", "profile", "initial_state",
                      "smoke_expiry", "channels", "topic", "led", "full_floor"))
        require(type(device.get("full_floor", False)) is bool, "Ungültiges Etagenformat.")
        family = device["family"]
        require(family in MODELS and device["room"] in rooms and device["category"] in TOPIC_CATEGORIES,
                "Unbekanntes Modell, Raum oder Geräteart.")
        if family == "shelly2pmg4":
            require(device.get("profile") in ("cover", "switch"), "2PM-Betriebsart auswählen.")
        else:
            require("profile" not in device, "Betriebsart nur für den 2PM.")
        if "initial_state" in device:
            require(channels(device)[0].startswith("switch:") and device["initial_state"] in
                    ("off", "on", "restore_last"), "Ungültiger Einschaltzustand.")
        if "led" in device:
            require(family == "plug" and device["led"] in ("off", "power", "switch"), "Ungültiger LED-Modus.")
        if "smoke_expiry" in device:
            require(family == "shellyplussmoke" and type(device["smoke_expiry"]) is int and
                    24 <= device["smoke_expiry"] <= 168, "Ungültige Meldefrist.")
        rows = device.get("channels", [])
        require(family != "shellyplussmoke" or not rows, "Rauchmelder haben keine schaltbaren Ausgänge.")
        require(isinstance(rows, list) and len(rows) <= len(channels(device)), "Ungültige Kanalanzahl.")
        for row in rows:
            keys(row, ("name", "room"))
            label(row["name"])
            require(row["room"] in rooms, "Kanalraum fehlt.")
        topic = effective(plan, device)["topic"]
        require(all(topic != old and not old.startswith(topic + "/") and not topic.startswith(old + "/")
                    for old in topics), "MQTT-Prefix bereits im Plan belegt: " + topic)
        topics.append(topic)
    if plan["schema"] in (3, 4):
        resolved = cover_plan.resolve(plan)
        if "coverValues" in plan:
            require(digest(plan["coverValues"]) == digest(resolved), "Technische Sollwerte sind inkonsistent.")
    if plan["schema"] == 4:
        extra = cover_plan.resolve_extra(plan)
        if "technicalValues" in plan:
            require(digest(plan["technicalValues"]) == digest(extra), "Gerätevorgaben sind inkonsistent.")
    return plan


def snapshot(plan, key):
    device = plan["devices"][key]
    require(device["family"] not in DISPLAYS, "Displays sind nur zur Planung vorgesehen.")
    areas = {component: plan["rooms"][row["room"]].get("area", "")
             for component, row in zip(channels(device), device.get("channels", []))}
    device = {k:v for k,v in device.items() if k not in ("coverOverrides","technicalOverrides")}
    return dict(device=device, fields=effective(plan, device), areas=areas, network=plan.get("network", {}))


class Repository:
    def __init__(self, http, repo, token, branch):
        require(re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo or ""), "Privates Haus-Repository angeben.")
        require(token and branch, "GitHub-Zugang und Branch angeben.")
        self.http, self.branch = http, branch
        self.base = "https://api.github.com/repos/" + repo
        self.headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}

    async def request(self, method, path, **kwargs):
        async with self.http.request(method, self.base + path, headers=self.headers,
                                     allow_redirects=False, **kwargs) as response:
            if response.status == 404 and path.startswith("/contents/") and method == "GET":
                return None
            if response.status in (409, 422):
                raise ValueError("GitHub-Stand geändert oder Schreibkonflikt. Neu laden und vergleichen.")
            require(200 <= response.status < 300, f"GitHub meldet HTTP {response.status}.")
            return await response.json()

    async def check(self):
        meta = await self.request("GET", "")
        require(meta.get("private") is True, "Standortdaten benötigen ein privates Repository.")
        await self.request("GET", "/branches/" + quote(self.branch, safe=""))

    async def read(self, path, default):
        data = await self.request("GET", "/contents/" + path, params={"ref": self.branch})
        if data is None:
            return default, ""
        return json.loads(base64.b64decode(data["content"])), data["sha"]

    async def write(self, path, data, sha, message):
        body = {"message": message, "branch": self.branch, "content": base64.b64encode(
            (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()).decode()}
        if sha:
            body["sha"] = sha
        result = await self.request("PUT", "/contents/" + path, json=body)
        return result["content"]["sha"]
