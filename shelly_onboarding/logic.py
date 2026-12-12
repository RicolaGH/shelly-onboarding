import copy
import ipaddress
from device_migrator.universal import build_discovery
import re
import unicodedata


# Fields writable via SetConfig that do not carry the source device's identity
# or connection profile. Protection limits are only portable within a model.
TEMPLATE_FIELDS = {
    "switch:0": ("Switch", (
        "in_mode", "in_locked", "auto_on", "auto_on_delay", "auto_off", "auto_off_delay",
        "power_restore_delay_enable", "power_restore_delay", "autorecover_voltage_errors",
        "power_limit", "voltage_limit", "undervoltage_limit", "current_limit", "counts",
    )),
    "sys": ("Sys", ("device.eco_mode", "device.discoverable", "location.tz", "location.lat", "location.lon", "sntp.server")),
    "ble": ("BLE", ("enable", "rpc.enable", "observer.enable")),
    "cloud": ("Cloud", ("enable",)),
    "matter": ("Matter", ("enable",)),
}
SWITCH_PROTECTION = {"power_limit", "voltage_limit", "undervoltage_limit", "current_limit", "autorecover_voltage_errors"}
CHANNEL_FIELDS = {
    "switch": TEMPLATE_FIELDS["switch:0"],
    "light": ("Light", ("in_mode", "auto_on", "auto_on_delay", "auto_off", "auto_off_delay",
                        "transition_duration", "min_brightness", "max_brightness", "night_mode")),
    "cover": ("Cover", ("in_mode", "swap_inputs", "invert_directions", "obstruction_detection")),
    "input": ("Input", ("type", "invert", "enable")),
}
DEVICE_CHANNELS = {
    "shelly2pmg4": ("switch:0", "switch:1"),
    "shellyprodm1pm": ("light:0",),
    "shellyprodm2pm": ("light:0", "light:1"),
    "shellyplussmoke": ("smoke:0", "devicepower:0"),
}
ENTITY_DOMAINS = {"switch": "switch", "light": "light", "cover": "cover",
                  "smoke": "binary_sensor", "devicepower": "sensor"}
PLUG_UI = re.compile(r"plug[a-z0-9]*_ui", re.I)


def select_settings(config, paths):
    selected = {}
    for path in paths:
        parent, _, child = path.partition(".")
        if not child:
            if parent in config:
                selected[parent] = config[parent]
        elif isinstance(config.get(parent), dict) and child in config[parent]:
            selected.setdefault(parent, {})[child] = config[parent][child]
    return selected


def setting_values(config, prefix):
    values = {}
    for key, value in config.items():
        path = f"{prefix}.{key}"
        if isinstance(value, dict) and value:
            values.update(setting_values(value, path))
        else:
            values[path] = value
    return values


def template_settings(config):
    settings = {}
    for key, values in config.items():
        if not isinstance(values, dict):
            continue
        if PLUG_UI.fullmatch(key):
            method, fields = key.upper(), ("leds.mode", "leds.colors", "leds.night_mode", "controls")
        elif ":" in key and key.split(":")[0] in CHANNEL_FIELDS:
            method, fields = CHANNEL_FIELDS[key.split(":")[0]]
        elif key in TEMPLATE_FIELDS:
            method, fields = TEMPLATE_FIELDS[key]
        else:
            continue
        if selected := select_settings(values, fields):
            settings[key] = {"method": method, "config": selected}
    planned = {path for key, entry in settings.items() for path in setting_values(entry["config"], key)}
    planned.update({"switch:0.initial_state", "wifi.sta.ssid", "mqtt.server", "mqtt.user", "mqtt.ssl_ca"})
    skipped = []
    for key, value in config.items():
        if isinstance(value, dict) and (key in settings or key in TEMPLATE_FIELDS or key in ("wifi", "mqtt")):
            skipped.extend(path for path in setting_values(value, key) if path not in planned)
        else:
            skipped.append(key)
    return settings, sorted(skipped)


def compatible_settings(source, target):
    """Select source values whose keys are also supported by the target."""
    matched = {}
    for key in source.keys() & target.keys():
        value = source[key]
        if isinstance(value, dict):
            if isinstance(target[key], dict) and (nested := compatible_settings(value, target[key])):
                matched[key] = nested
        else:
            matched[key] = value
    return matched


