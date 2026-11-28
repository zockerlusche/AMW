"""A2297: Automatische Läufe der AMW (Bündel-Gesamtlauf, Prüfung C, Sprachprüfung, Gegenlesen) stehen unter dem Namen des
Leads bzw. Agenten, benutzen aber keinen Klon. Sie belegen dessen Platz „ein Agent rechnet nie zwei Läufe zugleich“ nicht und
warten nicht darauf. Zwei eigene Läufe desselben Agenten laufen weiter nacheinander; alle anderen Regeln gelten weiter."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from unittest import mock

from amw import betrieb, buendel, db, disponent, gegenlesen, vorpruefung
from tests import test_rechner_schlange as schlange

GESAMT = ["python -m unittest discover -s tests"]
KLON = "sein Klon"


class Gefangen(BaseException):
    """Bricht den Aufrufer direkt nach lauf_start ab – auch durch „except Exception“ hindurch."""


class AutoLaeufe(schlange.Grund):
    def auto(self, text, **k):
        return self.start("Eins", "Chef", text, selbst=True, ohne_klon=True, **k)

    def test_buendel_gesamtlauf_haelt_gegenlesen_und_sprachpruefung_nicht_auf(self):
        with mock.patch.object(betrieb, "leichte_laeufe", return_value=4):
            g = self.auto("Gesamtlauf Bündel 1.205.1", schwer=False, befehl=GESAMT)
            self.assertEqual(self.status(g), "laeuft")
            lesen = self.auto("Gegenlesen TH168 Fassung 2 (haiku, A1914, automatisch)", schwer=False)
            sprache = self.auto("Sprachprüfung P960 (pyright, A2004, automatisch)", schwer=False)
            c = self.auto("Prüfung C A2297", schwer=False)
            self.assertEqual([self.status(x) for x in (lesen, sprache, c)], ["laeuft"] * 3)

    def test_eigener_lauf_des_leads_und_auto_lauf_halten_sich_nicht_auf(self):
        with mock.patch.object(betrieb, "leichte_laeufe", return_value=4):
            eigen = self.start("Eins", "Chef", "eigener Test", schwer=False)
            auto = self.auto("Sprachprüfung P1 (pyright, A2004, automatisch)", schwer=False)
            self.assertEqual((self.status(eigen), self.status(auto)), ("laeuft", "laeuft"))   # auto wartet nicht auf den Klon
            betrieb.lauf_ende(self.con, self.p["Eins"], "Chef", eigen, 0)
            zweit = self.start("Eins", "Chef", "noch ein eigener Test", schwer=False)
            self.assertEqual(self.status(zweit), "laeuft")                                 # der Auto-Lauf belegt den Klon nicht

    def test_wartender_auto_lauf_startet_neben_dem_eigenen_lauf_des_agenten(self):
        """Prüfung C steht unter dem Agenten des Pakets: wartet sie auf die leichte Spur, startet die Schlange sie, sobald die frei
        ist – auch wenn der Agent selbst gerade rechnet."""
        with mock.patch.object(betrieb, "leichte_laeufe", return_value=2):
            fremd = self.start("Eins", "B", "Lauf von B", schwer=False)
            eigen = self.start("Eins", "A", "eigener Lauf von A", schwer=False)
            c = self.start("Eins", "A", "Prüfung C A1", schwer=False, selbst=True, ohne_klon=True)
            self.assertEqual([self.status(x) for x in (fremd, eigen, c)], ["laeuft", "laeuft", "angemeldet"])   # Spur voll
            betrieb.lauf_ende(self.con, self.p["Eins"], "B", fremd, 0, speicher_frei=32.0)
            self.assertEqual((self.status(eigen), self.status(c)), ("laeuft", "laeuft"))

    def test_zwei_laeufe_im_selben_klon_bleiben_nacheinander(self):
        with mock.patch.object(betrieb, "leichte_laeufe", return_value=4):
            a = self.start("Eins", "A", "eins", schwer=False)                       # A hat eine Sitzung (Grund): die Schlange startet ihn
            b = self.start("Eins", "A", "zwei", schwer=False)
            self.assertEqual((self.status(a), self.status(b)), ("laeuft", "angemeldet"))
            self.assertIn(KLON, betrieb.wartegrund(self.con, self.p["Eins"], betrieb.lauf_zeile(self.con, self.p["Eins"], b)))
            betrieb.lauf_ende(self.con, self.p["Eins"], "A", a, 0, speicher_frei=32.0)
            self.assertEqual(self.status(b), "laeuft")

    def test_die_anderen_regeln_gelten_weiter(self):
        with mock.patch.object(betrieb, "leichte_laeufe", return_value=4):
            self.start("Eins", "A", "Gesamtlauf A", schwer=False, befehl=GESAMT)
            g = self.auto("Gesamtlauf Bündel", schwer=False, befehl=GESAMT)
            self.assertEqual(self.status(g), "angemeldet")                                  # ein Gesamtlauf zur Zeit
            l = betrieb.lauf_zeile(self.con, self.p["Eins"], g)
            grund = betrieb.wartegrund(self.con, self.p["Eins"], l)
            self.assertIn("höchstens einer zur Zeit", grund)
            self.assertNotIn(KLON, grund)
            self.assertEqual([w["id"] for w in betrieb.wartende(self.con) if w["ohne_klon"]], [g])

    def test_die_automatischen_aufrufer_melden_ohne_klon_an(self):
        gesehen = {}

        def fangen(con, pid, agent, beschreibung, *a, **k):
            gesehen[beschreibung.split()[0]] = k.get("ohne_klon")
            raise Gefangen()

        pid = self.p["Eins"]
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=pid, titel="t", agent="A", angelegt_von="Chef", angelegt_utc=db.jetzt())
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(                    # Bündel braucht die drei
                {"version_datei": "VERSION", "changelog_datei": "CHANGELOG.md", "gesamtlauf_befehl": GESAMT[0]}), pid))
            tid = db.einfuegen(self.con, "thema", projekt_id=pid, name="T", angelegt_von="Chef", angelegt_utc=db.jetzt())
        aufrufe = [lambda: buendel.gesamtlauf_rechnen(self.con, pid, self.ordner.name, "0" * 40, "Gesamtlauf Bündel 9.9.9", None),
                   lambda: gegenlesen.ausfuehren(self.con, pid, tid, 1),
                   lambda: vorpruefung.ausfuehren(self.con, pid, 99999),
                   lambda: disponent._im_lauf(self.con, pid, aid, "Prüfung C A1", lambda: None)]
        with mock.patch.object(betrieb, "lauf_start", fangen):
            for f in aufrufe:
                try:
                    f()
                except BaseException:                    # noqa: BLE001 – nur, was lauf_start mitbekam, zählt
                    pass
        self.assertEqual(gesehen, {"Gesamtlauf": True, "Gegenlesen": True, "Sprachprüfung": True, "Prüfung": True})


if __name__ == "__main__":
    unittest.main()
