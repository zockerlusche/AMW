"""Sperrliste aufteilen (4), Paket 2729: der Zugang der Workbench (Rechner, Host/Origin, Sitzungs-Schlüssel, Server) steht in
workbench_zugang.py (gesperrt), die Ansichten in workbench.py (frei). Jeder schreibende Weg geht durch workbench_zugang.schreiben, jeder
lesende durch workbench_zugang.lesen. Ort der Einstellungsdatei und Datenbank-Pfad stehen in einstellungen_ort.py (gesperrt)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import ast
import inspect
import textwrap
import unittest

from amw import abnahme, einstellungen, workbench


def _erste_aufrufe(funktion):
    """Die Namen der Aufrufe in der ersten Anweisung einer Methode (z. B. workbench_zugang.schreiben)."""
    kopf = ast.parse(textwrap.dedent(inspect.getsource(funktion))).body[0]
    assert isinstance(kopf, ast.FunctionDef)
    erste = kopf.body[0]
    namen = []
    for n in ast.walk(erste):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
            namen.append(f"{n.func.value.id}.{n.func.attr}")
    return namen


class Zugang(unittest.TestCase):
    def test_modul_gesperrt_workbench_frei(self):
        from amw import workbench_zugang                                      # noqa: F401 – das Modul gibt es
        self.assertTrue(abnahme.gesperrt(["amw/workbench_zugang.py"]))
        self.assertEqual(abnahme.gesperrt(["amw/workbench.py"]), [])

    def test_jeder_schreibende_weg_geht_durch_den_zugang(self):
        h = workbench.baue_handler(0, "x", None)
        self.assertEqual(sorted(k for k in vars(h) if k.startswith("do_")), ["do_GET", "do_POST"])   # kein PUT/DELETE/PATCH
        self.assertIn("workbench_zugang.schreiben", _erste_aufrufe(h._post))
        self.assertIn("workbench_zugang.lesen", _erste_aufrufe(h._get))

    def test_server_und_schluessel_aus_dem_zugang(self):
        from amw import workbench_zugang
        self.assertIs(workbench.Server, workbench_zugang.Server)
        self.assertIs(workbench.zugelassen, workbench_zugang.zugelassen)
        self.assertIs(workbench.host_ok, workbench_zugang.host_ok)


class Ort(unittest.TestCase):
    def test_datei_und_db_pfad_aus_dem_gesperrten_modul(self):
        from amw import einstellungen_ort
        self.assertTrue(abnahme.gesperrt(["amw/einstellungen_ort.py"]))
        self.assertEqual(abnahme.gesperrt(["amw/einstellungen.py"]), [])
        self.assertIs(einstellungen.pfad, einstellungen_ort.pfad)
        self.assertEqual(einstellungen.FELDER["db_pfad"][0], einstellungen_ort.DB_STANDARD)


if __name__ == "__main__":
    unittest.main()
