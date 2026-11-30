"""Betriebsart, ergänzt (A2328): host() zieht den Rechnernamen aus jeder Schreibweise einer Adresse, netz() ordnet ihn ein,
http_im_netz() lässt unverschlüsseltes http nur auf diesem PC und im Firmennetz zu – https ist davon nie betroffen.
Keiner dieser Tests fragt einen Namensdienst oder baut eine Verbindung auf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import socket
import tempfile
import unittest
import urllib.request
from unittest import mock

from amw import betriebsart


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        umgebung = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        betriebsart._namen.clear()
        self.addCleanup(betriebsart._namen.clear)

    def kein_netz(self):
        """Jeder Verbindungsaufbau und jede Namensauflösung lässt den Test scheitern."""
        def verboten(*a, **k):
            raise AssertionError(f"Verbindung nach außen versucht: {a[:1]}")
        for ziel, name in ((urllib.request, "urlopen"), (socket, "getaddrinfo"), (socket, "create_connection")):
            p = mock.patch.object(ziel, name, side_effect=verboten)
            p.start()
            self.addCleanup(p.stop)

    def aufloesung(self, ips):
        """Der Namensdienst antwortet mit genau diesen Adressen (ohne echte Anfrage)."""
        p = mock.patch.object(socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ips])
        p.start()
        self.addCleanup(p.stop)


class Host(Grund):
    def setUp(self):
        super().setUp()
        self.kein_netz()

    def test_mit_und_ohne_schema(self):
        for adresse, erwartet in (("https://dienst.example.com/pfad?x=1", "dienst.example.com"),
                                  ("http://192.168.1.5/", "192.168.1.5"),
                                  ("libsql://team.example.io", "team.example.io"),
                                  ("dienst.example.com", "dienst.example.com"),
                                  ("dienst.example.com/pfad", "dienst.example.com"),
                                  ("10.0.0.7", "10.0.0.7"),
                                  ("speicher", "speicher")):
            self.assertEqual(betriebsart.host(adresse), erwartet, adresse)

    def test_port_und_zugangsdaten_gehoeren_nicht_zum_namen(self):
        for adresse, erwartet in (("https://dienst.example.com:8443/x", "dienst.example.com"),
                                  ("localhost:11434", "localhost"),
                                  ("http://127.0.0.1:8780", "127.0.0.1"),
                                  ("http://nutzer:geheim@ntfy.firma.lan:8080/kanal", "ntfy.firma.lan")):
            self.assertEqual(betriebsart.host(adresse), erwartet, adresse)

    def test_ipv6_ohne_klammern(self):
        for adresse, erwartet in (("https://[::1]/x", "::1"),
                                  ("http://[::1]:8780/", "::1"),
                                  ("[2001:DB8::1]", "2001:db8::1"),
                                  ("http://[fe80::1]:80", "fe80::1")):
            self.assertEqual(betriebsart.host(adresse), erwartet, adresse)

    def test_grossschreibung_und_leerraum(self):
        for adresse, erwartet in (("HTTPS://Dienst.Example.COM/Pfad", "dienst.example.com"),
                                  ("LOCALHOST:8780", "localhost"),
                                  ("  https://dienst.example.com  ", "dienst.example.com"),
                                  ("\thttp://127.0.0.1\n", "127.0.0.1")):
            self.assertEqual(betriebsart.host(adresse), erwartet, repr(adresse))

    def test_leer_und_none(self):
        for adresse in ("", "   ", None, "http://", "https:///pfad"):
            self.assertEqual(betriebsart.host(adresse), "", repr(adresse))

    def test_kaputte_adresse_gibt_leer_statt_fehler(self):
        for adresse in ("http://[::1", "https://[2001:db8::1/x", "::::"):
            self.assertEqual(betriebsart.host(adresse), "", adresse)

    def test_kaputte_oder_leere_adresse_gilt_als_internet(self):
        for adresse in ("", None, "http://[::1", "::::", "http://"):
            self.assertEqual(betriebsart.netz(adresse, None), "internet", repr(adresse))
            self.assertEqual(betriebsart.netz(adresse), "internet", repr(adresse))       # auch mit Namensdienst: nichts gefragt


class Netz(Grund):
    def test_ohne_namensdienst(self):
        self.kein_netz()
        for adresse, stufe in (("http://LOCALHOST", "pc"), ("app.localhost:3000", "pc"), ("127.0.0.53", "pc"), ("[::1]", "pc"),
                               ("172.16.0.1", "firma"), ("http://[fe80::1]", "firma"), ("http://[fd00::5]", "firma"),
                               ("nas.home.arpa", "firma"), ("drucker.LOCAL", "firma"), ("SPEICHER", "firma"),
                               ("1.1.1.1", "internet"), ("http://[2606:4700::1111]", "internet"),
                               ("https://dienst.example.com", "internet")):
            self.assertEqual(betriebsart.netz(adresse, None), stufe, adresse)

    def test_aufgeloester_name(self):
        self.assertEqual(betriebsart.netz("https://nur-hier.example.com", lambda n: ["127.0.0.1"]), "pc")
        self.assertEqual(betriebsart.netz("https://gemischt.example.com", lambda n: ["127.0.0.1", "10.0.0.1"]), "firma")
        self.assertEqual(betriebsart.netz("https://zone.example.com", lambda n: ["fe80::1%3"]), "firma")       # Zonen-Angabe zählt nicht
        self.assertEqual(betriebsart.netz("https://unsinn.example.com", lambda n: ["kein-ip"]), "internet")
        gefragt = []
        betriebsart.netz("HTTPS://Gross.Example.COM:8443/x", lambda n: gefragt.append(n) or [])
        self.assertEqual(gefragt, ["gross.example.com"])                                                     # ohne Schema, Port, Großschreibung

    def test_namensaufloesung_wird_je_lauf_gemerkt(self):
        self.aufloesung(["10.1.2.3"])
        self.assertEqual(betriebsart.netz("https://intern.example.com"), "firma")
        self.assertEqual(betriebsart.netz("https://intern.example.com/anderer/pfad"), "firma")
        self.assertEqual(socket.getaddrinfo.call_count, 1)

    def test_nicht_aufloesbar_gilt_als_internet(self):
        p = mock.patch.object(socket, "getaddrinfo", side_effect=socket.gaierror("unbekannt"))
        p.start()
        self.addCleanup(p.stop)
        self.assertEqual(betriebsart.netz("https://weg.example.com"), "internet")


class HttpImNetz(Grund):
    def test_http_auf_diesem_pc_erlaubt(self):
        self.kein_netz()
        for adresse in ("http://localhost", "http://localhost:8780/x", "HTTP://LOCALHOST", "http://127.0.0.1", "http://127.0.0.1:8080/pfad",
                        "http://[::1]:8780/", "  http://127.0.0.1  "):
            self.assertTrue(betriebsart.http_im_netz(adresse), repr(adresse))

    def test_http_im_privaten_netz_erlaubt(self):
        self.kein_netz()
        for adresse in ("http://192.168.1.5", "http://192.168.1.5:8080", "http://10.0.0.7/x", "http://172.16.3.4", "http://[fd00::5]/",
                        "http://speicher", "http://ntfy.firma.lan", "http://nas.home.arpa:5000"):
            self.assertTrue(betriebsart.http_im_netz(adresse), adresse)

    def test_http_auf_name_der_nur_ins_firmennetz_zeigt_erlaubt(self):
        self.aufloesung(["10.1.2.3"])
        self.assertTrue(betriebsart.http_im_netz("http://intern.example.com"))

    def test_http_ins_internet_nicht(self):
        self.kein_netz()
        for adresse in ("http://8.8.8.8", "http://1.1.1.1:80/x", "http://[2606:4700::1111]/"):
            self.assertFalse(betriebsart.http_im_netz(adresse), adresse)

    def test_http_auf_oeffentlichen_oder_unbekannten_namen_nicht(self):
        self.aufloesung(["93.184.216.34"])
        self.assertFalse(betriebsart.http_im_netz("http://dienst.example.com"))
        betriebsart._namen.clear()
        self.aufloesung(["10.1.2.3", "93.184.216.34"])
        self.assertFalse(betriebsart.http_im_netz("http://halb.example.com"))
        betriebsart._namen.clear()
        self.aufloesung([])
        self.assertFalse(betriebsart.http_im_netz("http://weg.example.com"))

    def test_https_nie_betroffen(self):
        self.kein_netz()
        for adresse in ("https://localhost", "https://127.0.0.1:8443", "https://[::1]/", "https://192.168.1.5", "https://speicher",
                        "https://ntfy.firma.lan", "https://8.8.8.8", "HTTPS://10.0.0.7"):
            self.assertFalse(betriebsart.http_im_netz(adresse), adresse)

    def test_anderes_schema_leer_oder_kaputt_nicht(self):
        self.kein_netz()
        for adresse in ("", None, "   ", "http://", "http://[::1", "127.0.0.1", "localhost:8780", "libsql://192.168.1.5",
                        "ws://127.0.0.1", "httpx://127.0.0.1"):
            self.assertFalse(betriebsart.http_im_netz(adresse), repr(adresse))


if __name__ == "__main__":
    unittest.main()
