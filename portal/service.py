"""SmartHomeMaster 0.8.0. Operator-only client for independent private site repositories."""
import asyncio
import getpass
import http.client
import socket
import sqlite3
import contextlib
import html
import os
from pathlib import Path
import re
import secrets
import sys
import time
from urllib.parse import quote
import webbrowser

import aiohttp
from aiohttp import web

ROOT = Path(__file__).resolve().parent
HA = ROOT.parent / "shelly_onboarding"
sys.path.insert(0, str(HA))
from house import Repository, require, validate, label
from planner import planner_action
from catalog import MODELS
import cover_plan
import site_secret
from registry_store import Directory, clean
from registry_sync import GitHubRegistry, Sync, credentials, restore, separate


PRINCIPAL = web.RequestKey("principal", str)
BODY = web.RequestKey("data", dict)


class SiteRepo(Repository):
    def __init__(self, http, site):
        super().__init__(http, site["repo"], site["token"], site["branch"])
        self.expected = site.get("github_id")

    async def check(self):
        meta = await self.request("GET", "")
        require(meta.get("private") is True, "Nur private Repositories sind zulässig.")
        self.github_id = meta["id"]
        require(self.expected is None or self.github_id == self.expected,
                "Repository-Identität geändert. Zuordnung prüfen.")
        await self.request("GET", "/branches/" + quote(self.branch, safe=""))


def authorize(principal, permission, site_id=None):
    # Only the operator can authenticate today. No client-supplied roles or scopes.
    if principal != "operator":
        raise web.HTTPForbidden()
    if permission in ("directory", "manage"):
        return
    if not site_id or permission not in ("load", "preview", "publish", "summary", "simulate"):
        raise web.HTTPForbidden()


def change_template(directory, body):
    # Only reusable model settings may cross customer boundaries.
    name = label(body["name"])
    def change(data):
        templates = data.setdefault("templates", {})
        if body.get("remove") is True:
            require(name in templates, "Vorlage nicht gefunden.")
            del templates[name]
            return
        require(name not in templates, "Vorlagenname bereits vergeben.")
        source = body["settings"]
        require(isinstance(source, dict), "Vorlagendaten prüfen.")
        settings = {field: source[field] for field in
                    ("family", "category", "profile", "initial_state", "led", "smoke_expiry")
                    if field in source}
        validate(dict(schema=1, site="Test", rooms={"r":dict(floor="EG", name="Raum")},
                      devices={"d":dict(settings, name="Test", room="r")}))
        templates[name] = settings
    directory.update(change)


def summary(state):
    devices = state["plan"]["devices"]
    bound = {x.get("position"): x for x in state["stock"].values() if x.get("position") in devices}
    done = sum(v.get("step") == "Fertig" for v in bound.values())
    diff = sum(bool(v.get("differences")) for v in bound.values())
    pending = sum(v.get("applied") != state["hashes"][k] for k,v in bound.items() if v.get("step") == "Fertig")
    status = ("Abweichung" if diff else "Planänderung offen" if pending else
              "Eingerichtet" if devices and done == len(devices) else
              "Inbetriebnahme" if bound else "Planung" if state["revision"] else "Ohne Freigabe")
    base = state["plan"].get("coverBase", {})
    return dict(planned=len(devices), done=done, status=status, revision=state["revision"][:8],
                versions={kind: [layers.get(k,{}).get("version",0) for k in ("global","customer")]
                          for kind in cover_plan.MODELS
                          if kind != cover_plan.ROLLER and any(d["family"] == kind for d in devices.values())
                          for layers in [state["plan"].get("technicalBases",{}).get(kind,{})]},
                rollers=sum(cover_plan.pilot(d) for d in devices.values()),
                coverVersions=[base.get(k, {}).get("version", 0) for k in ("global", "customer")])


