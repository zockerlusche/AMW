"""A3013 (TH200 B3/E4, KR28-Rest der Schreibwege): die Leser der Themen eines Arbeitsgangs lesen die Verknüpfungstabelle
aufgabe_thema – die Verweis-Ereignisse in plan_ereignis sind nur noch Protokoll. Ausnahme B4: ein Arbeitsgang ohne Meilenstein
hat keine Zeile; dort gilt mit Grund weiter der Verweis.

Drei Arbeitsgänge, an denen jede Stelle geprüft wird:
- tab:  im Meilenstein, Thema t2 nur in aufgabe_thema (kein Ereignis) → jede Stelle sieht t2
- alt:  im Meilenstein, Thema t1 nur als Ereignis (keine Zeile)       → keine Stelle sieht t1 (Protokoll, nicht Quelle)
- lose: ohne Meilenstein, Thema t2 als Verweis (B4)                     → t2 gilt weiter
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re

from amw import (belege, db, einmal, grobplan, karte, konzeptaenderung, leitstand_amw, planansicht, planung, reihenfolge, themen,
                 tore, urteil, verknuepfung)
from tests import mit_thema
from tests.test_grobplan import Grund

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Leser(Grund):
    def setUp(self):
        super().setUp()
        self.frei()
        self.bid = mit_thema.bogen_neu(self.con, self.pid, "TL", "Anmelden", thema=f"TH{self.t1}")
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'aktiv' WHERE id = ?", (self.bid,))
        self.nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (self.bid,)).fetchone()[0]
        self.tab = planung.schritt_setzen(self.con, self.pid, "TL", titel="Maske", auftrag="bauen", bogen_id=self.bid)
        verknuepfung.arbeitsgang_verknuepfen(self.con, self.tab, self.t2, "TL")            # nur die Tabelle
        self.alt = planung.schritt_setzen(self.con, self.pid, "TL", titel="Alt", auftrag="bauen", bogen_id=self.bid)
        with db.schreiben(self.con):                                                        # nur das Protokoll, keine Zeile
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="TL", art=themen.VERWEIS,
                         aufgabe_id=self.alt, text=json.dumps({"aufgabe": self.alt, "thema": self.t1, "an": True}))
        self.lose = planung.schritt_setzen(self.con, self.pid, "TL", titel="Lose", auftrag="bauen")
        themen.verweise_setzen(self.con, self.pid, "TL", self.lose, [f"TH{self.t2}"])      # B4: ohne Meilenstein nur der Verweis
        self.assertEqual([t["thema_id"] for t in verknuepfung.themen_arbeitsgang(self.con, self.tab)], [self.t2])
        self.assertEqual(verknuepfung.themen_arbeitsgang(self.con, self.alt), [])
        self.assertEqual(verknuepfung.themen_arbeitsgang(self.con, self.lose), [])

    def drei(self, f):
        """f() einmal ohne und einmal mit Merker (A2081: ein Projekt-Abruf je Anfrage) – beides muss gleich lesen."""
        ohne = f()
        with einmal.merken(self.con):
            mit = f()
        self.assertEqual(ohne, mit)
        return ohne

    # --- die zentrale Stelle --------------------------------------------------------------------------------------------------
    def test_verweise_liest_die_tabelle(self):
        self.assertEqual(self.drei(lambda: themen.verweise(self.con, self.pid, self.tab)), [self.t2])
        self.assertEqual(self.drei(lambda: themen.verweise(self.con, self.pid, self.alt)), [])
        self.assertEqual(self.drei(lambda: themen.verweise(self.con, self.pid, self.lose)), [self.t2])

    def test_verweise_alle_je_arbeitsgang(self):
        je = self.drei(lambda: themen.verweise_alle(self.con, self.pid))
        self.assertEqual(je.get(self.tab), [self.t2])
        self.assertEqual(je.get(self.alt, []), [])
        self.assertEqual(je.get(self.lose), [self.t2])

    def test_lose_bekommt_meilenstein_und_behaelt_ihr_thema(self):
        """B4-Übergang: kommt der Arbeitsgang ohne Meilenstein in einen, wird sein Verweis zur Zeile – das Thema geht nicht verloren."""
        planung.schritt_setzen(self.con, self.pid, "TL", aid=self.lose, bogen_id=self.bid)
        self.assertEqual([t["thema_id"] for t in verknuepfung.themen_arbeitsgang(self.con, self.lose)], [self.t2])
        self.assertEqual(themen.verweise(self.con, self.pid, self.lose), [self.t2])

    def test_aufgaben_zu(self):
        self.assertEqual({a["id"] for a in themen.aufgaben_zu(self.con, self.pid, self.t2)}, {self.tab, self.lose})
        self.assertEqual(themen.aufgaben_zu(self.con, self.pid, self.t1), [])

    def test_luecken(self):
        l = themen.luecken(self.con, self.pid)
        ohne = {p["id"] for p in l["paket_ohne_thema"]}
        self.assertIn(self.alt, ohne)                       # nur ein Ereignis – hat kein Thema
        self.assertNotIn(self.tab, ohne)
        self.assertNotIn(self.lose, ohne)
        self.assertNotIn(self.t2, {t["id"] for t in l["thema_ohne_paket"]})

    # --- Stellen mit eigener Abfrage der Ereignisse (jetzt über themen.verweise_alle) -----------------------------------------
    def test_konzeptaenderung_betroffene(self):
        b2 = konzeptaenderung.betroffene(self.con, self.pid, [self.t2])
        self.assertIn(self.tab, b2["pakete"])
        self.assertNotIn(self.lose, b2["pakete"])           # ohne Meilenstein ist sie dort nie betroffen (wie bisher)
        self.assertEqual(konzeptaenderung.betroffene(self.con, self.pid, [self.t1])["pakete"], {})

    def test_planansicht_betroffen(self):
        z = planansicht.betroffen(self.con, self.pid, self.t2)
        self.assertEqual([x["bogen"]["id"] for x in z], [self.bid])
        self.assertIn(self.tab, z[0]["offen"] + z[0]["laeuft"])
        self.assertEqual(planansicht.betroffen(self.con, self.pid, self.t1), [])

    def test_karte_meilenstein_und_thema(self):
        listen = dict(self.drei(lambda: karte.karte(self.con, self.pid, f"M{self.nr}")["listen"]))
        self.assertEqual(listen.get("themen"), [f"TH{self.t2}"])
        listen = dict(self.drei(lambda: karte.karte(self.con, self.pid, f"TH{self.t2}")["listen"]))
        self.assertEqual(listen.get("meilensteine"), [f"M{self.nr}"])

    def test_leitstand_bezug(self):
        bezug = leitstand_amw._Bezug(self.con, self.pid)
        self.assertEqual(bezug(aid=self.tab), f"M{self.nr} › TH{self.t2} › A{self.tab}")
        self.assertEqual(bezug(aid=self.alt), f"M{self.nr} › – › A{self.alt}")

    # --- Aufrufer von themen.verweise -----------------------------------------------------------------------------------------
    def test_tore_meilenstein_themen(self):
        (m,) = [x for x in tore._meilensteine(self.con, self.pid) if x["id"] == self.bid]
        self.assertIn(self.t2, m["themen"])

    def test_belege_paket(self):
        a = self.con.execute("SELECT * FROM aufgabe WHERE id = ?", (self.tab,)).fetchone()
        self.assertEqual(belege.paket(self.con, self.pid, a, None, None)["themen"], [self.t2])

    def test_reihenfolge_pflichtfeld_thema(self):
        a = lambda i: self.con.execute("SELECT * FROM aufgabe WHERE id = ?", (i,)).fetchone()   # noqa: E731
        self.assertNotIn("Thema", reihenfolge.fehlende_felder(self.con, self.pid, a(self.tab)))
        self.assertIn("Thema", reihenfolge.fehlende_felder(self.con, self.pid, a(self.alt)))

    def test_grobplan_bestand_themen(self):
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.bid,)).fetchone()
        self.assertIn(self.t2, grobplan._bestand_themen(self.con, self.pid, b))

    def test_urteil_bogen_themen(self):
        self.assertEqual([(x["id"], x["aufgaben"]) for x in urteil.bogen_themen(self.con, self.pid, self.bid)], [(self.t2, [self.tab])])

    # --- KR28: keine Stelle liest die Ereignisse mehr selbst ------------------------------------------------------------------
    def test_keine_eigene_abfrage_der_verweis_ereignisse(self):
        """Gelesen werden die Verweis-Ereignisse nur noch in themen (Ausnahme B4 und das Protokoll) und im einmaligen Umzug."""
        erlaubt = {"themen.py", "umzug_verweise.py"}
        treffer = []
        for name in sorted(os.listdir(os.path.join(WURZEL, "amw"))):
            if not name.endswith(".py") or name in erlaubt:
                continue
            with open(os.path.join(WURZEL, "amw", name), encoding="utf-8") as f:
                text = f.read()
            if re.search(r"\(\s*(self\.)?pid,\s*themen\.VERWEIS\s*\)", text) or "themen._verweise_aus" in text:   # Abfrage-Parameter
                treffer.append(name)
        self.assertEqual(treffer, [])


if __name__ == "__main__":
    import unittest
    unittest.main()
