import sys
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0,str(Path(__file__).parent))
from service import create, authorize, SiteRepo
from registry_store import Directory
from house import PLAN, STOCK
from aiohttp import web
from unittest.mock import AsyncMock

PW = "only-used-in-unit-tests"
ORIGIN = "http://127.0.0.1:8410"


class Fake:
    def __init__(self, http, item):
        self.base = item["repo"]
        self.branch = item["branch"]
        self.github_id = self.base.lower()

    async def check(self):
        if self.base.endswith("/public"):
            raise ValueError("Nur private Repositories sind zulässig.")

    async def read(self, path, default):
        return deepcopy(self.store.get((self.base,path), (default,"")))

    async def write(self, path, body, sha, message):
        _, old = await self.read(path, {})
        if sha != old:
            raise ValueError("Konflikt")
        self.store[self.base,path] = deepcopy(body), old+"x"
        return old+"x"


class ServiceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/"test.db"
        Fake.store = {}
        self.directory = Directory(self.path, PW)
        self.client = TestClient(TestServer(create(self.directory, ORIGIN, Fake)))
        await self.client.start_server()
        self.headers = {"Origin":ORIGIN,"Host":"127.0.0.1:8410","X-Onboarding":"1"}

    async def asyncTearDown(self):
        await self.client.close()
        self.directory.db.close()
        self.tmp.cleanup()

    async def post(self,path,body=None,status=200):
        response = await self.client.post(path,json=body or {},headers=self.headers)
        data = await response.json()
        self.assertEqual(response.status,status,data)
        return data

    async def login(self):
        await self.post("/api/login",{"password":PW})

    async def add(self,number,repo):
        c = await self.post("/api/customer",dict(number=number,name="Familie "+number))
        payload = dict(customer=c["id"],repo=repo,branch="main",token="private_TEST_token",name="Haus "+number)
        site = await self.post("/api/site",payload)
        return "/sites/"+site["id"]+"/",payload

    async def test_access(self):
        await self.post("/api/list",status=401)
        with self.assertRaises(web.HTTPForbidden):
            authorize("customer","load","someone-else")
        await self.login()
        for bad in [{"Origin":"https://other.invalid"},{"Host":"other.invalid"},{"X-Onboarding":"0"}]:
            r = await self.client.post("/api/list",headers={**self.headers,**bad},json={})
            self.assertEqual(r.status,403)
        await self.post("/sites/invalid/api/house-load",status=404)
        await self.post("/api/logout")
        await self.post("/api/list",status=401)

    async def test_separation_and_existing_plan(self):
        await self.login()
        original = dict(schema=1,site="Bestand",rooms={"r":dict(floor="Erdgeschoss",name="Gästebad")},
            devices={"d":dict(family="shelly2pmg4",category="Rollo",profile="cover",name="Rollo_Gästebad",room="r",full_floor=True)})
        Fake.store["test/a",PLAN] = original,"old"
        a,config = await self.add("A","test/a")
        b,other = await self.add("B","test/b")
        self.assertEqual(len(Fake.store),1)
        self.assertEqual((await self.post(a+"api/house-summary"))["planned"],1)
        self.assertEqual((await self.post(b+"api/house-summary"))["planned"],0)
        self.assertNotIn(config["token"],str(await self.post("/api/list")))
        self.assertNotIn(config["token"].encode(),self.path.read_bytes())
        page = await (await self.client.get(a,headers=self.headers)).text()
        self.assertIn("Geräte simulieren",page)
        result=await self.post(a+"api/house-simulate",dict(example="shellyprodm2pm",scenario="standard",apply=True))
        self.assertEqual(result["attempted"],4)
        self.assertTrue(result["simulation"])
        self.assertIn("Familie A",page)
        self.assertNotIn("Familie B",page)
        self.assertNotIn("localStorage",page)
        self.assertNotIn(config["token"],page)
        load = await self.post(a+"api/house-load")
        self.assertEqual(load["plan"],original)
        self.assertNotEqual(load["scope"], (await self.post(b+"api/house-load"))["scope"])
        load["plan"]["site"]="Changed"
        await self.post(a+"api/house-publish",{**load,"repo":"test/b","customer":other["customer"]})
        self.assertNotIn(("test/b",PLAN),Fake.store)
        await self.post(a+"api/house-publish",load,400)
        await self.post("/api/site",{**other,"repo":"TEST/A","branch":"other"},400)
        await self.post("/api/site",{**other,"repo":"test/public"},400)
        await self.post("/api/site",{**other,"repo":"test/c"})
        with self.assertRaises(ValueError):
            Directory(self.path,"other-password-for-test")
        reopened=Directory(self.path,PW)
        self.assertEqual(len(reopened.read()["sites"]),3)
        reopened.db.close()

    async def test_identity_change(self):
        repo=SiteRepo(None,dict(repo="test/a",token="test",branch="main",github_id=42))
        for meta in ({"private":True,"id":43},{"private":False,"id":42}):
            repo.request=AsyncMock(return_value=meta)
            with self.assertRaises(ValueError):
                await repo.check()

    async def test_templates_cross_sites_without_customer_fields(self):
        await self.login()
        a,_ = await self.add("A","test/a")
        b,_ = await self.add("B","test/b")
        loaded = await self.post(a+"api/house-load")
        source = dict(family="shelly2pmg4", category="Rollo", profile="cover",
                      name="Customer A", room="room-a", topic="private/a", token="secret",
                      channels=[dict(room="room-b", name="private")])
        payload = dict(name="Standard", settings=source, version=loaded["templateVersion"])
        await self.post("/api/template",payload)
        other = await self.post(b+"api/house-load")
        self.assertEqual(other["templates"],{"Standard":dict(family="shelly2pmg4",category="Rollo",profile="cover")})
        self.assertFalse(Fake.store)
        await self.post("/api/template",dict(payload,remove=True),400)
        await self.post("/api/template",dict(name="Invalid",version=other["templateVersion"],
                         settings={"family":"unknown","category":"Rollo"}),400)
        result = await self.post("/api/template",dict(name="Standard",remove=True,version=other["templateVersion"]))
        self.assertEqual(result["templates"],{})
        self.assertFalse(Fake.store)

    async def test_standards_scoped_versioned_and_private(self):
        await self.login()
        a,config=await self.add("A","test/a")
        b,_=await self.add("B","test/b")
        state=await self.post("/api/list")
        g=dict(customer="",fields={"maxtime_open":45},version=state["sync"]["version"])
        saved=await self.post("/api/standards",g)
        await self.post("/api/standards",g,400)
        local=dict(customer=config["customer"],fields={"maxtime_open":None,"power_limit":0},
                   version=saved["version"])
        await self.post("/api/standards",dict(local,customer="missing"),400)
        await self.post("/api/standards",local)
        own=(await self.post(a+"api/house-load"))["centralBase"]
        other=(await self.post(b+"api/house-load"))["centralBase"]
        self.assertEqual(own["global"],other["global"])
        self.assertEqual(own["customer"]["fields"],local["fields"])
        self.assertEqual(other["customer"]["version"],0)
        self.assertNotIn(b"maxtime_open",self.path.read_bytes())
        self.assertFalse(Fake.store)

    async def test_model_standards_are_independent(self):
        await self.login()
        a,c = await self.add("A","test/a")
        b,_ = await self.add("B","test/b")
        state = await self.post("/api/list")
        version = state["sync"]["version"]
        for family,customer,fields in [
            ("shelly2pmg4","",{"maxtime_open":60}),
            ("shellyprodm2pm",c["customer"],{"light:1.auto_off":False}),
            ("shellyplussmoke","",{"ha_expiry":72})]:
            result=await self.post("/api/standards",dict(customer=customer,fields=fields,
                                                       version=version,family=family))
            version=result["version"]
        own=(await self.post(a+"api/house-load"))["centralBases"]
        other=(await self.post(b+"api/house-load"))["centralBases"]
        self.assertEqual(own["shelly2pmg4"]["global"]["fields"],{"maxtime_open":60})
        self.assertEqual(own["shellyprodm2pm"]["customer"]["version"],1)
        self.assertEqual(other["shellyprodm2pm"]["customer"]["version"],0)
        self.assertEqual(own["shellyprodm1pm"]["global"]["version"],0)
        self.assertEqual(other["shellyplussmoke"]["global"]["fields"],{"ha_expiry":72})
        self.assertFalse(Fake.store)

    async def test_password_handoff_and_reauthentication(self):
        import site_secret
        await self.login()
        a,c = await self.add("A","test/a")
        b,_ = await self.add("B","test/b")
        state = await self.post("/api/list")
        site=a.split("/")[2]
        route="/api/site-password"
        req=dict(site=site,master=PW,version=state["sync"]["version"])
        saved=await self.post(route,dict(req,operation="save"))
        req["version"]=saved["sync"]["version"]
        value=(await self.post(route,dict(req,operation="password")))["password"]
        self.assertNotIn(value, str(await self.post("/api/list")))
        self.assertNotIn(value, str(await self.post(a+"api/house-load")))
        self.assertNotIn(value.encode(), self.path.read_bytes())
        await self.post(route,dict(req,operation="save",password="test-replacement-password"),400)
        await self.post(route,dict(req,site=b.split("/")[2],operation="save",password=value),400)
        vault=site_secret.Vault(self.path.parent,"test/a:main")
        package=(await self.post(route,dict(req,operation="transfer",code=vault.begin())))["package"]
        self.assertNotIn(value,package)
        self.assertEqual(vault.accept(package),1)
        self.assertEqual(vault.record["password"],value)
        self.assertFalse(Fake.store)
        await self.post(route,dict(req,operation="password",master="wrong-password"),400)
        await self.post(route,dict(req,operation="password"),429)

    async def test_password_survives_backup_and_rotation(self):
        from registry_sync import restore
        await self.login()
        a,c=await self.add("A","test/a")
        state = await self.post("/api/list")
        site=a.split("/")[2]
        route="/api/site-password"
        req=dict(site=site,master=PW,version=state["sync"]["version"])
        for n in (1,2):
            saved=await self.post(route,dict(req,operation="save",replace=n==2,
                                              password=f"test-site-password-{n}"))
            req["version"]=saved["sync"]["version"]
        blob=await (await self.client.post("/api/backup",headers=self.headers,json={})).read()
        self.assertNotIn(b"test-site-password",blob)
        path=self.path.parent/"recovered.db"
        restore(path,PW,blob)
        db=Directory(path,PW)
        try:
            self.assertEqual(db.read()["shellyVault"][site],
                             dict(version=2,password="test-site-password-2",previous="test-site-password-1"))
        finally:
            db.db.close()
