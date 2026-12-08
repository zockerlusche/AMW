"""A2369 (B2951): Tagessicherung im Dienst – einmal am Tag ab 03:00, wie `amw sichern` (Datenbank plus Ablage), 7 behalten,
ältere ins Archiv VERSCHOBEN (nie gelöscht); Archiv fehlt oder voll → nichts verschieben, Warnung; nicht während eines schweren
Laufs oder Gesamtlaufs. Sicherungen vor Änderungen (KR17) neben der Datenbank bleiben unberührt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import collections
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import betrieb_seite, buendel, db, dienst, einstellungen, kern, platte

Platz = collections.namedtuple("Platz", "total used free")
_wert = einstellungen.wert


def tag(n, stunde=3, minute=5):
    return datetime.datetime(2026, 12, n, stunde, minute)


class Tagessicherung(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.daten = os.path.join(self.ordner.name, "daten")
        self.archiv = os.path.join(self.ordner.name, "archiv")
        os.makedirs(self.daten)
        os.makedirs(self.archiv)
        umgebung = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.ordner.name, "lokal")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        self.pfad = os.path.join(self.daten, "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        for p in (mock.patch.object(db, "db_pfad", lambda: self.pfad),
                  mock.patch.object(einstellungen, "wert", lambda k: self.archiv if k == "archiv_ordner" else _wert(k))):
            p.start()
            self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.tages = platte.tages_ordner()

    def namen(self, ordner):
        return sorted(n for n in os.listdir(ordner) if n.endswith(".db")) if os.path.isdir(ordner) else []

    def lauf(self, schwer, befehl=None, beschreibung="Lauf"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung=beschreibung, schwer=int(schwer),
                         status="laeuft", angemeldet_utc=db.jetzt(), start_utc=db.jetzt(), befehl=json.dumps(befehl) if befehl else None)

    def test_neuer_tag_genau_eine_zweiter_takt_keine(self):
        self.assertIs(platte.tages_faellig(self.con, tag(2)), True)
        platte.tagessichern(self.con, tag(2))
        self.assertEqual(self.namen(self.tages), ["sicherung-2026-12-02-0305.db"])
        self.assertIs(platte.tages_faellig(self.con, tag(2, 14)), False)               # zweiter Takt am selben Tag
        self.assertIs(platte.tages_faellig(self.con, tag(3, 2, 59)), False)            # vor 03:00 gilt noch der Vortag
        self.assertIs(platte.tages_faellig(self.con, tag(3, 3, 0)), True)              # neuer Sicherungstag

    def test_dienst_startet_im_takt_genau_eine(self):
        d = object.__new__(dienst.Dienst)
        d.con, d.sicherung = self.con, None
        self.assertTrue(d.tagessichern())
        faden = d.sicherung
        assert faden is not None                                                         # der Dienst hat den Faden gestartet
        faden.join(60)
        self.assertEqual(len(self.namen(self.tages)), 1)
        self.assertFalse(d.tagessichern())                                              # gleich danach: nicht noch einmal
        self.assertEqual(len(self.namen(self.tages)), 1)
        k = db.verbinde(os.path.join(self.tages, self.namen(self.tages)[0]))            # eine vollständige, lesbare Datenbank
        try:
            self.assertEqual(k.execute("SELECT name FROM projekt").fetchone()[0], "P")
        finally:
            k.close()

    def test_achte_tagessicherung_aelteste_ins_archiv_nicht_geloescht(self):
        neben = os.path.join(self.daten, "sicherung-2026-11-30-1200.db")               # Sicherung vor einer Änderung (KR17)
        open(neben, "wb").close()
        for n in range(1, 9):
            erg = platte.tagessichern(self.con, tag(n))
        self.assertEqual(len(self.namen(self.tages)), 7)
        self.assertNotIn("sicherung-2026-12-01-0305.db", self.namen(self.tages))
        self.assertIn("sicherung-2026-12-01-0305.db", self.namen(self.archiv))         # verschoben, nicht gelöscht
        self.assertEqual(len(erg["archiviert"]), 1)
        self.assertIsNone(erg["warnung"])
        with open(os.path.join(self.archiv, "archiv-protokoll.txt"), encoding="utf-8") as f:
            self.assertIn("sicherung-2026-12-01-0305.db", f.read())
        self.assertTrue(os.path.exists(neben))                                          # KR17-Sicherung bleibt, wo sie ist

    def test_archiv_fehlt_nichts_verschoben_warnung(self):
        os.rmdir(self.archiv)
        for n in range(1, 8):
            platte.tagessichern(self.con, tag(n))
        erg = platte.tagessichern(self.con, tag(8))
        self.assertEqual(len(self.namen(self.tages)), 8)                                # nichts verschoben, nichts gelöscht
        self.assertEqual(erg["archiviert"], [])
        self.assertIn("fehlt", erg["warnung"])
        an = {r[0] for r in self.con.execute("SELECT e.agent FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                             " WHERE n.kurz LIKE 'Tagessicherung:%'")}
        self.assertEqual(an, {"TL", kern.ENTWICKLER})                                    # Lead und Mensch

    def test_archiv_voll_nichts_verschoben_warnung(self):
        for n in range(1, 8):
            platte.tagessichern(self.con, tag(n))
        gemeldet = []
        with mock.patch.object(platte.shutil, "disk_usage", lambda p: Platz(100, 100, 0)):
            erg = platte.tagessichern(self.con, tag(8), warnen=lambda con, text: gemeldet.append(text))
        self.assertEqual(len(self.namen(self.tages)), 8)
        self.assertEqual(self.namen(self.archiv), [])
        self.assertEqual(len(gemeldet), 1)
        self.assertIn("frei", gemeldet[0])

    def test_schwerer_lauf_oder_gesamtlauf_spaeter(self):
        self.lauf(True)
        self.assertEqual(platte.tages_faellig(self.con, tag(2)), "spaeter")
        self.con.execute("UPDATE lauf SET status = 'fertig'")
        self.con.commit()
        self.lauf(False, beschreibung="Kurzer Test")                                    # ein leichter Lauf hält nicht auf
        self.assertIs(platte.tages_faellig(self.con, tag(2)), True)
        self.lauf(False, [buendel.GESAMTLAUF_PARALLEL], beschreibung="Gesamtlauf Bündel")   # Bündel-Gesamtlauf (leicht angemeldet)
        self.assertEqual(platte.tages_faellig(self.con, tag(2)), "spaeter")
        d = object.__new__(dienst.Dienst)
        d.con, d.sicherung = self.con, None
        self.assertFalse(d.tagessichern(tag(2)))
        self.assertEqual(self.namen(self.tages), [])

    def test_stand_fuer_betrieb(self):
        s = platte.tages_stand(tag(2, 10))
        self.assertEqual((s["zuletzt"], s["behalten"], s["anzahl"]), (None, 7, 0))
        platte.tagessichern(self.con, tag(2))
        s = platte.tages_stand(tag(2, 10))
        self.assertEqual(s["zuletzt"], "2026-12-02T03:05:00")
        self.assertEqual(s["naechste"], "2026-12-03T03:00:00")
        self.assertEqual(betrieb_seite.rechner(self.con)["tagessicherung"]["behalten"], 7)
        self.assertNotIn("sicherung-2026-12-02-0305.db", [x["name"] for x in platte.vorschlaege(self.con)["sicherungen"]])


class Anzeige(unittest.TestCase):                  # P1161: der Abschnitt widerspricht sich nicht
    def test_kein_leerer_hinweis_unter_der_tagessicherung(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "amw", "workbench", "skript", "13-betrieb.js"), encoding="utf-8").read()
        self.assertIn(': null].filter(Boolean)', js)                                   # null nie als Text; A2573: ohne Sicherung bleibt leer leer
        self.assertNotIn("bt2_keine_sicherung", js)


if __name__ == "__main__":
    unittest.main()