def create(directory, origin, repo_factory=SiteRepo, remote_factory=GitHubRegistry):
    # A running service receives a path. Tests may supply an externally owned directory.
    path = directory if isinstance(directory, Path) else None
    if path is not None:
        directory = None
    sync = Sync(directory) if directory is not None else None
    active = 0

    def expire():
        nonlocal directory, sync
        now = time.monotonic()
        for key in list(sessions):
            if sessions[key] <= now:
                sessions.pop(key)
        if path is not None and not sessions and not active and directory is not None:
            directory.db.close()
            directory = sync = None
            summaries.clear()

    async def sweep():
        while True:
            await asyncio.sleep(5)
            expire()

    sync_lock = asyncio.Lock()

    async def reconcile(settings=None):
        config = sync.config()
        if not config and not settings:
            return
        try:
            await sync.run(remote_factory(http, {**(config or {}), **(settings or {})}), settings)
            summaries.clear()
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError) as exc:
            sync.error = str(exc) if isinstance(exc, ValueError) else "GitHub-Abgleich fehlgeschlagen. Erneut versuchen."
            if settings:
                raise ValueError(sync.error) from None

    def check_version(body):
        if sync.config():
            require(body.get("version") == sync.status()["version"],
                    "Verzeichnis inzwischen geändert. Liste neu laden und Eingabe prüfen.")

    async def sync_action(request):
        authorize(request[PRINCIPAL], "manage")
        async with sync_lock:
            if request.path == "/api/connect":
                await reconcile(credentials(request[BODY]))
            else:
                await reconcile()
            return web.json_response(sync.status())

    async def backup(request):
        authorize(request[PRINCIPAL], "manage")
        return web.Response(body=sync.export(), content_type="application/octet-stream",
                            headers={"Content-Disposition":"attachment; filename=registry.enc"})

    sessions = {}
    summaries = {}
    next_login = 0
    limit = asyncio.Semaphore(3)
    secure = origin.startswith("https://")
    cookie = "__Host-shm" if secure else "shm_local"

    @web.middleware
    async def gate(request, handler):
        nonlocal active
        expire()
        if request.host != origin.split("://", 1)[1]:
            raise web.HTTPForbidden()
        if request.method == "POST" and (request.headers.get("Origin") != origin or
                request.headers.get("X-Onboarding") != "1" or request.content_type != "application/json"):
            raise web.HTTPForbidden()
        session = request.cookies.get(cookie, "")
        now = time.monotonic()
        if request.path not in ("/login", "/api/login") and sessions.get(session, 0) <= now:
            if request.method == "GET":
                raise web.HTTPFound("/login")
            return web.json_response({"error": "Sitzung abgelaufen. In einem zweiten Tab neu anmelden."}, status=401)
        if session in sessions and sessions[session] > now:
            request[PRINCIPAL] = "operator"
            sessions[session] = now + 1800
        active += 1
        try:
            if request.method == "POST":
                request[BODY] = await request.json()
                require(isinstance(request[BODY], dict), "Formular prüfen.")
            return await handler(request)
        except (aiohttp.ClientError, TimeoutError):
            return web.json_response({"error":"GitHub nicht erreichbar. Verbindung prüfen."}, status=502)
        except (KeyError, TypeError, AttributeError, UnicodeError):
            return web.json_response({"error":"Ungültige oder unvollständige Daten."}, status=400)
        except ValueError as exc:
            return web.json_response({"error":str(exc)}, status=400)
        finally:
            active -= 1
            expire()

    async def headers(request, response):
        response.headers.update({"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer", "Content-Security-Policy":
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'"})

    app = web.Application(middlewares=[gate])
    app.on_response_prepare.append(headers)
    async def setup(app):
        nonlocal http
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25),
                                        cookie_jar=aiohttp.DummyCookieJar()) as http:
            task = asyncio.create_task(sweep())
            try:
                yield
            finally:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
                sessions.clear()
                expire()
    http = None
    app.cleanup_ctx.append(setup)

    async def login(request):
        nonlocal next_login, directory, sync
        now = time.monotonic()
        if now < next_login:
            return web.json_response({"error":"Bitte kurz warten."}, status=429)
        next_login = now + 2
        body = request[BODY]
        password = body.pop("password", None)
        confirm = body.pop("confirm", None)
        initialize = body.get("initialize") is True
        failure = web.json_response({"error":"Anmeldung fehlgeschlagen. Masterpasswort oder Verzeichnis prüfen."}, status=401)
        if not isinstance(password, str):
            return failure
        async with sync_lock:
            if initialize:
                require(path is not None and directory is None and not path.exists() and not secure,
                        "Neueinrichtung hier nicht möglich. Bitte Anmeldeseite neu laden.")
                require(len(password) >= 16, "Bitte mindestens 16 Zeichen wählen.")
                require(password == confirm, "Passwörter stimmen nicht überein.")
            if directory is None:
                if not initialize and not path.is_file():
                    raise ValueError("Verzeichnis fehlt. Bitte Anmeldeseite neu laden.")
                try:
                    opened = await Directory.unlock(path, password, initialize=initialize)
                    try:
                        sync = Sync(opened)
                    except Exception:
                        opened.db.close()
                        raise
                    directory = opened
                except (sqlite3.Error, OSError):
                    raise ValueError("Kundenverzeichnis nicht lesbar. Datenpfad und Sicherung prüfen.") from None
                except ValueError:
                    return failure
            elif not await asyncio.to_thread(directory.authenticate, password):
                return failure
            del password, confirm
            await reconcile()
        sessions.pop(request.cookies.get(cookie), None)
        now = time.monotonic()
        key = secrets.token_urlsafe(32)
        sessions[key] = now + 1800
        response = web.json_response({})
        response.set_cookie(cookie, key, httponly=True, secure=secure, samesite="Strict", path="/")
        return response

    async def logout(request):
        sessions.pop(request.cookies.get(cookie), None)
        response = web.json_response({})
        response.del_cookie(cookie, path="/", secure=secure)
        return response

    async def home(request):
        page = cover_plan.page(ROOT / "dashboard.html")
        if request.path == "/login" and path is not None and not path.exists():
            page = page.replace('data-mode="login"', 'data-mode="restore"' if secure else 'data-mode="setup"')
        return web.Response(text=page, content_type="text/html", headers={"X-SmartHomeMaster":"0.8.0"})

    async def listing(request):
        authorize(request[PRINCIPAL], "directory")
        data = directory.read()
        return web.json_response(dict(technicalFields=cover_plan.MODELS, models=MODELS,
                    profileSets={k:data.get(cover_plan.bucket(k),{}) for k in cover_plan.MODELS},
                    coverFields=cover_plan.FIELDS, profiles=data.get("coverProfiles", {}), sync=sync.status(), customers=data["customers"], sites={
            k:dict(**{f:v[f] for f in ("name","customer","repo","branch")},secretVersion=data.get("shellyVault",{}).get(k,{}).get("version",0)) for k,v in data["sites"].items()}))

    async def save_customer(request):
        authorize(request[PRINCIPAL], "manage")
        async with sync_lock:
            check_version(request[BODY])
            key = directory.save_customer(request[BODY])
            await reconcile()
            return web.json_response({"id":key})

    async def save_site(request):
        authorize(request[PRINCIPAL], "manage")
        body = request[BODY]
        existing = body.get("id")
        data = directory.read()
        if existing:
            item = data["sites"][existing]
        else:
            require(body["customer"] in data["customers"], "Kunde unbekannt.")
            item = dict(customer=body["customer"], repo=clean(body["repo"], "Repository"),
                        branch=clean(body["branch"], "Branch"))
        item["name"] = clean(body.get("name"), "Standort")
        token = body.get("token") or item.get("token")
        require(isinstance(token, str) and re.fullmatch(r"[a-zA-Z0-9_]+", token),
                "GitHub-Token prüfen.")
        item["token"] = token
        repo = repo_factory(http, item)
        state = await planner_action(repo, "load", {})
        item["github_id"] = repo.github_id
        async with sync_lock:
            check_version(body)
            config = sync.config()
            if config:
                separate({"sites":{"candidate":item}}, config)
            key = directory.save_site(item, existing)
            await reconcile()
        summaries[key] = (time.monotonic(), summary(state))
        return web.json_response({"id":key, **summary(state)})

    def template_info():
        state = sync.status()
        return dict(templates=directory.read().get("templates", {}),
                    templateVersion=state["version"], templatePending=bool(state["dirty"] or state["error"]))

    next_unlock = 0

    async def site_password(request):
        nonlocal next_unlock
        authorize(request[PRINCIPAL], "manage")
        body = request[BODY]
        async with sync_lock:
            now = time.monotonic()
            if now < next_unlock:
                return web.json_response({"error":"Bitte kurz warten."},status=429)
            next_unlock = now + 3
            master = body.pop("master", None)
            require(isinstance(master,str) and await asyncio.to_thread(directory.authenticate,master),
                    "Masterpasswort prüfen.")
            next_unlock = 0
            key, op = body["site"],body["operation"]
            data = directory.read()
            require(key in data["sites"], "Standort unbekannt.")
            record = data.get("shellyVault",{}).get(key)
            require(body.get("version")==sync.status()["version"], "Verzeichnis geändert. Liste aktualisieren.")
            if op=="save":
                value = body.get("password") or secrets.token_urlsafe(18)
                require(value != master, "Separates Gerätepasswort wählen.")
                directory.update(lambda state: site_secret.change(state,key,value,body.get("replace")))
                await reconcile()
                return web.json_response(dict(saved=True, sync=sync.status()))
            require(record, "Zuerst ein Passwort speichern.")
            if op=="transfer":
                state=sync.status()
                require(not state["dirty"] and not state["error"], "Zuerst Kundenverzeichnis abgleichen.")
                return web.json_response(dict(package=site_secret.seal(body["code"],
                        site_secret.scope(data["sites"][key]),record)))
            require(op in ("password","previous") and op in record,"Kein entsprechender Eintrag.")
            return web.json_response(dict(password=record[op]))

    async def standards(request):
        authorize(request[PRINCIPAL], "manage")
        body = request[BODY]
        async with sync_lock:
            require(body.get("version") == sync.status()["version"], "Verzeichnis geändert. Bitte neu laden.")
            directory.update(lambda data: cover_plan.save(data, body["customer"], body["fields"], body.get("family", cover_plan.ROLLER)))
            await reconcile()
            return web.json_response(sync.status())

    async def template(request):
        authorize(request[PRINCIPAL], "manage")
        async with sync_lock:
            require(request[BODY].get("version") == sync.status()["version"],
                    "Zentrale geändert. Hausplan nach Sicherung des Entwurfs neu öffnen.")
            change_template(directory, request[BODY])
            await reconcile()
            return web.json_response(template_info())

    async def site(request):
        key = request.match_info["site"]
        action = request.match_info.get("action", "load")
        authorize(request[PRINCIPAL], action, key)
        data = directory.read()
        item = data["sites"].get(key)
        if not item:
            return web.json_response({"error":"Standort unbekannt."}, status=404)
        if request.method == "GET":
            customer = data["customers"][item["customer"]]
            caption = html.escape(" · ".join([customer["number"], customer["name"], item["name"]]))
            nav = f'<p><a href="/">← Kunden</a> &nbsp; {caption}</p>'
            page = cover_plan.page(HA / "planner.html")
            page = page.replace("<main>", "<main>"+nav, 1).replace("localStorage", "sessionStorage")
            page = page.replace("Version 0.8.0", "Zentrale 0.8.0 · Hausplan 0.8.0")
            return web.Response(text=page, content_type="text/html")
        if action == "summary" and not request[BODY].get("refresh") and key in summaries:
            when, cached = summaries[key]
            if time.monotonic() - when < 300:
                return web.json_response(cached)
        repo = repo_factory(http, item)
        async with limit:
            result = await planner_action(repo, "load" if action=="summary" else action, request[BODY])
        if action == "publish":
            summaries.pop(key, None)
        elif action in ("summary","load"):
            summaries[key] = (time.monotonic(), summary(result))
        if action == "summary":
            result = summary(result)
        if action == "load":
            result["scope"] = key
            result.update(template_info())
            result["centralBases"] = cover_plan.all_bases(data, item["customer"])
            result["centralBase"] = cover_plan.current(data, item["customer"])
        return web.json_response(result)

    app.router.add_get("/login", home)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/logout", logout)
    app.router.add_get("/", home)
    app.router.add_post("/api/list", listing)
    app.router.add_post("/api/template", template)
    app.router.add_post("/api/standards", standards)
    app.router.add_post("/api/site-password", site_password)
    app.router.add_post("/api/connect", sync_action)
    app.router.add_post("/api/sync", sync_action)
    app.router.add_post("/api/backup", backup)
    app.router.add_post("/api/customer", save_customer)
    app.router.add_post("/api/site", save_site)
    app.router.add_get("/sites/{site}/", site)
    app.router.add_post("/sites/{site}/api/house-{action}", site)
    return app


