import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from config import STATE_PATH
from version import VERSION

REPO = "DennisB1102/MedDocSum"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASE_BY_TAG_URL = f"https://api.github.com/repos/{REPO}/releases/tags/v{{version}}"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
ASSET_NAME = "MedDocSum.exe"

_pending = None


def _parse_version(text):
    parts = []
    for chunk in text.lstrip("vV").split(".")[:3]:
        digits = ""
        for ch in chunk:
            if not ch.isdigit():
                break
            digits += ch
        parts.append(int(digits or 0))
    return tuple(parts)


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def check_for_update():
    global _pending
    _pending = None
    request = urllib.request.Request(
        API_URL, headers={"User-Agent": "MedDocSum-Updater", "Accept": "application/vnd.github+json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            release = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"available": False}
        return {"available": False, "error": f"Update-Server meldet Fehler {exc.code}."}
    except Exception:
        return {"available": False, "error": "Update-Server nicht erreichbar."}

    tag = release.get("tag_name", "")
    if _parse_version(tag) <= _parse_version(VERSION):
        return {"available": False}

    asset = next((a for a in release.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset or not str(asset.get("browser_download_url", "")).startswith(DOWNLOAD_PREFIX):
        return {"available": False, "error": f"Die neue Version {tag} enthält keine {ASSET_NAME}."}

    _pending = {
        "url": asset["browser_download_url"],
        "digest": asset.get("digest") or "",
        "size": asset.get("size") or 0,
    }
    return {"available": True, "version": tag.lstrip("vV"), "can_install": is_frozen()}


def _download(url, target, expected_digest):
    request = urllib.request.Request(url, headers={"User-Agent": "MedDocSum-Updater"})
    sha = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as out:
        first = True
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            if first and not chunk.startswith(b"MZ"):
                raise RuntimeError("Heruntergeladene Datei ist keine Windows-Programmdatei.")
            first = False
            sha.update(chunk)
            out.write(chunk)
    if expected_digest.startswith("sha256:") and sha.hexdigest() != expected_digest[len("sha256:"):]:
        raise RuntimeError("Prüfsumme der Update-Datei stimmt nicht überein.")


def swap(exe, new):
    """Ersetzt die laufende exe. Windows erlaubt das Umbenennen, aber nicht das Ueberschreiben."""
    old = exe.with_name(exe.name + ".old")
    old.unlink(missing_ok=True)
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except Exception:
        os.replace(old, exe)
        raise


def launch(exe):
    env = dict(os.environ)
    # Sonst erbt die neue exe den Entpack-Ordner der alten und startet nicht sauber.
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe)], env=env, creationflags=flags, close_fds=True, cwd=str(exe.parent))


def download_and_install():
    if _pending is None:
        return {"ok": False, "error": "Es ist kein Update vorbereitet."}
    if not is_frozen():
        return {"ok": False, "error": "Updates lassen sich nur in der installierten exe einspielen."}

    exe = Path(sys.executable).resolve()
    new = exe.with_name(exe.name + ".new")
    try:
        _download(_pending["url"], new, _pending["digest"])
        swap(exe, new)
    except Exception as exc:
        new.unlink(missing_ok=True)
        return {"ok": False, "error": f"Update fehlgeschlagen: {exc}"}

    launch(exe)
    return {"ok": True}


def _read_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(state):
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def _fetch_notes(version):
    request = urllib.request.Request(
        RELEASE_BY_TAG_URL.format(version=version),
        headers={"User-Agent": "MedDocSum-Updater", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.load(response).get("body") or ""
    except Exception:
        return ""
    body = body.replace("\r\n", "\n")
    body = re.sub(r"^\s{0,3}#{1,6}\s*", "", body, flags=re.MULTILINE).replace("**", "")
    return body.strip()[:1500]


def whats_new(existing_install):
    """Liefert einmalig die Versionshinweise, wenn die App in einer neueren Version als zuletzt gestartet wird."""
    state = _read_state()
    last = state.get("last_seen_version")
    if last == VERSION:
        return None
    state["last_seen_version"] = VERSION
    _write_state(state)
    if last is None and not existing_install:
        return None  # frische Installation
    if last is not None and _parse_version(last) >= _parse_version(VERSION):
        return None  # Downgrade
    return {"version": VERSION, "notes": _fetch_notes(VERSION)}


def cleanup_after_update():
    if is_frozen():
        exe = Path(sys.executable).resolve()
        try:
            exe.with_name(exe.name + ".old").unlink(missing_ok=True)
        except OSError:
            pass
