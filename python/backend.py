# -*- coding: utf-8 -*-
"""Moteur de l'application Répondeur.

Relève par IMAP les e-mails envoyés par le répondeur OVHcloud
(modèle telephony/voicemailNewMessage), en extrait le numéro,
la date, la transcription et le fichier MP3, et tient un index local.
"""

import email
import fcntl
import email.utils
import imaplib
import json
import os
import re
import socket
import ssl
import threading
import time
from email import policy

APP_DIR = os.path.expanduser("~/.local/share/fr.solodki/repondeur")
AUDIO_DIR = os.path.join(APP_DIR, "audio")
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
INDEX_FILE = os.path.join(APP_DIR, "index.json")
NAMES_FILE = os.path.join(APP_DIR, "names.json")
STATUS_FILE = os.path.join(APP_DIR, "status.json")
LOCK_FILE = os.path.join(APP_DIR, ".lock")

OVH_SENDER = "no-reply@ovh.fr"
OVH_DOMAIN = "ovh.fr"
OVH_TEMPLATE = "telephony/voicemailNewMessage"
# Larger e-mails are ignored: a real voicemail weighs a few hundred kB.
MAX_MESSAGE_SIZE = 20 * 1024 * 1024

DEFAULT_CONFIG = {
    "host": "mail.infomaniak.com",
    "port": 993,
    "user": "",
    "password": "",
    "folder": "INBOX",
    "deleteOnServer": True,
    "interval": 15,
    # Name the receiving mail server gives itself in its Authentication-Results
    # headers. Only its DMARC verdict is trusted to tell real OVHcloud e-mails
    # from forged ones. Empty: no check (not recommended).
    "trustedAuthServ": "mx.infomaniak.com",
}

class _IndexLock:
    """Verrou partagé entre l'interface et le service d'arrière-plan."""

    def __init__(self):
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._file = None

    def __enter__(self):
        self._thread_lock.acquire()
        if self._depth == 0:
            os.makedirs(APP_DIR, exist_ok=True)
            self._file = open(LOCK_FILE, "a")
            fcntl.flock(self._file, fcntl.LOCK_EX)
        self._depth += 1
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        if self._depth == 0:
            fcntl.flock(self._file, fcntl.LOCK_UN)
            self._file.close()
            self._file = None
        self._thread_lock.release()
        return False


_lock = _IndexLock()


# ---------------------------------------------------------------- fichiers

def _ensure_dirs():
    os.makedirs(AUDIO_DIR, exist_ok=True)


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _load_index():
    data = _read_json(INDEX_FILE, {})
    data.setdefault("messages", [])
    data.setdefault("deletedUids", [])
    return data


# ---------------------------------------------------------- configuration

def get_config():
    _ensure_dirs()
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(_read_json(CONFIG_FILE, {}))
    return cfg


def save_config(cfg):
    _ensure_dirs()
    current = get_config()
    for key in DEFAULT_CONFIG:
        if key in cfg:
            current[key] = cfg[key]
    current["port"] = int(current["port"] or 993)
    current["interval"] = int(current["interval"] or 0)
    _write_json(CONFIG_FILE, current)
    return True


def is_configured():
    cfg = get_config()
    return bool(cfg["host"] and cfg["user"] and cfg["password"])


# ----------------------------------------------------------------- analyse

_TIMING = re.compile(r"^\s*\d{1,2}:\d{2}(\.\d+)?\s*->\s*\d{1,2}:\d{2}(\.\d+)?\s*$")
_CALLER = re.compile(r"provenant du num[ée]ro\s+(\S+)\s+vers votre num[ée]ro\s+(\S+?)\.?\s*$",
                     re.MULTILINE)
_DURATION = re.compile(r"message de\s+(\d+)\s+seconde")


