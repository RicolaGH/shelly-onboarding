import asyncio
import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"shelly_onboarding"))
from app import Assistant, AP, ShellyRPCError
from logic import discovery, extend, plug, radio, local_ip, mqtt_topic, plan_fields

MAC = "aabbccddeeff"
FIXTURE=json.loads(Path(__file__).with_name("plug.json").read_text())
INFO = dict(mac=MAC.upper(),id=FIXTURE["id"],app="PlusPlugS",gen=2,model="Plug S",ver="1.5")
PLAN = dict(topic="lights/christmas-"+MAC, name="Stern",ssid="IoT",broker="broker:8883",user="plug",
            area="garten",tls="user_ca.pem",initial_state="off")
NET = {"interfaces":[dict(interface="eth0",type="ethernet",connected=True,primary=True),
                     dict(interface="wlan0",type="wireless",enabled=False,connected=False)]}


CONFIG={**FIXTURE["device_config"],"mqtt":{**FIXTURE["device_config"]["mqtt"],"topic_prefix":PLAN["topic"]}}


class Rules(unittest.TestCase):
    def test_auto_prefix_uses_readable_ascii_segments(self):
        data = dict(PLAN, topic_mode="auto", mqtt_floor="Erdgeschoss", mqtt_room="Küche",
                    category="Licht", name="Weihnachtsstern Küchenfenster 1")
        self.assertEqual(mqtt_topic(data), "shellies/EG/Kueche/Licht/WeihnachtssternKuechenfenster1")
        self.assertEqual(plan_fields(data)["topic"], mqtt_topic(data))
        with self.assertRaises(ValueError):
            mqtt_topic(dict(data, mqtt_room=""))
        with self.assertRaises(ValueError):
            mqtt_topic({"topic": "shellies/EG/+/Stern"})

    def test_identity(self):
        a = discovery(INFO,PLAN,"homeassistant",CONFIG,"192.168.1.5")
        b = discovery(INFO,{**PLAN,"name":"Renamed"},"homeassistant",CONFIG,"192.168.1.5")
        self.assertEqual([m["topic"] for m in a[0]], [m["topic"] for m in b[0]])
        self.assertGreater(len(a[0]),1)
        self.assertEqual(a[1],b[1])
        with self.assertRaises(ValueError):
            plug({**INFO,"app":"Plus2PM"})

    def test_network(self):
        self.assertEqual(radio(NET,"wlan0")["interface"],"wlan0")
        with self.assertRaises(ValueError):
            radio({"interfaces":[NET["interfaces"][1]]},"wlan0")
        for bad in ("8.8.8.8","127.0.0.1","host:8080","::1"):
            with self.assertRaises(ValueError):
                local_ip(bad)

    def test_actions(self):
        source = {"triggers":[{"entity_id":"switch.a"}],"actions":[{"choose":[{"sequence":[
            {"action":"switch.turn_on","target":{"entity_id":"switch.a"}}]}]}]}
        updated, changes = extend(source,"switch.a","switch.b")
        self.assertEqual(len(changes),1)
        self.assertEqual(updated["triggers"],source["triggers"])
        self.assertNotIn("switch.b",str(source))
        self.assertFalse(extend(updated,"switch.a","switch.b")[1])

    def test_validation(self):
        self.assertEqual(plan_fields(PLAN),PLAN)
        with self.assertRaises(ValueError):
            plan_fields({**PLAN,"topic":"#"})


