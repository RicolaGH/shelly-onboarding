"""Standalone web planner, also served inside HA Ingress."""
import hmac
from copy import deepcopy
from logic import mqtt_segment, mqtt_topic
from catalog import CATALOG, DISPLAYS
from house import COMPAT, validate_transition
import os
from pathlib import Path
import cover_plan
import firmware
import aiohttp
from aiohttp import web
from house import EMPTY, MODELS, PLAN, STOCK, Repository, effective, require, validate, snapshot, digest


REPO_KEY = web.AppKey("repo", Repository)


def functional_topic(plan, device):
    room = plan["rooms"][device["room"]]
    name = device["name"].strip()
    root = device["category"] + "_" + "_".join(room["name"].split())
    # Strip only a complete generated prefix, never part of a free-form name.
    if name.casefold() == root.casefold():
        suffix = "1"
    elif name.casefold().startswith(root.casefold() + "_"):
        suffix = name[len(root)+1:]
    else:
        suffix = name
    require(mqtt_segment(suffix), "Bitte eine gültige MQTT-Endung im Gerätenamen angeben.")
    return mqtt_topic(dict(topic_mode="auto", category=device["category"], name=suffix,
                           mqtt_floor=room["floor"], mqtt_room=room["name"]), full_floor=True)


async def planner_action(repo, action, data):
    if action == "simulate":
        if data.get("example"):
            plan, key = firmware.example(data["example"]), "demo"
        else:
            plan, key = validate(data["plan"]), data["position"]
        return firmware.simulate(plan, key, data["scenario"], data.get("apply") is True)
    if action != "preview":
        await repo.check()
    if action == "load":
        plan, revision = await repo.read(PLAN, EMPTY)
        if revision:
            validate(plan)
            plan.pop("coverValues", None)
            plan.pop("technicalValues", None)
        stock, _ = await repo.read(STOCK, {})
        return dict(technicalFields=cover_plan.MODELS, coverFields=cover_plan.FIELDS, plan=plan, revision=revision, stock=stock, models=MODELS, catalog=CATALOG, scope=repo.base + ":" + repo.branch,
                    hashes={k: digest(snapshot(plan, k)) for k,d in plan["devices"].items() if d["family"] not in DISPLAYS})
    plan = data["plan"]
    if action == "preview" and data.get("functional"):
        plan = deepcopy(plan)
        for key in data["functional"]:
            device = plan["devices"][key]
            if device.get("mobile") or device["family"] in DISPLAYS:
                continue
            require(not device.get("topic"), "Festen MQTT-Prefix zuerst entfernen.")
            device["topic"] = functional_topic(plan, device)
    validate(plan)
    previews = {key: effective(plan, device)["topic"] for key, device in plan["devices"].items()}
    if action == "publish":
        old, base = await repo.read(PLAN, EMPTY)
        require(base == data["revision"], "Hausplan wurde geändert. Bitte neu laden.")
        validate_transition(old, plan)
        if plan["schema"] in (3, 4):
            plan = deepcopy(plan)
            plan["coverValues"] = cover_plan.resolve(plan)
            if plan["schema"] == 4:
                plan["technicalValues"] = cover_plan.resolve_extra(plan)
        if plan["schema"] >= 2:
            support, _ = await repo.read(COMPAT, {})
            require(plan["schema"] in support.get("schemas", []), "Freigabe wartet auf HA-App 0.7.2. App aktualisieren und Standort synchronisieren. Entwurf bleibt erhalten.")
        stock, _ = await repo.read(STOCK, {})
        for mac, item in stock.items():
            key = item.get("position")
            reserved = item.get("topic")
            if reserved:
                for pos, topic in previews.items():
                    if not topic or pos in (key, "geraet-" + mac):
                        continue
                    require(not (topic == reserved or topic.startswith(reserved + "/") or reserved.startswith(topic + "/")),
                            "MQTT-Prefix bereits im Gerätebestand belegt: " + reserved)
            if key:
                require(key in previews and previews[key] == item["topic"] and
                        plan["devices"][key]["family"] == item["family"],
                        "Gebundene Position, Modell und MQTT-Prefix beibehalten: " + key)
        revision = await repo.write(PLAN, plan, data["revision"], "Hausplan freigeben")
        return dict(revision=revision, previews=previews)
    require(action == "preview", "Unbekannte Aktion.")
    return dict(previews=previews)


def server():
    from aiohttp import BasicAuth
    password = os.environ["HOUSE_PASSWORD"]
    require(len(password) >= 16, "HOUSE_PASSWORD benötigt mindestens 16 Zeichen.")

    @web.middleware
    async def auth(request, handler):
        try:
            given = BasicAuth.decode(request.headers.get("Authorization", ""))
            ok = hmac.compare_digest(given.password.encode(), password.encode()) and given.login == "planer"
        except ValueError:
            ok = False
        if not ok:
            raise web.HTTPUnauthorized(headers={"WWW-Authenticate": 'Basic realm="Hausplan", charset="UTF-8"'})
        return await handler(request)

    app = web.Application(middlewares=[auth])
    async def setup(app):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as http:
            app[REPO_KEY] = Repository(http, os.environ["HOUSE_REPO"], os.environ["HOUSE_TOKEN"],
                                     os.environ.get("HOUSE_BRANCH", "main"))
            yield
    async def page(request):
        return web.Response(text=cover_plan.page(Path(__file__).with_name("planner.html")), content_type="text/html", headers={"Cache-Control": "no-store"})
    async def action(request):
        require_json = request.content_type == "application/json" and request.headers.get("X-Onboarding") == "1"
        if not require_json:
            raise web.HTTPForbidden()
        try:
            result = await planner_action(app[REPO_KEY], request.match_info["action"], await request.json())
            return web.json_response(result, headers={"Cache-Control": "no-store"})
        except (ValueError, KeyError, TypeError, TimeoutError, aiohttp.ClientError) as error:
            return web.json_response({"error": str(error) or "GitHub nicht erreichbar."}, status=400)
    app.cleanup_ctx.append(setup)
    app.router.add_get("/", page)
    app.router.add_post("/api/house-{action}", action)
    return app


if __name__ == "__main__":
    web.run_app(server(), host=os.environ.get("HOUSE_BIND", "127.0.0.1"), port=8100, access_log=None)