def normalize_number(raw):
    """Met un numéro au format international +33…, ou renvoie '' s'il est masqué."""
    if not raw:
        return ""
    if raw.strip().lower() in ("anonymous", "anonyme", "unknown", "inconnu"):
        return ""
    digits = re.sub(r"[^\d+]", "", raw)
    if not digits:
        return ""
    if digits.startswith("+"):
        return digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    if digits.startswith("0") and len(digits) == 10:
        return "+33" + digits[1:]
    if digits.startswith("33") and len(digits) == 11:
        return "+" + digits
    return digits


def _mp3_duration(data):
    """Durée exacte d'un MP3 à débit constant, en secondes (0 si inconnue)."""
    try:
        pos = 0
        if data[:3] == b"ID3":
            size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | \
                   ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
            pos = 10 + size
        while pos < len(data) - 4:
            if data[pos] == 0xFF and (data[pos + 1] & 0xE0) == 0xE0:
                break
            pos += 1
        h = data[pos:pos + 4]
        version = (h[1] >> 3) & 0x03      # 3 = MPEG1, 2 = MPEG2, 0 = MPEG2.5
        layer = (h[1] >> 1) & 0x03        # 1 = Layer III
        index = (h[2] >> 4) & 0x0F
        if layer != 1 or index in (0, 15):
            return 0
        if version == 3:
            rates = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
        else:
            rates = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
        bitrate = rates[index] * 1000
        return round((len(data) - pos) * 8 / bitrate, 1)
    except (IndexError, ZeroDivisionError):
        return 0


class Forged(Exception):
    """An e-mail that looks like an OVHcloud voicemail but was not sent by OVHcloud."""


def check_authentic(msg, authserv):
    """Raise Forged unless msg really comes from OVHcloud.

    Anyone can send an e-mail with the OVHcloud template header, a made-up
    caller number and a made-up transcription. OVHcloud does not sign these
    e-mails (no DKIM), but its domain passes DMARC through SPF, and the
    receiving server records the verdict in an Authentication-Results header.
    A sender can add fake Authentication-Results headers but cannot remove the
    server's own, so every DMARC verdict bearing the server's name must say
    "pass" for ovh.fr, and there must be at least one."""
    sender = email.utils.parseaddr(msg.get("From") or "")[1].lower()
    if sender != OVH_SENDER:
        raise Forged("expéditeur %s" % (sender or "absent"))
    if not authserv:
        return
    verdicts = []
    for header in msg.get_all("Authentication-Results") or []:
        text = " ".join(str(header).split())
        server, _, results = text.partition(";")
        if server.strip().lower() != authserv.lower():
            continue
        for result in results.split(";"):
            m = re.search(r"\bdmarc=(\w+)", result)
            if m:
                d = re.search(r"header\.from=([^\s;]+)", result)
                verdicts.append((m.group(1).lower(), (d.group(1) if d else "").lower()))
    if not verdicts:
        raise Forged("aucun contrôle DMARC de %s" % authserv)
    for verdict, domain in verdicts:
        if verdict != "pass" or domain != OVH_DOMAIN:
            raise Forged("DMARC %s pour %s" % (verdict, domain or "?"))


