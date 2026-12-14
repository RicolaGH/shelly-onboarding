"""Profile v1. Only simulation accepts changes. Live observations contain no raw config."""
import re
from copy import deepcopy

import cover_plan as cp
from house import PLAN, require, validate
from logic import device_family

VERSION = 1
SAMPLES = {
    cp.ROLLER: {"maxtime_open": 90, "maxtime_close": 90, "power_limit": 1000,
                "obstruction_detection": {"enable": False, "direction": "both",
                                          "action": "reverse", "power_thr": 200, "holdoff": 1}},
    cp.SMOKE: {"name": None},
    "light": {"initial_state": "off", "in_mode": "dim", "transition_duration": 1,
              "min_brightness_on_toggle": 10, "button_fade_rate": 3,
              "button_presets": {"button_doublepush": {"brightness": 100}},
              "auto_off": False, "auto_off_delay": 60, "power_limit": 150,
              "night_mode": {"enable": False, "brightness": 20,
                             "active_between": ["22:00", "06:00"]}},
}


def target(plan, key):
    device = plan["devices"][key]
    family = device["family"]
    require(family in cp.MODELS and (family != cp.ROLLER or cp.pilot(device)),
            "Kein Prüfprofil für diese Betriebsart.")
    values = {}
    if family == cp.ROLLER and "coverBase" in plan:
        values = cp.resolve(plan)[key]
    elif family != cp.ROLLER and "technicalBases" in plan:
        values = cp.resolve_extra(plan).get(key, {})
    return family, values


def paths(family):
    for field in cp.MODELS[family]:
        if field == "ha_expiry":
            continue
        if family == cp.ROLLER:
            yield field, "cover:0", field
        elif family == cp.SMOKE:
            yield field, "smoke:0", "name"
        else:
            yield field, *field.split(".", 1)


def flatten(obj, prefix="", depth=0):
    for name, val in obj.items():
        if not re.fullmatch("[a-zA-Z0-9_]{1,64}", name):
            continue
        path = prefix + name
        if isinstance(val, dict) and depth < 5:
            yield from flatten(val, path+".", depth+1)
        else:
            yield path, val


def kind(v):
    if type(v) in (float, int):
        return "number"
    return type(v).__name__


def normalize(family, field, value):
    if field == "sensor_name":
        require(value is None or isinstance(value, str) and len(value)<=64, "Name prüfen.")
    else:
        if field.endswith(".active_between"):
            require(isinstance(value, list) and len(value)==2, "Zeitfenster prüfen.")
            def hhmm(t):
                require(isinstance(t,str) and re.fullmatch(r"[0-9]{1,2}:[0-9]{1,2}",t), "Uhrzeit prüfen.")
                return ":".join(p.zfill(2) for p in t.split(":"))
            value = "-".join(map(hhmm, value))
        cp.validate_fields({field: value}, family)
        require(value is not None, "Wert fehlt.")
    return value


def compare(family, wanted, config, methods):
    rows, changes, types = [], {}, {}
    known = set()
    for field, component, path in paths(family):
        known.add(component+"."+path)
    components = {component for _,component,_ in paths(family)}
    flat = {}
    for component in sorted(components):
        values = config.get(component)
        if isinstance(values, dict):
            for path, value in flatten(values):
                if path == "id":
                    continue
                full = component+"."+path
                flat[full] = value
                types[full] = kind(value)
    for field, component, path in paths(family):
        full = component+"."+path
        desired = wanted.get(field)
        actual = None
        method = component.split(":")[0].capitalize()+".SetConfig"
        if full not in flat:
            state = "Fehlt"
        else:
            try:
                actual = normalize(family, field, flat[full])
            except (TypeError, ValueError):
                state = "Format prüfen"
            else:
                if desired is None:
                    state = "Beibehalten"
                elif actual == desired:
                    state = "Identisch"
                elif method not in methods:
                    state = "Schreibmethode fehlt"
                else:
                    state = "Abweichung"
                    changes.setdefault(component, {})[path] = (
                        desired.split("-") if field.endswith(".active_between") else desired)
        rows.append(dict(field=field, state=state, actual=actual, desired=desired))
    if family == cp.SMOKE:
        rows.append(dict(field="ha_expiry", state="Nur HA · Planung", actual=None,
                         desired=wanted.get("ha_expiry")))
    return dict(rows=rows, unknown=sorted(types.keys()-known), profile=VERSION), changes, types


