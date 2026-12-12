"""Operator directory. Only an encrypted, versioned record is written to SQLite."""
import base64
import hashlib
import json
import secrets
import sqlite3
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=2,
                          maxmem=128*1024*1024, dklen=32)


def clean(value, title):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 100 or not value.isprintable():
        raise ValueError(title + " prüfen.")
    return value.strip()


def customer(data):
    return dict(number=clean(data.get("number"), "Kundennummer"),
                name=clean(data.get("name"), "Kundenname"),
                contact=clean(data.get("contact") or "–", "Ansprechpartner"))


class Directory:
    def __init__(self, path, password, initial=None):
        if len(password) < 16:
            raise ValueError("Das Masterpasswort benötigt mindestens 16 Zeichen.")
        self.db = sqlite3.connect(path)
        try:
            self.db.execute("CREATE TABLE IF NOT EXISTS vault(id INTEGER PRIMARY KEY CHECK(id=1),salt BLOB,data BLOB)")
            salt = initial[0] if initial else secrets.token_bytes(16)
            row = self.db.execute("SELECT salt FROM vault").fetchone()
            self.salt = row[0] if row else salt
            key = derive(password, self.salt)
            self.cipher = Fernet(base64.urlsafe_b64encode(key))
            self.verifier = hashlib.sha256(key).digest()
            if not row:
                with self.db:
                    self.db.execute("INSERT INTO vault VALUES (1,?,?)", (salt, initial[1] if initial else self.encode(
                        dict(version=1, customers={}, sites={}))))
            self.read()
        except Exception:
            self.db.close()
            raise

    def authenticate(self, password):
        return secrets.compare_digest(self.verifier, hashlib.sha256(derive(password, self.salt)).digest())

    def encode(self, data):
        return self.cipher.encrypt(json.dumps(data).encode())

    def read(self):
        try:
            data = json.loads(self.cipher.decrypt(self.db.execute("SELECT data FROM vault").fetchone()[0]))
        except InvalidToken:
            raise ValueError("Masterpasswort falsch oder Verzeichnis beschädigt.") from None
        if data.get("version") != 1:
            raise ValueError("Unbekannte Verzeichnisversion.")
        return data

    def update(self, change):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            data = self.read()
            result = change(data)
            self.db.execute("UPDATE vault SET data=? WHERE id=1", (self.encode(data),))
            return result

    def save_customer(self, payload):
        item = customer(payload)
        def change(data):
            customers = data["customers"]
            key = payload.get("id") or uuid4().hex
            if payload.get("id") and key not in customers:
                raise ValueError("Kunde unbekannt.")
            if any(k != key and c["number"].casefold() == item["number"].casefold()
                   for k,c in customers.items()):
                raise ValueError("Kundennummer bereits vergeben.")
            customers[key] = item
            return key
        return self.update(change)

    def save_site(self, item, existing=None):
        def change(data):
            if item["customer"] not in data["customers"]:
                raise ValueError("Kunde unbekannt.")
            sites = data["sites"]
            if existing:
                old = sites[existing]
                for field in ("customer","repo","branch","github_id"):
                    if old[field] != item[field]:
                        raise ValueError("Die Repository-Zuordnung darf sich nicht ändern.")
            if any(k != existing and (s["github_id"] == item["github_id"] or
                   s["repo"].casefold() == item["repo"].casefold()) for k,s in sites.items()):
                raise ValueError("Dieses Repository ist bereits einem Standort zugeordnet.")
            key = existing or uuid4().hex
            sites[key] = item
            return key
        return self.update(change)
