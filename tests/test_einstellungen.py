"""Tests für das Zahnrad: Einstellungen des PCs, Projekt, Agenten, Online-Seite; was nur am PC geändert werden darf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import abgleich, aktionen, db, einstellungen, kern, workbench


class Einstellungen(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.alt = {k: os.environ.get(k) for k in ("AMW_DB", "LOCALAPPDATA")}
        os.environ["AMW_DB"] = os.path.join(self.ordner.name, "amw.db")
        os.environ["LOCALAPPDATA"] = self.ordner.name
        self.con = db.anlegen()
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.online = os.path.join(self.ordner.name, "online.db")
        os.makedirs(os.path.join(self.ordner.name, "amw"))
        with open(abgleich.zugang_pfad(), "w", encoding="utf-8") as f:
            json.dump({"sqlite": self.online, "url": "libsql://x.turso.io", "token": "GEHEIM-123"}, f)  # geheimnis: beispiel
        abgleich.SqliteSpeicher(self.online).ausfuehren([(s, []) for s in abgleich.SCHEMA])

    def tearDown(self):
        self.con.close()
        for k, v in self.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.ordner.cleanup()

    def tun(self, teil, daten, kanal="seite"):
        return aktionen.ausfuehren(self.con, self.pid, f"/api/einstellungen/{teil}", daten, kanal)

    def test_pc_vorgaben_speichern_und_pruefen(self):
        self.assertEqual(einstellungen.laden()["port"], 8780)
        self.tun("pc", {"port": 8790, "aufsicht_s": 45, "bruecke_an": "aus"})
        e = einstellungen.laden()
        self.assertEqual((e["port"], e["aufsicht_s"], e["bruecke_an"]), (8790, 45, False))
        with self.assertRaises(aktionen.Ungueltig):
            self.tun("pc", {"port": 80})
        with self.assertRaises(aktionen.Ungueltig):
            self.tun("pc", {"db_pfad": "C:/gibt/es/nicht/x.db"})
        with self.assertRaises(aktionen.Ungueltig):
            self.tun("pc", {"unbekannt": 1})

    def test_pc_und_turso_nicht_aus_dem_netz(self):
        for teil in ("pc", "turso"):
            with self.assertRaises(aktionen.Ungueltig):
                self.tun(teil, {"port": 9000}, kanal="netz")
        self.assertEqual(einstellungen.laden()["port"], 8780)

    def test_projekt_und_agenten(self):
        self.tun("projekt", {"takt_min": 60, "speicher_grenze_gb": 12}, kanal="netz")
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt").fetchone()[0])
        self.assertEqual((e["takt_min"], e["speicher_grenze_gb"]), (60, 12))
        with self.assertRaises(kern.AmwFehler):
            self.tun("projekt", {"takt_min": 5000})
        self.tun("agent", {"kennung": "CC1", "soll": "ruht", "rolle": "", "empfaengt_rund": False, "puls_grenze_s": 600})
        a = self.con.execute("SELECT soll, rolle, empfaengt_rund, puls_grenze_s FROM agent WHERE kennung = 'CC1'").fetchone()
        self.assertEqual(tuple(a), ("ruht", None, 0, 600))
        self.tun("agent", {"kennung": "CC9", "neu": True, "grenzen": "nur Doku"}, kanal="netz")
        self.assertEqual(self.con.execute("SELECT zustaendig FROM agent WHERE kennung = 'CC9'").fetchone()[0], "nur Doku")   # „grenzen“ = früherer Name
        self.tun("agent", {"kennung": "CC9", "fachgebiet": "Doku", "arbeitsweise": "desktop", "fasst_nicht_an": "Code"})
        self.assertEqual(tuple(self.con.execute("SELECT rolle, fachgebiet, arbeitsweise, fasst_nicht_an FROM agent WHERE kennung = 'CC9'").fetchone()),
                         (None, "Doku", "desktop", "Code"))
        for falsch in ({"kennung": "CC9", "neu": True}, {"kennung": "Entwickler", "neu": True},
                       {"kennung": "CC1", "soll": "vielleicht"}, {"kennung": "CC1", "id": 3}):
            with self.assertRaises((kern.AmwFehler, aktionen.Ungueltig)):
                self.tun("agent", falsch)
        with self.assertRaises(kern.AmwFehler):                       # Agenten selbst dürfen das nicht
            kern.agent_einstellen(self.con, self.pid, "CC1", "CC1", soll="aus")

    def test_online_seite_im_online_speicher(self):
        self.tun("web", {"leerlauf_min": 60, "fehl_je_ip": 4}, kanal="netz")
        self.assertEqual(abgleich.web_einstellungen(abgleich.SqliteSpeicher(self.online))["leerlauf_min"], 60)
        with self.assertRaises(aktionen.Ungueltig):
            self.tun("web", {"leerlauf_min": 1})

    def test_ansicht_ohne_geheimnisse(self):
        d = workbench.daten_einstellungen(self.con, self.pid)
        self.assertNotIn("GEHEIM-123", json.dumps(d))
        self.assertTrue(d["turso"]["schluessel_gespeichert"])
        self.assertEqual(d["web"]["leerlauf_min"], 30)
        self.assertIn("/api/einstellungen", abgleich.ansichten(self.con, self.pid))


if __name__ == "__main__":
    unittest.main()


class NichtsGehtVerloren(unittest.TestCase):
    """A1703 (Marcel 14.11. 13:41): „Gespeichert“, trotzdem stand heimnetz danach leer in der Datei. Speichern liest die Datei,
    mischt die neuen Werte hinein und schreibt alles zurück – war sie im Moment gesperrt oder halb geschrieben, galt sie als
    leer, und es blieb nur der neue Wert stehen. Jetzt: kurz erneut lesen, im Zweifel nichts überschreiben."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        alt = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.ordner.name
        self.addCleanup(lambda: os.environ.__setitem__("LOCALAPPDATA", alt) if alt else os.environ.pop("LOCALAPPDATA", None))
        einstellungen.speichern({"heimnetz": "192.168.178.0/24", "port": 8781})

    def test_kurz_gesperrt_kein_verlust(self):
        from unittest import mock
        echt, n = open, {"x": 0}
        def oeffnen(datei, *a, **k):
            if str(datei) == einstellungen.pfad() and "w" not in (a[0] if a else k.get("mode", "r")) and n["x"] < 3:
                n["x"] += 1
                raise PermissionError(13, "Der Prozess kann nicht auf die Datei zugreifen")   # Windows: gerade gesperrt
            return echt(datei, *a, **k)
        with mock.patch("builtins.open", side_effect=oeffnen), mock.patch.object(einstellungen, "LESEN_PAUSE_S", 0, create=True):
            einstellungen.speichern({"sprache": "de"})
        d = json.load(open(einstellungen.pfad(), encoding="utf-8"))
        self.assertEqual((d["heimnetz"], d["port"], d["sprache"]), ("192.168.178.0/24", 8781, "de"))

    def test_kaputte_datei_wird_nicht_ueberschrieben(self):
        from unittest import mock
        with open(einstellungen.pfad(), "w", encoding="utf-8") as f:
            f.write('{"heimnetz": "192.168.178.0/24", "port": 87')            # halb geschrieben
        with mock.patch.object(einstellungen, "LESEN_PAUSE_S", 0, create=True), self.assertRaises(ValueError) as e:
            einstellungen.speichern({"sprache": "de"})
        self.assertIn("nichts gespeichert", str(e.exception))
        self.assertEqual(open(einstellungen.pfad(), encoding="utf-8").read(), '{"heimnetz": "192.168.178.0/24", "port": 87')

    def test_ohne_datei_wie_bisher(self):
        os.remove(einstellungen.pfad())
        einstellungen.speichern({"sprache": "de"})
        self.assertEqual(json.load(open(einstellungen.pfad(), encoding="utf-8")), {"sprache": "de"})
