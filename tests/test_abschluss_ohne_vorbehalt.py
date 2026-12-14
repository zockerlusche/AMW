"""A2189 (TH164 F5/F6, Marcel W2499): keine Abnahme unter Vorbehalt.

Zu jedem Vorbehalt verlangt der Prüfer ein Nacharbeits-Paket im selben Meilenstein oder einen Verweis auf ein späteres Paket. Ein Vorbehalt
ohne beides wird Nacharbeit (der Feinplaner plant sie, ohne neues Ja); ein Verweis zählt nur auf ein Paket, das es vor dem Start dieser
Prüfung schon gab. Höchstens zwei Runden, dann entscheidet der Lead – zum Menschen kommt der Meilenstein mit offenem Vorbehalt nie als
Vorlage zur Abnahme. Ohne Planer bleibt es beim Bisherigen.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
from unittest import mock

from amw import abschluss, abschlusslage, db, feinplanung, planansicht, planhinweis, planung
from tests import mit_thema
from tests import test_a2082_abschlusslage
from tests.test_a2082_abschlusslage import KEIN_TEST

V = "Der Wechsel des Firmenkontos ist nur für einen Anbieter gezeigt"
FRUEH = "2026-01-01T00:00:00Z"


class Grund(test_a2082_abschlusslage.Grund):
    def p(self, schluessel, titel):
        return {"schluessel": schluessel, "meilenstein": "M1", "thema": f"TH{self.t1}", "titel": titel, "auftrag": f"Auftrag zu {titel}.",
                "groesse": "S", "art": "mechanisch", "ausfuehrung": "p", "fertig_quelle": "commit",
                "abnahme_befehl": "python -m unittest tests.test_sso", "bereiche": "app/sso.py"}

    def pruefen(self, *vorbehalte, nacharbeit=None):
        """Bereit, die Prüfung startet (abschluss_angestossen), dann das Ergebnis: alles erfüllt, mit diesen Vorbehalten."""
        self.alt_bereit()
        self.assertEqual(abschluss.vor_bereit(self.con, self.pid, self.b(), self.jetzt()), "pruefung")    # abschluss_angestossen: der Prüfstart
        u = {**self.urteil(), "vorbehalte": list(vorbehalte), **({"nacharbeit": nacharbeit} if nacharbeit else {})}
        return abschluss.eintragen(self.con, self.pid, self.m, self.jetzt(), KEIN_TEST, json.dumps(u, ensure_ascii=False))

    def fein(self):
        return [g for g in self.gestartet if g[0] == "fein"]

    def fein_hinweis(self):
        r = self.con.execute("SELECT text FROM plan_ereignis WHERE art = ? ORDER BY id DESC LIMIT 1", (feinplanung.ANGESTOSSEN,)).fetchone()
        return json.loads(r[0]) if r else None

    def spaeter(self, angelegt=FRUEH, fein_geplant=True):
        """Ein späterer Meilenstein M2 – fein geplant mit einem Paket (angelegt zu dieser Zeit) oder noch ohne Pakete."""
        m2 = mit_thema.bogen_neu(self.con, self.pid, "TL", "Ausbau", ziel=f"TH{self.t1} Anmeldung")
        if not fein_geplant:
            return m2, None
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Weitere Anbieter", bogen_id=m2, agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET angelegt_utc = ? WHERE id = ?", (angelegt, aid))
        return m2, aid

    def pruefer_vorbehalte(self, e):
        return [v for v in e.get("vorbehalte") or [] if v["art"] == "pruefer"]


class OhnePaket(Grund):
    def test_vorbehalt_ohne_paket_wird_nacharbeit_statt_abnahme(self):
        e = self.pruefen({"text": V})
        self.assertTrue(e["ok"])                                                   # das Urteil über die Themen bleibt
        self.assertEqual(e["vorbehalte_offen"], [V])
        self.assertTrue(e["nacharbeit_geplant"])
        self.assertEqual(len(self.fein()), 1)                                      # der Feinplaner plant die Nacharbeit
        h = self.fein_hinweis()
        assert h is not None
        self.assertTrue(h["nacharbeit"])
        self.assertIn(V, h["hinweis"])
        self.assertEqual(abschluss.vor_bereit(self.con, self.pid, self.b(), self.jetzt()), "nacharbeit")
        self.assertFalse(abschluss.erneut_moeglich(self.con, self.pid, e))
        self.assertIn("Meilenstein 1: Vorbehalte – Feinplaner plant Nacharbeit", [k for _, k in self.post("TL")])
        self.assertNotEqual(self.lage(), "abnehmbar")

    def test_reiner_text_wie_bisher_gelesen(self):
        e = self.pruefen(V)                                                        # vor A2189: nur Text – ein Vorbehalt ohne Paket und Verweis
        self.assertEqual(e["vorbehalte_offen"], [V])
        self.assertIn({"art": "pruefer", "text": V}, e["vorbehalte"])

    def test_auftrag_verlangt_paket_oder_verweis(self):
        self.assertIn("Zu JEDEM Vorbehalt gehört ein", abschluss.AUFTRAG)
        self.assertIn('"verweis": "A123"', abschluss.SCHEMA_TEXT)

    def test_feinplaner_geht_nicht_dann_der_lead(self):
        with mock.patch.object(feinplanung, "anstossen", return_value={"gestartet": False, "text": "Es plant schon ein Feinplaner"}):
            e = self.pruefen({"text": V})
        self.assertNotIn("nacharbeit_geplant", e)
        self.assertEqual(e["nacharbeit_nicht"], "Es plant schon ein Feinplaner")
        self.assertEqual(self.lage(), "nicht_erfuellt")
        self.assertIn("Meilenstein 1: Nacharbeit für Vorbehalte nicht geplant", [k for _, k in self.post("TL")])


class MitPaket(Grund):
    def test_vorbehalt_mit_nacharbeits_paket_wird_angelegt(self):
        e = self.pruefen({"text": V, "nacharbeit": "N1"}, nacharbeit=[self.p("N1", "Zweiten Anbieter zeigen")])
        self.assertEqual(list(e["angelegt"]), ["N1"])
        self.assertEqual(self.pruefer_vorbehalte(e), [{"art": "pruefer", "text": V, "nacharbeit": e["angelegt"]["N1"]}])
        self.assertNotIn("vorbehalte_offen", e)
        self.assertEqual(self.fein(), [])
        self.assertIn("Zweiten Anbieter zeigen", self.offen())
        self.assertIn(f"Vorbehalt: {V} – Nacharbeit {e['angelegt']['N1']}", abschluss.bericht_teil(self.con, self.pid, self.m))

    def test_schluessel_ohne_paket_bleibt_offen(self):
        e = self.pruefen({"text": V, "nacharbeit": "N7"})
        self.assertEqual(e["vorbehalte_offen"], [V])
        self.assertTrue(e["nacharbeit_geplant"])


class Verweis(Grund):
    def test_verweis_auf_frueher_angelegtes_spaeteres_paket_ist_abnehmbar(self):
        _, aid = self.spaeter()
        e = self.pruefen({"text": V, "verweis": f"A{aid}"})
        self.assertEqual(e["verschoben"], [{"text": V, "verweis": f"A{aid}"}])
        self.assertEqual(self.pruefer_vorbehalte(e), [])                          # kein offener Punkt
        self.assertNotIn("vorbehalte_offen", e)
        self.assertEqual(self.fein(), [])
        self.assertEqual(abschluss.vor_bereit(self.con, self.pid, self.b(), self.jetzt()), "melden")
        self.assertNotEqual(self.lage(), "nicht_erfuellt")
        self.assertFalse(planansicht.vorbehalte(self.con, self.pid, self.b())["liste"] and
                         any(v["art"] == "pruefer" for v in planansicht.vorbehalte(self.con, self.pid, self.b())["liste"]))
        self.assertIn(f"Verschoben: {V} – A{aid}", abschluss.bericht_teil(self.con, self.pid, self.m))

    def test_paket_nach_dem_pruefstart_zaehlt_nicht(self):
        _, aid = self.spaeter(angelegt="2099-01-01T00:00:00Z")                   # TH164 F6 (c): erst nach dem Start angelegt
        e = self.pruefen({"text": V, "verweis": f"A{aid}"})
        self.assertNotIn("verschoben", e)
        self.assertEqual(e["vorbehalte_offen"], [V])
        self.assertTrue(e["nacharbeit_geplant"])

    def test_paket_im_selben_meilenstein_ist_kein_verweis(self):
        a = self.paket(status="fertig")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET angelegt_utc = ? WHERE id = ?", (FRUEH, a))
        e = self.pruefen({"text": V, "verweis": f"A{a}"})
        self.assertNotIn("verschoben", e)
        self.assertEqual(e["vorbehalte_offen"], [V])

    def test_meilenstein_ohne_feinplan_mit_hinweis_davor(self):
        m2, _ = self.spaeter(fein_geplant=False)
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (m2,)).fetchone()[0]
        with db.schreiben(self.con):                      # ein Hinweis an M2 (planhinweis, wie „amw thema hinweis grob --zu M2“), vor dem Prüfstart
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=FRUEH, von="TL", art=planhinweis.ART,
                         text=json.dumps({"plan": "grob", "thema": None, "bezug": f"M{nr}", "text": "Weitere Anbieter für das Firmenkonto"}))
        e = self.pruefen({"text": V, "verweis": f"M{nr}"})
        self.assertEqual(e["verschoben"], [{"text": V, "verweis": f"M{nr}"}])

    def test_meilenstein_ohne_hinweis_zaehlt_nicht(self):
        m2, _ = self.spaeter(fein_geplant=False)
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (m2,)).fetchone()[0]
        e = self.pruefen({"text": V, "verweis": f"M{nr}"})
        self.assertNotIn("verschoben", e)
        self.assertEqual(e["vorbehalte_offen"], [V])


class DritteRunde(Grund):
    def test_nach_zwei_runden_entscheidet_der_lead(self):
        with db.schreiben(self.con):
            for i in (1, 2):
                abschluss._ereignis(self.con, self.pid, abschluss.ERGEBNIS, bogen=self.m, stand=f"runde{i}", themen=[], vorfuehrung=[],
                                    ok=True, angelegt={}, nacharbeit_geplant=True)
        e = self.pruefen({"text": V, "nacharbeit": "N1"}, nacharbeit=[self.p("N1", "Zweiten Anbieter zeigen")])
        self.assertTrue(e["grenze"])
        self.assertEqual(e["angelegt"], {})                                        # keine dritte Runde
        self.assertEqual(e["vorbehalte_offen"], [V])
        self.assertEqual(self.fein(), [])
        self.assertEqual(self.lage(), "nicht_erfuellt")                            # nicht als Vorlage zur Abnahme beim Menschen
        self.assertFalse(abschlusslage.bei_mensch(self.con, self.pid, self.lage()))
        x, schritt, _ = self.karte()
        self.assertEqual((x["lage"], x["bei_dir"], schritt["wer"]), ("nicht_erfuellt", False, ["TL"]))
        kurz, text = next((k, t) for k, t in self.lead_post() if "Nacharbeits-Runden" in k)
        self.assertEqual(kurz, "Meilenstein 1: nach 2 Nacharbeits-Runden noch offen")
        self.assertIn(f"Offene Vorbehalte: {V}", text)
        self.assertIn("amw frage neu --an entwickler", text)

    def lead_post(self):
        return [(r["kurz"], r["text"]) for r in self.con.execute(
            "SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL' AND n.von = 'AMW' ORDER BY n.id")]


class OhnePlaner(Grund):
    def test_planer_aus_wie_bisher(self):
        with mock.patch.dict(os.environ, {"AMW_PLANER_AUS": "1"}):
            self.alt_bereit()
            u = {**self.urteil(), "vorbehalte": [{"text": V}]}
            e = abschluss.eintragen(self.con, self.pid, self.m, self.jetzt(), KEIN_TEST, json.dumps(u, ensure_ascii=False))
            self.assertNotIn("vorbehalte_offen", e)
            self.assertNotIn("nacharbeit_geplant", e)
            self.assertIn({"art": "pruefer", "text": V}, e["vorbehalte"])
            self.assertEqual(abschluss.vor_bereit(self.con, self.pid, self.b(), self.jetzt()), "melden")
            self.assertTrue(planansicht.vorbehalte(self.con, self.pid, self.b())["nur_mensch"])     # wie bisher: nur der Mensch nimmt ab
        self.assertEqual(self.fein(), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
