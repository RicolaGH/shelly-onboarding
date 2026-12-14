import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
from time import time
from urllib.parse import quote, urlsplit

import cover_plan
import firmware
import device_access
import site_secret
import aiohttp
from aiohttp import web
from logic import discovery, extend, local_ip, plan_fields, device_mac, device_family, device_channels, radio
from logic import PLUG_UI, SWITCH_PROTECTION, compatible_settings, setting_values, template_settings
from logic import mqtt_floor, mqtt_segment, mqtt_topic

import housesync
from catalog import DISPLAYS
from house import digest, require, snapshot
from planner import planner_action

ROOT = Path("/data")
AP = "192.168.33.1"
FACTORY = re.compile(r"shelly[\w-]*-([a-f0-9]{12})", re.I)


class ShellyRPCError(ValueError):
    def __init__(self, method, code):
        super().__init__(f"{method}: Gerät meldet Fehler {code}")
        self.code = code


class Assistant:
    def __init__(self, directory=ROOT):
        self.directory = directory
        self.options = json.loads((directory / "options.json").read_text())
        self.vault = site_secret.Vault(directory,site_secret.scope(self.options))
        self.path = directory / "onboarding.json"
        self.db = json.loads(self.path.read_text()) if self.path.exists() else {}
        for key in ("jobs", "seen", "ignored", "backups", "mqtt_locations"):
            self.db.setdefault(key, {})
        self.registry_identifiers = set()
        self.aps = []
        self.notice = ""
        self.task = None
        self.lock = asyncio.Lock()
        self.headers = {"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"]}

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.db, ensure_ascii=False))
        tmp.replace(self.path)

    async def call(self, path, body=None):
        async with self.http.request("GET" if body is None else "POST", "http://supervisor/" + path,
                                     headers=self.headers, json=body, allow_redirects=False) as r:
            if r.status >= 300:
                raise ValueError(f"HA {path.split('?')[0]} meldet HTTP {r.status}.")
            data = await r.json(content_type=None)
            if not path.startswith("core/api/"):
                if data.get("result") != "ok":
                    raise ValueError("Supervisor hat die Anfrage abgelehnt.")
                return data["data"]
            return data

    async def ws(self, kind, **kw):
        async with self.http.ws_connect("ws://supervisor/core/websocket", headers=self.headers, timeout=10) as sock:
            await sock.receive_json(timeout=12)
            await sock.send_json({"type":"auth", "access_token":os.environ["SUPERVISOR_TOKEN"]})
            if (await sock.receive_json(timeout=12))["type"] != "auth_ok":
                raise ValueError("HA-WebSocket-Anmeldung fehlgeschlagen.")
            await sock.send_json(dict(type=kind, id=1, **kw))
            res = await sock.receive_json(timeout=15)
            if not res.get("success"):
                raise ValueError("HA lehnt " + kind + " ab.")
            return res["result"]

    async def rpc(self, ip, method, params=None, auth=False):
        ip = local_ip(ip)
        payload = {"id":1, "method":method, "params":params or {}}
        middlewares = ()
        password = None
        if isinstance(auth,str):
            password = auth
        elif auth is not None and method != "Shelly.GetDeviceInfo":
            vault = getattr(self, "vault", None)
            if vault and vault.record:
                password = vault.record["password"]
            elif auth:
                password = self.options.get("shelly_admin_password")
        if password:
            middlewares = (aiohttp.DigestAuthMiddleware("admin",password),)
        async with self.http.post(f"http://{ip}/rpc", json=payload, middlewares=middlewares,
                                  allow_redirects=False, timeout=aiohttp.ClientTimeout(total=7)) as r:
            if r.status == 401:
                raise device_access.Denied()
            try:
                data = await r.json(content_type=None)
            except ValueError:
                if r.status == 200:
                    raise
                data = {}
            if isinstance(data, dict) and isinstance(data.get("error"), dict):
                if data["error"].get("code")==401:
                    raise device_access.Denied()
                raise ShellyRPCError(method, data["error"].get("code"))
            if r.status != 200:
                raise ValueError(f"{method}: HTTP {r.status}")
            if not isinstance(data, dict) or "result" not in data:
                raise ValueError(f"{method}: Ungültige Antwort vom Gerät.")
            return data["result"]

    async def firmware_rpc(self, job, method, params=None):
        ip = job["ip"]
        for attempt in range(13):
            try:
                if attempt:
                    await self.identify(ip, job["mac"])
                return await self.rpc(ip, method, params)
            except ShellyRPCError as error:
                if str(error.code) not in ("-109", "109"):
                    raise
            except (TimeoutError, aiohttp.ClientConnectionError):
                if not attempt:
                    raise
            if attempt == 0:
                job["progress"] = "Warte auf Firmware-Bereitschaft (109) …"
            if attempt < 12:
                await asyncio.sleep(5)
        raise ValueError(f"{method}: Gerät nach Fehler 109 noch nicht bereit. Bitte später fortsetzen.")

    async def service(self, domain, service, body):
        return await self.call(f"core/api/services/{domain}/{service}", body)

    @property
    def iface(self):
        return quote(self.options["wifi_interface"], safe="")

    async def scan(self):
        if self.db.get("lease"):
            return
        result = await self.call(f"network/interface/{self.iface}/accesspoints")
        aps = result["accesspoints"] if isinstance(result, dict) else result
        self.aps = sorted({a["ssid"] for a in aps if FACTORY.fullmatch(a.get("ssid") or "")})
        for ap in self.aps:
            if ap in self.db["seen"] or ap in self.db["ignored"]:
                continue
            await self.service("persistent_notification", "create", {
                "title":"Neuen Shelly gefunden", "message":f"{ap} ist in Funkreichweite. Öffne Shelly Onboarding für die Einrichtung.",
                "notification_id":"onboarding_" + ap.lower()})
            self.db["seen"][ap] = True
            self.save()
        self.notice = ""

    async def watch(self):
        while True:
            try:
                if not self.lock.locked() and not (self.task and not self.task.done()):
                    await self.scan()
            except Exception as e:
                self.notice = f"WLAN-Scan: {str(e) or type(e).__name__}"
            await asyncio.sleep(self.options["scan_interval"])

    async def release_radio(self):
        lease = self.db.get("lease")
        if lease:
            net = await self.call("network/info")
            wlan = next(d for d in net["interfaces"] if d["interface"] == lease["interface"])
            ssid = (wlan.get("wifi") or {}).get("ssid")
            if wlan.get("primary") or ssid and ssid != lease["ssid"]:
                raise ValueError("WLAN wurde extern geändert. Adapter in HA prüfen.")
            # Disabling the dedicated adapter also disconnects a factory AP.
            await self.call("network/interface/" + quote(lease["interface"], safe="") + "/update", {"enabled":False})
            del self.db["lease"]
            self.save()

    async def inventory(self):
        devices, entities, areas, labels = await asyncio.gather(*(
            self.ws("config/" + k + "_registry/list") for k in ("device","entity","area","label")))
        try:
            floors = await self.ws("config/floor_registry/list")
        except ValueError:
            floors = []
        floor_names = {floor["floor_id"]: mqtt_floor(floor["name"]) for floor in floors}
        self.registry_identifiers = {value for device in devices for _, value in device.get("identifiers", [])}
        locations = self.db["mqtt_locations"]
        areas = [
            {**area,
             "mqtt_floor": floor_names.get(area.get("floor_id")) or locations.get(area["area_id"], {}).get("floor", ""),
             "mqtt_room": locations.get(area["area_id"], {}).get("room") or mqtt_segment(area["name"])}
            for area in areas
        ]
        sources = []
        for d in devices:
            if "shelly" not in json.dumps([d.get("manufacturer"),d.get("identifiers")]).lower():
                continue
            host = urlsplit(d.get("configuration_url") or "").hostname or ""
            installed = next((j for j in self.db["jobs"].values() if j.get("entity") and any(
                e["entity_id"]==j["entity"] and e.get("device_id")==d["id"] for e in entities)),None)
            if installed:
                host = installed["ip"]
            try:
                host = local_ip(host)
            except ValueError:
                host = ""
            reference_entities = [e["entity_id"] for e in entities if e.get("device_id") == d["id"]
                                  and e["entity_id"].split(".")[0] in ("switch", "light", "cover", "binary_sensor", "sensor")
                                  and not e.get("disabled_by")]
            macs = [v.replace(":","").lower() for k,v in d.get("connections",[]) if k=="mac"]
            for _, value in d.get("identifiers", []):
                match = re.search(r"([a-f\d]{12})$",value,re.I)
                if match:
                    macs.append(match[1].lower())
            identifiers = [v for _,v in d.get("identifiers",[])]
            if installed:
                macs.append(installed["mac"])
            for ent in entities:
                if ent.get("device_id")==d["id"]:
                    match = re.search(r"shelly[a-z0-9]+-([a-f0-9]{12})(?:-|_|$)",str(ent.get("unique_id","")),re.I)
                    if match:
                        macs.append(match[1].lower())
                        break
            sources.append(dict(identifiers=identifiers,id=d["id"], name=d.get("name_by_user") or d.get("name"), model=d.get("model"),
                                ip=host, entities=reference_entities, macs=macs, area=d.get("area_id")))
        return dict(sources=sources,areas=areas,labels=labels)

    def topic_preview(self, topic, extra_topics=()):
        occupied = {job["plan"]["topic"] for job in self.db["jobs"].values()} | set(extra_topics)

        def conflict(candidate):
            return (any(candidate == existing or candidate.startswith(existing + "/")
                        or existing.startswith(candidate + "/") for existing in occupied)
                    or "dms_" + hashlib.sha256(candidate.encode()).hexdigest()[:20] in self.registry_identifiers)

        if not conflict(topic):
            return dict(topic=topic, duplicate=False)
        if not any(topic.startswith(existing + "/") for existing in occupied):
            stem = re.sub(r"-[0-9]+$", "", topic)
            for number in range(2, 101):
                suggestion = f"{stem}-{number}"
                if len(suggestion) <= 300 and not conflict(suggestion):
                    return dict(topic=topic, duplicate=True, suggestion=suggestion)
        return dict(topic=topic, duplicate=True)

    async def template(self, data):
        src = next((s for s in (await self.inventory())["sources"] if s["id"] == data["source"]),None)
        if not src:
            raise ValueError("Vorlage ist nicht mehr registriert.")
        ip = local_ip(data["ip"] or src["ip"])
        info = await self.rpc(ip,"Shelly.GetDeviceInfo")
        mac = device_mac(info)
        if mac not in src["macs"]:
            raise ValueError("Die Geräteidentität passt nicht zur gewählten HA-Vorlage.")
        config = await self.rpc(ip,"Shelly.GetConfig",auth=True)
        family = device_family(info)
        if family == "plug" and not any(PLUG_UI.fullmatch(key) for key in config):
            # Some firmware versions expose the LED component via its own getter.
            for method in (await self.rpc(ip, "Shelly.ListMethods", auth=True)).get("methods", []):
                namespace, _, action = method.partition(".")
                if action == "GetConfig" and PLUG_UI.fullmatch(namespace):
                    config[namespace.lower()] = await self.rpc(ip, method, auth=True)
        settings, skipped = template_settings(config)
        mqtt = config["mqtt"]
        return dict(ssid=(config.get("wifi", {}).get("sta") or {}).get("ssid"),broker=mqtt.get("server"),user=mqtt.get("user"),
                    tls=mqtt.get("ssl_ca") or "off", initial_state=config.get("switch:0", {}).get("initial_state"), family=family,
                    area=src["area"], source_topic=mqtt.get("topic_prefix") or info["id"],
                    settings=settings, skipped=skipped, model=info.get("model"))

    async def apply_template_settings(self, job, info):
        template = job["template"]
        ip = job["ip"]
        expected, warnings = [], []
        restart = False
        for key, entry in template["settings"].items():
            namespace = entry["method"]
            params = {"id": int(key.split(":")[1])} if ":" in key else {}
            source = entry["config"]
            try:
                current = await self.rpc(ip, namespace + ".GetConfig", params)
                selected = compatible_settings(source, current)
                if key.startswith("switch:") and (not template["model"] or template["model"] != info.get("model")):
                    selected = {field: value for field, value in selected.items() if field not in SWITCH_PROTECTION}
                unavailable = sorted(setting_values(source, key).keys() - setting_values(selected, key).keys())
                warnings.extend(f"{path}: vom Zielgerät nicht übernommen." for path in unavailable)
                if selected and compatible_settings(current, selected) != selected:
                    response = await self.rpc(ip, namespace + ".SetConfig", {**params, "config": selected})
                    restart |= bool(response.get("restart_required"))
                if selected:
                    expected.append((key, namespace, params, selected))
            except (ValueError, TimeoutError, aiohttp.ClientError) as error:
                warnings.append(f"{key}: {error or type(error).__name__}")
        return restart, expected, warnings

    async def verify_template_settings(self, ip, expected, warnings):
        confirmed = []
        for key, namespace, params, settings in expected:
            try:
                actual = await self.rpc(ip, namespace + ".GetConfig", params)
                readback = setting_values(actual, key)
                for path, value in setting_values(settings, key).items():
                    if path in readback and value == readback[path]:
                        confirmed.append(path)
                    else:
                        warnings.append(f"{path}: Zielwert konnte nicht bestätigt werden.")
            except (ValueError, TimeoutError, aiohttp.ClientError) as error:
                warnings.append(f"{key}: Kontrolle fehlgeschlagen ({error or type(error).__name__}).")
        return sorted(confirmed)

    async def identify(self, ip, expected):
        info = await self.rpc(ip, "Shelly.GetDeviceInfo")
        if device_mac(info) != expected:
            raise ValueError("MAC stimmt nicht mit dem ausgewählten Plug überein.")
        return info

    async def wait_ip(self, job, attempts=45):
        for _ in range(attempts):
            if job.get("ip"):
                try:
                    return await self.identify(job["ip"],job["mac"])
                except (aiohttp.ClientError,ValueError,TimeoutError):
                    pass
            await asyncio.sleep(2)
        raise ValueError("Plug nicht erreichbar. DHCP-Adresse prüfen und mit Ziel-IP fortsetzen.")

    def phase(self, job, step):
        job.update(step=step,error="")
        self.save()

    async def run(self, job):
        p = job["plan"]
        opt = self.options
        try:
            if job.get("house_scope"):
                require(job["house_scope"] == opt.get("house_repo","")+":"+opt.get("house_branch","main"),
                        "Standort des Auftrags prüfen.")
            if job["step"] == "Geräteschutz":
                await self.finish_access(job)
                return
            if job["step"] == "WLAN":
                await self.release_radio()
                radio(await self.call("network/info"), opt["wifi_interface"])
                self.db["lease"] = {"interface":opt["wifi_interface"],"ssid":job["ap"]}
                self.save()
                try:
                    await self.call(f"network/interface/{self.iface}/update", {
                        "enabled":True,"wifi":{"ssid":job["ap"],"auth":"open","mode":"infrastructure"},
                        "ipv4":{"method":"static","address":["192.168.33.2/24"]},"ipv6":{"method":"disabled"}})
                    info = await self.wait_ip(dict(ip=AP,mac=job["mac"]), 8)
                    job["family"] = device_family(info)
                    housesync.check_family(job, job["family"])
                    device_channels(job["family"], await self.rpc(AP, "Shelly.GetConfig"))
                    await self.rpc(AP,"WiFi.SetConfig",{"config":{"sta":{"enable":True,"ssid":p["ssid"],
                                   "pass":opt["wifi_password"],"ipv4mode":"dhcp"}}})
                    for _ in range(30):
                        await asyncio.sleep(2)
                        try:
                            await self.identify(AP,job["mac"])
                            status = await self.rpc(AP,"WiFi.GetStatus")
                        except (aiohttp.ClientError, TimeoutError):
                            continue
                        if status.get("sta_ip") and status.get("ssid") == p["ssid"]:
                            job["ip"] = local_ip(status["sta_ip"])
                            self.phase(job,"Firmware")
                            break
                    else:
                        raise ValueError("Keine DHCP-Adresse erhalten. WLAN-Profil prüfen oder mit Ziel-IP fortsetzen.")
                finally:
                    await self.release_radio()
            ip = job["ip"]
            smoke_pending = job["step"] == "Discovery" and job.get("family") == "shellyplussmoke" and job.get("primary")
            if not smoke_pending:
                info = await self.wait_ip(job, 8 if job.get("family") == "shellyplussmoke" else 45)
                job["family"] = device_family(info)
            if not smoke_pending:
                housesync.check_family(job, job["family"])
                job["firmware"] = info.get("ver", "")
            family = job["family"]
            smoke = family == "shellyplussmoke"
            if job["step"] == "Firmware" and smoke:
                self.phase(job, "MQTT")
            if job["step"] == "Firmware":
                device_channels(family, await self.rpc(ip, "Shelly.GetConfig"))
                attempted_versions = set()
                while update := (await self.firmware_rpc(job, "Shelly.CheckForUpdate")).get("stable"):
                    version = update.get("version")
                    if not version:
                        raise ValueError("Shelly meldet ein Firmwareupdate ohne Versionsnummer.")
                    if version == info.get("ver") or version in attempted_versions:
                        raise ValueError(f"Shelly meldet Firmware {version} erneut. Bitte später fortsetzen.")
                    attempted_versions.add(version)
                    await self.firmware_rpc(job, "Shelly.Update", {"stage":"stable"})
                    job["progress"] = f"Installiere Firmware {version} und warte auf den Neustart …"
                    await asyncio.sleep(30)
                    for attempt in range(55):
                        if attempt:
                            await asyncio.sleep(3)
                        try:
                            info = await self.identify(ip,job["mac"])
                        except (ValueError,TimeoutError,aiohttp.ClientError):
                            continue
                        if info.get("ver") == version:
                            job["progress"] = "Prüfe auf weitere Firmware-Updates …"
                            break
                    else:
                        raise ValueError("Firmwareversion noch nicht bestätigt.")
                job.pop("progress", None)
                self.phase(job,"MQTT")
            if job["step"] == "MQTT":
                config = await self.rpc(ip, "Shelly.GetConfig")
                profile = p.get("profile")
                if family == "shelly2pmg4" and profile and device_channels(family, config)[0].split(":")[0] != profile:
                    await self.rpc(ip, "Shelly.SetProfile", {"name": profile})
                    job["progress"] = "Warte auf Neustart nach Profilwechsel …"
                    await asyncio.sleep(10)
                    for _ in range(20):
                        try:
                            info = await self.identify(ip, job["mac"])
                            config = await self.rpc(ip, "Shelly.GetConfig")
                            device_channels(family, config, profile)
                            break
                        except (ValueError, TimeoutError, aiohttp.ClientError):
                            await asyncio.sleep(3)
                    else:
                        raise ValueError("2PM-Profil konnte nach dem Neustart nicht bestätigt werden.")
                    job.pop("progress", None)
                job["firmware"] = info.get("ver", "")
                channels = device_channels(family, config)
                restart, expected, warnings = False, [], []
                if "template" in job:
                    restart, expected, warnings = await self.apply_template_settings(job, info)
                if "led" in job.get("desired", {}).get("device", {}):
                    key = await housesync.led_component(self, job, config)
                    result = await self.rpc(ip, key.upper() + ".SetConfig", {"config": {"leds": {"mode": job["desired"]["device"]["led"]}}})
                    restart |= bool(result.get("restart_required"))
                if p["tls"]=="user_ca.pem":
                    cert = opt["ca_pem"].strip()+"\n"
                    for offset in range(0,len(cert),1000):
                        await self.rpc(ip,"Shelly.PutUserCA",{"data":cert[offset:offset+1000],"append":bool(offset)})
                await self.rpc(ip,"Sys.SetConfig",{"config":{"device":{"name":p["name"]}}})
                for channel in channels:
                    component, index = channel.split(":")
                    if component not in ("switch", "light", "cover"):
                        continue
                    values = {}
                    if component == "switch":
                        values["initial_state"] = p["initial_state"]
                    if name := p.get("channel_" + index):
                        values["name"] = name
                    if values:
                        result = await self.rpc(ip, component.title() + ".SetConfig", {"id": int(index), "config": values})
                        restart |= bool((result or {}).get("restart_required"))
                if smoke and job.get("ap"):
                    await self.rpc(ip, "WiFi.SetConfig", {"config": {"ap": {"enable": False}}})
                res = await self.rpc(ip,"MQTT.SetConfig",{"config":{"enable":True,"server":p["broker"],
                    "user":p["user"] or None,"pass":opt["mqtt_password"],"ssl_ca":None if p["tls"]=="off" else p["tls"],
                    "topic_prefix":p["topic"],"client_id":info["id"],"enable_control":not smoke,"enable_rpc":True,"rpc_ntf":True,"status_ntf":True}})
                if smoke:
                    config = await self.rpc(ip, "Shelly.GetConfig")
                    if job.get("position"):
                        await housesync.verify(self, job, config)
                    await self.publish_discovery(job, info, config)
                    if "template" in job:
                        job["template_confirmed"] = await self.verify_template_settings(ip, expected, warnings)
                        job["template_warnings"] = warnings
                    if restart or res.get("restart_required"):
                        await self.rpc(ip, "Shelly.Reboot")
                    self.phase(job, "Discovery")
                elif restart or res.get("restart_required"):
                    await self.rpc(ip,"Shelly.Reboot")
                    await asyncio.sleep(7)
                if not smoke:
                    for _ in range(25):
                        try:
                            await self.identify(ip,job["mac"])
                            if (await self.rpc(ip,"MQTT.GetStatus")).get("connected"):
                                break
                        except (aiohttp.ClientError,ValueError,TimeoutError):
                            pass
                        await asyncio.sleep(2)
                    else:
                        raise ValueError("Keine Brokerverbindung. DNS, TLS, Zugang und ACL prüfen.")
                    if "template" in job:
                        job["template_confirmed"] = await self.verify_template_settings(ip, expected, warnings)
                        job["template_warnings"] = warnings
                    self.phase(job,"Discovery")
            if job["step"]=="Discovery":
                if not smoke or not job.get("primary"):
                    await self.publish_discovery(job, info, await self.rpc(ip, "Shelly.GetConfig"))
                if smoke:
                    job["progress"] = "Warte auf Rauch- und Batteriestatus per MQTT. Bei Bedarf Melder erneut aufwecken."
                primary = job["primary"]
                for _ in range(20):
                    await asyncio.sleep(2)
                    if not smoke:
                        await self.refresh_status(job)
                    entities = await self.ws("config/entity_registry/list")
                    by_unique = {entity["unique_id"]: entity for entity in entities if entity["platform"] == "mqtt"}
                    if not all(unique in by_unique for unique in primary.values()):
                        continue
                    registered = {channel: by_unique[unique] for channel, unique in primary.items()}
                    states = await asyncio.gather(*(self.call("core/api/states/" + e["entity_id"]) for e in registered.values()))
                    if any(state.get("state") in (None, "unknown", "unavailable") for state in states):
                        continue
                    device_ids = {entity["device_id"] for entity in registered.values()}
                    if len(device_ids) != 1 or None in device_ids:
                        raise ValueError("Primärentitäten müssen zum selben HA-Gerät gehören.")
                    if p["area"]:
                        await self.ws("config/device_registry/update",device_id=device_ids.pop(),area_id=p["area"])
                    if job.get("position"):
                        for component, area in job["desired"]["areas"].items():
                            if area:
                                await self.ws("config/entity_registry/update", entity_id=registered[component]["entity_id"], area_id=area)
                        if not smoke:
                            await housesync.verify(self, job, await self.rpc(ip, "Shelly.GetConfig"))
                        if job.get("differences"):
                            self.phase(job, "MQTT")
                            raise ValueError("Abweichung vom Hausplan. Fortsetzen überträgt die Einstellungen erneut.")
                        job["applied"] = digest(job["desired"])
                    if job.get("ap") and not smoke:
                        await self.identify(ip,job["mac"])
                        await self.rpc(ip,"WiFi.SetConfig",{"config":{"ap":{"enable":False}}})
                    job["entities"] = {channel: entity["entity_id"] for channel, entity in registered.items()}
                    job["entity"] = next(iter(job["entities"].values()))
                    if job.get("secure_on_finish"):
                        self.phase(job,"Geräteschutz")
                    await self.finish_access(job)
                    break
                else:
                    if smoke:
                        raise ValueError("Kein Rauch- und Batteriestatus per MQTT. Melder erneut aufwecken und Fortsetzen wählen.")
                    raise ValueError("Nicht alle MQTT-Kanäle in HA verfügbar. Discovery-Präfix und ACL prüfen.")
        except Exception as e:
            job.pop("progress", None)
            if isinstance(e,device_access.Denied):
                device_access.status(job,"Abweichend")
            job["error"] = str(e) or type(e).__name__
            if job.get("family") == "shellyplussmoke" and job["step"] != "Discovery":
                job["error"] += " Melder bei Bedarf erneut aufwecken und Fortsetzen wählen."
            self.save()

    async def finish_access(self,job):
        if job.get("secure_on_finish"):
            await device_access.secure(self, job, apply=True)
        job["completed_at"] = time()
        job.pop("progress",None)
        self.phase(job,"Fertig")

    async def publish_discovery(self, job, info, config):
        p = job["plan"]
        messages, primary = discovery(info, p, self.options["discovery_prefix"], config, job["ip"], multi=True)
        for message in messages:
            await self.service("mqtt", "publish", dict(
                topic=message["topic"], payload=json.dumps(message["payload"]), retain=True, qos=1))
        job.update(primary=primary, entities_published=len(messages))
        self.save()

    async def refresh_status(self,job):
        info = await self.identify(job["ip"],job["mac"])
        status = await self.rpc(job["ip"],"Shelly.GetStatus")
        status.setdefault("sys",{})["installed_version"] = info.get("ver","")
        topic = job["plan"]["topic"]
        updates = [("/status/rpc", json.dumps(status))]
        if job.get("family", "plug") == "plug":
            updates.append(("/command/switch:0", "status_update"))
        else:
            for channel, value in status.items():
                if channel.split(":")[0] in ("switch", "light", "cover", "input") and isinstance(value, dict):
                    updates.append(("/status/" + channel, json.dumps(value)))
        if (status.get("mqtt") or {}).get("connected"):
            updates.append(("/online","true"))
        updates.append(("/status/sys",json.dumps(status["sys"])))
        for suffix,payload in updates:
            await self.service("mqtt","publish",dict(topic=topic+suffix,payload=payload,retain=False,qos=1))

    async def monitor(self):
        while True:
            for job in list(self.db["jobs"].values()):
                if job.get("house_scope") and job["house_scope"] != self.options.get("house_repo","")+":"+self.options.get("house_branch","main"):
                    continue
                if job.get("security") == "Abweichend":
                    continue
                if job["step"]=="Fertig" and job.get("family") != "shellyplussmoke":
                    try:
                        await self.refresh_status(job)
                    except (ValueError,TimeoutError,aiohttp.ClientError):
                        continue
            await asyncio.sleep(120)

    async def effects(self, data, job):
        old = data["old"]
        new = self.target_entity(data, job)
        inventory = await self.inventory()
        source = next((s for s in inventory["sources"] if old in s.get("entities", s.get("switches", []))),None)
        if not source or old in job.get("entities", {"primary": job["entity"]}).values() or old.split(".")[0] != new.split(".")[0]:
            raise ValueError("Andere Referenzentität desselben Typs auswählen.")
        requested = data.get("apply_all")
        if requested is None:
            requested = {data["apply"]: data.get("digest")} if data.get("apply") else {}
        if not isinstance(requested, dict):
            raise ValueError("Ungültige Auswahl zur Übernahme.")
        refs, skipped = [], []
        pending = {}
        for state in await self.call("core/api/states"):
            domain, key = state["entity_id"].split(".",1)
            if domain not in ("automation","script"):
                continue
            if domain == "automation":
                key = state["attributes"].get("id")
            path = f"core/api/config/{domain}/config/{quote(str(key),safe='')}"
            try:
                if not key:
                    raise ValueError()
                cfg = await self.call(path)
                if not isinstance(cfg,dict):
                    raise ValueError()
            except ValueError:
                skipped.append(state["entity_id"])
                continue
            raw = json.dumps(cfg)
            if old not in raw and source["id"] not in raw:
                continue
            updated, changes = extend(cfg, old, new)
            digest = hashlib.sha256(raw.encode()).hexdigest()
            refs.append(dict(path=path,name=state["entity_id"],changes=changes,digest=digest))
            if path in requested:
                if requested[path] != digest or not changes:
                    raise ValueError("Vorschau veraltet. Bitte erneut prüfen.")
                pending[path] = (state["entity_id"], cfg, updated)
        if not requested:
            return dict(refs=refs,skipped=skipped)
        if pending.keys() != requested.keys():
            raise ValueError("Eine Änderung ist nicht mehr verfügbar. Bitte erneut prüfen.")

        saved, failed = [], []
        for path, (entity, before, after) in pending.items():
            try:
                if await self.call(path) != before:
                    raise ValueError("Konfiguration wurde seit der Vorschau geändert.")
                backup_id = job["mac"] + ":" + entity
                previous = self.db["backups"].get(backup_id)
                if previous and previous["after"] == before:
                    before = previous["before"]
                self.db["backups"][backup_id] = {"path": path, "before": before, "after": after}
                self.save()
                await self.call(path, after)
            except (ValueError, TimeoutError, aiohttp.ClientError) as error:
                failed.append({"name": entity, "error": str(error) or type(error).__name__})
            else:
                saved.append(entity)
        return dict(saved=saved, failed=failed)

    def target_entity(self, data, job):
        entity = data.get("target") or job["entity"]
        if entity not in job.get("entities", {"primary": job["entity"]}).values():
            raise ValueError("Entität gehört nicht zu diesem Gerät.")
        return entity

    async def action(self, action, d):
        jobs = self.db["jobs"]
        busy = self.task and not self.task.done()
        if action.startswith("security-"):
            require(not busy, "Eine Einrichtung läuft bereits.")
            require(self.vault.site and self.vault.site==site_secret.scope(self.options), "Standort fehlt.")
            if action=="security-pair":
                return dict(code=self.vault.begin())
            if action=="security-import":
                require(d.get("confirmed") is True,"Import bestätigen.")
                version=self.vault.accept(d["package"])
                return dict(version=version)
            require(action in ("security-check","security-apply"), "Unbekannte Aktion.")
            job=jobs[d["mac"]]
            write=action=="security-apply"
            require(not write or d.get("confirmed") is True, "Änderung bestätigen.")
            old=self.vault.record.get("previous") if d.get("rotate") is True else d.get("current")
            require(old is None or (isinstance(old,str) and len(old)<=256), "Bisheriges Passwort prüfen.")
            await device_access.secure(self,job,apply=write,previous=old)
            return dict(status=job["security"])
        if action=="house-observe":
            require(not busy, "Eine Einrichtung läuft bereits.")
            return await firmware.observe(self, housesync.repository(self), d)
        if action=="house-simulate":
            return await planner_action(None, "simulate", d)
        if action=="house-load":
            result = await planner_action(housesync.repository(self), "load", d)
            result["liveRead"] = True
            return result
        if action.startswith("house-"):
            return await planner_action(housesync.repository(self), action.removeprefix("house-"), d)
        if action == "plan-options":
            bucket = housesync.cache(self)
            return dict(revision=bucket["revision"], positions=housesync.available(self, d["family"]), notice=bucket["notice"])
        if action == "plan-sync":
            await housesync.sync(self)
            await housesync.announce(self)
            return {"ok": True}
        if action == "plan-bind":
            require(not busy, "Eine Einrichtung läuft bereits.")
            job = jobs[d["mac"]]
            require(job["step"] == "Fertig" and not job.get("position"), "Ungebundenes eingerichtetes Gerät wählen.")
            bucket = housesync.cache(self)
            target = housesync.available(self, job["family"]).get(d["position"])
            require(target and bucket["revision"] == d["revision"], "Planposition oder Freigabe prüfen.")
            require(target["fields"]["topic"] == job["plan"]["topic"], "Bestehenden MQTT-Prefix im Plan beibehalten.")
            info = await self.identify(job["ip"], job["mac"])
            require(device_family(info) == target["device"]["family"], "Modell passt nicht.")
            job.update(position=d["position"], desired=target, revision=bucket["revision"], applied="",
                       house_scope=self.options["house_repo"] + ":" + self.options.get("house_branch", "main"))
            self.save()
            return {"ok": True}
        if action in ("plan-check", "plan-physical", "plan-update"):
            require(not busy, "Eine Einrichtung läuft bereits.")
            job = jobs[d["mac"]]
            require(job["step"] == "Fertig" and job.get("position"), "Abgeschlossene Planposition wählen.")
            scope = self.options.get("house_repo", "") + ":" + self.options.get("house_branch", "main")
            require(job.get("house_scope") == scope, "Gerät gehört zu einem anderen Standort.")
            if action == "plan-physical":
                job["physical"] = True
            elif action == "plan-check":
                info = await self.identify(job["ip"], job["mac"])
                housesync.check_family(job, device_family(info))
                job["firmware"] = info.get("ver", "")
                await housesync.verify(self, job, await self.rpc(job["ip"], "Shelly.GetConfig"))
            else:
                bucket = housesync.cache(self)
                target = snapshot(bucket["plan"], job["position"])
                require(not target["device"].get("mobile"), "Mobile Planänderungen erst mit dem gezielten Standortabgleich anwenden.")
                require(target["device"]["family"] == job["family"] and target["fields"]["topic"] == job["plan"]["topic"],
                        "Modellwechsel oder Topic-Migration separat durchführen.")
                require(target["device"].get("profile") == job["plan"].get("profile"), "Betriebsartwechsel eines gebundenen 2PM erfordert separate Migration.")
                require(bucket["revision"] == d["revision"], "Hausplan wurde erneut geändert.")
                require(all(self.options[k] == v for k, v in target["network"].items()), "Lokales Standortprofil prüfen.")
                job["desired"], job["revision"] = target, bucket["revision"]
                job["plan"].update(target["fields"])
                for key in ("channel_0", "channel_1", "smoke_expiry"):
                    if key not in target["fields"]:
                        job["plan"].pop(key, None)
                job.update(physical=False, applied="", checked=None)
                job.pop("primary", None)
                self.phase(job, "MQTT")
                self.task = asyncio.create_task(self.run(job))
            self.save()
            return {"ok": True}
        if action=="state":
            vault=getattr(self,"vault",None)
            return dict(securityVersion=vault.record.get("version",0) if vault else 0,
                        securityPrevious=bool(vault and vault.record.get("previous")),
                        securitySite=vault.site if vault else "",aps=[a for a in self.aps if a not in self.db["ignored"] and FACTORY.fullmatch(a)[1].lower() not in jobs],
                        ignored=list(self.db["ignored"]),notice=self.notice,
                        jobs={mac: {key: value for key, value in job.items() if key not in ("template", "profileBaseline")} for mac, job in jobs.items()},
                        busy=bool(busy), house=bool(self.options.get("house_repo")), house_notice=housesync.cache(self)["notice"],
                        backups=list(self.db["backups"]),profile={k:self.options[k] for k in ("ssid","broker","tls","mqtt_user")})
        if action=="inventory":
            return await self.inventory()
        if action=="topic":
            return self.topic_preview(mqtt_topic(d), [d["template_topic"]] if d.get("template_topic") else [])
        if action=="device":
            ip = local_ip(d["ip"])
            info = await self.identify(ip, d["mac"])
            family = device_family(info)
            channels = device_channels(family, await self.rpc(ip, "Shelly.GetConfig"))
            return dict(family=family, model=info.get("model"), channels=channels)
        if action=="template":
            template = await self.template(d)
            settings = template.pop("settings")
            template["field_paths"] = sorted(path for key, entry in settings.items() for path in setting_values(entry["config"], key))
            return template
        if busy:
            raise ValueError("Eine Einrichtung läuft bereits.")
        if action=="discard":
            job = jobs[d["mac"]]
            if job["step"]=="Fertig":
                raise ValueError("Abgeschlossene Einrichtung bleibt registriert.")
            await self.release_radio()
            del jobs[d["mac"]]
            self.save()
        elif action=="scan":
            await self.scan()
        elif action=="ignore":
            if d["ap"] in self.db["ignored"]:
                self.db["ignored"].pop(d["ap"])
            elif d["ap"] in self.aps:
                self.db["ignored"][d["ap"]] = True
            self.save()
        elif action=="start":
            position = d.get("position")
            desired = None
            if position:
                bucket = housesync.cache(self)
                require(bucket.get("plan") and d.get("revision") == bucket["revision"], "Hausplan aktualisieren.")
                desired = snapshot(bucket["plan"], position)
                require(all(self.options[k] == v for k, v in desired["network"].items()), "Standortprofil und lokale Verbindungseinstellungen weichen ab.")
                d = {**{k: d.get(k) for k in ("ap", "ip", "expected")}, **desired["fields"],
                     **{k: self.options[k] for k in ("broker", "ssid", "tls")}, "user": self.options["mqtt_user"]}
            p = plan_fields(d)
            if d.get("topic_mode") == "auto" and d.get("topic") != p["topic"]:
                raise ValueError("MQTT-Vorschau hat sich geändert. Bitte den Prefix erneut bestätigen.")
            ap = d.get("ap")
            if ap:
                if self.options["wifi_password"] == "":
                    raise ValueError("WLAN-Passwort im lokalen Profil ergänzen.")
                if ap not in self.aps or not FACTORY.fullmatch(ap):
                    raise ValueError("Werks-WLAN erneut suchen.")
                mac = FACTORY.fullmatch(ap)[1].lower()
                family = ap.lower().rsplit("-", 1)[0]
                step, ip = "WLAN", None
            else:
                ip = local_ip(d["ip"])
                info = await self.rpc(ip,"Shelly.GetDeviceInfo")
                mac, step = device_mac(info),"Firmware"
                family = device_family(info)
                if d.get("expected","").lower()!=mac:
                    raise ValueError("MAC für die manuelle Inbetriebnahme stimmt nicht überein.")
            if desired:
                actual = "plug" if "plug" in family else family
                require(position in housesync.available(self, actual), "Planposition belegt oder Modell unpassend.")
                require(mac not in bucket["stock"], "Hardware bereits im Hausbestand.")
            if mac in jobs:
                raise ValueError("Vorgang existiert bereits. Bitte fortsetzen.")
            if family == "shelly2pmg4" and not p.get("profile"):
                raise ValueError("Für den Shelly 2PM Gen4 zuerst das Schalter- oder Rolloprofil auswählen.")
            if p["broker"] != self.options["broker"] or (ap and p["ssid"] != self.options["ssid"]) or p["user"] != self.options["mqtt_user"]:
                raise ValueError("Zugangsdaten gehören zum lokalen Profil. SSID, Broker und Benutzer zuerst in der App-Konfiguration anpassen.")
            if p["tls"] != self.options["tls"]:
                raise ValueError("TLS-Modus muss zum lokalen Profil passen.")
            if p["tls"]=="user_ca.pem":
                try:
                    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=self.options["ca_pem"])
                except (ssl.SSLError, ValueError) as e:
                    raise ValueError("Gültiges PEM-CA-Zertifikat im lokalen Profil hinterlegen.") from e
            template = None
            if d.get("source"):
                template = await self.template({"source":d["source"],"ip":d.get("source_ip","")})
            inv = await self.inventory()
            if desired:
                area_ids = {a["area_id"] for a in inv["areas"]}
                require(all(not area or area in area_ids for area in [p["area"], *desired["areas"].values()]),
                        "Geplante HA-Bereichs-ID existiert nicht.")
            if self.options.get("house_repo"):
                plan = housesync.cache(self).get("plan") or {}
                for other in plan.get("devices", {}):
                    if plan["devices"][other]["family"] in DISPLAYS:
                        continue
                    topic = snapshot(plan, other)["fields"]["topic"]
                    require(other == position or not (topic == p["topic"] or topic.startswith(p["topic"] + "/")
                            or p["topic"].startswith(topic + "/")), "MQTT-Prefix ist im Hausplan reserviert.")
            if any(mac in s["macs"] for s in inv["sources"]):
                raise ValueError("Dieser Shelly ist bereits in HA registriert.")
            prefix = self.topic_preview(p["topic"], [template["source_topic"]] if template else [])
            if prefix["duplicate"]:
                message = f"MQTT-Prefix {p['topic']} ist bereits belegt."
                if prefix.get("suggestion"):
                    message += f" Freier Vorschlag: {prefix['suggestion']}"
                raise ValueError(message)
            job = dict(mac=mac,ip=ip,ap=ap,plan=p,step=step,error="",entity="",family=family)
            if self.options.get("house_repo"):
                job["house_scope"] = self.options["house_repo"] + ":" + self.options.get("house_branch", "main")
                if getattr(self,"vault",None) and self.vault.record:
                    job["secure_on_finish"] = True
            if desired:
                job.update(position=position, desired=desired, revision=bucket["revision"])
            if template is not None:
                job["template"] = {"settings": template["settings"], "model": template["model"]}
                job["template_skipped"] = template["skipped"]
                job["reference"] = {"source": d["source"], "ip": d.get("source_ip", "")}
            if p["area"] and p.get("mqtt_floor") and p.get("mqtt_room"):
                self.db["mqtt_locations"][p["area"]] = {
                    "floor": mqtt_floor(p["mqtt_floor"]), "room": mqtt_segment(p["mqtt_room"]),
                }
            jobs[mac] = job
            self.save()
            self.task = asyncio.create_task(self.run(job))
        elif action=="resume":
            job = jobs[d["mac"]]
            if job["step"]=="Fertig":
                raise ValueError("Bereits abgeschlossen.")
            await self.release_radio()
            if d.get("ip"):
                ip = local_ip(d["ip"])
                await self.identify(ip,job["mac"])
                job["ip"] = ip
                if job["step"]=="WLAN":
                    self.phase(job,"Firmware")
            self.task = asyncio.create_task(self.run(job))
        elif action in ("label","effects"):
            job = jobs[d["mac"]]
            if job["step"]!="Fertig":
                raise ValueError("Discovery zuerst abschließen.")
            if action=="effects":
                return await self.effects(d,job)
            target = self.target_entity(d, job)
            ent = next(e for e in await self.ws("config/entity_registry/list") if e["entity_id"]==target)
            await self.ws("config/entity_registry/update",entity_id=job["entity"],
                          labels=sorted(set(ent.get("labels",[])) | {d["label"]}))
        elif action=="undo":
            b = self.db["backups"][d["key"]]
            current = await self.call(b["path"])
            if current != b["after"]:
                raise ValueError("Seit der Änderung abweichender Stand. Manuell prüfen.")
            await self.call(b["path"],b["before"])
            del self.db["backups"][d["key"]]
            self.save()
        else:
            raise ValueError("Unbekannte Aktion.")
        return {"ok":True}


