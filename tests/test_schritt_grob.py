"""A2936 (TH200 E, Fassung 9 „schlicht wie Schritt 1“, Marcel 13.12. 15:34–15:38): Schritt 2 Grobplanung – die Daten der Seite
(schritt_grob.daten), ohne Anzeige. Kopf „n Themen → m Meilensteine“, Thema vorne und Meilensteine darunter (Reihenfolge-Zahl, „nach
M…“, Aufwand, Kosten), ab dem 2. Mal „(siehe oben)“; ein geändertes Thema in seiner Zeile markiert, betroffene Meilensteine darunter;
unten Zurückgestellt und Verworfen; „Meilensteine anlegen“ gesperrt nur, solange Fragen offen sind; nach dem Anlegen nur das Delta.
Nicht: Funde, rotes Thema, Fragen-Zeile, Block „Änderungen“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect

from amw import db, grobplan, kern, schritt_grob, themen, verknuepfung
from tests import test_grobplan as grob_test

plan = grob_test.plan


class Daten(grob_test.Grund):
    def eintragen(self, fassung, d):
        e = grobplan.entwurf_eintragen(self.con, self.pid, fassung, d, modell="opus", usd=0.5)
        self.assertIn("entwurf", e, e)
        return e

    def test_ohne_grobplan_leer(self):
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual((d["stand"], d["vorschlag"], d["themen"]), ("leer", None, []))

    def test_vorschlag_kopf_liste_seitenfenster(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual(d["stand"], "vorschlag")
        v = d["vorschlag"]
        self.assertEqual(v["kopf"], {"fassung": 1, "themen": 2, "meilensteine": 2})
        self.assertEqual([(t["id"], t["name"], t["aenderung"]) for t in d["themen"]], [(self.t1, "Anmeldung", None), (self.t2, "Sicherung", None)])
        (z,) = d["themen"][1]["meilensteine"]
        self.assertEqual({k: z[k] for k in ("schluessel", "titel", "platz", "nach", "aufwand", "usd", "siehe_oben")},
                         {"schluessel": "M2", "titel": "Sichern", "platz": 2, "nach": ["M1"], "aufwand": "S", "usd": 8, "siehe_oben": False})
        m2 = v["meilensteine"]["M2"]                                                         # Seitenfenster: alle Felder aus E3
        self.assertEqual((m2["ziel"], m2["fertig_wenn"], m2["themen"], m2["tage"], m2["endet_mit"]),
                         (f"TH{self.t2} Sicherung läuft jede Nacht", "Sicherung und Rücksicherung vorgeführt", [self.t2], 2, "vorfuehrung"))
        self.assertEqual(v["begruendung"], "erst anmelden, dann sichern")
        self.assertEqual(v["fassung"]["nr"], 1)
        self.assertEqual(v["knoepfe"]["anlegen"]["weg"], "/api/projektweg/grob-freigeben")
        self.assertEqual(v["knoepfe"]["ueberarbeiten"]["weg"], "/api/projektweg/ueberarbeiten")
        for weg in ("funde", "befunde", "ohne", "abdeckung", "fragen"):                      # TH200 E9: nicht auf der Seite
            self.assertNotIn(weg, v)
            self.assertNotIn(weg, v["kopf"])

    def test_siehe_oben_und_thema_ohne_meilenstein_ohne_rot(self):
        t3 = themen.neu(self.con, self.pid, "TL", "Hilfe", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", t3, "Hilfe im Programm.")
        self.frei()
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, t3)
        d = plan(self.t1, self.t2)
        d["meilensteine"][1]["themen"] = [f"TH{self.t1}", f"TH{self.t2}"]                    # M1 hat zwei Themen
        d["befunde"].append({"art": "abdeckung", "themen": [f"TH{t3}"], "text": "Hilfe ist schon gebaut.", "vorschlag": None})
        self.eintragen(1, d)
        zeilen = {t["id"]: t for t in schritt_grob.daten(self.con, self.pid)["themen"]}
        self.assertEqual([(m["schluessel"], m["siehe_oben"]) for m in zeilen[self.t1]["meilensteine"]], [("M1", False)])
        self.assertEqual([(m["schluessel"], m["siehe_oben"]) for m in zeilen[self.t2]["meilensteine"]], [("M1", True), ("M2", False)])
        self.assertEqual(zeilen[t3]["meilensteine"], [])                                     # leer, ohne rote Markierung
        self.assertNotIn("ohne", zeilen[t3])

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

    def test_anlegen_gesperrt_nur_durch_offene_fragen(self):
        """TL #48355 (A): „Meilensteine anlegen“ ersetzt das „passt“ je Meilenstein – gesperrt nur, solange Fragen offen sind."""
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        a = schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]
        self.assertEqual((a["geht"], a["grund"]), (False, "erst 1 Frage unter „Fragen“ beantworten"))
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")
        a = schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]
        self.assertEqual((a["geht"], a["grund"]), (True, None))

    def test_ohne_fragen_gleich_anlegen(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2, fragen=[]))
        self.assertTrue(schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]["geht"])

    def test_nach_dem_anlegen_nur_das_delta(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual((d["stand"], d["vorschlag"], d["themen"]), ("angenommen", None, []))   # Schritt leer (E4)
        bid = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Sichern'", (self.pid,)).fetchone()[0]
        verknuepfung.meilenstein_verknuepfen(self.con, bid, self.t2, "TL")                  # fest verknüpft (bogen_thema, A2922)
        themen.pflegen(self.con, self.pid, "CC1", self.t2, "Jede Nacht eine Sicherung, dazu jede Woche eine Rücksicherung.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.t2)                       # neue Fassung von TH2
        (z,) = schritt_grob.daten(self.con, self.pid)["themen"]                              # nur das geänderte Thema (E5)
        self.assertEqual((z["id"], z["aenderung"]["fassung"]), (self.t2, 2))
        self.assertEqual([b["titel"] for b in z["betroffen"]], ["Sichern"])
        self.assertTrue(z["betroffen"][0]["stand_text"])

    def test_unten_zurueckgestellt_und_verworfen(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)
        boegen = {r["titel"]: r["id"] for r in self.con.execute("SELECT id, titel FROM bogen WHERE projekt_id = ?", (self.pid,))}
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'zurueckgestellt' WHERE id = ?", (boegen["Sichern"],))
            self.con.execute("UPDATE bogen SET status = 'verworfen' WHERE id = ?", (boegen["Anmelden"],))
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual([b["titel"] for b in d["zurueckgestellt"]], ["Sichern"])
        self.assertEqual([b["titel"] for b in d["verworfen"]], ["Anmelden"])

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
