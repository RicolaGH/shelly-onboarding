"""Encrypted directory snapshots. The local sync credentials never enter a snapshot."""
import base64
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from registry_store import Directory, derive, clean
from house import Repository, require, PLAN, STOCK

MAGIC = b"SHM1\n"
LIMIT = 1000000
FILE = "/contents/registry.enc"


class Remote(Protocol):
    async def fetch(self) -> tuple[bytes, str, int]: ...
    async def push(self, content: bytes, previous: str) -> str: ...


def credentials(body):
    token = body.get("token")
    require(isinstance(token, str) and re.fullmatch(r"[a-zA-Z0-9_]+", token), "GitHub-Token prüfen.")
    return dict(repo=clean(body.get("repo"), "Repository"),
                branch=clean(body.get("branch"), "Branch"), token=token)


def separate(data, config):
    for site in data["sites"].values():
        require(site["repo"].casefold() != config["repo"].casefold() and
                site["github_id"] != config.get("github_id"),
                "Für die Zentrale ein separates privates Repository verwenden.")


def git_id(content):
    # Git's object identifier, independent of the API's size field.
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content, usedforsecurity=False).hexdigest()


def verified_content(item, sha):
    if item.get("encoding") != "base64" or item.get("sha") != sha:
        return None
    content = item.get("content")
    if not isinstance(content, str) or len(content) > 2 * LIMIT:
        return None
    try:
        blob = base64.b64decode("".join(content.split()), validate=True)
    except ValueError:
        return None
    if 0 < len(blob) <= LIMIT and git_id(blob) == sha:
        return blob
    return None


class GitHubRegistry(Repository):
    def __init__(self, http, config):
        super().__init__(http, config["repo"], config["token"], config["branch"])
        self.expected = config.get("github_id")

    async def fetch(self):
        meta = await self.request("GET", "")
        require(meta.get("private") is True, "Die Zentrale benötigt ein privates Repository.")
        require(self.expected is None or self.expected == meta["id"], "Repository-Identität geändert.")
        await self.request("GET", "/branches/" + quote(self.branch, safe=""))
        params = {"ref":self.branch}
        if self.expected is None:
            for path in (PLAN, STOCK):
                require(await self.request("GET", "/contents/" + path, params=params) is None,
                        "Ein Haus-Repository darf nicht als Zentrale dienen.")
        item = await self.request("GET", FILE, params=params)
        if item is None:
            return b"", "", meta["id"]
        sha = item.get("sha")
        require(item.get("type") == "file" and isinstance(sha, str) and
                re.fullmatch(r"[a-f0-9]{40}", sha), "Ungültige GitHub-Dateireferenz für registry.enc.")
        blob = verified_content(item, sha)
        if blob is None or len(blob) != item.get("size"):
            # Read the exact same revision. Never mix data from two branch heads.
            retry = await self.request("GET", "/git/blobs/" + sha)
            second = verified_content(retry, sha)
            if second is not None:
                blob = second
            if blob is None:
                raise ValueError(f"registry.enc konnte nicht verifiziert werden (Stand {sha[:8]}, "
                                 f"gemeldet {item.get('size')} Bytes). Abgleich gestoppt. Lokale Sicherung speichern.")
        return blob, sha, meta["id"]

    async def push(self, content, previous):
        require(len(content) <= LIMIT, "Verzeichnis über 1 MB. Bitte lokal sichern.")
        body = dict(branch=self.branch, message="Verschlüsseltes Verzeichnis aktualisiert",
                    content=base64.b64encode(content).decode())
        if previous:
            body["sha"] = previous
        result = await self.request("PUT", FILE, json=body)
        sha = result["content"]["sha"]
        require(sha == git_id(content), "GitHub hat eine abweichende Prüfsumme gemeldet. Erneut abgleichen.")
        return sha


def unpack(blob, cipher, salt):
    require(blob.startswith(MAGIC + salt), "Andere Sicherung oder anderer Schlüssel. Beide Stände bleiben erhalten.")
    encrypted = blob[len(MAGIC)+16:]
    try:
        data = json.loads(cipher.decrypt(encrypted))
    except InvalidToken:
        raise ValueError("Falsches Masterpasswort oder beschädigte Sicherung.") from None
    require(isinstance(data,dict) and data.get("version")==1 and
            isinstance(data.get("customers"),dict) and isinstance(data.get("sites"),dict),
            "Ungültige Verzeichnisversion.")
    return encrypted, data