def create_app(controller):
    @web.middleware
    async def ingress(request,handler):
        if request.remote != "172.30.32.2":
            raise web.HTTPForbidden()
        if request.method=="POST" and (request.content_type!="application/json" or request.headers.get("X-Onboarding")!="1"):
            raise web.HTTPForbidden()
        return await handler(request)

    app = web.Application(middlewares=[ingress])
    async def page(request):
        return web.FileResponse(Path(__file__).with_name("index.html"), headers={"Cache-Control": "no-store"})
    async def api(request):
        try:
            d = await request.json()
            async with controller.lock:
                result = await controller.action(request.match_info["action"],d)
            return web.json_response(result,headers={"Cache-Control":"no-store"})
        except (ValueError,KeyError,TypeError,RuntimeError,TimeoutError,aiohttp.ClientError) as e:
            return web.json_response({"error":str(e) or type(e).__name__},status=400)
    async def ctx(app):
        controller.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=35))
        try:
            await controller.release_radio()
        except Exception as e:
            controller.notice = str(e)
        watcher = asyncio.create_task(controller.watch())
        monitor = asyncio.create_task(controller.monitor())
        sync_task = asyncio.create_task(housesync.worker(controller))
        try:
            yield
        finally:
            watcher.cancel()
            for task in (watcher,monitor,sync_task,controller.task):
                if task:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            await controller.http.close()
    app.cleanup_ctx.append(ctx)
    async def planner(request):
        return web.Response(text=cover_plan.page(Path(__file__).with_name("planner.html")), content_type="text/html", headers={"Cache-Control": "no-store"})
    app.router.add_get("/planner", planner)
    app.router.add_get("/",page)
    app.router.add_post("/api/{action}",api)
    return app


if __name__=="__main__":
    os.umask(0o077)
    web.run_app(create_app(Assistant()),port=8099,access_log=None)