def parse_message(raw_bytes, authserv=None):
    """Analyse un e-mail OVHcloud. Renvoie (entrée, octets MP3) ou None.
    With authserv, raises Forged for an e-mail that imitates OVHcloud."""
    msg = email.message_from_bytes(raw_bytes, policy=policy.default)
    if (msg.get("X-Ovh-Template") or "").strip() != OVH_TEMPLATE:
        return None
    if authserv is not None:
        check_authentic(msg, authserv)

    body = ""
    audio = None
    audio_name = None
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype == "text/plain" and not body:
            body = part.get_content()
        elif ctype.startswith("audio/") and audio is None:
            audio = part.get_payload(decode=True)
            audio_name = part.get_filename()

    caller = ""
    called = ""
    m = _CALLER.search(body)
    if m:
        caller = m.group(1)
        called = m.group(2)
    else:
        subj = msg.get("Subject") or ""
        caller = subj.replace("Message vocal du", "").strip()

    transcript = ""
    start = body.find("Voici la transcription")
    if start >= 0:
        start = body.find("\n", start)
        end = body.find("Attention :", start)
        chunk = body[start:end if end >= 0 else len(body)]
        lines = [l.strip() for l in chunk.splitlines()]
        lines = [l for l in lines if l and not _TIMING.match(l)]
        transcript = " ".join(lines)

    try:
        date = email.utils.parsedate_to_datetime(msg.get("Date")).isoformat()
    except (TypeError, ValueError):
        date = ""

    duration = _mp3_duration(audio) if audio else 0
    if not duration:
        d = _DURATION.search(body)
        duration = int(d.group(1)) if d else 0

    ident = (os.path.splitext(audio_name)[0] if audio_name
             else (msg.get("Message-ID") or "").strip("<>"))
    ident = re.sub(r"[^A-Za-z0-9._-]", "_", ident) or "message"

    entry = {
        "id": ident,
        "number": normalize_number(caller),
        "rawNumber": caller,
        "calledNumber": normalize_number(called),
        "date": date,
        "duration": duration,
        "transcript": transcript,
        "audio": "",
        "read": False,
    }
    return entry, audio


# -------------------------------------------------------------------- IMAP

def _connect(cfg):
    ctx = ssl.create_default_context()
    try:
        conn = imaplib.IMAP4_SSL(cfg["host"], int(cfg["port"]), ssl_context=ctx, timeout=30)
    except TypeError:  # Python < 3.9 : pas de paramètre timeout
        socket.setdefaulttimeout(30)
        conn = imaplib.IMAP4_SSL(cfg["host"], int(cfg["port"]), ssl_context=ctx)
    conn.login(cfg["user"], cfg["password"])
    typ, _ = conn.select(_quote(cfg["folder"] or "INBOX"))
    if typ != "OK":
        raise RuntimeError("Dossier introuvable : %s" % cfg["folder"])
    # UIDs only mean something together with the folder's UIDVALIDITY: if the
    # server renumbers the folder, an old UID may name another e-mail.
    _, value = conn.response("UIDVALIDITY")
    conn.uid_validity = value[0].decode() if value and value[0] else ""
    return conn


def _quote(name):
    return '"%s"' % name.replace('"', '\\"')


def _error_text(exc):
    text = str(exc)
    if isinstance(exc, imaplib.IMAP4.error) and "auth" in text.lower():
        return "Identifiant ou mot de passe refusé par le serveur."
    if isinstance(exc, (OSError, ssl.SSLError)):
        return "Connexion impossible au serveur (%s)." % text
    return text or exc.__class__.__name__


def _check_uid_validity(conn, index, log):
    """Forget every stored UID if the server renumbered the folder."""
    current = getattr(conn, "uid_validity", "")
    previous = index.get("uidValidity", "")
    if current and previous and current != previous:
        log("UIDVALIDITY changée (%s -> %s) : UID oubliés" % (previous, current))
        for m in index["messages"]:
            m.pop("uid", None)
        index["deletedUids"] = []
    if current:
        index["uidValidity"] = current


