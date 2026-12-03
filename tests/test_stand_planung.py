"""A2155 (D1834 §6 Paket 4, §7, §8): /api/planung und /api/projektweg lesen den fertigen Stand (amw/stand.py). Gleich wie die frische
Rechnung – auch nach jeder Art von Änderung; aus dem Stand höchstens drei Abfragen und keine Rechnung; nach einer eigenen Handlung
wartet der erste Abruf auf die Rechnung; Schalter „stand_aus“ je Ansicht."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
import urllib.request
from unittest import mock

from amw import db, dokumente, einstellungen, kern, planung, stand, workbench
from tests.rundgang import freier_port

ANSICHTEN = {"planung": workbench.daten_planung, "projektweg": workbench.daten_projektweg}
# hängen an der Uhr oder an Dateien und dürfen zwischen zwei Rechnungen um Sekunden abweichen (Zeitklasse „minute“)
UHR = {"prognose", "rechner_heute", "token", "ki_fenster", "seit_s"}


def ohne_uhr(x):
    if isinstance(x, dict):
        return {k: ohne_uhr(v) for k, v in x.items() if k not in UHR and k != "_stand"}
    if isinstance(x, list):
        return [ohne_uhr(v) for v in x]
    return x


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "AMW_STAND_RUHE_S": "0", "AMW_STAND_WACHE": "an"})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.b = planung.bogen_neu(self.con, self.pid, "TL", "Spielstände", ziel="Z", abnahme="V")
        planung.bogen_status(self.con, self.pid, "TL", self.b, "aktiv")
        self.eins = planung.schritt_setzen(self.con, self.pid, "TL", titel="Speichern", bogen_id=self.b, agent="CC1")
        stand.leeren()
        self.addCleanup(stand.leeren)

    def frisch(self, ansicht):
        return json.loads(json.dumps(ANSICHTEN[ansicht](self.con, self.pid)))

    def aus_dem_stand(self, ansicht):
        return json.loads(json.dumps(stand.lesen(self.con, self.pid, ansicht)))


class Stand(Grund):
    def test_ansichten_wie_in_den_einstellungen(self):
        self.assertEqual(set(stand.BAUSTEINE), set(einstellungen.STAND_ANSICHTEN))

    def test_nach_jeder_art_von_aenderung_gleich_wie_frisch(self):
        zwei = {}

        def schritt_zwei():
            zwei["id"] = planung.schritt_setzen(self.con, self.pid, "TL", titel="Laden", bogen_id=self.b, agent="CC1")

        def fertig():
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (db.jetzt(), self.eins))

        def wartegrund():
            with db.schreiben(self.con):
                db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=zwei["id"], art="entwickler", bezug="Entwickler",
                             angelegt_utc=db.jetzt(), angelegt_von="TL")

        aenderungen = (
            ("Agent", lambda: kern.agent_neu(self.con, self.pid, "CC2")),
            ("Aufgabe ohne Meilenstein", lambda: kern.aufgabe_neu(self.con, self.pid, "TL", "Ohne Meilenstein", agent="CC2")),
            ("Schritt im Meilenstein", schritt_zwei),
            ("Abhängigkeit", lambda: planung.abhaengigkeit_setzen(self.con, self.pid, "TL", zwei["id"], [self.eins])),
            ("Frage", lambda: kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Welche Farbe?", [("A", "rot"), ("B", "blau")], "A",
                                             "weil", geprueft="keine Treffer")),
            ("Dokument", lambda: dokumente.ablegen_inhalt(self.con, self.pid, "CC1", b"Stand", "stand.md", titel="Stand", art="ergebnis",
                                                          aufgabe=self.eins)),
            ("Aufgabe fertig", fertig),
            ("Wartegrund", wartegrund),
            ("Meilenstein neu", lambda: planung.bogen_neu(self.con, self.pid, "TL", "Menü", ziel="Z2", abnahme="V2")),
        )
        for ansicht in ANSICHTEN:
            self.aus_dem_stand(ansicht)
        for name, tun in aenderungen:
            tun()
            for ansicht in ANSICHTEN:
                with self.subTest(aenderung=name, ansicht=ansicht):
                    d = self.aus_dem_stand(ansicht)
                    self.assertEqual(d["_stand"]["quelle"], "gerechnet")
                    self.assertEqual(ohne_uhr(d), ohne_uhr(self.frisch(ansicht)))

    def test_ruhe_liefert_den_letzten_eintrag_und_handlung_wartet(self):
        with mock.patch.dict(os.environ, {"AMW_STAND_RUHE_S": "60"}):
            for ansicht in ANSICHTEN:
                self.aus_dem_stand(ansicht)
            neu = planung.schritt_setzen(self.con, self.pid, "TL", titel="Optionen", bogen_id=self.b, agent="CC1")
            ruhig = self.aus_dem_stand("planung")
            stand.handlung()                                              # wie nach jeder Schreib-Anfrage der Seite (do_POST)
            danach = self.aus_dem_stand("planung")
        ids = lambda d: [s["id"] for b in d["boegen"] for s in b["schritte"]]
        self.assertEqual(ruhig["_stand"]["quelle"], "stand")
        self.assertNotIn(neu, ids(ruhig))
        self.assertEqual(danach["_stand"]["quelle"], "gerechnet")
        self.assertIn(neu, ids(danach))

    def test_schalter_je_ansicht(self):
        werte = einstellungen.laden()
        with mock.patch.object(einstellungen, "wert", side_effect=lambda k: ["planung"] if k == "stand_aus" else werte[k]):
            a = [self.aus_dem_stand(x)["_stand"]["quelle"] for x in ("planung", "planung", "projektweg", "projektweg")]
        self.assertEqual(a, ["frisch", "frisch", "gerechnet", "stand"])

    def test_einstellung_stand_aus(self):
        self.assertEqual(einstellungen.FELDER["stand_aus"][1]("Planung, projektweg,planung"), ["planung", "projektweg"])
        self.assertEqual(einstellungen.FELDER["stand_aus"][1](""), [])
        with self.assertRaises(ValueError):
            einstellungen.FELDER["stand_aus"][1]("planungen")


class Abrufe(Grund):
    """Über HTTP wie die Seite: gleiche Antwort wie frisch, aus dem Stand höchstens drei Abfragen und keine Rechnung."""

    def setUp(self):
        super().setUp()
        port = freier_port()
        self.srv = workbench.starten(port)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.basis = f"http://127.0.0.1:{port}"

    def holen(self, weg):
        with urllib.request.urlopen(self.basis + weg, timeout=60) as r:
            return json.loads(r.read())

    def test_gleich_wie_frisch(self):
        for ansicht in ANSICHTEN:
            with self.subTest(ansicht=ansicht):
                d = self.holen(f"/api/{ansicht}")
                if ansicht == "planung":
                    self.assertEqual(set(d["_stand"]), {"nr", "gerechnet_utc", "quelle"})
                else:                                     # die Seite Projektweg vergleicht die ganze Antwort (A2060)
                    self.assertNotIn("_stand", d)
                self.assertEqual(ohne_uhr(d), ohne_uhr(self.frisch(ansicht)))

    def test_projektweg_zweimal_gleich(self):
        """Ohne Änderung zweimal dieselbe Antwort – sonst zeichnet die Seite bei jedem Abruf neu (test_projektweg_seite)."""
        self.assertEqual(self.holen("/api/projektweg"), self.holen("/api/projektweg"))

    def test_aus_dem_stand_hoechstens_drei_abfragen(self):
        for ansicht, name in (("planung", "daten_planung"), ("projektweg", "daten_projektweg")):
            with self.subTest(ansicht=ansicht):
                self.holen(f"/api/{ansicht}")
                zaehler = {"n": 0}
                echt = db.verbinde

                def verbinde(*a, **k):
                    con = echt(*a, **k)
                    con.set_trace_callback(lambda s: zaehler.__setitem__("n", zaehler["n"] + (
                        not s.lstrip().upper().startswith(("PRAGMA", "BEGIN", "ROLLBACK")))))
                    return con
                with mock.patch.object(db, "verbinde", verbinde), mock.patch.object(workbench, name, side_effect=AssertionError("gerechnet")):
                    d = self.holen(f"/api/{ansicht}")
                self.assertEqual(d.get("_stand", {"quelle": "stand"})["quelle"], "stand")
                self.assertLessEqual(zaehler["n"], 3)


if __name__ == "__main__":
    unittest.main()
