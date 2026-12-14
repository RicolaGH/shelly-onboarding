import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"shelly_onboarding"))
import firmware as fw
import cover_plan as cp
from house import PLAN
from planner import planner_action
from test_house import SITE, FakeRepo


class Firmware(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.plan = deepcopy(SITE)
        self.plan.update(schema=3,numbers={},coverBase=cp.current({},"x"))
        self.plan["coverBase"]["customer"].update(version=1,fields={"maxtime_open":60,"maxtime_close":60})
        self.plan["devices"]["a"]=dict(family=cp.ROLLER,profile="cover",category="Rollo",
            room="k",name="Rollo",coverOverrides={"maxtime_open":45,"power_limit":None})
        self.repo=FakeRepo()
        self.repo.files[PLAN]=(self.plan,"r1")
        self.mac="abcdef012345"
        self.job=dict(position="a",house_scope="test/haus:main",step="Fertig",family=cp.ROLLER,
                      mac=self.mac,ip="192.168.1.2")
        self.c=MagicMock(options={"house_repo":"test/haus"},db={"jobs":{self.mac:self.job}})
        self.info=dict(id=cp.ROLLER+"-"+self.mac,profile="cover",model="model",ver="1")
        self.c.identify=AsyncMock(return_value=self.info)
        self.config={"cover:0":deepcopy(fw.SAMPLES[cp.ROLLER]),"wifi":{"password":"secret"}}
        self.c.rpc=AsyncMock(side_effect=lambda ip,m:{"Shelly.ListMethods":{"methods":["Cover.SetConfig"]},
                                                      "Shelly.GetConfig":self.config}[m])
        self.request=dict(position="a",revision="r1")

    async def test_examples(self):
        for family in cp.MODELS:
            for scenario in ("standard","update","readonly","error"):
                req=dict(example=family,scenario=scenario,apply=True)
                result=await planner_action(None,"simulate",req)
                states=[r["state"] for r in result["rows"]]
                self.assertTrue(result["simulation"])
                if scenario=="standard":
                    self.assertNotIn("Abweichung",states)
                    self.assertIn("Identisch",states)
                if scenario=="update":
                    self.assertIn("Fehlt",states)
                    self.assertTrue(result["delta"])
                    self.assertIn("demo_neu",str(result["unknown"]))
                if scenario=="readonly":
                    self.assertEqual(result["attempted"],0)
                    self.assertIn("Schreibmethode fehlt",states)
                if scenario=="error":
                    self.assertIn("Abweichung",states)

    async def test_overrides_and_isolation(self):
        orig=deepcopy(self.plan)
        r=await planner_action(None,"simulate",dict(self.request,plan=self.plan,scenario="standard",apply=True))
        self.assertEqual([x["actual"] for x in r["rows"][:2]],[45,60])
        self.assertEqual(r["attempted"],2)
        self.assertEqual(orig,self.plan)

    def test_dim_and_time(self):
        family="shellyprodm2pm"
        _,wanted=fw.target(fw.example(family),"demo")
        report,changes,_=fw.compare(family,wanted,{"light:0":{"night_mode":{"active_between":["23:0","5:00"]}},
                                  "light:1":{"auto_off":False}},["Light.SetConfig"])
        self.assertEqual(changes,{"light:1":{"auto_off":True}})
        self.assertIn("Identisch",[r["state"] for r in report["rows"]])

    def test_smoke_ha_only(self):
        r=fw.simulate(fw.example(cp.SMOKE),"demo","standard",True)
        self.assertEqual(r["attempted"],1)
        self.assertEqual(r["rows"][0]["actual"],"Flur")
        self.assertEqual(r["rows"][1]["state"],"Nur HA · Planung")

    async def test_read_only_and_firmware_delta(self):
        one=await fw.observe(self.c,self.repo,self.request)
        self.assertFalse(one["simulation"])
        self.assertNotIn("secret",str(one)+str(self.job))
        self.info["ver"]="2"
        self.config["cover:0"].pop("power_limit")
        self.config["cover:0"].update(maxtime_open=True,new_option="secret")
        two=await fw.observe(self.c,self.repo,self.request)
        self.assertEqual(two["baseline"],"1")
        self.assertEqual(len(two["delta"]),3)
        self.assertNotIn("secret",str(two)+str(self.job))
        self.assertEqual(two["rows"][0]["state"],"Format prüfen")
        self.assertEqual(self.repo.writes,0)

    async def test_wrong_site_or_revision(self):
        for field,value in (("revision","other"),("position","other")):
            with self.assertRaises(ValueError):
                await fw.observe(self.c,self.repo,dict(self.request,**{field:value}))
        self.c.rpc.assert_not_called()

    async def test_profile_and_firmware_change(self):
        self.c.identify.side_effect=[self.info,dict(self.info,ver="2"),dict(self.info,profile="switch")]
        for _ in range(2):
            with self.assertRaises(ValueError):
                await fw.observe(self.c,self.repo,self.request)
        self.c.save.assert_not_called()
