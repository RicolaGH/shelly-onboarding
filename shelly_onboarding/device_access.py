"""Shelly access for an explicitly paired site. No authentication data in jobs."""
import hashlib
from time import time
import aiohttp

from house import require
from logic import device_family
from site_secret import scope


class Denied(ValueError):
    def __init__(self):
        super().__init__("Anmeldung abgelehnt. Gerätepasswort prüfen.")


def status(job, text):
    job["security"] = text
    job["security_checked"] = int(time())


async def verify(controller, ip, password):
    # A successful open endpoint does not prove that the password is valid.
    try:
        await controller.rpc(ip, "Shelly.GetConfig", auth=None)
    except Denied:
        await controller.rpc(ip, "Shelly.GetConfig", auth=password)
        return
    raise ValueError("Geschützter Lesezugriff nicht bestätigt.")


async def secure(controller, job, *, apply=False, previous=None):
    vault = controller.vault
    require(vault.record and job.get("house_scope")==controller.options.get("house_repo","")+":"+controller.options.get("house_branch","main") and vault.site==scope(controller.options),
            "Aktiven Standort und Kopplung prüfen.")
    ip, mac = job["ip"], job["mac"]
    record = vault.record
    status(job, "Prüfung offen")
    try:
        info = await controller.identify(ip, mac)
        require(device_family(info)==job["family"], "Gerätemodell prüfen.")
        realm = info.get("id","")
        require(realm.lower().endswith("-"+mac.lower()) and info.get("ver"),
                "Modellkennung oder Firmware nicht bestätigt.")
        enabled = info.get("auth_en")
        require(type(enabled) is bool, "Passwortunterstützung unbekannt.")
        password = record["password"]
        if enabled:
            try:
                await verify(controller, ip, password)
            except Denied:
                status(job, "Abweichend")
                if not apply or not previous:
                    raise
                await verify(controller, ip, previous)
            else:
                job.update(security_version=record["version"])
                status(job, "Geschützt")
                return
        elif not apply:
            status(job, "Offen")
            return
        methods = await controller.rpc(ip,"Shelly.ListMethods",auth=previous if enabled else None)
        require(isinstance(methods,dict) and isinstance(methods.get("methods"),list),
                "Unterstützung nicht bestätigt.")
        if "Shelly.SetAuth" not in methods["methods"]:
            status(job, "SetAuth nicht gemeldet")
            raise ValueError("Keine bestätigte Passwortfunktion. Modell und Firmware prüfen.")
        fresh = await controller.identify(ip, mac)
        require(fresh.get("auth_en") is enabled and fresh.get("id")==realm and fresh.get("ver")==info["ver"],
                "Gerätestatus geändert. Erneut prüfen.")
        status(job, "Bestätigung offen")
        controller.save()
        ha1 = hashlib.sha256(f"admin:{realm}:{password}".encode()).hexdigest()
        await controller.rpc(ip,"Shelly.SetAuth",dict(user="admin", realm=realm, ha1=ha1),
                             auth=previous if enabled else None)
        fresh = await controller.identify(ip,mac)
        require(fresh.get("auth_en") is True and fresh.get("id")==realm,
                "Passwortschutz noch nicht bestätigt. Erneut prüfen.")
        await verify(controller,ip,password)
        job.update(security_version=record["version"])
        status(job, "Geschützt")
    except (TimeoutError,aiohttp.ClientError):
        raise ValueError("Gerät nicht erreichbar. Gegebenenfalls aufwecken und erneut prüfen.") from None
    finally:
        controller.save()