def fingerprint(blob):
    return hashlib.sha256(blob).hexdigest()


class Sync:
    def __init__(self, directory):
        self.directory = directory
        self.db = directory.db
        self.db.execute("CREATE TABLE IF NOT EXISTS registry_sync(id INTEGER PRIMARY KEY CHECK(id=1),data BLOB)")
        self.error = ""

    def export(self):
        return MAGIC + self.directory.salt + self.db.execute("SELECT data FROM vault WHERE id=1").fetchone()[0]

    def config(self):
        row = self.db.execute("SELECT data FROM registry_sync WHERE id=1").fetchone()
        return json.loads(self.directory.cipher.decrypt(row[0])) if row else None

    def status(self):
        cfg = self.config() or {}
        current = fingerprint(self.export())
        return dict(repo=cfg.get("repo",""), branch=cfg.get("branch","main"), last=cfg.get("last"),
                    dirty=bool(cfg and current != cfg["base"]), error=self.error, version=current)

    def commit(self, cfg, blob, sha, expected):
        encrypted, data = unpack(blob, self.directory.cipher, self.directory.salt)
        separate(data, cfg)
        config = dict(cfg, base=fingerprint(blob), sha=sha, last=int(time.time()))
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            require(self.export()==expected, "Lokale Änderung während des Abgleichs. Erneut abgleichen.")
            if blob != expected:
                self.db.execute("UPDATE vault SET data=? WHERE id=1", (encrypted,))
            self.db.execute("INSERT OR REPLACE INTO registry_sync VALUES(1,?)", (self.directory.encode(config),))
        self.error = ""

    async def run(self, remote: Remote, settings=None):
        cfg = self.config()
        if settings:
            if cfg:
                require((cfg["repo"],cfg["branch"]) == (settings["repo"],settings["branch"]),
                        "Die zentrale Zuordnung ist fest.")
            cfg = {**(cfg or {}), **settings}
        require(cfg, "Zuerst die Zentrale verbinden.")
        local = self.export()
        separate(self.directory.read(), cfg)
        blob, sha, identity = await remote.fetch()
        require(cfg.get("github_id",identity) == identity, "Repository-Identität geändert.")
        cfg["github_id"] = identity
        separate(self.directory.read(), cfg)
        if blob == local:
            pass  # Includes an upload whose response was lost.
        elif "base" not in cfg:
            require(not blob, "Sicherung vorhanden. Für einen neuen Rechner Wiederherstellen.cmd nutzen.")
            blob = local
            sha = await remote.push(local, "")
        elif not blob:
            raise ValueError("registry.enc fehlt auf GitHub. Kein automatischer Ersatz.")
        elif sha == cfg["sha"] and fingerprint(blob) == cfg["base"]:
            blob = local
            sha = await remote.push(local, sha)
        else:
            require(fingerprint(local) == cfg["base"],
                    "Konflikt. Lokal und auf GitHub geändert. Lokal sichern und beide Stände vergleichen.")
            # Clean local copy: authenticate before replacing it in the same transaction.
        self.commit(cfg, blob, sha, local)


def restore(path, password, blob, config=None, sha=None):
    """Validate before opening a destination. Never overwrite an existing directory."""
    path = Path(path)
    require(not path.exists(), "kunden.db existiert bereits. Wiederherstellung nur in einem leeren Verzeichnis.")
    require(blob.startswith(MAGIC) and len(blob)>len(MAGIC)+16, "Keine gültige Sicherung.")
    salt = blob[len(MAGIC):len(MAGIC)+16]
    cipher = Fernet(base64.urlsafe_b64encode(derive(password,salt)))
    encrypted, data = unpack(blob,cipher,salt)
    if config:
        separate(data,config)
    path.touch(exist_ok=False)
    try:
        directory = Directory(path, password, initial=(salt,encrypted))
        try:
            if config:
                Sync(directory).commit(config,blob,sha,blob)
        finally:
            directory.db.close()
    except Exception:
        path.unlink(missing_ok=True)
        raise
