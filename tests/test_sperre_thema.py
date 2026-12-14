"""A2929/A2930 (TH200 M2, A5): Sperre am Thema vorbei – aufgabe neu ohne --thema, aufgabe neu --ohne-bogen (Agent), bogen neu ohne
--thema (Agent), bogen starten ohne Plan-Freigabe (Agent) und bogen status von einem Agenten (auch dem Lead; nur Mensch und
Automatik). Jeder Treffer bricht vor dem Anlegen bzw. Setzen ab und steht im Protokoll (plan_ereignis sperre_thema: wer, welcher
Weg). Seit A2930 ohne Einführungs-Stufe: thema_pflicht und --ohne-thema-grund sind weg (KR28); ohne fachliches Thema nennt man
--thema "gilt für alle". Bestehende Pakete ohne Thema starten und enden wie bisher. Ein Projekt ohne Themen sperrt nichts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, kern, planansicht, planung, sperre_thema, verknuepfung
from tests.test_themen_luecken import Grund


class Basis(Grund):
    def protokoll(self):
        return [{"von": r["von"], **json.loads(r["text"])} for r in self.con.execute(
            "SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (self.pid, sperre_thema.ART))]

    def wege(self):
        return [(p["wer"], p["weg"]) for p in self.protokoll()]

    def zahl(self, tabelle):
        return self.con.execute(f"SELECT count(*) FROM {tabelle} WHERE projekt_id = ?", (self.pid,)).fetchone()[0]

    def bogen(self, status="geplant", frei=False):
        bid = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Anmeldung bauen", thema=self.tid)
        if status != "geplant":
            with db.schreiben(self.con):
                self.con.execute("UPDATE bogen SET status = ? WHERE id = ?", (status, bid))
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Maske", "CC1")
        planung.schritt_setzen(self.con, self.pid, "TL", aid=aid, bogen_id=bid)
        if frei:
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER,
                             art=planansicht.FREI, bogen_id=bid, text=json.dumps({"bogen": bid, "art": "plan", "an": True}))
        return bid

    def nr(self, bid):
        return self.con.execute("SELECT nr FROM bogen WHERE id = ?", (bid,)).fetchone()[0]

    def status(self, bid):
        return self.con.execute("SELECT status FROM bogen WHERE id = ?", (bid,)).fetchone()[0]


class AufgabeNeu(Basis):
    def test_ohne_thema_abbruch_vor_dem_anlegen_und_protokoll(self):
        rc, _ = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("aufgabe"), 0)
        self.assertEqual(self.wege(), [("TL", "aufgabe neu")])
        with self.assertRaises(kern.AmwFehler) as f:                   # die Meldung nennt den Weg ohne fachliches Thema
            sperre_thema.aufgabe_neu(self.con, self.pid, "TL", None, False)
        self.assertIn('--thema "gilt für alle"', str(f.exception))

    def test_mit_thema_kein_treffer(self):
        rc, aus = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--thema", f"TH{self.tid}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.wege(), [])

    def test_ohne_thema_grund_gibt_es_nicht_mehr(self):
        try:
            rc, _ = self.cli("aufgabe", "neu", "--titel", "Aufräumen", "--agent", "CC1", "--ohne-thema-grund", "Pflege", "--von", "TL")
        except SystemExit as x:                                         # argparse: unbekanntes Argument
            rc = x.code
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("aufgabe"), 0)

    def test_ohne_bogen_vom_agenten_abbruch(self):
        rc, _ = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--thema", f"TH{self.tid}", "--ohne-bogen", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("aufgabe"), 0)
        self.assertEqual(self.wege(), [("TL", "aufgabe neu --ohne-bogen")])

    def test_ohne_bogen_vom_menschen_kein_treffer(self):
        rc, aus = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--thema", f"TH{self.tid}", "--ohne-bogen",
                           "--von", kern.ENTWICKLER)
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.wege(), [])


class BogenNeu(Basis):
    def test_mit_thema_verknuepft(self):
        rc, aus = self.cli("bogen", "neu", "--titel", "Anmeldung", "--thema", f"TH{self.tid}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        bid = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        self.assertEqual([t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, bid)], [self.tid])
        self.assertEqual(self.wege(), [])

    def test_ohne_thema_abbruch_nichts_angelegt(self):
        rc, _ = self.cli("bogen", "neu", "--titel", "Anmeldung", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("bogen"), 0)
        self.assertEqual(self.wege(), [("TL", "bogen neu")])

    def test_unbekanntes_thema_legt_nichts_an(self):
        with self.assertRaises(kern.AmwFehler):
            planung.bogen_neu(self.con, self.pid, "TL", "Anmeldung", thema="TH999")
        self.assertEqual(self.zahl("bogen"), 0)

    def test_mensch_und_direkte_wege_ohne_treffer(self):
        planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Vom Menschen")
        planung.bogen_neu(self.con, self.pid, "TL", "Aus dem Grobplan", direkt=True)
        self.assertEqual(self.wege(), [])


class BogenStarten(Basis):
    def test_ohne_freigabe_abbruch(self):
        bid = self.bogen()
        rc, _ = self.cli("bogen", "starten", f"M{self.nr(bid)}", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.status(bid), "geplant")
        self.assertEqual(self.wege(), [("TL", "bogen starten")])

    def test_mit_freigabe_startet_ohne_treffer(self):
        bid = self.bogen(frei=True)
        rc, aus = self.cli("bogen", "starten", f"M{self.nr(bid)}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.status(bid), "aktiv")
        self.assertEqual(self.wege(), [])                 # auch kein Treffer „bogen status“: der Start setzt aktiv als AMW


class BogenStatus(Basis):
    def test_lead_abbruch(self):
        bid = self.bogen()
        with self.assertRaises(kern.AmwFehler):
            planung.bogen_status(self.con, self.pid, "TL", bid, "verworfen")
        self.assertEqual(self.status(bid), "geplant")
        self.assertEqual(self.wege(), [("TL", "bogen status")])

    def test_mensch_und_automatik_ohne_treffer(self):
        bid = self.bogen()
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "aktiv")
        planung.bogen_status(self.con, self.pid, "AMW", bid, "verworfen", automatik=True)
        self.assertEqual(self.wege(), [])


class BestandOhneThema(Basis):
    """Lead #49364: der Abbruch trifft nur neue Pakete – bestehende ohne Thema starten und enden wie bisher (GlassWorld, LayerIT)."""

    def test_bestehendes_paket_ohne_thema_startet_und_endet(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Altes Paket ohne Thema", "CC1")   # angelegt vor A2930, kein Verweis
        rc, aus = self.cli("aufgabe", "start", str(aid), "--von", "CC1")
        self.assertEqual(rc, 0, aus)
        rc, aus = self.cli("aufgabe", "fertig", str(aid), "--beleg", "abc1234", "--zusammenfassung", "erledigt", "--von", "CC1")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (aid,)).fetchone()[0], "fertig")
        self.assertEqual(self.wege(), [])

    def test_alte_einstellung_in_der_db_stoert_nicht(self):
        with db.schreiben(self.con):                       # ein alter Wert bleibt liegen und wird nicht mehr gelesen
            self.con.execute("UPDATE projekt SET einstellungen = json_set(COALESCE(einstellungen, '{}'), '$.thema_pflicht', 'aus')"
                             " WHERE id = ?", (self.pid,))
        rc, _ = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertNotIn("thema_pflicht", kern.PROJEKT_WAHL)


class OhneThemen(Basis):
    def test_projekt_ohne_themen_sperrt_nichts(self):
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name="Alt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, pid, "TL2", rolle="lead")
        bid = planung.bogen_neu(self.con, pid, "TL2", "Ohne Thema")
        planung.bogen_status(self.con, pid, "TL2", bid, "verworfen")
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art = ?", (sperre_thema.ART,)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