async def recover(file):
    require(not file.exists(), "kunden.db existiert bereits. Wiederherstellung abgebrochen.")
    source = input("Sicherung von GitHub (G) oder Datei (D)? ").strip().upper()
    config = sha = None
    if source == "G":
        config = credentials(dict(repo=input("Privates Repository (Eigentümer/Name) > ").strip(),
                                  branch=input("Branch [main] > ").strip() or "main",
                                  token=getpass.getpass("GitHub-Token > ").strip()))
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as http:
            blob,sha,identity = await GitHubRegistry(http,config).fetch()
            require(blob, "Keine registry.enc im angegebenen Repository.")
            config["github_id"] = identity
    elif source == "D":
        blob = Path(input("Pfad zur Sicherungsdatei > ").strip().strip('"')).read_bytes()
    else:
        raise ValueError("Bitte G oder D wählen.")
    restore(file, getpass.getpass("Bisheriges Masterpasswort > "), blob, config, sha)
    print("Wiederherstellung abgeschlossen. Jetzt Start.cmd öffnen.")


def main():
    os.umask(0o077)
    folder = Path(os.environ.get("SHM_DATA") or Path.home() / ".smarthomemaster")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = folder / "kunden.db"
    origin = os.environ.get("SHM_ORIGIN", "http://127.0.0.1:8410")
    require(origin == "http://127.0.0.1:8410" or re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?", origin),
            "SHM_ORIGIN muss eine HTTPS-Adresse ohne abschließenden Schrägstrich sein.")
    print("SmartHomeMaster 0.8.0 ·", file)
    if sys.argv[1:] == ["--restore"]:
        asyncio.run(recover(file))
        return
    if sys.argv[1:]:
        raise ValueError("Unbekannte Startoption.")
    app = create(file, origin)
    def started(_):
        print("Im Browser öffnen", origin, "· Beenden mit Strg+C")
        if origin.startswith("http:"):
            webbrowser.open(origin)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", 8410))
        except OSError:
            if origin.startswith("http:") and running_local():
                print("SmartHomeMaster läuft bereits. Öffne die bestehende Zentrale.")
                webbrowser.open(origin)
                return
            raise ValueError("Port 8410 ist belegt. Vor einem Update das bisherige Startfenster mit Strg+C beenden.") from None
        web.run_app(app, sock=listener, access_log=None, print=started)


def running_local():
    conn = http.client.HTTPConnection("127.0.0.1", 8410, timeout=2)
    try:
        conn.request("GET", "/login")
        response = conn.getresponse()
        return response.status == 200 and response.getheader("X-SmartHomeMaster") == "0.8.0"
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, aiohttp.ClientError) as exc:
        sys.exit(str(exc))
