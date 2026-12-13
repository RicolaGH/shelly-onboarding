"""Simulated paired controllers, no network hardware or GitHub credentials."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"shelly_onboarding"))
from app import Assistant
from device_access import Denied
from site_secret import Vault,seal

MAC="aabbccddeeff"
SITE="example/home:main"
PUBLIC="simulated-test-passphrase"
NEXT="simulated-other-password"


class Access(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        opts=dict(house_repo="Example/Home",house_branch="main",ssid="",broker="",tls="",mqtt_user="")
        (self.root/"options.json").write_text(json.dumps(opts))
        with patch.dict(os.environ,SUPERVISOR_TOKEN="mock"):
            self.c=Assistant(self.root)
        self.id="shelly2pmg4-"+MAC
        self.job=dict(house_scope="Example/Home:main",family="shelly2pmg4",mac=MAC,
                      ip="192.168.1.9",plan={},step="Geräteschutz",secure_on_finish=True)
        self.c.db["jobs"][MAC]=self.job
        self.secret=None
        self.writes=0
        self.methods=["Shelly.SetAuth"]
        self.lost=False
        self.c.rpc=self.rpc
        self.vault=self.c.vault
        self.vault.accept(seal(self.vault.begin(),SITE,dict(version=1,password=PUBLIC)))

    def hash(self,password):
        return hashlib.sha256(f"admin:{self.id}:{password}".encode()).hexdigest()

    async def rpc(self,ip,method,params=None,auth=False):
        if method=="Shelly.GetDeviceInfo":
            return dict(id=self.id,mac=MAC,ver="test",auth_en=self.secret is not None)
        if self.secret and (not auth or self.hash(auth)!=self.secret):
            raise Denied()
        if method=="Shelly.GetConfig":
            return {"sys":{}}
        if method=="Shelly.ListMethods":
            return {"methods":self.methods}
        if method=="Shelly.SetAuth":
            self.assertEqual(params["user"],"admin")
            self.assertEqual(params["realm"],self.id)
            self.secret=params["ha1"]
            self.writes+=1
            if self.lost:
                raise TimeoutError
            return {}
        raise AssertionError(method)

    async def test_vault_recovery_and_replay(self):
        loaded=Vault(self.root,SITE)
        self.assertEqual(loaded.record["password"],PUBLIC)
        self.assertNotIn(PUBLIC.encode(),loaded.path.read_bytes())
        self.assertFalse(Vault(self.root,"elsewhere/home:main").record)
        code=loaded.begin()
        with self.assertRaises(ValueError):
            seal(code,"elsewhere/home:main",dict(version=2,password=NEXT))
        package=seal(code,SITE,dict(version=2,password=NEXT,previous=PUBLIC))
        loaded.accept(package)
        with self.assertRaises(ValueError):
            loaded.accept(package)
        with self.assertRaises(ValueError):
            loaded.accept(seal(loaded.begin(),SITE,dict(version=1,password=PUBLIC)))
        with patch("site_secret.monotonic",return_value=10**14),self.assertRaises(ValueError):
            loaded.accept(package)

    async def test_finish_and_no_leaks(self):
        await self.c.run(self.job)
        self.assertEqual(self.job["step"],"Fertig")
        self.assertEqual(self.job["security"],"Geschützt")
        self.assertEqual(self.secret,self.hash(PUBLIC))
        state=await self.c.action("state",{})
        for string in [self.secret,PUBLIC]:
            self.assertNotIn(string,json.dumps(state))
            self.assertNotIn(string,self.c.path.read_text())

    async def test_interruption_after_write(self):
        self.lost=True
        await self.c.run(self.job)
        self.assertEqual(self.job["step"],"Geräteschutz")
        await self.c.run(self.job)
        self.assertEqual(self.job["step"],"Fertig")
        self.assertEqual(self.writes,1)

    async def test_existing_auth_and_rotation(self):
        self.secret=self.hash(PUBLIC)
        await self.c.run(self.job)
        self.assertEqual(self.writes,0)
        self.vault.accept(seal(self.vault.begin(),SITE,dict(version=2,password=NEXT,previous=PUBLIC)))
        with self.assertRaises(Denied):
            await self.c.action("security-check",dict(mac=MAC))
        with self.assertRaises(ValueError):
            await self.c.action("security-apply",dict(mac=MAC,rotate=True))
        self.assertEqual(self.writes,0)
        await self.c.action("security-apply",dict(mac=MAC,rotate=True,confirmed=True))
        self.assertEqual(self.secret,self.hash(NEXT))
        self.assertEqual(self.job["security_version"],2)

    async def test_missing_capability_and_site(self):
        self.methods=[]
        await self.c.run(self.job)
        self.assertEqual(self.job["step"],"Geräteschutz")
        self.job["house_scope"]="other/home:main"
        with self.assertRaises(ValueError):
            await self.c.action("security-apply",dict(mac=MAC,confirmed=True))
        self.assertEqual(self.writes,0)

    async def test_existing_password_preserved(self):
        self.secret=self.hash(NEXT)
        await self.c.run(self.job)
        self.assertEqual(self.job["security"],"Abweichend")
        self.assertEqual(self.writes,0)
        await self.c.action("security-apply",dict(mac=MAC,confirmed=True,current=NEXT))
        self.assertEqual(self.writes,1)
        self.assertNotIn(NEXT,self.c.path.read_text())

    async def test_http_digest_readback(self):
        import aiohttp
        from aiohttp import web
        from aiohttp.test_utils import TestServer
        from urllib.request import parse_http_list, parse_keqv_list
        import device_access
        realm=self.id
        def sha(text):
            return hashlib.sha256(text.encode()).hexdigest()
        async def rpc(request):
            body=await request.json()
            self.assertEqual(body["method"],"Shelly.GetConfig")
            auth=request.headers.get("Authorization","")
            if auth:
                params=parse_keqv_list(parse_http_list(auth.removeprefix("Digest ")))
                self.assertEqual(params["username"],"admin")
                self.assertEqual(params["uri"],"/rpc")
                expected=sha(":".join([self.hash(PUBLIC),"testnonce",params["nc"],params["cnonce"],
                                       "auth",sha("POST:/rpc")]))
                if params["response"]==expected:
                    return web.json_response({"result":{"sys":{}}})
            return web.Response(status=401,headers={"WWW-Authenticate":
                f'Digest realm="{realm}", nonce="testnonce", algorithm=SHA-256, qop="auth"'})
        app=web.Application()
        app.router.add_post("/rpc",rpc)
        del self.c.rpc
        async with TestServer(app) as srv, aiohttp.ClientSession() as self.c.http:
            with patch("app.local_ip",return_value=f"127.0.0.1:{srv.port}"):
                await device_access.verify(self.c,"192.168.1.9",PUBLIC)
                with self.assertRaises(Denied):
                    await device_access.verify(self.c,"192.168.1.9",NEXT)
                await self.c.rpc("192.168.1.9","Shelly.GetConfig")
