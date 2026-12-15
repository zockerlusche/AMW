"""A2939 (TH200 H5, H10–H13): Prüfanleitung je Punkt und Rücksprung je Art der Ablehnung (Lead #49657).

- Prüfanleitung je Paket des Meilensteins über benutzertest.punkt (Was = Hinweis, sonst Titel; Wo = Bild/Mockup; Klickweg aus
  aufgabe.klickweg – A3026, leer entfällt er); verworfene fehlen, fertige zuerst.
- fehler → Nachtrag im selben Meilenstein, zurück in die Umsetzung · anders_gewollt → themen.zurueck als der Mensch (Auftrag an den
  Pfleger) · falsch_geschnitten → Auftrag an den Lead · ganz_weg → nur der Mensch; fertig → abnahme_zuruecknehmen, sonst Auftrag
  an den Lead. Ohne Grund kein Rücksprung; je Rücksprung ein Ereignis abnahme_ruecksprung am Meilenstein."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import abnahme_ruecksprung as ar
from amw import benutzertest, db, kern, planansicht, planung, themen, verknuepfung
from tests import test_a2029_abschluss as a2029

GRUND = "Die Anmeldung mit Firmenkonto bricht ab"


class Grund(a2029.Grund):
    def setUp(self):
        super().setUp()
        for tid in (self.t1, self.t2):
            if tid not in [t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, self.m)]:
                verknuepfung.meilenstein_verknuepfen(self.con, self.m, tid, "TL")

    def ereignisse(self):
        return [json.loads(r[0]) for r in self.con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = ? ORDER BY id",
                                                             (self.m, ar.EREIGNIS))]

    def status(self):
        return self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.m,)).fetchone()[0]


class Pruefanleitung(Grund):
    def test_je_paket_ein_punkt_aus_derselben_quelle_wie_der_benutzertest(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET hinweis = 'Anmelden mit Firmenkonto', fertig_utc = '2026-12-01T10:00:00Z' WHERE id = ?", (self.a1,))
            self.con.execute("UPDATE aufgabe SET fertig_utc = '2026-12-01T09:00:00Z' WHERE id = ?", (self.a2,))
            d = db.einfuegen(self.con, "dokument", projekt_id=self.pid, titel="Anmeldeseite", art="bild", status="aktuell",
                             bezug_art="aufgabe", bezug_id=self.a1, angelegt_von="CC1", angelegt_utc=db.jetzt())
            db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Weg damit", status="verworfen", bogen_id=self.m,
                         angelegt_von="TL", angelegt_utc=db.jetzt())
            offen = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Noch offen", bogen_id=self.m, angelegt_von="TL",
                                 angelegt_utc=db.jetzt())
        punkte = ar.pruefanleitung(self.con, self.pid, self.m)
        self.assertEqual([p["aid"] for p in punkte], [self.a2, self.a1, offen])            # fertige nach fertig_utc, dann offene; verworfene fehlen
        p = punkte[1]
        self.assertEqual((p["was"], [w["id"] for w in p["wo"]], p["klickweg"], p["fertig"]), ("Anmelden mit Firmenkonto", [d], None, True))
        self.assertEqual(punkte[0]["was"], "Nachtsicherung")                                # ohne Hinweis der Titel
        self.assertIsNone(punkte[0]["klickweg"])                                            # leer: entfällt
        benutzertest.klickweg_setzen(self.con, self.pid, kern.ENTWICKLER, self.a1, "Projektweg › Schritt 5 › Anmeldung")   # A3026
        p = ar.pruefanleitung(self.con, self.pid, self.m)[1]
        self.assertEqual(p["klickweg"], "Projektweg › Schritt 5 › Anmeldung")
        self.assertIn("  Klickweg: Projektweg › Schritt 5 › Anmeldung", ar.zeilen([p]))
        self.assertIn(f"A{self.a1}: Anmelden mit Firmenkonto", ar.zeilen(punkte))
        self.assertIn(f"  Wo: D{d} Anmeldeseite", ar.zeilen(punkte))

    def test_unbekannter_meilenstein(self):
        with self.assertRaises(kern.AmwFehler):
            ar.pruefanleitung(self.con, self.pid, 9999)


class Ruecksprung(Grund):
    def test_ohne_grund_oder_falsche_art_kein_ruecksprung(self):
        for art, grund in (("fehler", "  "), ("weiss_nicht", GRUND)):
            with self.assertRaises(kern.AmwFehler):
                ar.einordnen(self.con, self.pid, "TL", self.m, art, grund, aid=self.a1)
        self.assertEqual(self.ereignisse(), [])

    def test_fehler_nachtrag_im_selben_meilenstein_zurueck_in_umsetzung(self):
        self.assertEqual(self.offen(), [])                                                   # wartet auf Abnahme: alle Pakete fertig
        ar.einordnen(self.con, self.pid, "TL", self.m, "fehler", GRUND, aid=self.a1)
        n = self.con.execute("SELECT * FROM aufgabe WHERE titel LIKE ? ", (f"Nachtrag A{self.a1}:%",)).fetchone()
        self.assertIsNotNone(n)
        self.assertEqual(n["bogen_id"], self.m)
        self.assertIn(GRUND, n["auftrag"])
        self.assertEqual(self.status(), "aktiv")
        self.assertEqual(self.offen(), [n["titel"]])                                         # ein offenes Paket: wieder Umsetzung
        e = self.ereignisse()[-1]
        self.assertEqual((e["art"], e["ziel"], e["aid"], e["folge"]), ("fehler", "feinplanung", self.a1, {"nachtrag": n["id"]}))

    def test_fehler_an_fertigem_meilenstein_nie(self):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.m, "fertig", erzwingen=True, automatik=True)
        with self.assertRaises(kern.AmwFehler):                                              # TH200: fertig wird nie angefasst
            ar.einordnen(self.con, self.pid, "TL", self.m, "fehler", GRUND, aid=self.a1)
        self.assertEqual(self.offen(), [])

    def test_fehler_braucht_ein_paket_dieses_meilensteins(self):
        fremd = kern.aufgabe_neu(self.con, self.pid, "TL", "Anderswo", "CC1")
        for aid in (None, fremd):
            with self.assertRaises(kern.AmwFehler):
                ar.einordnen(self.con, self.pid, "TL", self.m, "fehler", GRUND, aid=aid)

    def test_anders_gewollt_thema_zurueck_als_der_mensch(self):
        themen.pflegen(self.con, self.pid, "CC1", f"TH{self.t1}", "Anmeldung mit Passwort.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, f"TH{self.t1}")
        vorher = len(self.post("CC1"))
        ar.einordnen(self.con, self.pid, "TL", self.m, "anders_gewollt", GRUND, thema=f"TH{self.t1}")
        z = self.con.execute("SELECT von, text FROM plan_ereignis WHERE art = 'thema_zurueck' AND text LIKE ?", (f'{{"thema": {self.t1},%',)).fetchone()
        self.assertEqual(z["von"], kern.ENTWICKLER)
        self.assertIn(GRUND, json.loads(z["text"])["notiz"])
        self.assertEqual(len(self.post("CC1")), vorher + 1)                                  # Auftrag an den Pfleger
        self.assertEqual((self.ereignisse()[-1]["ziel"], self.ereignisse()[-1]["thema"]), ("konzept", self.t1))

    def test_anders_gewollt_mehrere_themen_fragt_nach(self):
        with self.assertRaises(kern.AmwFehler) as f:
            ar.einordnen(self.con, self.pid, "TL", self.m, "anders_gewollt", GRUND)
        self.assertIn(f"TH{self.t1}", str(f.exception))
        self.assertEqual(self.ereignisse(), [])

    def test_falsch_geschnitten_auftrag_an_den_lead(self):
        ar.einordnen(self.con, self.pid, kern.ENTWICKLER, self.m, "falsch_geschnitten", GRUND)
        kurz = [k for art, k in self.post("TL") if art == "auftrag"]
        self.assertTrue(any(k.startswith("Grobplanung: M") and "falsch geschnitten" in k for k in kurz), kurz)
        self.assertEqual(self.ereignisse()[-1]["ziel"], "grobplanung")

    def test_ganz_weg_nur_der_mensch(self):
        for von in ("TL", "CC1"):
            with self.assertRaises(kern.AmwFehler):
                ar.einordnen(self.con, self.pid, von, self.m, "ganz_weg", GRUND)
        self.assertEqual(self.ereignisse(), [])

    def test_ganz_weg_fertig_ueber_abnahme_zuruecknehmen(self):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.m, "fertig", erzwingen=True, automatik=True)
        ar.einordnen(self.con, self.pid, kern.ENTWICKLER, self.m, "ganz_weg", GRUND)
        z = self.con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = ?", (self.m, planansicht.ABNAHME_ZURUECK)).fetchone()
        self.assertIsNotNone(z)
        self.assertEqual(json.loads(z[0])["grund"], GRUND)
        self.assertEqual(self.ereignisse()[-1]["folge"], {"abnahme_zurueck": True})

    def test_ganz_weg_nicht_fertig_auftrag_an_den_lead(self):
        ar.einordnen(self.con, self.pid, kern.ENTWICKLER, self.m, "ganz_weg", GRUND)
        self.assertTrue(any(k.startswith("Zurückrollen: M") for art, k in self.post("TL") if art == "auftrag"))
        self.assertIsNone(self.con.execute("SELECT 1 FROM plan_ereignis WHERE bogen_id = ? AND art = ?",
                                           (self.m, planansicht.ABNAHME_ZURUECK)).fetchone())
        self.assertEqual(self.ereignisse()[-1], {"art": "ganz_weg", "ziel": "zurueckrollen", "grund": GRUND, "aid": None, "thema": None,
                                                 "folge": {"an": "TL"}})

    def test_agent_ordnet_nicht_ein(self):
        with self.assertRaises(kern.AmwFehler):
            ar.einordnen(self.con, self.pid, "CC1", self.m, "falsch_geschnitten", GRUND)


if __name__ == "__main__":
    unittest.main()
