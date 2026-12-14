"""One local installation owns device observations for its site."""
import asyncio
import re
from copy import deepcopy
from time import time
import aiohttp
from house import MODELS, Repository, PLAN, STOCK, validate, digest, snapshot, require, channels
from logic import PLUG_UI
from catalog import DISPLAYS
from house import COMPAT


def repository(controller):
    opt = controller.options
    return Repository(controller.http, opt.get("house_repo", ""), opt.get("house_token", ""),
                      opt.get("house_branch", "main"))


def cache(controller):
    opt = controller.options
    scope = opt.get("house_repo", "") + ":" + opt.get("house_branch", "main")
    buckets = controller.db.setdefault("houses", {})
    return buckets.setdefault(scope, {"revision": "", "stock": {}, "notice": ""})


def record(job):
    p = job["plan"]
    fields = ("name", "category", "mqtt_room", "mqtt_floor", "topic", "area", "profile",
              "initial_state", "channel_0", "channel_1", "smoke_expiry")
    item = {key: p[key] for key in fields if key in p}
    item.update(family=job["family"], step=job["step"], firmware=job.get("firmware", ""),
                position=job.get("position", ""), revision=job.get("revision", ""),
                applied=job.get("applied", ""), completed=job.get("completed_at"),
                checked=job.get("checked"), differences=job.get("differences", {}),
                entities=job.get("entities", {}), physical=job.get("physical", False))
    return item


async def sync(controller):
    repo = repository(controller)
    await repo.check()
    plan, rev = await repo.read(PLAN, None)
    if rev:
        validate(plan)
    stock, base = await repo.read(STOCK, {})
    require(isinstance(stock, dict), "Ungültiger GitHub-Bestand.")
    bucket = cache(controller)
    bucket.update(plan=plan, revision=rev, stock=deepcopy(stock))
    scope = controller.options.get("house_repo", "") + ":" + controller.options.get("house_branch", "main")
    for mac, job in controller.db["jobs"].items():
        if job.get("house_scope") != scope:
            continue
        if not job.get("position") and job["step"] != "Fertig":
            continue
        item = record(job)
        require(not stock.get(mac, {}).get("position") or stock[mac]["position"] == item["position"],
                "Widersprüchliche Hardwarebindung im Bestand.")
        require(not item["position"] or not any(k != mac and v.get("position") == item["position"]
                for k, v in stock.items()), "Planposition bereits auf anderer Hardware gebunden.")
        stock[mac] = item
    inventory_notice = ""
    if controller.options.get("house_inventory", True):
        try:
            sources = (await controller.inventory())["sources"]
        except (ValueError, KeyError, TimeoutError, aiohttp.ClientError):
            sources = []
            inventory_notice = "HA-Bestandsimport ausstehend."
        for source in sources:
            macs = {m for m in source["macs"] if re.fullmatch(r"[a-f0-9]{12}", m)}
            if len(macs) != 1:
                continue
            mac = macs.pop()
            if mac not in stock and mac in controller.db["jobs"]:
                known = controller.db["jobs"][mac]
                if known.get("step") == "Fertig" and not known.get("house_scope"):
                    stock[mac] = record(known)
            if mac in stock or (mac in controller.db["jobs"] and controller.db["jobs"][mac].get("step") != "Fertig"):
                continue
            description = " ".join([str(source.get("model") or ""), *source.get("identifiers", [])]).lower()
            compact = re.sub(r"[^a-z0-9]", "", description)
            aliases = {"prodimmer1pm": "shellyprodm1pm", "prodimmer2pm": "shellyprodm2pm",
                       "2pmgen4": "shelly2pmg4", "plussmoke": "shellyplussmoke"}
            family = next((f for f in MODELS if f not in DISPLAYS and f in compact), "")
            family = family or next((f for name, f in aliases.items() if name in compact), "")
            stock[mac] = dict(name=source["name"], family=family, model=source.get("model"),
                              area=source.get("area"), position="", step="In HA gefunden",
                              entities=source.get("entities", []), origin="ha_registry")
    # Rebuild from durable jobs on every attempt, including after a crash.
    if stock != bucket["stock"]:
        await repo.write(STOCK, stock, base, "Gerätebestand aktualisieren")
    bucket.update(stock=stock, notice=inventory_notice, synced=int(time()))
    controller.save()


