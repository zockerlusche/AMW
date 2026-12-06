"""A2342 (TH177 F6 P5d, F8): nach Teil A wird derselbe Chat der Co für das Konzept – Projekt-Anweisung des Co, seine Werkzeuge
(Themen anlegen/ändern über die AMW) statt der Assistent-Werkzeuge; Wahl 1/2/3 nach dem Anlegen. Kennung und Sprache aus dem
Onboarding gehen beim Anlegen mit (/api/projekt/neu) und stehen danach im Projekt und rechts in der Ansicht.
Ohne Modell: die Attrappe aus test_onboarding_agent ersetzt den SDK-Zug."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest

from amw import aktionen, kern, themen
from amw import onboarding_agent as oa
from tests.test_onboarding_agent import Attrappe
from tests.test_projekte import ZweiProjekte


class Fall(ZweiProjekte):
    def setUp(self):
        super().setUp()
        self.z = oa.neu("leer")
        self.ordner_neu = os.path.join(self.ordner.name, "sternenfall")
        os.makedirs(self.ordner_neu)

    def frage(self, text, attrappe):
        return oa.frage(self.con, self.a, self.z["id"], text, attrappe.laeufer())

    def anlegen(self, **mehr):
        return aktionen.projekt_neu(self.con, {"name": "Sternenfall", "ordner": self.ordner_neu, "lead": "Chef", **mehr})

    def co(self, uid, attrappe=None, wahl="3"):
        return oa.co_beginnen(self.con, self.a, self.z["id"], uid, wahl, attrappe.laeufer() if attrappe else None)


class KennungUndSprache(Fall):
    def test_gehen_beim_anlegen_mit_und_stehen_rechts(self):
        r = self.anlegen(kennung="sternenfall", sprache="en")
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE uid = ?", (r["uid"],)).fetchone()[0])
        self.assertEqual((e["kennung"], e["sprache"]), ("sternenfall", "en"))
        s = oa.sicht(self.co(r["uid"], wahl="1"))
        self.assertEqual((s["felder"]["kennung"], s["felder"]["sprache"]), ("sternenfall", "en"))
        self.assertEqual(s["projekt"]["kennung"], "sternenfall")
        felder = [f["feld"] for t in s["maske"] for f in t["felder"]]
        self.assertIn("kennung", felder)
        self.assertIn("sprache", felder)

    def test_ungueltige_kennung_legt_nichts_an(self):
        for k, s in (("Stern Fall", ""), ("ok-name", "fr")):
            with self.assertRaises(aktionen.Ungueltig):
                self.anlegen(kennung=k, sprache=s)
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE name = 'Sternenfall'").fetchone())

    def test_ohne_kennung_wie_bisher(self):
        r = self.anlegen()
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE uid = ?", (r["uid"],)).fetchone()[0])
        self.assertNotIn("kennung", e)

    def test_onboarding_prueft_die_kennung(self):
        with self.assertRaises(kern.AmwFehler):
            oa.feld_setzen(self.z, "kennung", "Stern Fall")
        self.assertFalse(oa.Werkzeuge().feld_vorschlagen("kennung", "-x")["ok"])
        self.assertTrue(oa.Werkzeuge().feld_vorschlagen("sprache", "de")["ok"])


class Uebergang(Fall):
    def test_verlauf_bleibt_dieselbe_sitzung(self):
        a = Attrappe(lambda w: w.feld_vorschlagen("name", "Sternenfall"), antwort="Name Sternenfall?")
        self.frage("Ein ruhiges Weltraumspiel", a)
        r = self.anlegen(kennung="sternenfall", sprache="de")
        z = self.co(r["uid"], a)
        self.assertEqual([n["wer"] for n in z["verlauf"]], ["mensch", "agent", "mensch", "agent"])   # nichts verloren
        self.assertEqual(z["verlauf"][2]["text"], oa.CO_WAHL_ZEILEN["de"][2])                     # die Wahl steht wie geklickt
        self.assertEqual((a.aufrufe[1]["sitzung"], a.aufrufe[1]["fortsetzen"]), (a.aufrufe[0]["sitzung"], True))
        self.assertIn("Ab jetzt bist du der Co", a.aufrufe[1]["text"])

    def test_wahl_im_gespraech_in_der_sprache_der_oberflaeche(self):
        """P1370: Projekt englisch, Oberfläche deutsch – die gewählte Zeile steht deutsch im Gespräch (wie der Knopf)."""
        a = Attrappe(antwort="Gut.")
        self.frage("Ein ruhiges Weltraumspiel", a)
        r = self.anlegen(kennung="sternenfall", sprache="en")
        z = oa.co_beginnen(self.con, self.a, self.z["id"], r["uid"], "3", a.laeufer(), sprache="de")
        self.assertEqual(z["verlauf"][2]["text"], oa.CO_WAHL_ZEILEN["de"][2])
        z = oa.co_beginnen(self.con, self.a, self.z["id"], r["uid"], "3", a.laeufer())                # ohne Angabe: Sprache des Projekts
        self.assertEqual(z["verlauf"][-2]["text"], oa.CO_WAHL_ZEILEN["en"][2])
        self.assertIn("Sternenfall", a.aufrufe[1]["text"])
        self.assertEqual(oa.laden(self.z["id"])["rolle"], "co")                                   # bleibt nach Neuladen
        self.frage("weiter", a)
        self.assertNotIn("Ab jetzt", a.aufrufe[2]["text"])                                        # nur beim ersten Zug als Co

    def test_wahl_1_und_2_ohne_zug(self):
        r = self.anlegen()
        a = Attrappe()
        for w in ("1", "2"):
            z = self.co(r["uid"], a, wahl=w)
            self.assertEqual(z["co_wahl"], w)
        self.assertEqual(a.aufrufe, [])
        with self.assertRaises(kern.AmwFehler):
            self.co(r["uid"], a, wahl="4")
        with self.assertRaises(kern.AmwFehler):
            self.co("gibt-es-nicht", a)

    def test_ueber_die_api(self):
        r = self.anlegen()
        s = oa.api(self.con, self.a, "/api/onboarding/co", {"id": self.z["id"], "uid": r["uid"], "wahl": "2"})
        self.assertEqual((s["rolle"], s["projekt"]["name"]), ("co", "Sternenfall"))


class Rechte(Fall):
    def test_werkzeuge_wechseln_mit_der_rolle(self):
        for w in oa.WERKZEUGE_CO:
            self.assertTrue(oa.erlaubt(f"mcp__onboarding__{w}", "co"), w)
        for w in ("feld_vorschlagen", "bedienelement_anbieten", "bestand_sichten", "suchen", "datei_lesen", "felder_lesen"):
            self.assertTrue(oa.erlaubt(f"mcp__onboarding__{w}"), w)
            self.assertFalse(oa.erlaubt(f"mcp__onboarding__{w}", "co"), w)
        for w in ("thema_anlegen", "thema_aendern", "themen_lesen"):
            self.assertFalse(oa.erlaubt(f"mcp__onboarding__{w}"), w)
        for w in ("Write", "Edit", "Bash", "Read", "WebFetch"):
            self.assertFalse(oa.erlaubt(w, "co"), w)
        self.assertNotEqual(oa.prompt_laden("co"), oa.prompt_laden())
        self.assertIn("Co", oa.prompt_laden("co").splitlines()[0])

    def test_als_co_keine_felder_mehr(self):
        r = self.anlegen()
        self.co(r["uid"], wahl="1")
        for aktion, daten in (("feld", {"feld": "name", "wert": "Anders"}), ("ordner", {"ordner": self.ordner.name}),
                              ("antwort", {"feld": "lage", "wert": "neu"})):
            with self.assertRaises(kern.AmwFehler, msg=aktion):
                oa.api(self.con, self.a, f"/api/onboarding/{aktion}", {"id": self.z["id"], **daten})
        self.assertEqual(oa.laden(self.z["id"])["felder"]["name"], "Sternenfall")


class Themen(Fall):
    def test_co_legt_themen_an_und_aendert_sie_ueber_die_amw(self):
        r = self.anlegen(kennung="sternenfall", sprache="de")
        npid = self.con.execute("SELECT id FROM projekt WHERE uid = ?", (r["uid"],)).fetchone()[0]

        def zug1(w):
            self.assertEqual(w.rolle, "co")
            self.assertEqual(w.projekt_lesen()["projekt"]["kennung"], "sternenfall")
            self.assertTrue(w.thema_anlegen("Raumschiff", "Module: Antrieb, Brücke, Frachtraum.")["ok"])
            self.assertFalse(w.thema_anlegen("raumschiff", "doppelt")["ok"])
            self.assertFalse(w.thema_anlegen("Geheim", "sk-ant-" + "x" * 30)["ok"])
        z = self.co(r["uid"], Attrappe(zug1))
        t = themen.finden(self.con, npid, "Raumschiff")
        self.assertEqual(themen._fassung(self.con, t["id"])["text"], "Module: Antrieb, Brücke, Frachtraum.")
        self.assertEqual(t["angelegt_von"], "Chef")                                  # unter dem Lead – wie der Connector
        self.assertEqual([x["name"] for x in z["themen"]], ["Raumschiff"])           # rechts in der Ansicht
        self.assertEqual(z["verlauf"][-1]["themen"][0] | {"nr": None}, {"art": "anlegen", "name": "Raumschiff", "nr": None,
                                                                           "fassung": 1, "ok": True})

        def zug2(w):
            self.assertEqual([x["name"] for x in w.themen_lesen()["themen"]], ["Raumschiff"])   # der Stand der AMW
            self.assertTrue(w.thema_aendern(f"TH{t['id']}", "Module: Antrieb, Brücke, Garten.")["ok"])
            self.assertFalse(w.thema_aendern("Stadt", "gibt es nicht")["ok"])
        z = self.frage("Garten statt Frachtraum", Attrappe(zug2))
        self.assertEqual(themen._fassung(self.con, t["id"])["nr"], 2)
        self.assertEqual(z["themen"][0]["text"], "Module: Antrieb, Brücke, Garten.")
        self.assertIsNone(self.con.execute("SELECT 1 FROM thema WHERE projekt_id = ?", (self.a,)).fetchone())   # nur im neuen Projekt

    def test_assistent_hat_keine_themen_werkzeuge(self):
        w = oa.Werkzeuge()
        self.frage("Leg ein Thema an", Attrappe(lambda w: w.thema_anlegen("X", "Y")))   # die Attrappe ruft es direkt …
        self.assertIsNone(self.con.execute("SELECT 1 FROM thema").fetchone())            # … aber als Assistent führt keiner es aus
        self.assertEqual(w.rolle, "assistent")


if __name__ == "__main__":
    unittest.main()
