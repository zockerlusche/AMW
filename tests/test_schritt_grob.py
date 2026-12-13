"""A2936 (TH200 E): Schritt 2 Grobplanung – die Daten der Seite (schritt_grob.daten), ohne Anzeige.
Vorschlag mit Kopf „t Themen → m Meilensteine“, Thema vorne und Meilensteine darunter, ab dem 2. Mal „(siehe oben)“, Thema ohne
Meilenstein rot, „Was der Planer gefunden hat“, Felder aus E3 mit Reihenfolge-Nummer und Änderungen gegenüber der vorigen Fassung,
Knöpfe über die vorhandenen Wege; nach dem Ja ist der Schritt leer (E4), Änderungen kommen oben als Karten (A2933)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect

from amw import grobplan, kern, schritt_grob, themen
from tests import test_grobplan as grob_test

plan = grob_test.plan


class Daten(grob_test.Grund):
    def eintragen(self, fassung, d):
        e = grobplan.entwurf_eintragen(self.con, self.pid, fassung, d, modell="opus", usd=0.5)
        self.assertIn("entwurf", e, e)
        return e

    def test_ohne_grobplan_leer(self):
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual((d["stand"], d["vorschlag"], d["aenderungen"]), ("leer", None, []))

    def test_vorschlag_kopf_liste_funde_knoepfe(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual(d["stand"], "vorschlag")
        v = d["vorschlag"]
        self.assertEqual(v["kopf"] | {"zeit_utc": None}, {"fassung": 1, "zeit_utc": None, "themen": 2, "meilensteine": 2, "ohne": 0})
        self.assertEqual([(t["id"], t["name"], [m["schluessel"] for m in t["meilensteine"]]) for t in v["themen"]],
                         [(self.t1, "Anmeldung", ["M1"]), (self.t2, "Sicherung", ["M2"])])
        m2 = v["meilensteine"]["M2"]
        self.assertEqual((m2["titel"], m2["themen"], m2["nach"], m2["platz"], m2["tage"], m2["usd"], m2["endet_mit"]),
                         ("Sichern", [self.t2], ["M1"], 2, 2, 8, "vorfuehrung"))
        self.assertEqual(v["meilensteine"]["M1"]["platz"], 1)                                # Reihenfolge-Nummer nach Abhängigkeit (E6)
        self.assertEqual(v["grund"], "erst anmelden, dann sichern")
        (b,) = v["funde"]["befunde"]
        self.assertEqual((b["art"], b["themen"]), ("doppelt", [self.t1, self.t2]))
        (q,) = v["funde"]["fragen"]
        self.assertEqual((q["nr"], q["empfehlung"], q["beantwortet"]), (0, "A", False))
        k = v["knoepfe"]
        self.assertEqual((k["uebernehmen"]["weg"], k["uebernehmen"]["fassung"], k["uebernehmen"]["geht"]),
                         ("/api/projektweg/grob-freigeben", 1, False))                       # erst durchsprechen (A2408)
        self.assertEqual(k["ueberarbeiten"]["weg"], "/api/projektweg/ueberarbeiten")
        self.assertEqual([x["fassung"] for x in v["fassungen"]], [1])

    def test_siehe_oben_und_thema_ohne_meilenstein(self):
        t3 = themen.neu(self.con, self.pid, "TL", "Hilfe", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", t3, "Hilfe im Programm.")
        self.frei()
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, t3)
        d = plan(self.t1, self.t2)
        d["meilensteine"][1]["themen"] = [f"TH{self.t1}", f"TH{self.t2}"]                    # M1 hat zwei Themen
        d["befunde"].append({"art": "abdeckung", "themen": [f"TH{t3}"], "text": "Hilfe ist schon gebaut.", "vorschlag": None})
        self.eintragen(1, d)
        v = schritt_grob.daten(self.con, self.pid)["vorschlag"]
        zeilen = {t["id"]: t for t in v["themen"]}
        self.assertEqual(zeilen[self.t1]["meilensteine"], [{"schluessel": "M1", "siehe_oben": False}])
        self.assertEqual(zeilen[self.t2]["meilensteine"], [{"schluessel": "M2", "siehe_oben": False}, {"schluessel": "M1", "siehe_oben": True}])
        self.assertTrue(zeilen[t3]["ohne"])
        self.assertEqual(zeilen[t3]["abdeckung"], "Hilfe ist schon gebaut.")
        self.assertEqual((v["kopf"]["themen"], v["kopf"]["ohne"]), (3, 1))

    def test_aenderungen_gegenueber_voriger_fassung(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        d = plan(self.t1, self.t2)
        d["meilensteine"][0]["tage"] = 3                                                     # „Sichern“ dauert länger
        d["meilensteine"][1]["titel"] = "Anmelden mit Firmen-Konto"                          # neu (über den Titel verglichen)
        self.eintragen(2, d)
        v = schritt_grob.daten(self.con, self.pid)["vorschlag"]
        self.assertEqual(v["kopf"]["fassung"], 2)
        self.assertEqual(v["meilensteine"]["M2"]["geaendert"], ["nach", "tage"])            # „nach“ über den Titel des Vorgängers
        self.assertFalse(v["meilensteine"]["M2"]["neu"])
        self.assertTrue(v["meilensteine"]["M1"]["neu"])
        self.assertEqual(v["entfallen"], ["Anmelden"])
        self.assertEqual([x["fassung"] for x in v["fassungen"]], [1, 2])

    def test_uebernehmen_gesperrt_nur_durch_offene_fragen(self):
        """TL #48355 (A): Plan übernehmen ersetzt das „passt“ je Meilenstein – gesperrt nur, solange Fragen offen sind."""
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        u = schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["uebernehmen"]
        self.assertEqual((u["geht"], u["fehlt"]), (False, ["erst 1 Frage unter „Fragen“ beantworten"]))
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")              # kein „passt“ je Meilenstein nötig
        v = schritt_grob.daten(self.con, self.pid)["vorschlag"]
        self.assertEqual((v["knoepfe"]["uebernehmen"]["geht"], v["knoepfe"]["uebernehmen"]["fehlt"]), (True, []))
        self.assertTrue(v["funde"]["fragen"][0]["beantwortet"])

    def test_ohne_fragen_gleich_uebernehmen(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2, fragen=[]))
        self.assertTrue(schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["uebernehmen"]["geht"])

    def test_nach_dem_ja_leer(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual((d["stand"], d["vorschlag"]), ("angenommen", None))

    def test_planer_laeuft_und_fehler(self):
        self.frei()
        grobplan.abschliessen(self.con, self.pid, kern.ENTWICKLER)                           # stößt den Planer an (Attrappe)
        self.assertEqual(schritt_grob.daten(self.con, self.pid)["stand"], "laeuft")
        grobplan.entwurf_eintragen(self.con, self.pid, self.gestartet[-1][1], None, fehler="kein JSON")
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual(d["stand"], "fehler")
        self.assertEqual(d["fehler"]["funde"], ["kein JSON"])

    def test_nur_lesend(self):
        quelle = inspect.getsource(schritt_grob)
        for wort in ("INSERT", "UPDATE", "DELETE", "db.schreiben", "einfuegen"):
            self.assertNotIn(wort, quelle)


if __name__ == "__main__":
    import unittest
    unittest.main()
