"""Regression tests for the browser-only unlock flow, using isolated vaults."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).parent))
from service import Directory, create, running_local

ORIGIN = "http://127.0.0.1:8410"
PASSWORD = "local-regression-test-only"


class BrowserLogin(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name)/"kunden.db"
        self.headers = {"Origin":ORIGIN,"Host":"127.0.0.1:8410","X-Onboarding":"1"}
        await self.start()

    async def start(self):
        self.client = TestClient(TestServer(create(self.file, ORIGIN)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, route, status=200, **body):
        response = await self.client.post("/api/"+route, headers=self.headers, json=body)
        self.assertEqual(response.status, status, await response.text())
        return await response.json()

    async def test_first_launch_and_reopen(self):
        page = await self.client.get('/login', headers=self.headers)
        self.assertIn('data-mode="setup"',await page.text())
        await self.post("list",401)
        await self.post("login",400,password=PASSWORD,initialize=True,confirm="different")
        self.assertFalse(self.file.exists())
        await self.client.close()
        await self.start()
        await self.post("login",password=PASSWORD,initialize=True,confirm=PASSWORD)
        await self.post("customer",number="101",name="Sample")
        await self.post("logout")
        await self.post("list",401)
        await self.client.close()
        await self.start()
        page = await self.client.get('/login',headers=self.headers)
        self.assertIn('data-mode="login"',await page.text())
        await self.post("login",password=PASSWORD)
        self.assertEqual(len((await self.post("list"))["customers"]),1)

    async def test_existing_vault_wrong_password_and_expiry(self):
        old = Directory(self.file,PASSWORD)
        old.save_customer(dict(name="Existing",number="1"))
        old.db.close()
        before=self.file.read_bytes()
        await self.post("login",401,password="wrong-passphrase-for-this-test")
        self.assertEqual(before,self.file.read_bytes())
        await self.post("list",401)
        await self.client.close()
        await self.start()
        with patch("service.time") as clock:
            clock.monotonic.return_value=100
            await self.post("login",password=PASSWORD)
            self.assertEqual(len((await self.post("list"))["customers"]),1)
            clock.monotonic.return_value=1901
            await self.post("list",401)
            await self.post("backup",401)

    async def test_refuse_reinitialization_and_broken_db(self):
        self.file.write_bytes(b"not-a-database")
        await self.post("login",400,password=PASSWORD,initialize=True,confirm=PASSWORD)
        await self.client.close()
        await self.start()
        await self.post("login",400,password=PASSWORD)
        self.assertEqual(self.file.read_bytes(),b"not-a-database")

    def test_port_check(self):
        with patch("service.http.client.HTTPConnection") as conn:
            reply=conn.return_value.getresponse.return_value
            reply.status=200
            reply.getheader.return_value=None
            self.assertFalse(running_local())
            reply.getheader.return_value="0.7.1"
            self.assertTrue(running_local())
