"""A2942 (TH200 H, I): Daten für Schritt 5 Abnahme und Archiv – Karte mit Prüfanleitung, eine Zeile „geprüft“, Knöpfe nur nach Lage,
Archiv „Abgenommen (n)“ mit wann/von und „ohne Abnahme“, Seitenfenster mit „Abnahme zurücknehmen“ nur am abgenommenen Meilenstein."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import glob
import io
import json
import os
import unittest
from unittest import mock

from amw import (abnahme_frist, abnahme_ruecksprung, abschluss, aktionen, cli, db, kern, planansicht, planung, projektweg_seite,
                 schritt_abnahme, verknuepfung)
from tests import test_a2029_abschluss as a2029


class Grund(a2029.Grund):
    def setUp(self):
        super().setUp()
        for tid in (self.t1, self.t2):
            if tid not in [t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, self.m)]:
                verknuepfung.meilenstein_verknuepfen(self.con, self.m, tid, "TL")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET hinweis = 'Anmelden mit Firmenkonto' WHERE id = ?", (self.a1,))

    def bereit(self):
        self.runde()
        e = abschluss.eintragen(self.con, self.pid, self.m, self.stand(), {"lauf": 7, "rc": 0, "befehl": "python -m unittest"}, self.urteil())
        self.assertTrue(e["ok"])
        self.runde()

    def abnehmen(self, bid=None):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid or self.m, "fertig", erzwingen=True, automatik=True)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-12-14T10:00:00Z", von=kern.ENTWICKLER,
                         art=planansicht.FREI, bogen_id=bid or self.m, text=json.dumps({"bogen": bid or self.m, "art": "abschluss", "an": True}))


class Karte(Grund):
    def test_ohne_pruefung_keine_karte(self):
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["karten"], [])

    def test_karte_mit_anleitung_geprueft_und_knoepfen(self):
        self.bereit()
        k, = schritt_abnahme.daten(self.con, self.pid)["karten"]
        self.assertEqual(k["bogen"], self.m)
        self.assertEqual([t["id"] for t in k["themen"]], [t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, self.m)])
        self.assertEqual(k["geprueft"], {"test": True, "konzept": True})
        self.assertEqual(k["anleitung"], abnahme_ruecksprung.pruefanleitung(self.con, self.pid, self.m))
        self.assertIn("Anmelden mit Firmenkonto", [p["was"] for p in k["anleitung"]])
        self.assertEqual(k["lage"], "abnehmbar")
        self.assertEqual(k["knoepfe"], ["abnehmen", "nachbessern", "zurueckrollen"])
        self.assertNotIn("ansehen", k["knoepfe"])                                           # Lead #49764: nicht gebaut

    def test_haengt_kein_abnehmen(self):
        self.bereit()
        abnahme_frist.haengen(self.con, self.pid, "TL", self.m, "Vorführung am Gerät", "kein Gerät da", "CC1", "2026-12-20T10:00:00Z")
        k, = schritt_abnahme.daten(self.con, self.pid)["karten"]
        self.assertEqual(k["lage"], "haengt")
        self.assertNotIn("abnehmen", k["knoepfe"])
        self.assertEqual(k["haengt"][0], {"punkt": "Vorführung am Gerät", "grund": "kein Gerät da", "verantwortlich": "CC1",
                                          "frist_utc": "2026-12-20T10:00:00Z"})                    # H2: Grund + wer + Frist

    def test_nicht_erfuellt_keine_karte(self):
        """TH200 G7: Nacharbeit → zurück nach 4 – ein nicht erfülltes Ergebnis zeigt keine Abnahme-Karte."""
        self.runde()
        abschluss.eintragen(self.con, self.pid, self.m, self.stand(), {"lauf": 7, "rc": 1, "befehl": "python -m unittest"}, self.urteil(erfuellt=(False, True)))
        self.runde()
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["karten"], [])

    def test_geprueft_eine_zeile(self):
        g = schritt_abnahme._geprueft
        self.assertEqual(g({"pruefung": None}), {"test": None, "konzept": None})
        p = {"test": {"befehl": "x", "rc": 1}, "themen": [{"erfuellt": True}, {"erfuellt": False}], "ziel": {"erfuellt": True}, "fehler": False}
        self.assertEqual(g({"pruefung": p}), {"test": False, "konzept": False})
        p = {"test": {}, "themen": [{"erfuellt": True}], "ziel": {"erfuellt": True}, "fehler": False}
        self.assertEqual(g({"pruefung": p}), {"test": None, "konzept": True})                # kein Gesamttest eingestellt
        self.assertEqual(g({"pruefung": {**p, "fehler": True}})["konzept"], False)
        nb = {"test": {}, "themen": [{"erfuellt": True}], "ziel": {"erfuellt": False, "zustand": "nicht_pruefbar"}, "fehler": False}
        self.assertEqual(g({"pruefung": nb})["konzept"], "nicht_pruefbar")                   # A2092: fehlende Belege sind nicht „nicht erfüllt“
        nb["themen"] = [{"erfuellt": False, "zustand": "nicht_erfuellt"}]
        self.assertEqual(g({"pruefung": nb})["konzept"], False)


class LaufendePflege(Grund):
    """A3025 (TH200 B5/K3): ein als Laufende Pflege markierter M18 steht nicht in Schritt 4 und nicht in Schritt 5, sondern im eigenen
    Bereich neben dem Projektweg – und lässt sich nicht vorlegen, nicht aus „laufend“ nehmen und kommt nie zur Abnahme."""
    def markieren(self):
        from amw import abschlusslage, umzug_altlasten
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET nr = 18 WHERE id = ?", (self.m,))
            abschlusslage._ereignis(self.con, self.pid, "AMW", abschlusslage.LAUFEND, self.m, an=True)
            abschlusslage._ereignis(self.con, self.pid, "AMW", umzug_altlasten.PFLEGE, self.m, an=True)

    def test_nicht_in_schritt_4_und_5_sondern_daneben(self):
        from amw import fein_umsetzung_daten, schritt_fein_umsetzung
        self.bereit()
        self.assertEqual([k["bogen"] for k in schritt_abnahme.daten(self.con, self.pid)["karten"]], [self.m])     # vorher: Karte da
        self.assertIn(self.m, [m["bogen"] for m in fein_umsetzung_daten.umsetzung(self.con, self.pid)["meilensteine"]])
        self.markieren()
        self.runde()
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["karten"], [])
        u = schritt_fein_umsetzung.umsetzung(self.con, self.pid)
        self.assertNotIn(self.m, [m["bogen"] for m in u["meilensteine"]])
        self.assertNotIn(self.m, [m["bogen"] for m in fein_umsetzung_daten.umsetzung(self.con, self.pid)["meilensteine"]])
        p, = u["pflege"]
        self.assertEqual((p["bogen"], p["nr"], p["titel"]), (self.m, 18, "Anmelden"))
        self.assertEqual(p["fortschritt"]["text"], f"{p['fortschritt']['x']} von {p['fortschritt']['y']}")
        self.assertNotIn("knoepfe", p)                                                    # keine Abnahme-Knöpfe
        d = projektweg_seite.daten(self.con, self.pid)
        self.assertIn(self.m, [m["bogen"] for m in d["umsetzung_schritt"]["pflege"]])
        self.assertNotIn(self.m, [m["bogen"] for m in d["umsetzung"]["meilensteine"]])     # auch nicht im Kopf „n Meilensteine laufen“

    def test_nie_zur_abnahme(self):
        from amw import abschlusslage
        self.bereit()
        self.markieren()
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m,)).fetchone()
        for weg in (lambda: abschlusslage.vorlegen(self.con, self.pid, kern.ENTWICKLER, self.m),
                    lambda: abschlusslage.schalten(self.con, self.pid, kern.ENTWICKLER, self.m, False)):
            with self.assertRaises(kern.AmwFehler) as f:
                weg()
            self.assertIn("Laufende Pflege", str(f.exception))
        self.assertIsNone(abschlusslage.lage(self.con, self.pid, b))
        self.assertTrue(abschlusslage.ruht(self.con, b))
        with db.schreiben(self.con):                                                      # auch eine alte Vorlage öffnet den Weg nicht
            abschlusslage._ereignis(self.con, self.pid, "TL", abschlusslage.VORGELEGT, self.m, stand=abschlusslage.stand(self.con, b))
        self.assertTrue(abschlusslage.ruht(self.con, b))
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["karten"], [])


class Archiv(Grund):
    def test_abgenommen_mit_wann_und_von(self):
        self.abnehmen()
        d = schritt_abnahme.daten(self.con, self.pid)
        self.assertEqual(d["n"], 1)
        a, = d["archiv"]
        self.assertEqual((a["bogen"], a["wann"], a["von"], a["ohne_abnahme"]),
                         (self.m, "2026-12-14T10:00:00Z", kern.entwickler_name(self.con, self.pid), False))
        self.assertEqual(d["karten"], [])

    def test_alter_weg_ohne_abnahme(self):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.m, "fertig", erzwingen=True, automatik=True)
        a, = schritt_abnahme.daten(self.con, self.pid)["archiv"]
        self.assertTrue(a["ohne_abnahme"])
        self.assertIsNone(a["von"])
        self.assertTrue(a["wann"])

    def test_neueste_zuerst(self):
        m2 = planung.bogen_neu(self.con, self.pid, "TL", "Zweiter", ziel=f"TH{self.t1}", abnahme="Vorführung", thema=f"TH{self.t1}")
        self.abnehmen()
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, m2, "fertig", erzwingen=True, automatik=True)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-12-15T10:00:00Z", von=kern.ENTWICKLER,
                         art=planansicht.FREI, bogen_id=m2, text=json.dumps({"bogen": m2, "art": "abschluss", "an": True}))
        self.assertEqual([a["bogen"] for a in schritt_abnahme.daten(self.con, self.pid)["archiv"]], [m2, self.m])


class Fenster(Grund):
    def test_zuruecknehmen_nur_am_abgenommenen(self):
        f = schritt_abnahme.fenster(self.con, self.pid, self.m)
        self.assertFalse(f["zuruecknehmen"])
        self.assertIsNone(f["abgenommen"])
        self.abnehmen()
        f = schritt_abnahme.fenster(self.con, self.pid, self.m)
        self.assertTrue(f["zuruecknehmen"])
        self.assertEqual(f["abgenommen"]["wann"], "2026-12-14T10:00:00Z")
        self.assertEqual([v["was"] for v in f["verlauf"]], ["abgenommen"])

    def test_verlauf_mit_zuruecknehmen_und_ruecksprung(self):
        self.abnehmen()
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, self.m, "Knopf fehlt")
        abnahme_ruecksprung.einordnen(self.con, self.pid, "TL", self.m, "falsch_geschnitten", "zu groß geschnitten")
        f = schritt_abnahme.fenster(self.con, self.pid, self.m)
        self.assertEqual([v["was"] for v in f["verlauf"]], ["abgenommen", "zurueck", "zurueckgenommen", "ruecksprung"])
        self.assertEqual(f["verlauf"][-1]["art"], "falsch_geschnitten")
        self.assertEqual(f["verlauf"][2]["grund"], "Knopf fehlt")
        self.assertFalse(f["zuruecknehmen"])                                                # läuft wieder
        self.assertIsNone(f["abgenommen"])

    def test_fenster_in_den_daten_ohne_nachladen(self):
        """J3: das Seitenfenster zeigt denselben Stand wie die Liste – je Karte und Archiv-Eintrag in daten, ohne Prüfanleitung (die
        steht an der Karte)."""
        self.bereit()
        d = schritt_abnahme.daten(self.con, self.pid)
        f = d["fenster"][str(self.m)]
        self.assertIsNone(f["anleitung"])
        self.assertEqual({k: v for k, v in f.items() if k != "anleitung"},
                         {k: v for k, v in schritt_abnahme.fenster(self.con, self.pid, self.m).items() if k != "anleitung"})

    def test_daten_im_projektweg(self):
        self.bereit()
        self.assertEqual(projektweg_seite.daten(self.con, self.pid)["abnahme_schritt"]["karten"][0]["bogen"], self.m)

    def test_unbekannter_meilenstein(self):
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.fenster(self.con, self.pid, 9999)


class Nachbessern(Grund):
    """H9/H10: je Punkt, was nicht passt (mit D-Nummern eigener Dateien) – Auftrag an den Lead, an der Karte „Lead ordnet ein …“, bis
    er einordnet (amw abnahme einordnen)."""
    def auftraege(self):
        return self.con.execute("SELECT kurz, text FROM nachricht WHERE von = 'AMW' AND kurz LIKE 'Abnahme M%nachbessern%'").fetchall()

    def test_auftrag_an_den_lead_mit_punkten_und_dokumenten(self):
        self.bereit()
        r = schritt_abnahme.nachbessern(self.con, self.pid, kern.ENTWICKLER, self.m,
                                        [{"aid": self.a1, "text": "Knopf fehlt", "dokumente": ["D7"]}, {"aid": self.a2, "text": "  "},
                                         {"aid": None, "text": "Farbe zu grell"}])
        self.assertEqual(r["an"], "TL")
        n, = self.auftraege()
        self.assertIn(f"A{self.a1} (Anmelden mit Firmenkonto): Knopf fehlt [D7]", n["text"])
        self.assertIn("Sonst: Farbe zu grell", n["text"])
        self.assertNotIn(f"A{self.a2}", n["text"])                                         # leere Punkte zählen nicht
        self.assertIn("amw abnahme einordnen M", n["text"])
        k, = schritt_abnahme.daten(self.con, self.pid)["karten"]
        self.assertEqual((k["nachbessern"]["an"], k["nachbessern"]["n"]), ("TL", 2))
        self.assertNotIn("nachbessern", k["knoepfe"])                                       # einmal gesendet: der Lead ist dran
        self.assertEqual(schritt_abnahme.fenster(self.con, self.pid, self.m)["verlauf"][-1]["was"], "nachbessern")

    def test_eingeordnet_dann_wieder_frei(self):
        self.bereit()
        schritt_abnahme.nachbessern(self.con, self.pid, kern.ENTWICKLER, self.m, [{"aid": self.a1, "text": "Knopf fehlt"}])
        abnahme_ruecksprung.einordnen(self.con, self.pid, "TL", self.m, "falsch_geschnitten", "zu groß")
        k, = schritt_abnahme.daten(self.con, self.pid)["karten"] or [None]
        if k:                                                                               # Karte noch da: wieder offen
            self.assertIsNone(k["nachbessern"])
        self.assertIsNone(schritt_abnahme._offen_nachbessern(self.con, self.pid, self.m))

    def test_nur_der_mensch_mit_text_an_einem_punkt_des_meilensteins(self):
        self.bereit()
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.nachbessern(self.con, self.pid, "TL", self.m, [{"aid": self.a1, "text": "x"}])
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.nachbessern(self.con, self.pid, kern.ENTWICKLER, self.m, [{"aid": self.a1, "text": " "}])
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.nachbessern(self.con, self.pid, kern.ENTWICKLER, self.m, [{"aid": 99999, "text": "x"}])
        self.assertEqual(self.auftraege(), [])

    def test_route_auch_online(self):
        self.bereit()
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/nachbessern", {"bogen": self.m, "punkte": [{"aid": self.a1, "text": "x"}]})
        self.assertEqual(len(self.auftraege()), 1)
        with self.assertRaises(LookupError):                                                # KR28: die alte Route gibt es nicht mehr
            aktionen.ausfuehren(self.con, self.pid, "/api/meilenstein/nacharbeit", {"bogen": self.m, "hinweis": "x"})


class Zurueckrollen(Grund):
    def test_ganz_weg_nur_der_mensch_mit_grund(self):
        self.bereit()
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.zurueckrollen(self.con, self.pid, "TL", self.m, "weg damit")
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/zurueckrollen", {"bogen": self.m, "grund": " "})
        with self.assertRaises(aktionen.Ungueltig):                                         # online nicht
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/zurueckrollen", {"bogen": self.m, "grund": "weg"}, kanal="netz")
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/zurueckrollen", {"bogen": self.m, "grund": "weg damit"})
        e = self.con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = ?", (self.m, abnahme_ruecksprung.EREIGNIS)).fetchone()
        self.assertEqual(json.loads(e["text"])["art"], "ganz_weg")


class Befehl(Grund):
    def amw(self, *args, von="TL"):
        aus = io.StringIO()
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "CLAUDECODE": "", "CLAUDE_CODE_MESSAGING_SOCKET": ""}), \
                contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["--projekt", "P", "--von", von, *args])
        return rc, aus.getvalue()

    def nr(self):
        return self.con.execute("SELECT nr FROM bogen WHERE id = ?", (self.m,)).fetchone()[0]

    def test_lead_ordnet_ein(self):
        self.bereit()
        rc, text = self.amw("abnahme", "einordnen", f"M{self.nr()}", "--art", "fehler", "--aufgabe", f"A{self.a1}", "--grund", "Knopf fehlt")
        self.assertEqual(rc, 0, text)
        self.assertIn("Nachtrag", text)
        e = self.con.execute("SELECT von, text FROM plan_ereignis WHERE bogen_id = ? AND art = ?", (self.m, abnahme_ruecksprung.EREIGNIS)).fetchone()
        self.assertEqual((e["von"], json.loads(e["text"])["aid"]), ("TL", self.a1))

    def test_ganz_weg_nicht_vom_lead(self):
        self.bereit()
        rc, text = self.amw("abnahme", "einordnen", f"M{self.nr()}", "--art", "ganz_weg", "--grund", "weg")
        self.assertNotEqual(rc, 0, text)
        self.assertIn("nur der Mensch", text)


class AltesWegWeg(unittest.TestCase):
    """KR28: die alte Abschluss-Karte, die Reiter, die Chips unten und der tote Grob-/Feinplan der alten Planung sind weg."""
    def test_alte_wege_weg(self):
        wurzel = os.path.join(os.path.dirname(__file__), "..", "amw", "workbench")
        js = "".join(open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(wurzel, "skript", "*.js")))
        css = "".join(open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(wurzel, "stil", "*.css")))
        for weg in ("function pwAbschlussKarte", "function pwAbschlussListe", "function pwAbgenommen", "pwTrotzdem", "pjw_trotzdem",
                    "function pwMitReitern", "PW_REITER", "class: \"pjw-hinten\"", "function pmAnsicht", "/api/meilenstein/nacharbeit"):
            self.assertNotIn(weg, js, weg)
        for weg in (".pjw-seg", ".pjw-unter", ".pjw-hinten {", ".pjw-chip {"):
            self.assertNotIn(weg, css, weg)


if __name__ == "__main__":
    unittest.main()
