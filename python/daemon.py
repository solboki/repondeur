# -*- coding: utf-8 -*-
"""Service d'arrière-plan de Répondeur.

Reste connecté à la boîte IMAP et utilise la commande IDLE : le serveur
signale lui-même l'arrivée d'un e-mail, qui est aussitôt téléchargé.
Si le serveur ne connaît pas IDLE, le service relève toutes les minutes.
Chaque nouveau message déclenche une notification Sailfish.
"""

import faulthandler
import os
import select
import signal
import socket
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backend  # noqa: E402

IDLE_RENEW = 20 * 60       # renouveler IDLE avant la coupure serveur (29 min)
WAIT_STEP = 10             # vérification du réseau, de la configuration et de la veille
POLL_INTERVAL = 60         # relève si le serveur ne connaît pas IDLE
RESUME_GAP = 60            # écart d'horloge révélant une sortie de veille
SILENCE_LIMIT = 210        # Infomaniak envoie « OK Still here » toutes les 2 min :
                           # au-delà de 3 min 30 de silence, la connexion est suspecte

APP_SERVICE = "fr.solodki.repondeur"
ICON = "/usr/share/icons/hicolor/86x86/apps/repondeur.png"


LOG_FILE = os.path.join(backend.APP_DIR, "service.log")


def log(text):
    """Écrit dans le journal système et dans un fichier lisible sans droits."""
    print(text, flush=True)
    try:
        os.makedirs(backend.APP_DIR, exist_ok=True)
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 200000:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


_heartbeat = {"last": 0, "alive": time.monotonic()}
HANG_LIMIT = 300           # no sign of life for 5 minutes: the service is stuck


def watchdog():
    """Records that the main loop is alive, and refreshes status.json every
    minute so that the app can tell a running service from a killed one.

    The service runs in the Sailjail sandbox, which hides systemd's notify
    socket: the hang detection is done by _watchdog_thread instead."""
    _heartbeat["alive"] = time.monotonic()
    now = time.time()
    if now - _heartbeat["last"] >= backend.STATUS_HEARTBEAT:
        _heartbeat["last"] = now
        try:
            backend.touch_status()
        except OSError:
            pass


def _watchdog_thread():
    """Exits the process if the main loop has not called watchdog() for
    HANG_LIMIT seconds; systemd (Restart=always) then starts it again.
    The monotonic clock stops while the phone sleeps: no false alarm."""
    while True:
        time.sleep(30)
        silent = time.monotonic() - _heartbeat["alive"]
        if silent > HANG_LIMIT:
            log("Service bloqué depuis %d s : arrêt pour redémarrage" % silent)
            try:
                faulthandler.dump_traceback(file=_trace_file or sys.stderr, all_threads=True)
            except Exception:
                pass
            os._exit(3)


class ConfigChanged(Exception):
    pass


class NetworkChanged(Exception):
    pass


