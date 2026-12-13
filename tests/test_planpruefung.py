"""A2263 (TH178 S1, TH164 F8–F10): Plan-Prüfung vor Marcel – je Regel ein durchfallender und ein bestehender Plan."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import json
import os
import tempfile
import unittest
from typing import Any, cast
from unittest import mock

from amw import db, feinplanung, kern, planansicht, planer, planpruefung
from amw import planpruefung as pp
from tests import test_a2031_feinplanung as fp      # als Modul: ihre Testklassen laufen hier nicht ein zweites Mal
from tests import test_fuer_dich as tfd
from tests import test_planer as tp
from tests import test_projektweg_seite as pws

OHNE_MESSUNG = (None, {})


def paket(s, nach=(), bereiche=None, ausfuehrung="p", grund=None, titel=None, groesse="M", art="mechanisch", m="M1"):
    return {"schluessel": s, "meilenstein": m, "titel": titel or f"Baustein {s}", "groesse": groesse, "art": art,
            "ausfuehrung": ausfuehrung, "interaktiv_grund": grund, "bereiche": bereiche or f"amw/{s.lower()}.py",
            "nach": list(nach)}


def regeln(entwurf, **k):
    return [(b["regel"], b["paket"]) for b in pp.pruefen(None, None, entwurf, **k)]


class FensterOhneGrund(unittest.TestCase):
    def test_faellt_durch(self):
        e = {"pakete": [paket("P1"), paket("P2", ausfuehrung="agent", art="oberflaeche")]}
        self.assertEqual(regeln(e), [("fenster_ohne_grund", "P2")])

    def test_mit_grund_besteht(self):
        e = {"pakete": [paket("P1"), paket("P2", ausfuehrung="agent", art="oberflaeche", grund="Oberfläche")]}
        self.assertEqual(regeln(e), [])

    def test_jedes_paket_ein_befund(self):
        e = {"pakete": [paket("P1", ausfuehrung="agent"), paket("P2", ausfuehrung="agent", grund="  ")]}
        self.assertEqual(regeln(e), [("fenster_ohne_grund", "P1"), ("fenster_ohne_grund", "P2")])


class Kette(unittest.TestCase):
    def test_lange_kette_ohne_gemeinsame_datei_faellt_durch(self):
        e = {"pakete": [paket("P1"), paket("P2", ["P1"]), paket("P3", ["P2"]), paket("P4", ["P3"])]}
        self.assertEqual(regeln(e), [("kette", "P2"), ("kette", "P3"), ("kette", "P4")])

    def test_lange_kette_mit_gemeinsamen_dateien_besteht(self):
        e = {"pakete": [paket("P1", bereiche="amw/a.py"), paket("P2", ["P1"], "amw/a.py, amw/b.py"),
                        paket("P3", ["P2"], "amw/b.py"), paket("P4", ["P3"], "amw/b.py, tests/test_b.py")]}
        self.assertEqual(regeln(e), [])

    def test_kurze_kette_besteht(self):
        e = {"pakete": [paket("P1"), paket("P2", ["P1"]), paket("P3", ["P2"])]}
        self.assertEqual(regeln(e), [])

    def test_nur_das_lose_glied(self):
        e = {"pakete": [paket("P1", bereiche="amw/a.py"), paket("P2", ["P1"], "amw/a.py"), paket("P3", ["P2"], "amw/a.py"),
                        paket("P4", ["P3"], "amw/z.py")]}
        self.assertEqual(regeln(e), [("kette", "P4")])

    def test_vorgaenger_ausserhalb_des_entwurfs_zaehlen_nicht(self):
        e = {"pakete": [paket("P1", ["A100"]), paket("P2", ["P1", "A101"]), paket("P3", ["P2"])]}
        self.assertEqual(regeln(e), [])


class OhneRegel3(unittest.TestCase):
    def test_keine_prognose_regel(self):
        """Regel 3 entfällt (Lead #37172 → A): Prognose in Kalendertagen, Paketdauern in Agentenstunden."""
        self.assertFalse(hasattr(pp, "PROGNOSE_FAKTOR"))
        with self.assertRaises(TypeError):
            pp.pruefen(None, None, {"pakete": [paket("P1")]}, prognose_h=99)   # type: ignore[call-arg]

    def test_laengste_kette_als_information(self):
        e = {"pakete": [paket("P1"), paket("P2", ["P1"], bereiche="amw/p1.py"), paket("P3")]}
        text = "\n".join(pp.anteil_text(None, None, e, OHNE_MESSUNG))
        self.assertIn("Längste Kette: P1 → P2 (2 Pakete nacheinander)", text)
        self.assertNotIn("Längste Kette", "\n".join(pp.anteil_text(None, None, {"pakete": [paket("P1")]}, OHNE_MESSUNG)))


class Kleinprobe(unittest.TestCase):
    def test_eigenes_paket_faellt_durch(self):
        for titel in ("Kleinprobe Knopf", "Vorführung des Meilensteins", "Vorfuehrung vorbereiten"):
            e = {"pakete": [paket("P1"), paket("P2", titel=titel)]}
            self.assertEqual(regeln(e), [("kleinprobe", "P2")], titel)

    def test_im_bau_paket_besteht(self):
        for titel in ("Knopf bauen und vorzeigen", "Login-Seite bauen, Kleinprobe als Haltepunkt", "Seite mit Vorführung am Ende"):
            e = {"pakete": [paket("P1", titel=titel)]}
            self.assertEqual(regeln(e), [], titel)


class Bereich(unittest.TestCase):
    """A2965: Bereiche gegen den Projektordner – erfundener Ordner fällt durch, neue Datei nur ausdrücklich genannt, sonst Vorschlag."""
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = t.name
        for d in ("amw/ablauf_api.py", "amw/haltepunkte.py", "amw/kern.py", "tests/test_kern.py", "workbench/skript/20-ablauf.js"):
            pfad = os.path.join(self.ordner, *d.split("/"))
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            open(pfad, "w").close()

    def pruefe(self, bereiche, auftrag="Baut die Ansicht."):
        return pp.pruefen(None, None, {"pakete": [{**paket("P1", bereiche=bereiche), "auftrag": auftrag}]}, ordner=self.ordner)

    def test_vorhandene_bereiche_bestehen(self):
        self.assertEqual(self.pruefe("amw/ablauf_api.py, amw/haltepunkte.py; workbench/skript/20-ablauf.js, tests/test_kern.py"), [])
        self.assertEqual(self.pruefe("workbench/skript/*, amw/, tests/test_*.py"), [])

    def test_erfundener_ordner_faellt_durch(self):
        for b, ordner in (("amw/web/schritt_konzept.py", "amw/web"), ("amw/web/static/*", "amw/web/static"),
                          ("amw/static/ablauf.js", "amw/static")):
            befunde = self.pruefe(f"amw/kern.py, {b}")
            self.assertEqual([(x["regel"], x["paket"]) for x in befunde], [("bereich", "P1")], b)
            self.assertIn(f"den Ordner {ordner} gibt es im Projekt nicht", befunde[0]["text"])
            self.assertIn("fällt durch", pp.hinweis(befunde))

    def test_erfundener_ordner_auch_als_neu_genannt(self):
        self.assertEqual(len(self.pruefe("amw/web/schritt_konzept.py", "Neues Modul amw/web/schritt_konzept.py anlegen.")), 1)

    def test_neue_datei_mit_nennung_besteht(self):
        for auftrag in ("Neues Modul amw/zeitplan.py: rechnet die Zeiten.", "Lege zeitplan.py als neue Datei an.",
                        "Die Zeiten rechnet amw/zeitplan.py (neu)."):
            self.assertEqual(self.pruefe("amw/zeitplan.py, amw/kern.py", auftrag), [], auftrag)

    def test_neue_datei_ohne_nennung_faellt_durch(self):
        for auftrag in ("Baut die Zeiten.", "Die Zeiten kommen in amw/zeitplan.py.",
                        "Neue Spalte in der Tabelle." + " Text" * 30 + " – die Zeiten kommen in amw/zeitplan.py."):
            befunde = self.pruefe("amw/zeitplan.py", auftrag)
            self.assertEqual([(x["regel"], x["paket"]) for x in befunde], [("bereich", "P1")], auftrag)
            self.assertIn("Bereich amw/zeitplan.py gibt es nicht", befunde[0]["text"])
            self.assertIn("ausdrücklich als neues Modul", befunde[0]["text"])

    def test_vorschlag_aehnlicher_dateien(self):
        text = self.pruefe("amw/haltepunkt.py")[0]["text"]
        self.assertIn("ähnliche vorhandene Dateien: amw/haltepunkte.py", text)
        text = self.pruefe("amw/ablauf_daten.py")[0]["text"]
        self.assertIn("ähnliche vorhandene Dateien: amw/ablauf_api.py", text)
        self.assertNotIn("haltepunkte", text)
        text = self.pruefe("amw/erledigung.py")[0]["text"]
        self.assertNotIn("ähnliche", text)                                     # kein gleicher Wortstamm im Ordner
        self.assertEqual(pp.aehnliche(os.path.join(self.ordner, "tests"), "test_kernel.py"), ["test_kern.py"])

    def test_projektordner_aus_den_einstellungen(self):
        e = {"pakete": [paket("P1", bereiche="amw/web/schritt_konzept.py")]}
        with mock.patch.object(kern, "arbeitsorte", return_value=(self.ordner, None)):
            self.assertEqual([(b["regel"], b["paket"]) for b in pp.pruefen(object(), 1, e)], [("bereich", "P1")])
        with mock.patch.object(kern, "arbeitsorte", return_value=(None, None)):                # nicht eingetragen: Regel entfällt
            self.assertEqual(pp.pruefen(object(), 1, e), [])
        self.assertEqual(regeln(e), [])                                                         # ohne con kein Projektordner


class Anteil(unittest.TestCase):
    def test_nach_agentenzeit_nicht_nach_zahl(self):
        """Drei kleine p-Pakete (3 h) gegen ein großes Fenster-Paket (8 h): nach Zahl 75 %, nach Zeit 27 %."""
        e = {"pakete": [paket("P1", groesse="S"), paket("P2", groesse="S"), paket("P3", groesse="S"),
                        paket("P4", groesse="L", ausfuehrung="agent", grund="Oberfläche")]}
        m = pp.anteil(None, None, e, OHNE_MESSUNG)["M1"]
        self.assertEqual((m["p_h"], m["gesamt_h"], m["anteil"]), (3.0, 11.0, 0.273))
        self.assertEqual(m["gruende"], [("P4", "Baustein P4", "Oberfläche")])

    def test_je_meilenstein(self):
        e = {"pakete": [paket("P1", m="M1"), paket("P2", m="M2", ausfuehrung="agent", grund="Konzepttext")]}
        a = pp.anteil(None, None, e, OHNE_MESSUNG)
        self.assertEqual((a["M1"]["anteil"], a["M2"]["anteil"]), (1.0, 0.0))

    def test_unter_50_ist_kein_befund_und_steht_in_der_summe(self):
        e = {"pakete": [paket("P1", groesse="S"), paket("P2", groesse="L", ausfuehrung="agent", grund="Oberfläche")]}
        self.assertEqual(regeln(e), [])
        text = "\n".join(pp.anteil_text(None, None, e, OHNE_MESSUNG))
        self.assertIn("Headless 11% der geplanten Agentenzeit (1 von 9 h)", text)
        self.assertIn("unter 50 %", text)
        self.assertIn("P2 „Baustein P2“ im Fenster: Oberfläche", text)

    def test_mitte_der_gemessenen_spanne(self):
        tab = {("einfach", "M"): {"opus/medium": {"n": 9, "dauer_median_s": 3600, "dauer_p85_s": 7200}}}
        p = {**paket("P1"), "modell": "opus", "effort": "medium"}
        self.assertEqual(pp.agentenzeit_h(p, tab, {}), 1.5)
        self.assertEqual(pp.agentenzeit_h({**p, "effort": "high"}, tab, {}), 3.0)        # keine Messung → Vorgabe M


class Einhaengen(unittest.TestCase):
    """Feinplan: durchgefallen → einmal zurück an den Planer (Tagesgrenze), dann Meldung an den Lead, keine Pakete, nicht in Für dich."""
    con: Any
    pid: int
    m1: int
    setUp = fp.Feinplaner.setUp
    plan = fp.Feinplaner.plan
    post = fp.Feinplaner.post
    pakete = fp.Feinplaner.pakete

    def schlecht(self):
        p = self.plan()
        del p["pakete"][0]["interaktiv_grund"]                                   # Fenster-Paket ohne Grund
        return p

    def zeilen(self):
        return feinplanung._zeilen(self.con, self.pid, [self.m1])

    def test_ein_ruecklauf_mit_den_befunden(self):
        laeufe, hinweise = [], []

        def planen(con, pid, zeilen, hinweis, modell, prog=None, zusatz=None):
            laeufe.append(1)
            hinweise.append(hinweis)
            return {"ergebnis": json.dumps(self.schlecht() if len(laeufe) == 1 else self.plan()), "usd": 0.1, "fehler": None}
        with mock.patch.object(feinplanung, "planen", planen):
            aus = feinplanung.planen_mit_nachbesserung(self.con, self.pid, [self.m1], self.zeilen(), "erst die Seite", "sonnet")
        self.assertEqual(len(laeufe), 2)
        self.assertIn("Plan-Prüfung", hinweise[1])
        self.assertIn("P1 „Login-Seite bauen“ läuft im Fenster ohne Grund", hinweise[1])
        self.assertIn("erst die Seite", hinweise[1])
        self.assertEqual(len(aus["nachgebessert"]), 1)

    def test_ohne_tagesgrenze_kein_ruecklauf(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", planer_tagesgrenze_usd="0.5")
        laeufe = []
        with mock.patch.object(feinplanung, "planen", lambda *a, **k: (laeufe.append(1), {"ergebnis": json.dumps(self.schlecht()),
                                                                                         "usd": 0.7, "fehler": None})[1]):
            aus = feinplanung.planen_mit_nachbesserung(self.con, self.pid, [self.m1], self.zeilen(), None, "sonnet")
        self.assertEqual(len(laeufe), 1)
        self.assertIn("Tagesgrenze", aus["nicht_nachgebessert"])

    def test_zweites_durchfallen_meldung_keine_pakete_nicht_in_fuer_dich(self):
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "grob")
        e = feinplanung.entwurf_eintragen(self.con, self.pid, [self.m1], 1, self.plan())                # besteht
        self.assertEqual(sorted(e["angelegt"]), ["P1", "P2"])
        self.assertIn("Headless", self.nachricht())
        e = feinplanung.entwurf_eintragen(self.con, self.pid, [self.m1], 2, self.schlecht())            # fällt durch
        self.assertEqual(e["durchgefallen"], [{"regel": "fenster_ohne_grund", "paket": "P1"}])
        self.assertEqual(self.post()[-1], ("meldung", "Feinplan M1 Fassung 2: fällt durch die Plan-Prüfung"))
        self.assertIn("läuft im Fenster ohne Grund", self.nachricht())
        self.assertEqual(len(self.pakete(self.m1, "wartet")), 2)                                       # nichts Neues angelegt
        self.assertTrue(planpruefung.durchgefallen(self.con, self.pid, self.m1))
        feinplanung.entwurf_eintragen(self.con, self.pid, [self.m1], 3, self.plan())                    # neue Fassung besteht
        self.assertFalse(planpruefung.durchgefallen(self.con, self.pid, self.m1))

    def test_nacharbeit_wird_nicht_geprueft(self):
        """A2029: Pakete in einem laufenden Meilenstein starten gleich – sie stehen nie in Für dich."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'aktiv' WHERE id = ?", (self.m1,))
        feinplanung.anstossen(self.con, self.pid, [self.m1], nacharbeit=True)
        e = feinplanung.entwurf_eintragen(self.con, self.pid, [self.m1], 1, self.schlecht())
        self.assertEqual(sorted(e["angelegt"]), ["P1", "P2"])

    def nachricht(self):
        return self.con.execute("SELECT text FROM nachricht WHERE von = 'AMW' ORDER BY id DESC LIMIT 1").fetchone()[0]


class NichtInFuerDich(tfd.Grund):
    """Ein durchgefallener Feinplan steht nicht in „Für dich“ – der Lead ist dran; die nächste Fassung, die besteht, steht wieder da."""
    def setUp(self):
        super().setUp()
        pws.demo(self.con, self.pid, "fein")
        self.m = self.bogen("Welt sichtbar")

    def test_durchgefallen_nicht_in_fuer_dich(self):
        thema = feinplanung.themen_der(self.con, self.pid, self.m)[0]
        plan = fp.Feinplaner.plan(cast(Any, self), m=f"M{self.m['nr']}", th=f"TH{thema}")
        self.assertEqual(len(self.art("plan")), 1)
        schlecht = copy.deepcopy(plan)
        del schlecht["pakete"][0]["interaktiv_grund"]
        feinplanung.entwurf_eintragen(self.con, self.pid, [self.m["id"]], 1, schlecht)
        self.assertTrue(planpruefung.durchgefallen(self.con, self.pid, self.m["id"]))
        self.assertEqual(self.art("plan"), [])
        feinplanung.entwurf_eintragen(self.con, self.pid, [self.m["id"]], 2, plan)
        self.assertFalse(planpruefung.durchgefallen(self.con, self.pid, self.m["id"]))
        self.assertEqual(len(self.art("plan")), 1)


class ThemaPlaner(unittest.TestCase):
    """Planer je Thema: durchgefallen → kein Ja-Auftrag, Meldung mit Befund (wie ein Entwurf mit Funden); bestanden → Anteil in der Summe."""
    con: Any
    pid: int
    tid: int
    setUp = tp.Grund.setUp
    post = tp.Grund.post

    def ergebnis(self, grund: "str | None" = "Oberfläche"):
        e = copy.deepcopy(tp.ERGEBNIS)
        e["pakete"][0]["interaktiv_grund"] = grund
        if not grund:
            del e["pakete"][0]["interaktiv_grund"]
        return e

    def test_faellt_durch(self):
        eid = planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, self.ergebnis(None))
        e = planer.letzter_entwurf(self.con, self.pid, self.tid) or {}
        self.assertEqual((e["id"], e["durchgefallen"]), (eid, [{"regel": "fenster_ohne_grund", "paket": "P1"}]))
        self.assertNotIn("entwurf", e)
        self.assertEqual(self.post("TL")[-1][0], "meldung")
        self.assertIn("fällt durch die Plan-Prüfung", self.post("TL")[-1][1])

    def test_besteht_mit_anteil(self):
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, self.ergebnis())
        self.assertEqual(self.post("TL")[-1][0], "auftrag")
        text = self.con.execute("SELECT text FROM nachricht WHERE von = 'AMW' ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.assertIn("Headless", text)
        self.assertIn("im Fenster: Oberfläche", text)

    def test_ruecklauf_beim_planer(self):
        t = self.con.execute("SELECT * FROM thema WHERE id = ?", (self.tid,)).fetchone()
        laeufe, nach = [], []

        def planen(con, pid, t, fassung, modell, prog=None, zusatz=None, nachbessern=None):
            laeufe.append(1)
            nach.append(nachbessern)
            return {"ergebnis": json.dumps(self.ergebnis(None if len(laeufe) == 1 else "Oberfläche")), "usd": 0.1, "fehler": None, "delta": None}
        with mock.patch.object(planer, "planen", planen), mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""}):
            planer.planen_mit_nachbesserung(self.con, self.pid, t, 1, "sonnet")
        self.assertEqual(len(laeufe), 2)
        self.assertIn("läuft im Fenster ohne Grund", nach[1]["funde"][0])


if __name__ == "__main__":
    unittest.main()
