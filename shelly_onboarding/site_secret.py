"""One-use site transfers. No credentials in plans, job records or inventory."""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
from time import monotonic

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def scope(site):
    repo = site.get("repo") or site.get("house_repo")
    if not repo:
        return ""
    return repo.casefold()+":"+(site.get("branch") or site.get("house_branch") or "main")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def validate(value):
    check(isinstance(value, str) and 16 <= len(value) <= 64 and value.isascii()
          and value.isprintable() and value.strip()==value,
          "16 bis 64 druckbare ASCII-Zeichen ohne Rand-Leerzeichen verwenden.")


def change(data, key, value, replace):
    validate(value)
    check(key in data["sites"], "Standort unbekannt.")
    vault = data.setdefault("shellyVault", {})
    old = vault.get(key, {})
    check(not old or replace is True, "Passwortwechsel ausdrücklich bestätigen.")
    check(all(item.get("password") != value and item.get("previous") != value for item in vault.values()),
          "Bitte ein neues, standortspezifisches Gerätepasswort wählen.")
    vault[key] = dict(password=value, version=old.get("version",0)+1)
    if old:
        vault[key]["previous"] = old["password"]


def transfer_key(private, public, site):
    shared = private.exchange(X25519PublicKey.from_public_bytes(public))
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                   info=b"SmartHomeMaster/site/v1/"+site.encode()).derive(shared)
    return Fernet(base64.urlsafe_b64encode(derived))


def tag(site):
    return hashlib.sha256(site.encode()).hexdigest()[:24]


def seal(request, site, record):
    try:
        prefix, target, key = request.strip().split(".")
        if not site or prefix != "SHM1" or tag(site) != target:
            raise ValueError
        private = X25519PrivateKey.generate()
        cipher = transfer_key(private, base64.urlsafe_b64decode(key), site)
        encoded = cipher.encrypt(json.dumps(record).encode())
        return base64.urlsafe_b64encode(private.public_key().public_bytes_raw()+encoded).decode()
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Kopplungscode oder Standort passt nicht.") from None


def store(path, content):
    tmp = path.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_CREAT|os.O_TRUNC|os.O_WRONLY, 0o600),"wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


class Vault:
    def __init__(self, directory, site):
        self.site = site
        self.pending = None
        self.record = {}
        self.path = Path(directory)/("shelly-"+tag(site)+".enc")
        self.key = Path(directory)/"shelly-vault.key"
        if site and self.path.exists():
            try:
                self.record = json.loads(Fernet(self.key.read_bytes()).decrypt(self.path.read_bytes()))
                check(self.record.get("site")==site, "Standortbindung prüfen.")
            except (InvalidToken, ValueError, OSError):
                raise ValueError("Lokaler Shelly-Tresor unlesbar. Schlüssel und Sicherung prüfen.") from None

    def begin(self):
        check(self.site, "Zuerst ein Haus-Repository verbinden.")
        private = X25519PrivateKey.generate()
        self.pending = (monotonic()+600,private)
        return "SHM1."+tag(self.site)+"."+base64.urlsafe_b64encode(private.public_key().public_bytes_raw()).decode()

    def accept(self, package):
        check(self.pending and self.pending[0]>monotonic(), "Kopplung neu starten.")
        try:
            raw = base64.urlsafe_b64decode(package.strip())
            cipher = transfer_key(self.pending[1],raw[:32],self.site)
            data = json.loads(cipher.decrypt(raw[32:]))
            if not isinstance(data,dict) or not set(data) <= {"version","password","previous"}:
                raise ValueError
            validate(data["password"])
            if "previous" in data:
                validate(data["previous"])
        except (InvalidToken, ValueError, TypeError, KeyError, AttributeError):
            raise ValueError("Paket ungültig. Kopplung und Standort prüfen.") from None
        v = data.get("version")
        check(type(v) is int and v>0 and v>=self.record.get("version",0), "Veraltetes Passwortpaket.")
        if self.record:
            key = "password" if v==self.record["version"] else "previous"
            check(data.get(key)==self.record["password"], "Passwortstände passen nicht. Wechsel prüfen.")
        data["site"] = self.site
        if not self.key.exists():
            store(self.key, Fernet.generate_key())
        store(self.path, Fernet(self.key.read_bytes()).encrypt(json.dumps(data).encode()))
        self.pending = None
        self.record = data
        return v