def _route_signature():
    """Adresse locale qu'utiliserait le téléphone pour sortir sur Internet
    (aucun paquet envoyé). Change quand le réseau actif change."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("1.1.1.1", 53))
        return probe.getsockname()[0]
    except OSError:
        return ""
    finally:
        probe.close()


# ------------------------------------------------------------ notifications

def _format_number(number):
    if number.startswith("+33") and len(number) == 12:
        n = "0" + number[3:]
        return " ".join(n[i:i + 2] for i in range(0, 10, 2))
    return number


_contacts = {"stamp": None, "names": {}}


def _contact_names():
    """Number (last 9 digits) -> name, read from the Sailfish contacts database
    (the Contacts permission gives the sandbox access to it). Reread only when
    the database changes."""
    stamp = None
    for candidate in backend.CONTACTS_DB_CANDIDATES:
        try:
            stamp = (candidate, os.path.getmtime(os.path.expanduser(candidate)))
            break
        except OSError:
            continue
    if stamp != _contacts["stamp"]:
        result = backend.read_contacts()
        _contacts["names"] = result["names"]
        _contacts["stamp"] = stamp
        log(result["status"])
    return _contacts["names"]


def _caller(entry):
    number = entry.get("number") or ""
    if not number:
        return "Numéro masqué"
    try:
        name = _contact_names().get(backend.number_key(number))
    except Exception as exc:
        log("Carnet d'adresses illisible : %s" % exc)
        name = None
    return name or _format_number(number)


CATEGORY_DIR = "/usr/share/lipstick/notificationcategories"
CATEGORY = "x-nemo.messaging.sms"


def notify(entry):
    """Réglage établi par essais sur le Jolla : catégorie SMS sans effet imposé,
    soit bannière, entrée dans le volet, son et lumière selon les réglages SMS
    du système. (La vibration demanderait une seconde notification, « sms.preview »
    sans texte, mais elle arrive décalée : écartée à la demande de l'utilisateur.)"""
    summary = "Message vocal de " + _caller(entry)
    body = entry.get("transcript") or "Pas de transcription."
    if len(body) > 160:
        body = body[:157].rstrip() + "…"
    batch = [(summary, body, {
        "category": ("s", CATEGORY),
        "x-nemo-preview-summary": ("s", summary),
        "x-nemo-preview-body": ("s", body),
        "x-nemo-remote-action-default": ("s", "%s / %s open" % (APP_SERVICE, APP_SERVICE)),
    })]
    _send_all(batch)


def _send_all(batch):
    """Envoie plusieurs notifications ensemble : avec gdbus, les processus sont
    lancés en parallèle pour que son, bannière et vibration coïncident."""
    if not _no_python_dbus:
        try:
            for summary, body, hints in batch:
                _notify_dbus(summary, body, hints)
            return
        except ImportError:
            _no_python_dbus.append(True)
            log("python-dbus absent : notifications envoyées par gdbus")
        except Exception as exc:
            log("Notification python-dbus impossible (%s), essai avec gdbus" % exc)
    procs = []
    for summary, body, hints in batch:
        try:
            procs.append(subprocess.Popen(_gdbus_args(summary, body, hints),
                                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE))
        except OSError as exc:
            log("Notification impossible : %s" % exc)
    for proc in procs:
        try:
            _, err = proc.communicate(timeout=10)
            if proc.returncode:
                log("Notification refusée : %s" % err.decode("utf-8", "replace").strip())
        except subprocess.TimeoutExpired:
            proc.kill()
            log("Notification : gdbus ne répond pas")


_no_python_dbus = []


def _notify_dbus(summary, body, hints):
    import dbus
    kinds = {"s": dbus.String, "b": dbus.Boolean, "i": dbus.Int32, "y": dbus.Byte}
    bus = dbus.SessionBus()
    obj = bus.get_object("org.freedesktop.Notifications", "/org/freedesktop/Notifications")
    iface = dbus.Interface(obj, "org.freedesktop.Notifications")
    iface.Notify("Répondeur", dbus.UInt32(0), ICON, summary, body,
                 ["default", "Écouter"],
                 {k: kinds[t](v) for k, (t, v) in hints.items()}, dbus.Int32(-1))


def _gv(text):
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _gv_hint(kind, value):
    if kind == "s":
        return "<%s>" % _gv(value)
    if kind == "b":
        return "<%s>" % ("true" if value else "false")
    if kind == "i":
        return "<int32 %d>" % value
    return "<byte %d>" % value


def _gdbus_args(summary, body, hints):
    text = "{" + ", ".join("%s: %s" % (_gv(k), _gv_hint(t, v))
                           for k, (t, v) in hints.items()) + "}"
    return ["gdbus", "call", "--session",
            "--dest", "org.freedesktop.Notifications",
            "--object-path", "/org/freedesktop/Notifications",
            "--method", "org.freedesktop.Notifications.Notify", "--",
            _gv("Répondeur"), "uint32 0", _gv(ICON), _gv(summary), _gv(body),
            "['default', 'Écouter']", text, "int32 -1"]


# ---------------------------------------------------------------- relève

def _config_stamp():
    try:
        return os.path.getmtime(backend.CONFIG_FILE)
    except OSError:
        return 0


def _fetch(conn):
    for entry in backend.sync(conn, log):
        log("Nouveau message : %s" % (entry.get("number") or "numéro masqué"))
        notify(entry)


def _network_changed(conn):
    """Vrai si le téléphone ne passerait plus par la même adresse locale pour
    joindre le serveur : changement Wi-Fi/4G, perte du réseau…
    Aucun paquet n'est envoyé (socket UDP simplement « orientée »)."""
    try:
        local = conn.sock.getsockname()[0]
        peer = conn.sock.getpeername()[0]
        family = conn.sock.family
    except OSError:
        return True
    probe = socket.socket(family, socket.SOCK_DGRAM)
    try:
        probe.connect((peer, 993))
        return probe.getsockname()[0] != local
    except OSError:
        return True            # plus aucune route : réseau perdu
    finally:
        probe.close()


def _wait_readable(conn, seconds):
    """Attend des données du serveur. Renvoie True si quelque chose est arrivé."""
    sock = conn.sock
    if hasattr(sock, "pending") and sock.pending():
        return True
    readable, _, _ = select.select([sock], [], [], seconds)
    return bool(readable)


def _idle_once(conn, stamp):
    """Un cycle IDLE. Revient quand un e-mail arrive, après sortie de veille
    ou au bout de IDLE_RENEW secondes. Renvoie True s'il faut relever."""
    tag = conn._new_tag()
    conn.send(tag + b" IDLE\r\n")
    line = conn.readline()
    if not line.startswith(b"+"):
        raise RuntimeError("IDLE refusé : %r" % line)

    started = time.time()
    last = started
    last_data = started
    new_mail = False
    while True:
        watchdog()
        if _wait_readable(conn, WAIT_STEP):
            line = conn.readline()
            if not line:
                raise ConnectionError("connexion fermée par le serveur")
            last_data = time.time()
            text = line.decode("utf-8", "replace").strip()
            if "Still here" not in text:
                log("Serveur : %s" % text)
            if b"EXISTS" in line or b"RECENT" in line:
                new_mail = True
                break
            continue
        now = time.time()
        if _network_changed(conn):
            raise NetworkChanged()
        if now - last_data > SILENCE_LIMIT and now - last <= RESUME_GAP:
            log("Aucune nouvelle du serveur depuis %d s : vérification de la connexion"
                % (now - last_data))
            new_mail = True
            break
        if now - last > RESUME_GAP:
            log("Sortie de veille détectée")
            new_mail = True
            break
        last = now
        if _config_stamp() != stamp:
            break
        if now - started > IDLE_RENEW:
            log("Renouvellement de la connexion IDLE")
            break

    conn.send(b"DONE\r\n")
    # Lecture bloquante : la socket a un délai de 30 s, au-delà on reconnecte.
    for _ in range(100):
        line = conn.readline()
        if not line:
            raise ConnectionError("connexion fermée par le serveur")
        if line.startswith(tag):
            break
    else:
        raise ConnectionError("réponse inattendue après DONE")
    if _config_stamp() != stamp:
        raise ConfigChanged()
    return new_mail


_retry = {"delay": 10}


def _session(cfg, stamp):
    conn = backend._connect(cfg)
    try:
        conn.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    except OSError:
        pass
    try:
        _fetch(conn)
        _retry["delay"] = 10
        if "IDLE" in conn.capabilities:
            backend.set_status("push", "Connecté, en attente des messages")
            log("Connecté en IDLE")
            while True:
                if _idle_once(conn, stamp):
                    _fetch(conn)
                else:
                    conn.noop()
        else:
            backend.set_status("poll", "Le serveur ne permet pas le push : relève chaque minute")
            log("IDLE indisponible, relève périodique")
            while True:
                for _ in range(POLL_INTERVAL // 5):
                    watchdog()
                    time.sleep(5)
                    if _config_stamp() != stamp:
                        raise ConfigChanged()
                conn.noop()
                _fetch(conn)
    finally:
        try:
            conn.sock.settimeout(3)   # connexion peut-être morte : ne pas s'y attarder
            conn.logout()
        except Exception:
            pass
        try:
            conn.shutdown()
        except Exception:
            pass


_trace_file = None


def install_stack_dump():
    """`systemctl --user kill -s USR1 repondeur-daemon` écrit dans service.log
    l'endroit exact où le service se trouve, pour diagnostiquer un blocage."""
    global _trace_file
    try:
        os.makedirs(backend.APP_DIR, exist_ok=True)
        _trace_file = open(LOG_FILE, "a")
        faulthandler.register(signal.SIGUSR1, file=_trace_file, all_threads=True)
    except (OSError, AttributeError, ValueError):
        pass


def main():
    install_stack_dump()
    log("Démarrage du service Répondeur")
    threading.Thread(target=_watchdog_thread, daemon=True).start()
    backend.remove_legacy_files()
    try:
        _contact_names()          # logs the address book status
    except Exception as exc:
        log("Carnet d'adresses illisible : %s" % exc)
    while True:
        stamp = _config_stamp()
        if not backend.is_configured():
            backend.set_status("waiting", "Compte non configuré")
            while _config_stamp() == stamp:
                watchdog()
                time.sleep(10)
            continue
        try:
            _session(backend.get_config(), stamp)
        except ConfigChanged:
            log("Configuration modifiée, reconnexion")
            _retry["delay"] = 10
            continue
        except NetworkChanged:
            log("Changement de réseau détecté, reconnexion")
            backend.set_status("error", "Changement de réseau, reconnexion…")
            _retry["delay"] = 10
            time.sleep(2)
            continue
        except Exception as exc:
            text = backend._error_text(exc)
            delay = _retry["delay"]
            log("Erreur : %s (nouvel essai dans %d s)" % (text, delay))
            backend.set_status("error", text)
            waited = 0
            route = _route_signature()
            while waited < delay and _config_stamp() == stamp:
                watchdog()
                time.sleep(5)
                waited += 5
                current = _route_signature()
                if current != route and current:
                    log("Réseau disponible (%s), nouvel essai immédiat" % current)
                    _retry["delay"] = 10
                    break
            _retry["delay"] = min(delay * 2, 300)


if __name__ == "__main__":
    if "--test-notification" in sys.argv:
        notify({"number": "", "transcript": "Ceci est une notification d'essai de Répondeur."})
        sys.exit(0)
    try:
        main()
    except KeyboardInterrupt:
        pass
