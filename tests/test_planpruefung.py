"""A2263 (TH178 S1, TH164 F8–F10): Plan-Prüfung vor Marcel – je Regel ein durchfallender und ein bestehender Plan."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import planpruefung as pp

OHNE_MESSUNG = (None, {})


def paket(s, nach=(), bereiche=None, ausfuehrung="p", grund=None, titel=None, groesse="M", art="mechanisch", m="M1"):
    return {"schluessel": s, "meilenstein": m, "titel": titel or f"Baustein {s}", "groesse": groesse, "art": art,
            "ausfuehrung": ausfuehrung, "interaktiv_grund": grund, "bereiche": bereiche or f"amw/{s.lower()}.py",
            "nach": list(nach)}


def regeln(entwurf, **k):
    return [(b["regel"], b["paket"]) for b in pp.pruefen(None, None, entwurf, messwerte=OHNE_MESSUNG, **k)]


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


class Prognose(unittest.TestCase):
    def test_ueber_dem_doppelten_faellt_durch(self):
        e = {"pakete": [paket("P1"), paket("P2")]}                           # M = 3 h je Paket → Summe 6 h
        self.assertEqual(regeln(e, prognose_h=12.5), [("prognose", None)])

    def test_bis_zum_doppelten_besteht(self):
        e = {"pakete": [paket("P1"), paket("P2")]}
        self.assertEqual(regeln(e, prognose_h=12), [])

    def test_ohne_prognose_keine_regel(self):
        self.assertEqual(regeln({"pakete": [paket("P1")]}), [])


class Kleinprobe(unittest.TestCase):
    def test_eigenes_paket_faellt_durch(self):
        for titel in ("Kleinprobe Knopf", "Vorführung des Meilensteins", "Vorfuehrung vorbereiten"):
            e = {"pakete": [paket("P1"), paket("P2", titel=titel)]}
            self.assertEqual(regeln(e), [("kleinprobe", "P2")], titel)

    def test_im_bau_paket_besteht(self):
        e = {"pakete": [paket("P1", titel="Knopf bauen und vorzeigen")]}
        self.assertEqual(regeln(e), [])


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


if __name__ == "__main__":
    unittest.main()