def sync(conn, log=None):
    """Télécharge les nouveaux messages par une connexion ouverte.
    Renvoie la liste des entrées ajoutées. log(text) receives notable events,
    such as rejected forged e-mails."""
    log = log or (lambda text: None)
    authserv = (get_config().get("trustedAuthServ") or "").strip()
    with _lock:
        _ensure_dirs()
        index = _load_index()
        _check_uid_validity(conn, index, log)
        by_id = {m["id"]: m for m in index["messages"]}
        added = []
        try:
            # Pas de recherche par expéditeur : chez certains hébergeurs, l'index de
            # recherche est mis à jour avec retard et ignore les e-mails tout juste
            # arrivés. On liste toute la boîte et on vérifie nous-mêmes l'en-tête.
            typ, data = conn.uid("SEARCH", None, "ALL")
            if typ != "OK":
                raise RuntimeError("Recherche refusée par le serveur")
            uids = [u.decode() for u in data[0].split()] if data and data[0] else []
            present = set(uids)
            # Ignored UIDs no longer on the server will never come back: drop them,
            # so that the list does not grow forever.
            index["deletedUids"] = [u for u in index["deletedUids"] if u in present]
            known = {m.get("uid") for m in index["messages"]} | set(index["deletedUids"])
            new = [u for u in uids if u not in known]
            for uid in _ovh_uids(conn, new, index, log):
                typ, parts = conn.uid("FETCH", uid, "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if typ != "OK" or raw is None:
                    continue
                try:
                    parsed = parse_message(raw, authserv)
                except Forged as exc:
                    log("E-mail UID %s rejeté, faux message vocal : %s" % (uid, exc))
                    index["deletedUids"].append(uid)
                    continue
                if parsed is None:
                    index["deletedUids"].append(uid)
                    continue
                entry, audio = parsed
                if entry["id"] in by_id:
                    # Already known (UIDs forgotten after a renumbering): only
                    # record the new UID, keep the read state and the audio file.
                    by_id[entry["id"]]["uid"] = uid
                    continue
                entry["uid"] = uid
                by_id[entry["id"]] = entry
                if audio:
                    path = os.path.join(AUDIO_DIR, entry["id"] + ".mp3")
                    with open(path, "wb") as f:
                        f.write(audio)
                    entry["audio"] = path
                index["messages"].append(entry)
                added.append(entry)
        finally:
            _write_json(INDEX_FILE, index)
        return added


_UID_RE = re.compile(rb"UID (\d+)")


_SIZE_RE = re.compile(rb"RFC822\.SIZE (\d+)")


def _ovh_uids(conn, uids, index, log):
    """Parmi des e-mails inconnus, renvoie ceux qui viennent du répondeur OVHcloud
    (lecture du seul en-tête). Les autres sont mémorisés pour être ignorés."""
    result = []
    for start in range(0, len(uids), 50):
        batch = uids[start:start + 50]
        typ, parts = conn.uid("FETCH", ",".join(batch),
                              "(UID RFC822.SIZE BODY.PEEK[HEADER.FIELDS (X-OVH-TEMPLATE)])")
        if typ != "OK":
            continue
        seen = set()
        for part in parts:
            if not isinstance(part, tuple):
                continue
            m = _UID_RE.search(part[0])
            if not m:
                continue
            uid = m.group(1).decode()
            seen.add(uid)
            header = email.message_from_bytes(part[1], policy=policy.default)
            size = _SIZE_RE.search(part[0])
            if size and int(size.group(1)) > MAX_MESSAGE_SIZE:
                log("E-mail UID %s ignoré : %s octets" % (uid, size.group(1)))
                index["deletedUids"].append(uid)
            elif (header.get("X-Ovh-Template") or "").strip() == OVH_TEMPLATE:
                result.append(uid)
            else:
                index["deletedUids"].append(uid)
    return result


def check_mail():
    """Relève manuelle depuis l'interface. Renvoie {ok, added, error}."""
    if not is_configured():
        return {"ok": False, "added": 0, "error": "Compte non configuré."}
    try:
        conn = _connect(get_config())
        try:
            added = sync(conn)
        finally:
            try:
                conn.logout()
            except Exception:
                pass
    except Exception as exc:
        return {"ok": False, "added": 0, "error": _error_text(exc)}
    return {"ok": True, "added": len(added), "error": ""}


def test_connection(cfg):
    merged = get_config()
    merged.update(cfg)
    try:
        conn = _connect(merged)
        conn.logout()
        return {"ok": True, "error": ""}
    except Exception as exc:
        return {"ok": False, "error": _error_text(exc)}


# --------------------------------------------------------------- messages

def list_messages():
    index = _load_index()
    msgs = [m for m in index["messages"] if not m.get("audio") or os.path.exists(m["audio"])]
    msgs.sort(key=lambda m: m.get("date", ""), reverse=True)
    return msgs


def unread_count():
    return sum(1 for m in _load_index()["messages"] if not m.get("read"))


def set_read(ident, read=True):
    return set_read_many([ident], read)


def set_read_many(idents, read=True):
    wanted = set(idents)
    with _lock:
        index = _load_index()
        for m in index["messages"]:
            if m["id"] in wanted:
                m["read"] = bool(read)
        _write_json(INDEX_FILE, index)
    return True


def delete_message(ident):
    return delete_messages([ident])


def delete_messages(idents):
    """Supprime des messages localement, et sur le serveur si l'option est active
    (une seule connexion pour tout le lot)."""
    wanted = set(idents)
    with _lock:
        cfg = get_config()
        index = _load_index()
        targets = [m for m in index["messages"] if m["id"] in wanted]
        if not targets:
            return {"ok": True, "error": ""}
        index["messages"] = [m for m in index["messages"] if m["id"] not in wanted]
        uids = [m["uid"] for m in targets if m.get("uid")]
        index["deletedUids"].extend(uids)
        for m in targets:
            if m.get("audio"):
                try:
                    os.remove(m["audio"])
                except OSError:
                    pass
        _write_json(INDEX_FILE, index)

        if cfg.get("deleteOnServer") and uids and is_configured():
            try:
                conn = _connect(cfg)
                try:
                    validity = index.get("uidValidity", "")
                    if not validity or conn.uid_validity != validity:
                        # The stored UIDs may name other e-mails: delete nothing.
                        return {"ok": False, "error": "Supprimé du téléphone, mais pas du "
                                "serveur : la boîte a été renumérotée, relevez-la d'abord."}
                    conn.uid("STORE", ",".join(uids), "+FLAGS", "(\\Deleted)")
                    conn.expunge()
                finally:
                    conn.logout()
            except Exception as exc:
                return {"ok": False, "error": "Supprimé du téléphone, mais pas du serveur : "
                                              + _error_text(exc)}
        return {"ok": True, "error": ""}


# ------------------------------------------------- partage avec le service

def index_stamp():
    """Date de dernière modification de l'index, pour recharger la liste."""
    try:
        return os.path.getmtime(INDEX_FILE)
    except OSError:
        return 0


def remove_legacy_files():
    """names.json was a copy of contact names written by the app for the
    service; the service now reads the contacts itself."""
    try:
        os.remove(NAMES_FILE)
    except OSError:
        pass


def set_status(state, detail=""):
    _ensure_dirs()
    _write_json(STATUS_FILE, {"state": state, "detail": detail, "time": time.time()})


STATUS_HEARTBEAT = 60      # the service refreshes status.json this often
STATUS_STALE = 300         # silent this long, it is considered stopped


def touch_status():
    """Refresh the time of status.json, to show that the service is alive."""
    status = _read_json(STATUS_FILE, {})
    if status:
        set_status(status.get("state", ""), status.get("detail", ""))


def get_status():
    """État du service d'arrière-plan : push, poll, waiting, error ou stopped."""
    status = _read_json(STATUS_FILE, {})
    if not status:
        return {"state": "stopped", "detail": "", "time": 0}
    if time.time() - status.get("time", 0) > STATUS_STALE:
        # A service killed without warning leaves its last state behind.
        return {"state": "stopped", "detail": "", "time": status.get("time", 0)}
    return status


# ------------------------------------------------------- carnet d'adresses

CONTACTS_DB_CANDIDATES = [
    "~/.local/share/system/privileged/Contacts/qtcontacts-sqlite/contacts.db",
    "~/.local/share/system/Contacts/qtcontacts-sqlite/contacts.db",
]


def number_key(number):
    digits = re.sub(r"[^0-9]", "", number or "")
    return digits[-9:] if len(digits) >= 9 else ""


def _read_db(sqlite3, path):
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=5)
    try:
        return _query_contacts(db)
    finally:
        db.close()