def simulate(plan, key, scenario, apply):
    family, wanted = target(plan, key)
    require(scenario in ("standard","update","readonly","error"), "Testfall prüfen.")
    config = {c:deepcopy(SAMPLES.get(family,SAMPLES["light"])) for _,c,_ in paths(family)}
    first = next(iter(config.values()))
    methods = [] if scenario=="readonly" else ["Light.SetConfig","Cover.SetConfig","Smoke.SetConfig"]
    original = deepcopy(config)
    if scenario=="update":
        first.pop(next(iter(first)))
        first["demo_neu"] = True
        if len(first)>1:
            first[next(iter(first))] = "demo_format"
    report, changes, types = compare(family, wanted, config, methods)
    _, _, baseline = compare(family, wanted, original, methods)
    count = sum(map(len, changes.values()))
    if apply:
        # Keep the mock isolated even when run by the Home Assistant server.
        for component, patch in changes.items():
            for path, value in patch.items():
                dest = config[component]
                *parents, leaf = path.split(".")
                for parent in parents:
                    dest = dest[parent]
                if scenario != "error":
                    dest[leaf] = value
        report, _, _ = compare(family, wanted, config, methods)
    return dict(**report, simulation=True, firmware="Demo 2" if scenario=="update" else "Demo 1",
                delta=difference(baseline, types), attempted=count if apply else 0)


def difference(previous, types):
    delta = []
    for path in sorted(types.keys() | previous.keys()):
        if path not in types:
            delta.append("Entfallen · "+path)
        elif path not in previous:
            delta.append("Neu · "+path)
        elif types[path]!=previous[path]:
            delta.append("Format geändert · "+path)
    return delta


async def observe(controller, repo, request):
    key = request["position"]
    scope = controller.options["house_repo"]+":"+controller.options.get("house_branch","main")
    jobs = [j for j in controller.db["jobs"].values()
            if j.get("position")==key and j.get("house_scope")==scope]
    require(len(jobs)==1 and jobs[0]["step"]=="Fertig", "Zuerst ein Gerät an dieser Position fertig einrichten.")
    job = jobs[0]
    await repo.check()
    plan, rev = await repo.read(PLAN, None)
    require(rev and rev==request["revision"], "Hausplan neu laden.")
    family, wanted = target(validate(plan), key)
    require(family==job["family"], "Modell der Planposition prüfen.")
    ip, mac = job["ip"], job["mac"]
    info = await controller.identify(ip, mac)
    require(device_family(info)==family and info.get("ver") and info.get("model")
            and info["id"].lower()==family+"-"+mac, "Modell oder Firmware nicht bestätigt.")
    require(family!=cp.ROLLER or info.get("profile")=="cover", "Rollobetrieb nicht bestätigt.")
    methods = await controller.rpc(ip, "Shelly.ListMethods")
    config = await controller.rpc(ip, "Shelly.GetConfig")
    require(isinstance(config, dict) and isinstance(methods,dict)
            and isinstance(methods.get("methods"),list), "Geräteantwort unvollständig.")
    again = await controller.identify(ip,mac)
    require(all(info.get(k)==again.get(k) for k in ("id","model","ver","profile","fw_id")),
            "Gerät hat sich geändert. Erneut prüfen.")
    report, _, types = compare(family, wanted, config, methods["methods"])
    require(types, "Keine passenden Gerätekomponenten gefunden.")
    version = info.get("fw_id") or info["ver"]
    current = dict(version=version, model=info["model"], types=types,
                   methods=sorted(m for m in ("Light.SetConfig","Cover.SetConfig","Smoke.SetConfig")
                                  if m in methods["methods"]))
    old = job.get("profileBaseline")
    if not old or old["model"]!=current["model"]:
        job["profileBaseline"]=current
        controller.save()
        old=current
    delta = difference(old["types"], types)
    if current["methods"]!=old["methods"]:
        delta.append("Verfügbare Schreibmethoden geändert")
    return dict(**report, simulation=False, firmware=version, model=info["model"],
                baseline=old["version"], delta=delta)


def example(family):
    require(family in cp.MODELS, "Modell prüfen.")
    fields = {"maxtime_open":60,"maxtime_close":60,"obstruction_detection.enable":True,
              "obstruction_detection.direction":"close","obstruction_detection.action":"stop"}
    if family==cp.SMOKE:
        fields = {"sensor_name":"room","ha_expiry":48}
    elif family!=cp.ROLLER:
        fields = {"light:0.night_mode.enable":True,"light:0.night_mode.active_between":"23:00-05:00"}
        if family=="shellyprodm2pm":
            fields.update({"light:1.auto_off":True,"light:1.auto_off_delay":180})
    base = {"global":{"version":1,"fields":fields},"customer":{"version":0,"fields":{}}}
    return dict(devices={"demo":dict(family=family,profile="cover" if family==cp.ROLLER else "",
                                      room="r",name="Demo")}, rooms={"r":{"name":"Flur"}},
                **({"coverBase":base} if family==cp.ROLLER else {"technicalBases":{family:base}}))