async def announce(controller):
    repo = repository(controller)
    await repo.check()
    info, rev = await repo.read(COMPAT, {})
    if not rev or info.get("schemas") in ([1, 2], [1, 2, 3]):
        await repo.write(COMPAT, {"schemas": [1, 2, 3, 4], "app": "0.8.0"}, rev, "Hausplanformat 4 unterstützen")
    else:
        require(4 in info.get("schemas", []), "Kompatibilitätsdatei prüfen.")


async def worker(controller):
    announced = None
    while True:
        if controller.options.get("house_repo"):
            async with controller.lock:
                try:
                    await sync(controller)
                    scope = (controller.options.get("house_repo"), controller.options.get("house_branch"))
                    if scope != announced:
                        await announce(controller)
                        announced = scope
                except (ValueError, KeyError, TypeError, TimeoutError, aiohttp.ClientError) as error:
                    cache(controller)["notice"] = str(error) or "GitHub nicht erreichbar."
        await asyncio.sleep(90)


def available(controller, family):
    bucket = cache(controller)
    plan = bucket.get("plan")
    scope = controller.options.get("house_repo", "") + ":" + controller.options.get("house_branch", "main")
    if family in DISPLAYS:
        return {}
    used = {j.get("position") for j in bucket["stock"].values()}
    used.update(j.get("position") for j in controller.db["jobs"].values() if j.get("house_scope") == scope)
    return {key: snapshot(plan, key) for key, d in (plan or {}).get("devices", {}).items()
            if key not in used and d["family"] == family}


def check_family(job, family):
    if job.get("position"):
        require(job["desired"]["device"]["family"] == family, "Hardware passt nicht zur Planposition.")


async def verify(controller, job, config):
    p = job["desired"]["fields"]
    checks = {"mqtt.topic_prefix": (p["topic"], config.get("mqtt", {}).get("topic_prefix")),
              "sys.device.name": (p["name"], config.get("sys", {}).get("device", {}).get("name"))}
    local = job["plan"]
    for field, remote in (("broker", "server"), ("user", "user"), ("tls", "ssl_ca")):
        expected = local[field]
        if field == "tls" and expected == "off":
            expected = None
        checks["mqtt." + remote] = (expected or None, config.get("mqtt", {}).get(remote) or None)
    if job.get("ap"):
        checks["wifi.sta.ssid"] = (local["ssid"], config.get("wifi", {}).get("sta", {}).get("ssid"))
    for component in channels(job["desired"]["device"]):
        kind, index = component.split(":")
        if kind in ("switch", "light", "cover"):
            checks[component] = ("vorhanden", "vorhanden" if component in config else "fehlt")
            if p.get("channel_" + index):
                checks[component + ".name"] = (p["channel_" + index], config.get(component, {}).get("name"))
        if kind == "switch":
            checks[component + ".initial_state"] = (p["initial_state"], config.get(component, {}).get("initial_state"))
    device = job["desired"]["device"]
    if "led" in device:
        key = await led_component(controller, job, config)
        led = await controller.rpc(job["ip"], key.upper() + ".GetConfig")
        checks["led"] = (device["led"], led.get("leds", {}).get("mode"))
    job["differences"] = {k: {"soll": pair[0], "ist": pair[1]} for k, pair in checks.items() if pair[0] != pair[1]}
    job["checked"] = int(time())
    controller.save()


async def led_component(controller, job, config):
    for key in config:
        if PLUG_UI.fullmatch(key):
            return key
    methods = await controller.rpc(job["ip"], "Shelly.ListMethods")
    for method in methods.get("methods", []):
        key, _, action = method.partition(".")
        if PLUG_UI.fullmatch(key) and action == "GetConfig":
            return key
    raise ValueError("Dieser Plug unterstützt die geplante LED-Einstellung nicht.")
