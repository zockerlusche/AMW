"""A2929 (TH200 M2, A5): Sperre am Thema vorbei – aufgabe neu ohne --thema, aufgabe neu --ohne-bogen (Agent), bogen neu ohne --thema
(Agent), bogen starten ohne Plan-Freigabe (Agent) und bogen status von einem Agenten (auch dem Lead; nur Mensch und Automatik).
Einführungs-Stufe über die Projekt-Einstellung thema_pflicht (Lead #47635): aus = Hinweis und Protokoll je Treffer
(plan_ereignis sperre_thema: wer, welcher Weg), an = Abbruch vor dem Anlegen bzw. Setzen, ebenfalls protokolliert. Beide Stufen
für alle vier Wege gleich. --ohne-thema-grund bleibt bis zum Auffang-Thema (A2930). Ein Projekt ohne Themen sperrt nichts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, kern, planansicht, planung, sperre_thema, verknuepfung
from tests.test_themen_luecken import Grund


class Basis(Grund):
    def stufe(self, wert):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, thema_pflicht=wert)

    def protokoll(self):
        return [{"von": r["von"], **json.loads(r["text"])} for r in self.con.execute(
            "SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (self.pid, sperre_thema.ART))]

    def wege(self):
        return [(p["wer"], p["weg"], p["stufe"]) for p in self.protokoll()]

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
    def test_aus_hinweis_und_protokoll(self):
        rc, aus = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--von", "TL")
        self.assertEqual(rc, 0)
        self.assertIn("Hinweis: Zu welchem Thema gehört die Aufgabe?", aus)
        self.assertEqual(self.wege(), [("TL", "aufgabe neu", "hinweis")])
        self.assertEqual(self.zahl("aufgabe"), 1)

    def test_an_abbruch_vor_dem_anlegen_und_protokoll(self):
        self.stufe("an")
        rc, _ = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("aufgabe"), 0)
        self.assertEqual(self.wege(), [("TL", "aufgabe neu", "abbruch")])

    def test_mit_thema_kein_treffer(self):
        self.stufe("an")
        rc, aus = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--thema", f"TH{self.tid}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.wege(), [])

    def test_ohne_thema_grund_bleibt_bis_a2930(self):
        self.stufe("an")
        rc, aus = self.cli("aufgabe", "neu", "--titel", "Aufräumen", "--agent", "CC1", "--ohne-thema-grund", "Pflege", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.wege(), [])

    def test_ohne_bogen_vom_agenten(self):
        rc, aus = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--thema", f"TH{self.tid}", "--ohne-bogen", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Hinweis:", aus)
        self.assertEqual(self.wege(), [("TL", "aufgabe neu --ohne-bogen", "hinweis")])
        self.stufe("an")
        rc, _ = self.cli("aufgabe", "neu", "--titel", "SSO 2", "--agent", "CC1", "--thema", f"TH{self.tid}", "--ohne-bogen", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("aufgabe"), 1)
        self.assertEqual(self.wege()[-1], ("TL", "aufgabe neu --ohne-bogen", "abbruch"))

    def test_ohne_bogen_vom_menschen_kein_treffer(self):
        self.stufe("an")
        rc, aus = self.cli("aufgabe", "neu", "--titel", "SSO", "--agent", "CC1", "--thema", f"TH{self.tid}", "--ohne-bogen",
                           "--von", kern.ENTWICKLER)
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.wege(), [])


class BogenNeu(Basis):
    def test_mit_thema_verknuepft(self):
        self.stufe("an")
        rc, aus = self.cli("bogen", "neu", "--titel", "Anmeldung", "--thema", f"TH{self.tid}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        bid = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        self.assertEqual([t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, bid)], [self.tid])
        self.assertEqual(self.wege(), [])

    def test_aus_hinweis_und_protokoll(self):
        rc, aus = self.cli("bogen", "neu", "--titel", "Anmeldung", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Hinweis:", aus)
        self.assertEqual(self.zahl("bogen"), 1)
        self.assertEqual(self.wege(), [("TL", "bogen neu", "hinweis")])

    def test_an_abbruch_nichts_angelegt(self):
        self.stufe("an")
        rc, _ = self.cli("bogen", "neu", "--titel", "Anmeldung", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.zahl("bogen"), 0)
        self.assertEqual(self.wege(), [("TL", "bogen neu", "abbruch")])

    def test_unbekanntes_thema_legt_nichts_an(self):
        with self.assertRaises(kern.AmwFehler):
            planung.bogen_neu(self.con, self.pid, "TL", "Anmeldung", thema="TH999")
        self.assertEqual(self.zahl("bogen"), 0)

    def test_mensch_und_direkte_wege_ohne_treffer(self):
        self.stufe("an")
        planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Vom Menschen")
        planung.bogen_neu(self.con, self.pid, "TL", "Aus dem Grobplan", direkt=True)
        self.assertEqual(self.wege(), [])


class BogenStarten(Basis):
    def test_ohne_freigabe_aus_hinweis(self):
        bid = self.bogen()
        rc, aus = self.cli("bogen", "starten", f"M{self.nr(bid)}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Hinweis:", aus)
        self.assertEqual(self.status(bid), "aktiv")
        self.assertEqual(self.wege(), [("TL", "bogen starten", "hinweis")])

    def test_ohne_freigabe_an_abbruch(self):
        bid = self.bogen()
        self.stufe("an")
        rc, _ = self.cli("bogen", "starten", f"M{self.nr(bid)}", "--von", "TL")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.status(bid), "geplant")
        self.assertEqual(self.wege(), [("TL", "bogen starten", "abbruch")])

    def test_mit_freigabe_startet_ohne_treffer(self):
        bid = self.bogen(frei=True)
        self.stufe("an")
        rc, aus = self.cli("bogen", "starten", f"M{self.nr(bid)}", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.status(bid), "aktiv")
        self.assertEqual(self.wege(), [])                 # auch kein Treffer „bogen status“: der Start setzt aktiv als AMW


class BogenStatus(Basis):
    def test_lead_aus_hinweis_und_protokoll(self):
        bid = self.bogen()
        st = planung.bogen_status(self.con, self.pid, "TL", bid, "verworfen")
        self.assertIn("Hinweis:", (st or {}).get("hinweis", ""))
        self.assertEqual(self.status(bid), "verworfen")
        self.assertEqual(self.wege(), [("TL", "bogen status", "hinweis")])

    def test_lead_an_abbruch(self):
        bid = self.bogen()
        self.stufe("an")
        with self.assertRaises(kern.AmwFehler):
            planung.bogen_status(self.con, self.pid, "TL", bid, "verworfen")
        self.assertEqual(self.status(bid), "geplant")
        self.assertEqual(self.wege(), [("TL", "bogen status", "abbruch")])

    def test_cli_zeigt_hinweis(self):
        bid = self.bogen()
        rc, aus = self.cli("bogen", "status", f"M{self.nr(bid)}", "verworfen", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Hinweis:", aus)

    def test_mensch_und_automatik_ohne_treffer(self):
        bid = self.bogen()
        self.stufe("an")
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "aktiv")
        planung.bogen_status(self.con, self.pid, "AMW", bid, "verworfen", automatik=True)
        self.assertEqual(self.wege(), [])


class OhneThemen(Basis):
    def test_projekt_ohne_themen_sperrt_nichts(self):
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name="Alt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, pid, "TL2", rolle="lead")
        kern.projekt_einstellen(self.con, pid, kern.ENTWICKLER, thema_pflicht="an")
        bid = planung.bogen_neu(self.con, pid, "TL2", "Ohne Thema")
        planung.bogen_status(self.con, pid, "TL2", bid, "verworfen")
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art = ?", (sperre_thema.ART,)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