class Workflow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        opts = dict(wifi_interface="wlan0",wifi_password="wifi-secret",mqtt_password="mqtt-secret",
                    ca_pem="certificate",discovery_prefix="homeassistant")
        (self.root/"options.json").write_text(json.dumps(opts))
        with patch.dict(os.environ,SUPERVISOR_TOKEN="mock"):
            self.app = Assistant(self.root)
        self.job = dict(mac=MAC,ap=INFO["id"],ip=None,step="WLAN",error="",entity="",plan=PLAN)
        self.app.db["jobs"][MAC] = self.job
        self.app.ws = AsyncMock(return_value=[dict(platform="mqtt",unique_id=discovery(INFO,PLAN,"homeassistant",CONFIG,"192.168.1.5")[1],
                                                  device_id="test",entity_id="switch.stern")])
        self.app.service = AsyncMock()

    async def test_topic_preview_and_final_collision_check(self):
        data = dict(PLAN, topic_mode="auto", mqtt_floor="EG", mqtt_room="Küche",
                    category="Licht", ap=None, ip="192.168.1.12", expected=MAC, tls="off")
        data["topic"] = mqtt_topic(data)
        candidate = data["topic"]
        self.app.db["jobs"].clear()
        self.app.options.update(broker=PLAN["broker"], mqtt_user=PLAN["user"], ssid=PLAN["ssid"], tls="off")
        self.assertFalse((await self.app.action("topic", data))["duplicate"])
        self.app.db["jobs"]["other"] = {"plan": {"topic": candidate}}
        self.app.registry_identifiers.add("dms_" + hashlib.sha256((candidate + "-2").encode()).hexdigest()[:20])
        self.assertEqual((await self.app.action("topic", data))["suggestion"], candidate + "-3")
        self.app.db["jobs"].clear()

        async def inventory():
            self.app.registry_identifiers.add("dms_" + hashlib.sha256(candidate.encode()).hexdigest()[:20])
            return {"sources": []}

        self.app.inventory = AsyncMock(side_effect=inventory)
        self.app.rpc = AsyncMock(return_value=INFO)
        with self.assertRaisesRegex(ValueError, "bereits belegt"):
            await self.app.action("start", data)
        self.assertFalse(self.app.db["jobs"])

    async def test_area_uses_ha_floor_and_saved_mqtt_room(self):
        self.app.db["mqtt_locations"]["wokue"] = {"floor": "OG", "room": "Kueche"}
        self.app.db["mqtt_locations"]["garage"] = {"floor": "EG", "room": "Garage"}
        registries = {
            "config/area_registry/list": [
                {"area_id": "wokue", "name": "Wohnküche", "floor_id": "ground"},
                {"area_id": "garage", "name": "Garage", "floor_id": None},
            ],
            "config/floor_registry/list": [{"floor_id": "ground", "name": "Erdgeschoss"}],
        }
        self.app.ws = AsyncMock(side_effect=lambda path: registries.get(path, []))
        areas = (await self.app.inventory())["areas"]
        self.assertEqual([(area["mqtt_floor"], area["mqtt_room"]) for area in areas],
                         [("EG", "Kueche"), ("EG", "Garage")])

    async def test_supported_device_workflows(self):
        cases = [
            ("shelly2pmg4", "switch", ("switch:0", "switch:1")),
            ("shelly2pmg4", "cover", ("cover:0",)),
            ("shellyprodm1pm", "", ("light:0",)),
            ("shellyprodm2pm", "", ("light:0", "light:1")),
            ("shellyplussmoke", "", ("smoke:0", "devicepower:0")),
        ]
        domains = {"smoke": "binary_sensor", "devicepower": "sensor"}
        for model, profile, channels in cases:
            with self.subTest(model=model, profile=profile):
                smoke = model == "shellyplussmoke"
                plan = dict(PLAN, tls="off", profile=profile, channel_0="Kanal eins", channel_1="Kanal zwei")
                info = dict(INFO, id=model+"-"+MAC, app=model, model=model)
                config = copy.deepcopy(CONFIG)
                config["sys"]["device"]["fw_id"] = "20260901-123456/2.0.0-test"
                config["sys"]["device"]["profile"] = "switch" if profile else None
                initial = ("switch:0", "switch:1") if profile == "cover" else channels
                config.pop("switch:0", None)
                config.update({key: {"id": int(key[-1]), "name": None} for key in initial})
                methods = []
                job = dict(mac=MAC, ap=None, ip="192.168.1.12", step="Firmware", error="", entity="", plan=plan)
                present = False

                async def rpc(ip, method, params=None):
                    methods.append(method)
                    if method == "Shelly.GetDeviceInfo":
                        return info
                    if method == "Shelly.GetConfig":
                        return config
                    if method == "Shelly.SetProfile":
                        self.assertEqual(params, {"name": "cover"})
                        for key in initial:
                            config.pop(key)
                        config["cover:0"] = {"id": 0, "name": None}
                        config["sys"]["device"]["profile"] = "cover"
                    if method == "MQTT.GetStatus":
                        return {"connected": True}
                    if method == "Shelly.GetStatus":
                        return {"mqtt": {"connected": True}}
                    if method == "MQTT.SetConfig" and smoke:
                        self.assertFalse(params["config"]["enable_control"])
                        return {"restart_required": True}
                    return {}

                async def ws(method, **params):
                    if method == "config/entity_registry/list":
                        return [
                            {"unique_id": unique, "device_id": "test", "platform": "mqtt",
                             "entity_id": domains.get(key.split(":")[0], key.split(":")[0]) + ".test_" + key[-1]}
                            for key, unique in job["primary"].items()
                        ]
                    return {}

                async def ha(path):
                    if path.startswith("core/api/states/sensor."):
                        return {"state": "73" if present else "unknown"}
                    return {"state": "off"}

                self.app.rpc = AsyncMock(side_effect=rpc)
                self.app.ws = AsyncMock(side_effect=ws)
                self.app.call = AsyncMock(side_effect=ha)
                self.app.service.reset_mock()
                with patch("app.asyncio.sleep", new=AsyncMock()):
                    await self.app.run(job)
                    if smoke:
                        self.assertEqual(job["step"], "Discovery", job["error"])
                        self.assertIn("aufwecken", job["error"])
                        self.assertNotIn("Shelly.CheckForUpdate", methods)
                        self.assertNotIn("Shelly.GetStatus", methods)
                        self.assertTrue(all(call.args[2]["retain"] for call in self.app.service.await_args_list))
                        self.assertFalse(any("/button/" in call.args[2]["topic"] for call in self.app.service.await_args_list))
                        present = True
                        methods.clear()
                        await self.app.run(job)
                        self.assertEqual(methods, [])
                self.assertEqual(job["step"], "Fertig", job["error"])
                self.assertEqual(tuple(job["entities"]), channels)
                self.assertNotIn("WiFi.SetConfig", methods)
                if profile == "cover":
                    self.assertLess(methods.index("Shelly.SetProfile"), methods.index("Cover.SetConfig"))
                    self.assertNotIn("Cover.Calibrate", methods)
                if model == "shellyprodm2pm":
                    self.assertEqual(methods.count("Light.SetConfig"), 2)

    async def test_first_setup(self):
        async def rpc(ip,method,params=None):
            if method=="Shelly.GetDeviceInfo":
                return INFO
            if method=="WiFi.GetStatus":
                return dict(sta_ip="192.168.10.5",ssid="IoT")
            if method=="Shelly.GetConfig":
                return CONFIG
            if method=="MQTT.GetStatus":
                return dict(connected=True)
            return {}
        async def call(path,body=None):
            if path=="network/info":
                return NET
            if path.startswith("core/api/states"):
                return {"state":"off"}
            return {}
        self.app.rpc=AsyncMock(side_effect=rpc)
        self.app.call=AsyncMock(side_effect=call)
        with patch("app.asyncio.sleep",new=AsyncMock()):
            await self.app.run(self.job)
        self.assertEqual(self.job["step"],"Fertig",self.job["error"])
        self.assertEqual(self.job["ip"],"192.168.10.5")
        self.assertNotIn("lease",self.app.db)
        self.assertNotIn("secret",self.app.path.read_text())
        self.assertEqual(self.app.service.await_count,self.job["entities_published"]+3)

    async def test_wrong_plug(self):
        self.app.rpc=AsyncMock(return_value={**INFO,"mac":"112233445566"})
        self.app.call=AsyncMock(return_value=NET)
        with patch("app.asyncio.sleep",new=AsyncMock()):
            await self.app.run(self.job)
        self.assertTrue(self.job["error"])
        self.assertNotIn("lease",self.app.db)
        self.assertTrue(all(args.args[1]=="Shelly.GetDeviceInfo" for args in self.app.rpc.await_args_list))

    async def test_installs_all_stable_firmware_before_mqtt(self):
        self.job.update(step="Firmware", ip="192.168.1.12")
        versions = iter(["1.6", "1.7", None])
        installed = INFO["ver"]
        target = None
        methods = []
        retry_check = True
        retry_update = True

        async def sleep(seconds):
            methods.append(f"sleep:{seconds}")

        async def rpc(ip, method, params=None):
            nonlocal installed, target, retry_check, retry_update
            methods.append(method)
            if method == "Shelly.GetDeviceInfo":
                return {**INFO, "ver": installed}
            if method == "Shelly.GetConfig":
                return CONFIG
            if method == "Shelly.CheckForUpdate":
                if installed == "1.6" and retry_check:
                    retry_check = False
                    raise ShellyRPCError(method, -109)
                target = next(versions)
                return {"stable": {"version": target}} if target else {"beta": {"version": "2.0"}}
            if method == "Shelly.Update":
                if target == "1.7" and retry_update:
                    retry_update = False
                    raise ShellyRPCError(method, 109)
                installed = target
            if method == "MQTT.GetStatus":
                return {"connected": True}
            return {}

        self.app.rpc = AsyncMock(side_effect=rpc)
        self.app.call = AsyncMock(return_value={"state": "off"})
        with patch("app.asyncio.sleep", new=sleep):
            await self.app.run(self.job)

        self.assertEqual(self.job["step"], "Fertig", self.job["error"])
        self.assertEqual(installed, "1.7")
        before_mqtt = methods[:methods.index("MQTT.SetConfig")]
        self.assertEqual(before_mqtt.count("Shelly.CheckForUpdate"), 4)
        self.assertEqual(before_mqtt.count("Shelly.Update"), 3)
        self.assertEqual(before_mqtt.count("sleep:5"), 2)
        settled = [index for index, event in enumerate(before_mqtt) if event == "sleep:30"]
        self.assertEqual(len(settled), 2)
        for index in settled:
            self.assertEqual(before_mqtt[index-1:index+2], ["Shelly.Update", "sleep:30", "Shelly.GetDeviceInfo"])

    async def test_firmware_retry_is_bounded_and_keeps_other_errors(self):
        self.job.update(ip="192.168.1.12", step="Firmware")
        method = "Shelly.CheckForUpdate"
        self.app.identify = AsyncMock(return_value=INFO)
        self.app.rpc = AsyncMock(side_effect=ShellyRPCError(method, -109))
        with patch("app.asyncio.sleep", new=AsyncMock()) as sleep:
            with self.assertRaisesRegex(ValueError, "Fehler 109"):
                await self.app.firmware_rpc(self.job, method)
            self.assertEqual(sleep.await_count, 12)
        self.app.rpc.reset_mock(side_effect=True)
        self.app.rpc.side_effect = ShellyRPCError(method, -103)
        with self.assertRaisesRegex(ShellyRPCError, "-103"):
            await self.app.firmware_rpc(self.job, method)
        self.assertEqual(self.app.rpc.await_count, 1)

    async def test_bulk_effects_preflight_and_individual_undo(self):
        old, new = "switch.reference", "switch.stern"
        self.job.update(step="Fertig", entity=new)
        self.app.inventory = AsyncMock(return_value={"sources": [{"id": "reference", "switches": [old]}]})
        automation = "core/api/config/automation/config/123"
        script = "core/api/config/script/config/light_off"
        configs = {
            automation: {"actions": [{"action": "switch.turn_on", "target": {"entity_id": old}}]},
            script: {"sequence": [{"action": "switch.turn_off", "target": {"entity_id": old}}]},
        }
        original = configs.copy()

        async def call(path, body=None):
            if path == "core/api/states":
                return [
                    {"entity_id": "automation.light_on", "attributes": {"id": "123"}},
                    {"entity_id": "script.light_off", "attributes": {}},
                ]
            if body is not None:
                configs[path] = body
            return configs[path]

        self.app.call = AsyncMock(side_effect=call)
        request = {"mac": MAC, "old": old}
        preview = await self.app.action("effects", request)
        apply_all = {ref["path"]: ref["digest"] for ref in preview["refs"]}
        with self.assertRaisesRegex(ValueError, "Vorschau veraltet"):
            await self.app.action("effects", {**request, "apply_all": {**apply_all, script: "stale"}})
        self.assertEqual(configs, original)

        result = await self.app.action("effects", {**request, "apply_all": apply_all})
        self.assertEqual(result, {"saved": ["automation.light_on", "script.light_off"], "failed": []})
        self.assertTrue(all(new in str(config) for config in configs.values()))
        await self.app.action("undo", {"key": MAC + ":script.light_off"})
        self.assertEqual(configs[script], original[script])
        self.assertIn(new, str(configs[automation]))

    async def test_template_copies_led_off_and_checks_the_target(self):
        source_ip, target_ip = "192.168.1.5", "192.168.1.12"
        source_config = {
            "wifi": {"sta": {"ssid": "IoT", "ip": source_ip, "pass": "source-secret"}},
            "mqtt": {"server": "broker:8883", "user": "plug", "pass": "source-secret"},
            "switch:0": {"initial_state": "off", "auto_off": False, "current_limit": 12},
            "sys": {"device": {"name": "Vorlage", "mac": MAC, "eco_mode": True}},
        }
        source_ui = {"leds": {"mode": "off", "night_mode": {"enable": False}}}
        target = {
            "Switch": {"auto_off": True, "current_limit": 10},
            "PLUGS_UI": {"leds": {"mode": "switch", "night_mode": {"enable": True}}},
            "Sys": {"device": {"name": "Ziel", "eco_mode": False}},
        }
        self.app.inventory = AsyncMock(return_value={
            "sources": [{"id": "source", "ip": source_ip, "macs": [MAC], "area": "kitchen"}]
        })

        async def rpc(ip, method, params=None, auth=False):
            if ip == source_ip:
                return {
                    "Shelly.GetDeviceInfo": INFO,
                    "Shelly.GetConfig": source_config,
                    "Shelly.ListMethods": {"methods": ["PLUGS_UI.GetConfig", "PLUGS_UI.SetConfig"]},
                    "PLUGS_UI.GetConfig": source_ui,
                }[method]
            self.assertEqual(ip, target_ip)
            namespace, action = method.split(".")
            if action == "SetConfig":
                target[namespace].update(params["config"])
                return {"restart_required": namespace == "Sys"}
            return target[namespace]

        self.app.rpc = AsyncMock(side_effect=rpc)
        data = {"source": "source", "ip": source_ip}
        preview = await self.app.action("template", data)
        self.assertIn("plugs_ui.leds.mode", preview["field_paths"])
        self.assertIn("wifi.sta.ip", preview["skipped"])
        self.assertNotIn("source-secret", str(preview))
        template = await self.app.template(data)
        self.job.update(ip=target_ip, template=template)
        restart, expected, warnings = await self.app.apply_template_settings(
            self.job, {**INFO, "model": "Anderes Plug-Modell"}
        )

        self.assertTrue(restart)
        self.assertEqual(target["PLUGS_UI"], source_ui)
        self.assertFalse(target["Switch"]["auto_off"])
        self.assertEqual(target["Switch"]["current_limit"], 10)
        self.assertIn("switch:0.current_limit", warnings[0])
        self.assertNotIn("source-secret", str(template))
        self.assertIn("plugs_ui.leds.mode", await self.app.verify_template_settings(target_ip, expected, warnings))
        target["PLUGS_UI"] = {"leds": {"mode": "switch"}}
        self.assertNotIn("plugs_ui.leds.mode", await self.app.verify_template_settings(target_ip, expected, warnings))
        self.assertTrue(any("plugs_ui.leds.mode" in warning for warning in warnings))

    async def test_discovery_retry(self):
        self.job.update(step="Discovery",ip="192.168.1.12")
        self.app.rpc=AsyncMock(side_effect=lambda ip,method,*args: CONFIG if method=="Shelly.GetConfig" else INFO)
        self.app.call=AsyncMock(return_value={"state":"unknown"})
        with patch("app.asyncio.sleep",new=AsyncMock()):
            await self.app.run(self.job)
            self.assertEqual(self.job["step"],"Discovery")
            self.app.call.return_value={"state":"on"}
            await self.app.run(self.job)
        self.assertEqual(self.job["step"],"Fertig")
        self.assertTrue(all(args.args[1] in ("Shelly.GetDeviceInfo","Shelly.GetConfig","Shelly.GetStatus","WiFi.SetConfig") for args in self.app.rpc.await_args_list))


if __name__=="__main__":
    unittest.main()
