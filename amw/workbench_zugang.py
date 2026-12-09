"""Zugang zur Workbench (Paket 2729, D2290 Gruppe 3; vorher in workbench.py): welcher Rechner und welcher Host/Origin zugelassen ist,
der Sitzungs-Schlüssel der Seite (X-AMW-Token, bei jedem Start neu) und der Server selbst. Jede Anfrage geht hier durch: lesen() vor
jeder Antwort auf GET, schreiben() vor jeder Aktion (POST) – workbench.py mit den Ansichten ist frei.
Gesperrt (abnahme.GESPERRT, Grund „Oberfläche: Kanal, Token, Zugriff“).

Sicherheit: Absender-IP im Bereich (zugelassen), Host/Origin nur localhost oder IP aus dem Bereich – nie ein Name (host_ok, gegen
DNS-Rebinding); Schreibwege nur mit dem Sitzungs-Schlüssel der Seite und passendem Host/Origin.
"""
import ipaddress
import json
import secrets
import socket
import threading
from http.server import ThreadingHTTPServer

KOERPER_MAX = 3_000_000                    # Text berichtigen bis 400 000 Zeichen


def heimnetz():
    """Der eingestellte Heimnetz-Bereich (A1643) oder None (aus)."""
    from . import einstellungen
    w = einstellungen.wert("heimnetz")
    return ipaddress.ip_network(w) if w else None


def zugelassen(ip, netz):
    """Darf dieses Gerät die Workbench benutzen? Der PC selbst immer, sonst nur Adressen im Heimnetz (wenn an)."""
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    gemappt = getattr(a, "ipv4_mapped", None)            # ::ffff:192.168.… zählt wie die IPv4-Adresse
    if gemappt:
        a = gemappt
    return a.is_loopback or (netz is not None and a.version == 4 and a in netz)


def host_ok(host, port, netz):
    """Host- bzw. Origin-Angabe: 127.0.0.1/localhost mit diesem Port, im Heimnetz auch eine IP aus dem Bereich – nie ein
    Name (Schutz gegen DNS-Rebinding: eine fremde Seite, deren Name auf den PC zeigt, kommt nicht durch)."""
    if host in (f"127.0.0.1:{port}", f"localhost:{port}"):
        return True
    if netz is None or not host:
        return False
    h, _, p = host.rpartition(":")
    if p != str(port):
        return False
    try:
        a = ipaddress.ip_address(h)
    except ValueError:
        return False
    return a.version == 4 and a in netz


def lesen(handler, port, netz):
    """Vor jeder Antwort auf GET: (Code, Antwort) bei Ablehnung, sonst None (darf lesen)."""
    if not zugelassen(handler.client_address[0], netz) or not host_ok(handler.headers.get("Host"), port, netz):
        return 403, {"fehler": "Host"}
    return None


def schreiben(handler, port, token, netz):
    """Vor jeder Aktion (POST): ((Code, Antwort), None) bei Ablehnung, sonst (None, daten) mit dem gelesenen JSON-Körper.
    Nicht zugelassener Rechner: ablehnen, ohne etwas zu lesen – er hält so keinen Thread auf (CCamwTL P574).
    A2016: Bei zugelassenen Rechnern den Körper vor den übrigen Prüfungen lesen, auch wenn die Antwort „nicht erlaubt“ ist. Kopf
    und Körper kommen oft getrennt an (http.client und Browser senden sie einzeln); schließt der Server nach der Antwort, während
    der Körper noch ungelesen ankommt, setzt Windows die Verbindung zurück, und der Absender bekommt statt der Antwort WinError
    10053 (Gesamtlauf unter Last: test_workbench.test_schreiben_nur_mit_schluessel)."""
    if not zugelassen(handler.client_address[0], netz):
        return (403, {"fehler": "nicht erlaubt"}), None
    try:
        laenge = min(int(handler.headers.get("Content-Length") or 0), KOERPER_MAX)
    except ValueError:
        laenge = None
    roh = handler.rfile.read(laenge) if laenge and laenge > 0 else b""
    herkunft = handler.headers.get("Origin")
    if not host_ok(handler.headers.get("Host"), port, netz) or (herkunft and not host_ok(herkunft.split("//", 1)[-1], port, netz)):
        return (403, {"fehler": "nicht erlaubt"}), None
    if handler.headers.get("X-AMW-Token") != token:     # meist: Seite stammt von vor einem Neustart der Workbench
        return (403, {"fehler": "nicht erlaubt", "neu_laden": True}), None
    try:
        if laenge is None:
            raise ValueError("Content-Length")
        return None, json.loads(roh or b"{}")
    except ValueError:
        return (400, {"fehler": "JSON"}), None


class Server(ThreadingHTTPServer):
    """Ohne SO_REUSEADDR: unter Windows ließe es den Port eines anderen Programms mitbenutzen – die Workbench liefe
    dann still „neben“ einem fremden Server, und der Browser sähe den fremden. Belegter Port → OSError beim Start."""
    allow_reuse_address = False
    # A1918: Warteschlange für Verbindungen, die noch nicht angenommen sind. Der Standard (5) reicht nicht: Die Seite lädt
    # beim Öffnen vieles gleichzeitig (je Projekt, A1889), jede Anfrage ist eine eigene Verbindung (HTTP/1.0). Ist der
    # Server kurz beschäftigt, nahm Windows die sechste nicht an – im Browser „Failed to fetch“, die Seite blieb leer.
    request_queue_size = 128

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def starten(baue_handler, port, im_hintergrund=True, netz="einstellung"):
    """Heimnetz an (A1643): lauscht auf allen Adressen, jede Anfrage prüft zugelassen()/host_ok(); sonst nur 127.0.0.1.
    baue_handler(port, token, netz) kommt aus workbench.py; der Schlüssel entsteht hier, je Start neu."""
    token = secrets.token_urlsafe(24)
    netz = heimnetz() if netz == "einstellung" else netz
    srv = Server(("0.0.0.0" if netz else "127.0.0.1", port), baue_handler(port, token, netz))
    srv.daemon_threads = True
    if im_hintergrund:
        threading.Thread(target=srv.serve_forever, name="workbench", daemon=True).start()
    return srv
