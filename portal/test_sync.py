import asyncio
import base64
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0,str(Path(__file__).parent))
from service import create
from registry_store import Directory
from registry_sync import GitHubRegistry, Sync, restore, git_id
from test_service import PW, ORIGIN

CONFIG = dict(repo="example/registry", branch="main", token="not_a_real_token")


class MemoryRemote:
    blob = b""
    sha = ""
    count = 0
    identity = 123

    async def fetch(self):
        return self.blob,self.sha,self.identity

    async def push(self, content, previous):
        if previous != self.sha:
            raise ValueError("Konflikt")
        self.count += 1
        self.blob,self.sha = content,str(self.count)
        return self.sha


class SyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.a = self.open("a")
        self.remote = MemoryRemote()

    def open(self, name):
        d = Directory(self.root/name, PW)
        self.addCleanup(d.db.close)
        return Sync(d)

    def save(self,s,name):
        s.directory.save_customer(dict(name=name,number=name))

    async def test_old_local_directory_to_new_laptop(self):
        self.save(self.a,"Existing customer")
        await self.a.run(self.remote,CONFIG)
        self.assertNotIn(b"Existing customer",self.remote.blob)
        self.assertNotIn(CONFIG["token"].encode(),self.remote.blob)
        self.assertNotIn(CONFIG["token"].encode(),(self.root/"a").read_bytes())
        cfg=dict(CONFIG,github_id=123)
        restore(self.root/"b",PW,self.remote.blob,cfg,self.remote.sha)
        b=self.open("b")
        self.assertEqual(self.a.directory.read(),b.directory.read())
        self.save(b,"New customer")
        await b.run(self.remote)
        await self.a.run(self.remote)
        self.assertEqual(self.a.export(),b.export())
        self.assertEqual(self.remote.count,2)
        self.assertFalse(self.a.status()["dirty"])
        self.save(self.a,"Changed on A")
        self.save(b,"Changed on B")
        pending=b.export()
        await self.a.run(self.remote)
        with self.assertRaisesRegex(ValueError,"Konflikt"):
            await b.run(self.remote)
        self.assertEqual(b.export(),pending)
        self.assertTrue(b.status()["dirty"])
        self.assertEqual(self.remote.blob,self.a.export())

    async def test_encrypted_manual_backup(self):
        self.save(self.a,"Private customer")
        blob=self.a.export()
        for pw,content in [(PW,blob[:-8]),("bad password long enough",blob)]:
            with self.assertRaises(ValueError):
                restore(self.root/"new",pw,content)
            self.assertFalse((self.root/"new").exists())
        restore(self.root/"new",PW,blob)
        restored=self.open("new")
        self.assertEqual(blob,restored.export())
        self.assertIsNone(restored.config())
        with self.assertRaises(ValueError):
            restore(self.root/"new",PW,blob)

    async def test_deleted_tampered_or_swapped_remote(self):
        await self.a.run(self.remote,CONFIG)
        local=self.a.export()
        self.remote.identity=999
        with self.assertRaises(ValueError):
            await self.a.run(self.remote)
        self.remote.identity=123
        self.remote.sha="2"
        self.remote.blob=local[:-20]
        with self.assertRaises(ValueError):
            await self.a.run(self.remote)
        self.remote.blob=b""
        with self.assertRaises(ValueError):
            await self.a.run(self.remote)
        self.assertEqual(local,self.a.export())
        self.assertEqual(self.remote.count,1)

    async def test_failed_response_reconnect_and_existing_remote(self):
        await self.a.run(self.remote,CONFIG)
        self.save(self.a,"Offline")
        original=self.remote.push
        async def lost(blob,sha):
            await original(blob,sha)
            raise TimeoutError
        self.remote.push=lost
        with self.assertRaises(TimeoutError):
            await self.a.run(self.remote)
        await self.a.run(self.remote)
        self.assertFalse(self.a.status()["dirty"])
        b=self.open("b")
        with self.assertRaises(ValueError):
            await b.run(self.remote,CONFIG)
        self.assertIsNone(b.config())
        self.assertEqual(self.remote.count,2)

    async def test_github_contract(self):
        r=GitHubRegistry(None,CONFIG)
        r.request=AsyncMock(return_value={"private":False,"id":1})
        with self.assertRaises(ValueError):
            await r.fetch()
        r.request=AsyncMock(side_effect=[{"private":True,"id":1},{},{"sha":"house"}])
        with self.assertRaises(ValueError):
            await r.fetch()
        sha="f2ba8f84ab5c1bce84a7b441cb1959cfc7093b7f"  # git hash-object for abc
        r.request=AsyncMock(side_effect=[{"private":True,"id":1},{},None,None,
            dict(type="file",encoding="base64",size=3,content="YWJj",sha=sha),{"content":{"sha":git_id(b"changed")}}])
        self.assertEqual(await r.fetch(),(b"abc",sha,1))
        self.assertEqual(await r.push(b"changed",sha),git_id(b"changed"))
        body=r.request.call_args.kwargs["json"]
        self.assertEqual(body["sha"],sha)
        self.assertEqual(base64.b64decode(body["content"]),b"changed")

    async def test_incomplete_download_and_wrong_size(self):
        blob=self.a.export()
        sha=git_id(blob)
        item=dict(type="file",encoding="base64",size=len(blob),
                  content=base64.encodebytes(blob).decode(),sha=sha)
        r=GitHubRegistry(None,dict(CONFIG,github_id=1))
        for bad in (dict(item,content="YWJj"),dict(item,content="!"),
                    dict(item,size=len(blob)+1),dict(item,content=base64.b64encode(b"x"*len(blob)).decode())):
            r.request=AsyncMock(side_effect=[{"private":True,"id":1},{},bad,item])
            self.assertEqual(await r.fetch(),(blob,sha,1))
            self.assertEqual(r.request.call_args.args,("GET","/git/blobs/"+sha))
        r.request=AsyncMock(side_effect=[{"private":True,"id":1},{},dict(item,content="YWJj"),dict(item,content="YWJj")])
        with self.assertRaisesRegex(ValueError,"verifiziert"):
            await r.fetch()
        self.assertTrue(all(call.args[0]=="GET" for call in r.request.call_args_list))
        r.request=AsyncMock(return_value={"content":{"sha":sha}})
        with self.assertRaisesRegex(ValueError,"Prüfsumme"):
            await r.push(b"changed",sha)

    async def test_web_offline_and_retry(self):
        app=create(self.a.directory,ORIGIN,remote_factory=lambda *_:self.remote)
        headers={"Origin":ORIGIN,"Host":"127.0.0.1:8410","X-Onboarding":"1"}
        async with TestClient(TestServer(app)) as client:
            async def post(path,status=200,**body):
                resp=await client.post("/api/"+path,headers=headers,json=body)
                self.assertEqual(resp.status,status)
                return await resp.json()
            await post("backup",401)
            await post("login",password=PW)
            state=await post("connect",**CONFIG)
            self.assertNotIn(CONFIG["token"],str(state))
            fetch=self.remote.fetch
            self.remote.fetch=AsyncMock(side_effect=asyncio.TimeoutError())
            await post("customer",name="A",number="one",version=state["version"])
            info=(await post("list"))["sync"]
            self.assertTrue(info["dirty"] and info["error"])
            await post("customer",400,name="stale",number="two",version=state["version"])
            self.remote.fetch=fetch
            self.assertFalse((await post("sync"))["dirty"])
            blob=await (await client.post("/api/backup",headers=headers,json={})).read()
            self.assertEqual(blob,self.remote.blob)