def _read_db_copy(sqlite3, path):
    """Read a private copy of the database and its write-ahead log. In the
    Sailjail sandbox the contacts folder may be read-only, and SQLite cannot
    open a WAL database read-only without writing its -shm file next to it.
    The copy is deleted at once."""
    import shutil
    import tempfile
    _ensure_dirs()
    tmp = tempfile.mkdtemp(prefix=".contacts-", dir=APP_DIR)
    try:
        copy = os.path.join(tmp, "contacts.db")
        shutil.copyfile(path, copy)
        if os.path.exists(path + "-wal"):
            shutil.copyfile(path + "-wal", copy + "-wal")
        db = sqlite3.connect(copy, timeout=5)
        try:
            return _query_contacts(db)
        finally:
            db.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_contacts():
    """Lit la base SQLite des contacts de Sailfish.
    Renvoie {names: {9 derniers chiffres: nom}, status: texte}."""
    try:
        import sqlite3
    except ImportError:
        return {"names": {}, "status": "Module sqlite3 absent de Python."}

    tried = []
    for candidate in CONTACTS_DB_CANDIDATES:
        path = os.path.expanduser(candidate)
        if not os.path.exists(path):
            tried.append("%s : absent" % path)
            continue
        names = None
        how = ""
        for reader, label in ((_read_db, ""), (_read_db_copy, " (copie)")):
            try:
                names, count = reader(sqlite3, path)
                how = label
                break
            except (sqlite3.Error, sqlite3_error, OSError) as exc:
                tried.append("%s%s : %s" % (path, label, exc))
        if names:
            return {"names": names,
                    "status": "Carnet d'adresses%s : %d contacts, %d numéros reconnus."
                              % (how, count, len(names))}
        if names is not None:
            tried.append("%s : aucun numéro" % path)
    return {"names": {}, "status": "Carnet d'adresses illisible. " + " ; ".join(tried)}