def local_ip(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12")):
        raise ValueError("Private IPv4-Adresse erforderlich.")
    return str(address)


def plug(info):
    if info.get("gen") not in (2, 3, 4) or "plug" not in info.get("app", "").lower():
        raise ValueError("v0.1 unterstützt RPC-WLAN-Plugs der Generationen 2–4.")
    if not re.fullmatch(r"[0-9a-fA-F]{12}", info.get("mac", "")):
        raise ValueError("Ungültige Geräte-MAC.")
    return info["mac"].lower()


def device_family(info):
    family = str(info.get("id", "")).lower().rsplit("-", 1)[0]
    if family in DEVICE_CHANNELS:
        return family
    plug(info)
    return "plug"


def device_mac(info):
    device_family(info)
    mac = info.get("mac", "")
    if not re.fullmatch(r"[0-9a-fA-F]{12}", mac):
        raise ValueError("Ungültige Geräte-MAC.")
    return mac.lower()


def device_channels(family, config, profile=""):
    if family == "shelly2pmg4":
        if not profile:
            profile = "cover" if "cover:0" in config else "switch"
        channels = ("cover:0",) if profile == "cover" else DEVICE_CHANNELS[family]
    else:
        channels = DEVICE_CHANNELS.get(family, ("switch:0",))
    for channel in channels:
        if not isinstance(config.get(channel), dict):
            raise ValueError(f"{channel} fehlt in der Gerätekonfiguration.")
    return channels


def radio(network, interface):
    devices = network["interfaces"]
    wlan = next((d for d in devices if d["interface"] == interface), {})
    if wlan.get("type") != "wireless" or not any(d.get("type") == "ethernet" and d.get("primary") and d.get("connected") for d in devices):
        raise ValueError("Werks-WLAN benötigt primäres Ethernet und einen separaten WLAN-Adapter.")
    if wlan.get("primary") or wlan.get("connected") or (wlan.get("wifi") or {}).get("ssid"):
        raise ValueError("Der WLAN-Adapter muss frei und ohne gespeichertes WLAN sein.")
    factory = ipaddress.ip_network("192.168.33.0/24")
    for d in devices:
        for addr in (d.get("ipv4") or {}).get("address", []):
            if ipaddress.ip_interface(addr).network.overlaps(factory):
                raise ValueError("192.168.33.0/24 überschneidet sich mit einer Hostroute.")
    return wlan


def discovery(info, plan, prefix, config, ip, *, multi=False):
    family = device_family(info)
    channels = device_channels(family, config)
    data = {"id":info["id"], "device_config":config}
    messages = build_discovery("gen2", plan["topic"], data, ip, plan["name"])["messages"]
    if family == "shellyplussmoke":
        messages = [m for m in messages if m["topic"].split("/")[1] != "button"]
        expiry = plan.get("smoke_expiry", 72) * 3600
        for message in messages:
            payload = message["payload"]
            if "expire_after" in payload:
                payload["expire_after"] = expiry
    primary = {}
    for channel in channels:
        domain = ENTITY_DOMAINS[channel.split(":")[0]]
        match = next((m["payload"] for m in messages if m["topic"].split("/")[1] == domain
                      and m["payload"].get("state_topic", m["payload"].get("stat_t")) == "~status/" + channel
                      and (channel not in ("smoke:0", "devicepower:0") or
                           m["payload"].get("device_class", m["payload"].get("dev_cla")) ==
                           ("smoke" if channel == "smoke:0" else "battery"))), None)
        if match is None:
            raise ValueError(f"MQTT-Discovery für {channel} fehlt.")
        primary[channel] = match["unique_id"]
        if channel == "smoke:0":
            match.pop("val_tpl", None)
            match["value_template"] = (
                "{{ 'ON' if value_json.alarm is sameas true else "
                "'OFF' if value_json.alarm is sameas false else '' }}"
            )
            unique = match["unique_id"] + "_last_report"
            messages.append({
                "topic": "homeassistant/sensor/" + unique + "/config",
                "payload": {
                    "name": "Letzte Meldung", "unique_id": unique,
                    "device": copy.deepcopy(match["device"]), "device_class": "timestamp",
                    "entity_category": "diagnostic", "state_topic": plan["topic"] + "/events/rpc",
                    "value_template": "{{ utcnow().isoformat() if value_json.method == 'NotifyFullStatus' else this.state }}",
                },
            })
    for message in messages:
        message["topic"] = prefix + "/" + message["topic"].split("/",1)[1]
    return messages, primary if multi else next(iter(primary.values()))


def extend(config, old, new):
    result = copy.deepcopy(config)
    changes = []
    domain = new.split(".")[0]
    actions = {
        "switch": ("switch.turn_on", "switch.turn_off", "homeassistant.turn_on", "homeassistant.turn_off"),
        "light": ("light.turn_on", "light.turn_off", "homeassistant.turn_on", "homeassistant.turn_off"),
        "cover": ("cover.open_cover", "cover.close_cover", "cover.stop_cover", "cover.set_cover_position"),
    }.get(domain, ())
    def visit(node, path):
        if isinstance(node, list):
            for i, child in enumerate(node):
                visit(child, f"{path}/{i}")
        if not isinstance(node, dict):
            return
        service = node.get("action", node.get("service"))
        target = node.get("target")
        if service in actions and isinstance(target, dict):
            ids = target.get("entity_id", [])
            ids = [ids] if isinstance(ids, str) else ids
            if isinstance(ids, list) and old in ids and new not in ids:
                target["entity_id"] = [*ids, new]
                changes.append(path + "/target/entity_id")
        for key in ("action", "actions", "sequence", "then", "else", "choose", "default", "parallel", "repeat"):
            if key in node:
                visit(node[key], f"{path}/{key}")
    visit(result, "")
    return result, changes


TOPIC_CATEGORIES = {
    "Licht": "Licht", "Rollo": "Rollo", "Sicherheit": "Sicherheit", "Sonstige": "Sonstige",
}
FLOOR_ALIASES = {
    "erdgeschoss": "EG", "obergeschoss": "OG", "dachgeschoss": "DG",
    "keller": "KG", "untergeschoss": "KG", "kellergeschoss": "KG",
}
TOPIC_PATTERN = re.compile(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*")


def mqtt_segment(value):
    value = str(value or "").translate(str.maketrans({
        "ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss", "ẞ": "SS",
    }))
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[A-Za-z0-9]+", value)
    return "".join(word[:1].upper() + word[1:] for word in words)


def mqtt_floor(value):
    segment = mqtt_segment(value)
    if segment.lower() in ("eg", "og", "dg", "kg", "ug"):
        return segment.upper()
    return FLOOR_ALIASES.get(segment.lower(), segment)


def mqtt_topic(data, *, full_floor=False):
    if data.get("topic_mode") == "auto":
        floor = (mqtt_segment if full_floor else mqtt_floor)(data.get("mqtt_floor"))
        room = mqtt_segment(data.get("mqtt_room"))
        category = TOPIC_CATEGORIES.get(data.get("category"))
        name = mqtt_segment(data.get("name"))
        if not all((floor, room, category, name)):
            raise ValueError("Für den MQTT-Prefix Etage, Raum, Geräteart und Gerätenamen angeben.")
        topic = "/".join(("shellies", floor, room, category, name))
    else:
        topic = str(data.get("topic", "")).strip()
    if not TOPIC_PATTERN.fullmatch(topic) or len(topic) > 300:
        raise ValueError("Der MQTT-Prefix muss aus gültigen Segmenten bestehen und darf höchstens 300 Zeichen lang sein.")
    return topic


def plan_fields(data):
    p = {key: str(data.get(key, "")).strip() for key in ("name", "ssid", "broker", "user", "tls", "topic", "initial_state", "area")}
    if not p["name"] or len(p["name"]) > 64:
        raise ValueError("Gerätename mit höchstens 64 Zeichen erforderlich.")
    if (data.get("ap") or not data.get("ip")) and not 1 <= len(p["ssid"].encode()) <= 32:
        raise ValueError("Für die Einrichtung per Werks-WLAN ist eine gültige Ziel-SSID erforderlich.")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+:[0-9]{1,5}", p["broker"]) or not 0 < int(p["broker"].split(":")[1]) < 65536:
        raise ValueError("Broker als DNS-Name:Port angeben.")
    p["topic"] = mqtt_topic(data)
    for key in ("mqtt_floor", "mqtt_room", "category"):
        if data.get(key):
            p[key] = str(data[key]).strip()
    if p["tls"] not in ("off", "user_ca.pem", "ca.pem") or p["initial_state"] not in ("on", "off", "restore_last"):
        raise ValueError("Ungültige TLS- oder Einschaltoption.")
    if profile := str(data.get("profile") or ""):
        if profile not in ("switch", "cover"):
            raise ValueError("Ungültiges 2PM-Profil.")
        p["profile"] = profile
    for key in ("channel_0", "channel_1"):
        if name := str(data.get(key) or "").strip():
            if len(name) > 64:
                raise ValueError("Kanalname darf höchstens 64 Zeichen lang sein.")
            p[key] = name
    if data.get("smoke_expiry"):
        hours = int(data["smoke_expiry"])
        if not 24 <= hours <= 168:
            raise ValueError("Meldefrist muss zwischen 24 und 168 Stunden liegen.")
        p["smoke_expiry"] = hours
    return p
