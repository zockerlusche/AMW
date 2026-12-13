"""A2959 (Hinweis 13.12. Punkte 6 und 8): Haltepunkte und Erledigungen am Ende der Reihe; Erledigung „Aufräumung“ mit Protokoll.

- Stelle „am Ende“ ({"ende": True}): nach der letzten Zeile; erreicht, wenn alles davor fertig ist (z. B. ein Backup am Ende).
- aufraeumung: an ihrer Stelle wie ein Backup – ruft nur das vorhandene Aufräumen (work_aufraeumen.runde samt
  platte.sicherungen_rotieren, A2460). Das Protokoll hält fest, was gelöscht wurde und wie groß es war; Fremdes (im Archiv alles, was
  keine Sicherung der AMW ist, fremde Ordner) wird nur gelistet und nie gelöscht. Fertig: hebt sich selbst auf.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, einstellungen, haltepunkte as hp, kern, work_aufraeumen

PLAN = [{"zeile": 1, "pakete": [10, 11]}, {"zeile": 2, "pakete": [20, 21]}]
ALLE_FERTIG = {10, 11, 20, 21}
ENDE = {"ende": True}
MENSCH = kern.ENTWICKLER


def schreiben(pfad, inhalt="x", n=1):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(inhalt * n)


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "daten", "amw.db")
        os.makedirs(os.path.dirname(self.pfad))
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad"),
                                         "AMW_CLAUDE_BASIS": os.path.join(self.ordner.name, "claude")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Produkt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def setze(self, art, nach=ENDE):
        return hp.setzen(self.con, self.pid, PLAN, nach, art, MENSCH)["id"]

    def zustand(self, hid, fertig=ALLE_FERTIG, plan=PLAN):
        return next(h for h in hp.zustaende(plan, hp.lesen(self.con, self.pid), fertig) if h["id"] == hid)

    def wirken(self, fertig=ALLE_FERTIG):
        return hp.wirken(self.con, self.pid, PLAN, fertig)

    def wirkung(self, hid):
        return self.zustand(hid)["wirkung"]


class AmEnde(Grund):
    def test_stelle_ende(self):
        self.assertEqual(hp.stelle({"ende": True}), ("ende", True))
        self.assertEqual(hp.stelle(("ende", 1)), ("ende", True))
        with self.assertRaises(hp.HaltepunktFehler):
            hp.stelle({"ende": None})

    def test_erreicht_erst_wenn_alles_davor_fertig(self):
        hid = self.setze("stopp")
        self.assertEqual(self.zustand(hid, fertig={10, 11, 20})["zustand"], hp.AKTIV)
        self.assertEqual(self.zustand(hid)["zustand"], hp.ERREICHT)
        self.assertEqual(self.zustand(hid)["punkt"], 4)

    def test_haelt_kein_paket_an(self):
        self.setze("stopp")
        self.assertEqual(hp.wartegruende(PLAN, hp.lesen(self.con, self.pid), set()), {})

    def test_leerer_weg_gleich_erreicht(self):
        hid = self.setze("backup")
        self.assertEqual(self.zustand(hid, fertig=set(), plan=[])["zustand"], hp.ERREICHT)

    def test_jede_art_einmal_am_ende(self):
        self.setze("backup")
        with self.assertRaises(hp.HaltepunktFehler):
            self.setze("backup")
        self.setze("aufraeumung")

    def test_text(self):
        h = {"stelle": ("ende", True), "art": "backup"}
        self.assertTrue(hp.text(h).startswith("Backup am Ende"))
        self.assertTrue(hp.text({"stelle": ("ende", True), "art": "aufraeumung"}).startswith("Aufräumung am Ende"))

    def test_backup_am_ende_wirkt_erst_am_ende(self):
        hid = self.setze("backup")
        with mock.patch.object(hp, "_sichern", return_value="X:/s.db") as s:
            self.assertEqual(self.wirken(fertig={10, 11}), [])
            s.assert_not_called()
            self.assertIn("Backup grün", self.wirken()[0])
        self.assertEqual(self.zustand(hid)["zustand"], hp.GELAUFEN)


class Aufraeumung(Grund):
    """Die Erledigung ruft das vorhandene Aufräumen auf; ihr Protokoll steht in der Wirkung des Haltepunkts."""

    def setUp(self):
        super().setUp()
        self.daten = os.path.dirname(self.pfad)
        self.archiv = os.path.join(self.ordner.name, "archiv")
        os.makedirs(self.archiv)
        e = mock.patch.object(einstellungen, "wert",
                              side_effect=lambda k: self.archiv if k == "archiv_ordner" else einstellungen.FELDER[k][0])
        e.start()
        self.addCleanup(e.stop)

    def sicherung(self, ordner, zeit):
        n = f"sicherung-{zeit:%Y-%m-%d-%H%M}.db"
        schreiben(os.path.join(ordner, n), "s", 100)
        schreiben(os.path.join(ordner, n[:-3] + "-dokumente", "d.txt"), "d", 10)
        return n

    def test_art_ist_wirkung(self):
        self.assertIn("aufraeumung", hp.WIRKUNGEN)
        self.assertIn("aufraeumung", hp.ALLE)

    def test_wirkt_erst_wenn_erreicht(self):
        self.setze("aufraeumung")
        with mock.patch.object(work_aufraeumen, "runde") as r:
            self.assertEqual(self.wirken(fertig={10}), [])
            r.assert_not_called()

    def test_loescht_alte_sicherung_listet_fremdes(self):
        alt = self.sicherung(self.archiv, datetime.datetime.now() - datetime.timedelta(days=400))    # > 2 Monate im Archiv
        fremd_datei = os.path.join(self.archiv, "fotos.zip")
        fremd_ordner = os.path.join(self.archiv, "Steuer")
        fremd_aehnlich = os.path.join(self.archiv, "sicherung-kaputt.db")                           # kein Name der AMW
        schreiben(fremd_datei, "f", 50)
        schreiben(os.path.join(fremd_ordner, "a.pdf"))
        schreiben(fremd_aehnlich)
        work_aufraeumen.freigeben("Entwickler")
        hid = self.setze("aufraeumung")
        zeilen = self.wirken()
        self.assertEqual(len(zeilen), 1)
        self.assertIn("Aufräumung fertig", zeilen[0])
        self.assertFalse(os.path.exists(os.path.join(self.archiv, alt)))
        for f in (fremd_datei, fremd_ordner, fremd_aehnlich):
            self.assertTrue(os.path.exists(f), f)                  # Fremdes: nie gelöscht
        w = self.wirkung(hid)
        self.assertEqual(w["ergebnis"], "gruen")
        self.assertEqual(w["geloescht"], [{"was": os.path.join(self.archiv, alt), "bytes": 110}])
        self.assertEqual(w["bytes"], 110)
        fremd = {x["was"]: x["grund"] for x in w["fremd"]}
        self.assertEqual(set(fremd), {fremd_datei, fremd_ordner, fremd_aehnlich})
        self.assertTrue(all(g == work_aufraeumen.AUSSEN for g in fremd.values()))
        z = self.zustand(hid)
        self.assertEqual(z["zustand"], hp.GELAUFEN)                 # fertig: es geht weiter
        self.assertEqual(z["durch"], "Aufräumung fertig")

    def test_protokoll_bleibt_als_beleg(self):
        hid = self.setze("aufraeumung")
        with mock.patch.object(work_aufraeumen, "runde", return_value={"projekte": {}}):
            self.wirken()
        self.assertEqual(self.wirken(), [])                         # gelaufen: kein zweites Mal
        texte = [json.loads(r[0]) for r in self.con.execute("SELECT text FROM plan_ereignis WHERE art = ?", (hp.WIRKUNG,))]
        self.assertEqual(len(texte), 1)
        self.assertEqual(texte[0]["haltepunkt"], hid)
        self.assertIn("geloescht", texte[0])

    def test_ruft_das_vorhandene_aufraeumen_unveraendert(self):
        self.setze("aufraeumung")
        with mock.patch.object(work_aufraeumen, "runde", return_value={"projekte": {}}) as r:
            self.wirken()
        r.assert_called_once_with(self.con)

    def test_protokoll_aus_der_runde(self):
        erg = {"projekte": {"1": {"entfernt": [{"pfad": "W:/a1", "bytes": 1000}],
                                  "ausserhalb": [{"pfad": "P:/neben", "zweig": "x", "grund": work_aufraeumen.AUSSEN}]}},
               "daten": {"entfernt": [{"pfad": "D:/laeufe/L1", "bytes": 5}]},
               "claude": {"entfernt": []},
               "sicherungen": {"loeschen": [{"name": "sicherung-2026-11-01-0300.db", "bytes": 70}], "archiv_alt": [],
                               "geloescht": [os.path.join("D:/daten", "sicherung-2026-11-01-0300.db")], "warnung": None}}
        p = hp.aufraeumung_protokoll(erg)
        self.assertEqual([x["bytes"] for x in p["geloescht"]], [1000, 5, 70])
        self.assertEqual(p["bytes"], 1075)
        self.assertEqual(p["fremd"], [{"was": "P:/neben", "grund": work_aufraeumen.AUSSEN}])
        self.assertEqual(p["fehler"], [])

    def test_vor_der_freigabe_nichts_geloescht(self):
        alt = self.sicherung(self.archiv, datetime.datetime.now() - datetime.timedelta(days=400))
        hid = self.setze("aufraeumung")
        self.wirken()
        self.assertTrue(os.path.exists(os.path.join(self.archiv, alt)))
        self.assertEqual(self.wirkung(hid)["geloescht"], [])

    def test_teil_gescheitert_rot(self):
        hid = self.setze("aufraeumung")
        with mock.patch.object(work_aufraeumen, "runde", return_value={"projekte": {}, "sicherungen": {"fehler": "OSError: weg"}}):
            self.assertIn("rot", self.wirken()[0])
        self.assertEqual(self.zustand(hid)["zustand"], hp.ROT)
        self.assertIn("Aufräumung rot", hp.text(self.zustand(hid)))

    def test_ausnahme_rot(self):
        hid = self.setze("aufraeumung")
        with mock.patch.object(work_aufraeumen, "runde", side_effect=RuntimeError("kaputt")):
            self.assertIn("rot", self.wirken()[0])
        self.assertEqual(self.zustand(hid)["zustand"], hp.ROT)
        hp.weiter(self.con, self.pid, hid, MENSCH, "mensch")
        self.assertEqual(self.zustand(hid)["zustand"], hp.GELAUFEN)


if __name__ == "__main__":
    unittest.main()