def _columns(db, table):
    return {row[1] for row in db.execute("PRAGMA table_info(%s)" % table)}


def _query_contacts(db):
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "Contacts" not in tables or "PhoneNumbers" not in tables:
        raise sqlite3_error("tables attendues absentes : %s" % ", ".join(sorted(tables)))
    ccols = _columns(db, "Contacts")
    pcols = _columns(db, "PhoneNumbers")

    # Nom affiché : colonne displayLabel, sinon table Names, sinon prénom + nom.
    if "displayLabel" in ccols:
        name_sql = "c.displayLabel"
        join = ""
    elif "Names" in tables:
        name_sql = "TRIM(COALESCE(n.firstName,'') || ' ' || COALESCE(n.lastName,''))"
        join = "LEFT JOIN Names n ON n.contactId = c.contactId"
    else:
        name_sql = "TRIM(COALESCE(c.firstName,'') || ' ' || COALESCE(c.lastName,''))"
        join = ""
    where = []
    if "deleted" in ccols:
        where.append("COALESCE(c.deleted, 0) = 0")
    if "changeFlags" in ccols:
        where.append("(COALESCE(c.changeFlags, 0) & 4) = 0")   # 4 = supprimé
    number_cols = [c for c in ("normalizedNumber", "phoneNumber") if c in pcols]
    sql = ("SELECT %s, %s FROM PhoneNumbers p JOIN Contacts c ON c.contactId = p.contactId %s %s"
           % (name_sql, ", ".join("p." + c for c in number_cols), join,
              ("WHERE " + " AND ".join(where)) if where else ""))
    names = {}
    contacts = set()
    for row in db.execute(sql):
        label = (row[0] or "").strip()
        if not label:
            continue
        for number in row[1:]:
            key = number_key(number)
            if key and key not in names:
                names[key] = label
                contacts.add(label)
    return names, len(contacts)


class sqlite3_error(Exception):
    pass
