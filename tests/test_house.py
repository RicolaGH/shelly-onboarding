import asyncio
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shelly_onboarding"))
import house
import housesync
from planner import planner_action
from test_app import INFO, MAC, PLAN as LOCAL
from app import Assistant

SITE = {"schema": 1, "site": "Musterhaus", "rooms": {
    "k": {"floor": "EG", "name": "Küche", "area": "kueche"},
    "w": {"floor": "EG", "name": "Wohnen", "area": "wz"}}, "devices": {
    "fenster": {"name": "Fenster", "room": "k", "category": "Licht", "family": "plug", "led": "off"}}}


class FakeRepo:
    def __init__(self):
        self.base, self.branch = "test/haus", "main"
        self.files = {house.PLAN: (deepcopy(SITE), "r1")}
        self.check = AsyncMock()
        self.writes = 0

    async def read(self, path, default):
        return deepcopy(self.files.get(path, (default, "")))

    async def write(self, path, data, sha, msg):
        if sha != self.files.get(path, (None, ""))[1]:
            raise ValueError("Konflikt")
        self.writes += 1
        revision = str(self.writes)
        self.files[path] = deepcopy(data), revision
        return revision


class House(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repo = FakeRepo()
        c = self.c = Assistant.__new__(Assistant)
        c.options = {"house_repo": "test/haus", "mqtt_user": "test", "tls": "off", "broker": "broker:1883",
                     "ssid": "IoT", "wifi_password": "local"}
        c.task = None
        c.db = {"jobs": {}, "mqtt_locations": {}}
        c.registry_identifiers = set()
        c.inventory = AsyncMock(return_value={"sources": [], "areas": [{"area_id": "kueche"}]})
        c.save = MagicMock()
        c.rpc = AsyncMock(return_value=INFO)
        c.run = AsyncMock()

    def test_validate_modes_channels_and_secrets(self):
        p = deepcopy(SITE)
        p["devices"]["dimmer"] = dict(family="shellyprodm2pm", category="Licht", name="Dimmer", room="k",
                                      channels=[dict(name="Tisch", room="k"), dict(name="Sofa", room="w")])
        house.validate(p)
        snap = house.snapshot(p, "dimmer")
        self.assertEqual(snap["areas"], {"light:0": "kueche", "light:1": "wz"})
        for device in [dict(p["devices"]["fenster"]), dict(p["devices"]["fenster"], password="secret"),
                       dict(p["devices"]["fenster"], family="shelly2pmg4", profile="invalid")]:
            p["devices"]["bad"] = device
            with self.assertRaises(ValueError):
                house.validate(p)

    async def test_publish_compare_and_swap(self):
        p = deepcopy(SITE)
        result = await planner_action(self.repo, "publish", {"plan": p, "revision": "r1"})
        self.assertTrue(result["revision"])
        with self.assertRaises(ValueError):
            await planner_action(self.repo, "publish", {"plan": p, "revision": "r1"})

    async def test_start_pin_retry_and_inventory(self):
        with patch("housesync.repository", return_value=self.repo):
            await housesync.sync(self.c)
            opts = await self.c.action("plan-options", {"family": "plug"})
            self.assertEqual(list(opts["positions"]), ["fenster"])
            req = dict(ip="192.168.1.4", expected=MAC, position="fenster", revision="r1")
            with self.assertRaises(ValueError):
                await self.c.action("start", dict(req, revision="old"))
            await self.c.action("start", req)
            await self.c.task
            job = self.c.db["jobs"][MAC]
            self.assertEqual(job["plan"]["topic"], "shellies/EG/Kueche/Licht/Fenster")
            self.assertFalse(housesync.available(self.c, "plug"))
            job.update(step="Fertig", applied=house.digest(job["desired"]))
            with patch.object(self.repo, "write", side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    await housesync.sync(self.c)
            await housesync.sync(self.c)
            await housesync.sync(self.c)
            self.assertEqual(self.repo.writes, 1)
            self.assertEqual(self.c.run.await_count, 1)
            stock, _ = await self.repo.read(house.STOCK, {})
            self.assertEqual(stock[MAC]["revision"], "r1")
            self.assertNotIn("ssid", stock[MAC])
            p = deepcopy(SITE)
            p["devices"]["fenster"]["name"] = "Anders"
            with self.assertRaises(ValueError):
                await planner_action(self.repo, "publish", {"plan": p, "revision": "r1"})

    async def test_extra_and_registry_candidate(self):
        self.c.db["jobs"][MAC] = dict(mac=MAC, plan=LOCAL, step="Fertig", family="plug", house_scope="test/haus:main")
        self.c.inventory.return_value["sources"] = [dict(name="Bad", model="Plus Smoke", identifiers=[],
              macs=["112233445566"], entities=["binary_sensor.rauch"], area="bad")]
        with patch("housesync.repository", return_value=self.repo):
            await housesync.sync(self.c)
            await housesync.sync(self.c)
        stock = self.repo.files[house.STOCK][0]
        self.assertEqual(stock[MAC]["position"], "")
        self.assertEqual(stock["112233445566"]["origin"], "ha_registry")
        self.assertEqual(self.repo.writes, 1)

    async def test_unavailable_private_repo_never_written(self):
        self.repo.check.side_effect = ValueError("privates Repository erforderlich")
        with self.assertRaises(ValueError):
            await planner_action(self.repo, "publish", {"plan": SITE, "revision": "r1"})
        self.assertEqual(self.repo.writes, 0)
        self.assertTrue((await planner_action(self.repo, "preview", {"plan": SITE}))["previews"])

    async def test_readback_uses_target_and_detects_led_drift(self):
        target = house.snapshot(SITE, "fenster")
        job = dict(plan=dict(LOCAL, broker="broker:1883", tls="off"), desired=target, ip="192.168.1.2")
        config = {"sys": {"device": {"name": "Fenster"}}, "switch:0": {"initial_state": "off"},
                  "mqtt": {"topic_prefix": target["fields"]["topic"], "server": "broker:1883", "user": LOCAL["user"]},
                  "plugs_ui": {}}
        self.c.rpc.return_value = {"leds": {"mode": "switch"}}
        await housesync.verify(self.c, job, config)
        self.assertEqual(job["differences"], {"led": {"soll": "off", "ist": "switch"}})
        self.c.rpc.return_value = {"leds": {"mode": "off"}}
        await housesync.verify(self.c, job, config)
        self.assertFalse(job["differences"])

    async def test_publish_http_and_authentication(self):
        import os
        from aiohttp import BasicAuth
        from aiohttp.test_utils import TestServer, TestClient
        from planner import server
        with patch.dict(os.environ, HOUSE_PASSWORD="test-only-password", HOUSE_REPO="test/haus", HOUSE_TOKEN="test"), patch("planner.Repository", return_value=self.repo):
            async with TestClient(TestServer(server())) as client:
                self.assertEqual((await client.get("/")).status, 401)
                headers = {"Authorization": BasicAuth("planer", "test-only-password").encode()}
                self.assertIn("Hausplan", await (await client.get("/", headers=headers)).text())
                self.assertEqual((await client.post("/api/house-load", headers=headers, json={})).status, 403)
                headers["X-Onboarding"] = "1"
                loaded = await (await client.post("/api/house-load", headers=headers, json={})).json()
                self.assertEqual(loaded["plan"], SITE)
                p = deepcopy(SITE)
                p["rooms"]["og"] = dict(floor="OG", name="Kind")
                p["devices"]["stern"] = dict(name="Stern", family="plug", room="og", category="Licht")
                resp = await client.post("/api/house-publish", headers=headers, json=dict(plan=p, revision=loaded["revision"]))
                self.assertEqual((await resp.json())["previews"]["stern"], "shellies/OG/Kind/Licht/Stern")

    async def test_ingress_first_room(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from app import create_app

        @web.middleware
        async def supervisor(request, handler):
            return await handler(request.clone(remote="172.30.32.2"))

        self.repo.files.clear()
        self.c.lock = asyncio.Lock()
        app = create_app(self.c)
        app.cleanup_ctx.clear()  # No radio or background jobs in this test.
        app.middlewares.insert(0, supervisor)
        with patch("housesync.repository", return_value=self.repo):
            async with TestClient(TestServer(app)) as client:
                async def call(action, **data):
                    response = await client.post("/api/house-" + action, json=data,
                                                 headers={"X-Onboarding": "1"})
                    body = await response.json()
                    self.assertEqual(response.status, 200, body)
                    return body

                loaded = await call("load")
                self.assertTrue(loaded["liveRead"])
                report=await call("simulate",example="shelly2pmg4",scenario="standard",apply=True)
                self.assertEqual(report["attempted"],5)
                self.c.rpc.assert_not_called()
                plan = loaded["plan"]
                self.assertEqual(plan, house.EMPTY)
                plan["site"] = "Musterhaus"
                room = "raum-5c359359-626e-49ff-aa5d-f1bea88977d4"
                plan["rooms"][room] = dict(floor="EG", name="Küche", area="")
                saved = await call("publish", plan=plan, revision=loaded["revision"])
                self.assertEqual((await call("load"))["plan"], plan)
                plan["devices"]["stecker"] = dict(name="Test", family="plug", room=room, category="Licht")
                self.assertIn("stecker", (await call("preview", plan=plan))["previews"])
                await call("publish", plan=plan, revision=saved["revision"])
                self.assertEqual((await call("load"))["plan"], plan)


    def test_planner_floor_format_and_cover_target(self):
        plan = deepcopy(SITE)
        plan["rooms"]["k"].update(floor="Erdgeschoss", name="Gästebad")
        device = plan["devices"]["fenster"] = dict(
            name="Rollo_Gästebad", family="shelly2pmg4", category="Rollo",
            profile="cover", room="k", channels=[dict(name="Rollo_Gästebad", room="w")])
        self.assertEqual(house.effective(plan, device)["topic"], "shellies/EG/Gaestebad/Rollo/RolloGaestebad")
        device["full_floor"] = True
        snap = house.snapshot(house.validate(plan), "fenster")
        self.assertEqual(snap["fields"]["topic"], "shellies/Erdgeschoss/Gaestebad/Rollo/RolloGaestebad")
        self.assertEqual(snap["areas"], {"cover:0": "wz"})
        device["topic"] = "shellies/EG/Bestand"
        self.assertEqual(house.effective(plan, device)["topic"], device["topic"])

    async def test_planner_catalog_and_binding_guard(self):
        state = await planner_action(self.repo, "load", {})
        self.assertEqual(set(state["catalog"]),set(state["models"]))
        self.assertEqual(state["catalog"]["shelly2pmg4"]["manufacturer"],"Shelly")
        self.assertIn("cover",state["catalog"]["shelly2pmg4"]["features"])
        self.assertNotIn("catalog",state["plan"])
        self.repo.files[house.STOCK] = ({MAC:dict(position="fenster",family="plug",
            topic=house.snapshot(SITE, "fenster")["fields"]["topic"])},"s")
        draft = deepcopy(SITE)
        del draft["devices"]["fenster"]
        with self.assertRaisesRegex(ValueError, "Gebundene Position"):
            await planner_action(self.repo,"publish",dict(plan=draft,revision="r1"))
        self.assertEqual(self.repo.writes,0)

    async def test_series_rejects_all_on_conflict(self):
        batch = deepcopy(SITE)
        for key in ("first","second"):
            batch["devices"][key] = dict(family="shelly2pmg4",name="Rollo Küche",
                profile="cover",category="Rollo",room="k",full_floor=True)
        with self.assertRaisesRegex(ValueError,"MQTT-Prefix"):
            await planner_action(self.repo,"publish",dict(plan=batch, revision="r1"))
        self.assertEqual(self.repo.writes,0)
        batch["devices"]["second"]["name"]="Rollo Küche 2"
        result = await planner_action(self.repo,"preview",dict(plan=batch))
        self.assertEqual(len(set(result["previews"].values())),3)
        self.assertEqual(self.repo.writes,0)

    async def test_functional_suffixes_and_legacy_positions(self):
        plan = deepcopy(SITE)
        plan["rooms"]["w"].update(floor="Erdgeschoss", name="Wohnküche")
        names = {"one":"Rollo_Wohnküche", "two":"Rollo_Wohnküche_2",
                 "east":"Rollo_Wohnküche_Süd_links", "door":"Rollo_Wohnküche_Terrasse"}
        for k, name in names.items():
            plan["devices"][k] = dict(family="shelly2pmg4", name=name, room="w",
                                      profile="cover", category="Rollo", full_floor=True)
        old = deepcopy(plan)
        result = await planner_action(self.repo, "preview", dict(plan=plan,functional=list(names)))
        self.assertEqual(plan, old)
        self.assertEqual(result["previews"]["fenster"],house.effective(plan,plan["devices"]["fenster"])["topic"])
        for k, suffix in zip(names,("1","2","SuedLinks","Terrasse")):
            prefix = "shellies/Erdgeschoss/Wohnkueche/Rollo/"+suffix
            self.assertEqual(result["previews"][k],prefix)
            plan["devices"][k]["topic"] = prefix
        published = await planner_action(self.repo, "publish", dict(plan=plan, revision="r1"))
        self.assertEqual(result["previews"],published["previews"])

    async def test_suffix_collision_and_bound_topic(self):
        plan = deepcopy(SITE)
        for k, name in [("a","Rollo_Küche_links"),("b","Rollo_Küche_Links")]:
            plan["devices"][k] = dict(family="shelly2pmg4", name=name, room="k",
                                      profile="cover", category="Rollo")
        with self.assertRaisesRegex(ValueError,"MQTT-Prefix"):
            await planner_action(self.repo,"preview",dict(plan=plan,functional=["a","b"]))
        plan = deepcopy(SITE)
        item = plan["devices"]["fenster"]
        old = house.effective(plan,item)["topic"]
        self.repo.files[house.STOCK] = ({MAC:dict(position="fenster",family="plug",topic=old)},"s")
        item["topic"]="shellies/EG/Kueche/Licht/1"
        with self.assertRaisesRegex(ValueError,"Festen MQTT"):
            await planner_action(self.repo,"preview",dict(plan=plan,functional=["fenster"]))
        with self.assertRaisesRegex(ValueError,"Gebundene Position"):
            await planner_action(self.repo,"publish",dict(plan=plan,revision="r1"))
        self.assertEqual(self.repo.writes,0)


class PlanningV2(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repo = FakeRepo()
        self.plan = deepcopy(SITE)
        self.plan.update(schema=2, numbers={"P":1,"D":3})
        self.devices = self.plan["devices"]
        self.devices["plug1"] = dict(family="plug", room="k", name="Stern", category="Licht",
                                     mobile=True, code="P001")
        for i in range(1,4):
            self.devices["screen"+str(i)] = dict(family="display", room="", name="Display "+str(i),
                                                code=f"D{i:02d}", category="Bedienung")

    async def publish(self, rev="r1"):
        return await planner_action(self.repo, "publish", dict(plan=self.plan, revision=rev))

    async def test_capability_and_old_snapshot(self):
        old = house.digest(house.snapshot(SITE, "fenster"))
        with self.assertRaisesRegex(ValueError, "HA-App"):
            await self.publish()
        self.assertEqual(self.repo.writes, 0)
        with patch("housesync.repository",return_value=self.repo):
            await housesync.announce(None)
            await housesync.announce(None)
        self.assertEqual(self.repo.writes, 1)
        await self.publish()
        loaded = await planner_action(self.repo,"load",{})
        self.assertEqual(loaded["hashes"]["fenster"],old)
        self.assertEqual(set(loaded["hashes"]),{"fenster","plug1"})
        self.assertEqual(len(loaded["plan"]["devices"]),5)

    async def test_mobile_move_and_reuse(self):
        self.repo.files[house.COMPAT] = ({"schemas":[1,2]}, "c")
        first = await self.publish()
        prefix = "shellies/Mobil/Plug/P001"
        self.assertEqual(first["previews"]["plug1"], prefix)
        self.devices["plug1"].update(room="w",name="Lampe")
        move = await self.publish(first["revision"])
        self.assertEqual(move["previews"]["plug1"], prefix)
        self.assertEqual(house.snapshot(self.plan,"plug1")["fields"]["area"],"wz")
        removed = self.devices.pop("plug1")
        cleared = await self.publish(move["revision"])
        self.devices["new"] = removed
        with self.assertRaisesRegex(ValueError,"verwendet"):
            await self.publish(cleared["revision"])
        removed["code"]="P002"
        self.plan["numbers"]["P"]=2
        await self.publish(cleared["revision"])

    async def test_display_planning(self):
        screen = self.devices["screen2"]
        screen.update(family="display_xl",room="k",dashboard="dashboard-home/start",
                      targets=["k","w"],orientation="landscape",functions={"sensor":"manual"})
        result = await planner_action(self.repo,"preview",dict(plan=self.plan))
        self.assertEqual(result["previews"]["screen2"],"")
        with self.assertRaisesRegex(ValueError,"Planung"):
            house.snapshot(self.plan,"screen2")
        for patch_data in (dict(topic="topic"), dict(targets=["missing"]), dict(code="D01"),
                           dict(dashboard="https://host/?token=secret"),dict(functions={"command":"auto"})):
            self.devices["screen2"] = dict(screen,**patch_data)
            with self.assertRaises(ValueError):
                house.validate(self.plan)

    def test_mobile_collision_and_reassignment(self):
        old=deepcopy(self.plan)
        self.plan["numbers"]["P"]=2
        self.devices["plug1"]["code"]="P002"
        with self.assertRaises(ValueError):
            house.validate_transition(old,self.plan)
        self.devices["fenster"]["topic"]="shellies/Mobil/Plug/P002/test"
        with self.assertRaisesRegex(ValueError,"belegt"):
            house.validate(self.plan)

    def test_eleven_legacy_covers(self):
        rollers={f"r{i}":dict(family="shelly2pmg4",profile="cover",category="Rollo",
                              room="k",name=f"Rollo_{i}", full_floor=True) for i in range(11)}
        old=dict(deepcopy(SITE), devices=rollers)
        expected=[house.digest(house.snapshot(old,k)) for k in rollers]
        self.devices.update(rollers)
        house.validate(self.plan)
        self.assertEqual(expected,[house.digest(house.snapshot(self.plan,k)) for k in rollers])


class RollerSettings(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import cover_plan
        self.module=cover_plan
        self.repo=FakeRepo()
        self.plan=deepcopy(SITE)
        self.plan.update(schema=3,numbers={},coverBase=cover_plan.current({},"x"))
        for i in range(11):
            self.plan["devices"][str(i)]=dict(family="shelly2pmg4",profile="cover",
                                               category="Rollo",room="k",name=f"Rollo_{i}")
        self.base=self.plan["coverBase"]
        self.base["global"].update(version=1,fields={"maxtime_open":45,"power_limit":100,
                                                "obstruction_detection.enable":True})

    def test_inheritance_and_no_hardware_changes(self):
        key="10"
        before=house.digest(house.snapshot(self.plan,key))
        d=self.plan["devices"][key]
        d["coverOverrides"]={"maxtime_open":42,"power_limit":None,"obstruction_detection.enable":False}
        self.base["customer"].update(version=1,fields={"maxtime_open":40,"obstruction_detection.power_thr":0})
        values=self.module.resolve(house.validate(self.plan))
        self.assertEqual(sum(v["maxtime_open"]==40 for v in values.values()),10)
        self.assertIs(values[key]["obstruction_detection.enable"],False)
        self.assertIsNone(values[key]["power_limit"])
        self.assertEqual(values[key]["obstruction_detection.power_thr"],0)
        self.assertEqual(values[key]["maxtime_open"],42)
        self.assertEqual(before,house.digest(house.snapshot(self.plan,key)))
        del d["coverOverrides"]
        self.assertEqual(sum(v["maxtime_open"]==40 for v in self.module.resolve(self.plan).values()),11)

    def test_invalid_inputs(self):
        for fields in ({"maxtime_open":0},{"maxtime_close":301},{"power_limit":-1},{"power_limit":True},
                       {"obstruction_detection.enable":1},{"obstruction_detection.direction":"up"},
                       {"obstruction_detection.action":"run"},{"obstruction_detection.holdoff":float("nan")},
                       {"rpc":"dropped"}):
            with self.assertRaises(ValueError):
                self.module.validate_fields(fields)
        self.plan["devices"]["fenster"]["coverOverrides"]={"maxtime_open":5}
        with self.assertRaises(ValueError):
            house.validate(self.plan)

    async def test_release_and_compatibility(self):
        self.repo.files[house.COMPAT]=({"schemas":[1,2]},"old")
        with self.assertRaisesRegex(ValueError,"HA-App"):
            await planner_action(self.repo,"publish",dict(plan=self.plan,revision="r1"))
        with patch("housesync.repository",return_value=self.repo):
            await housesync.announce(None)
        await planner_action(self.repo,"publish",dict(plan=self.plan,revision="r1"))
        stored,_=self.repo.files[house.PLAN]
        house.validate(stored)
        self.assertEqual(len(stored["coverValues"]),11)
        self.base["global"]["fields"]["maxtime_open"]=60
        self.assertEqual(stored["coverValues"]["0"]["maxtime_open"],45)
        loaded=await planner_action(self.repo,"load",{})
        self.assertNotIn("coverValues",loaded["plan"])
        stored["coverValues"]["0"]["maxtime_open"]=2
        with self.assertRaises(ValueError):
            house.validate(stored)


class MultiSettings(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import cover_plan as profiles
        self.profiles = profiles
        self.plan = deepcopy(SITE)
        self.plan.update(schema=4, numbers={}, coverBase=profiles.current({}, "a"), technicalBases={})
        for i, family in enumerate(list(profiles.MODELS)[1:]):
            self.plan["technicalBases"][family] = profiles.current({}, "a", family)
            self.plan["devices"][str(i)] = dict(family=family, category="Sicherheit" if i==2 else "Licht",
                                                name="Test"+str(i),room="k")
        self.base = self.plan["technicalBases"]["shellyprodm2pm"]
        self.values = self.profiles.resolve_extra

    def test_dim_channels_independent(self):
        old = house.snapshot(self.plan,"1")
        self.base["global"]["fields"] = {"light:0.auto_off": True, "light:1.auto_off": True,
                                         "light:0.night_mode.active_between":"22:00-06:00"}
        self.base["customer"]["fields"] = {"light:1.auto_off": False, "light:0.transition_duration":0}
        self.plan["devices"]["1"]["technicalOverrides"] = {"light:0.auto_off": None}
        result = self.values(house.validate(self.plan))
        self.assertIsNone(result["1"]["light:0.auto_off"])
        self.assertIs(result["1"]["light:1.auto_off"],False)
        self.assertEqual(result["1"]["light:0.transition_duration"],0)
        self.assertFalse(result["0"])
        self.assertEqual(old,house.snapshot(self.plan,"1"))

    def test_invalid_model_fields(self):
        for family, fields in [
            ("shellyprodm1pm",{"light:1.auto_off":True}),
            ("shellyprodm2pm",{"light:0.night_mode.active_between":"24:00-02:00"}),
            ("shellyprodm2pm",{"light:0.night_mode.brightness":101}),
            ("shellyprodm2pm",{"light:0.button_fade_rate":True}),
            ("shellyplussmoke",{"ha_expiry":23}),("shellyplussmoke",{"mute":True}),
            ("shelly2pmg4",{"light:0.power_limit":20})]:
            with self.assertRaises(ValueError):
                self.profiles.validate_fields(fields,family)

    async def test_publish_v4(self):
        repo=FakeRepo()
        repo.files[house.COMPAT]=({"schemas":[1,2,3]},"prior")
        self.plan["devices"]["2"].update(smoke_expiry=72,technicalOverrides={"ha_expiry":96,"sensor_name":"room"})
        self.assertEqual(house.snapshot(self.plan,"2")["fields"]["smoke_expiry"],72)
        with self.assertRaisesRegex(ValueError,"HA-App"):
            await planner_action(repo,"publish",dict(plan=self.plan,revision="r1"))
        with patch("housesync.repository",return_value=repo):
            await housesync.announce(None)
        await planner_action(repo,"publish",dict(plan=self.plan,revision="r1"))
        stored = house.validate(repo.files[house.PLAN][0])
        self.assertEqual(stored["technicalValues"]["2"],{"ha_expiry":96,"sensor_name":"Küche"})
        self.assertEqual((await planner_action(repo,"load",{}))["plan"],self.plan)
        stored["technicalValues"]["2"]["ha_expiry"]=48
        with self.assertRaises(ValueError):
            house.validate(stored)
