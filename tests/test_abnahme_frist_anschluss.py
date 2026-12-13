"""Frist-Weg für hängende Abnahmen, angeschlossen: solange ein Punkt hängt, kommt der Meilenstein nicht zur Abnahme (abschlusslage.lage);
der Dienst stellt nach Ablauf der Frist die Frage (abnahme_frist.runde je Projekt); Lead oder Mensch tragen Punkte per Befehl ein
(amw bogen haengt) – mit Grund, Verantwortlichem und Frist, sonst abgewiesen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import inspect
import io
from unittest import mock

from amw import abnahme_frist, abschlusslage, cli, dienst, kern, planansicht
from tests.test_a2082_abschlusslage import Grund

FRIST = "2026-12-14T10:00:00Z"


class Lage(Grund):
    def haengen(self, punkt="Ziel nicht prüfbar"):
        abnahme_frist.haengen(self.con, self.pid, "TL", self.m, punkt, "Beleg fehlt", "TL", FRIST)

    def test_offener_punkt_nicht_vorlegbar_nach_erledigt_vorlegbar(self):
        self.alt_bereit()
        self.ergebnis()
        self.assertEqual(self.lage(), "abnehmbar")
        self.haengen()
        self.assertNotEqual(self.lage(), "abnehmbar")
        x, _, _ = self.karte()
        self.assertFalse(x.get("bei_dir"))                                            # niemand soll abnehmen, solange etwas hängt
        self.assertFalse(abschlusslage.bei_mensch(self.con, self.pid, self.lage()))
        abnahme_frist.erledigen(self.con, self.pid, "TL", self.m, "Ziel nicht prüfbar")
        self.assertEqual(self.lage(), "abnehmbar")
        x, _, _ = self.karte()
        self.assertTrue(x["bei_dir"])

    def test_kein_trotzdem_auch_nicht_der_mensch(self):
        self.alt_bereit()
        self.ergebnis()
        self.haengen()
        for von in ("TL", kern.ENTWICKLER):
            with self.subTest(von=von), self.assertRaisesRegex(kern.AmwFehler, "Die Abnahme hängt noch – offen: „Ziel nicht prüfbar“ \\(TL, bis "):
                planansicht.freigeben(self.con, self.pid, von, self.m, "abschluss")
        self.assertFalse(abschlusslage.wie_vorbehalt(self.con, self.pid, self.lage()))   # kein Knopf „Trotzdem selbst entscheiden“

    def test_ohne_lead_auch_nicht_beim_menschen(self):
        self.alt_bereit()
        self.ergebnis()
        self.ohne_lead()
        self.haengen()
        self.assertNotEqual(self.lage(), "abnehmbar")
        self.assertFalse(abschlusslage.bei_mensch(self.con, self.pid, self.lage()))
        self.assertTrue(abschlusslage.nur_lead(self.con, self.pid, self.b()) or self.lage() is None)   # keine „bereit zur Abnahme“


class Befehl(Grund):
    def amw(self, *teile, von="TL"):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus), mock.patch("sys.argv", ["amw"]):
            rc = cli.main(["--von", von, "bogen", "haengt", str(self.m), *teile])
        return rc or 0, aus.getvalue().strip()

    def test_ohne_grund_verantwortlichen_oder_frist_abgewiesen(self):
        voll = {"--punkt": "Ziel nicht prüfbar", "--grund": "Beleg fehlt", "--verantwortlich": "TL", "--frist": FRIST}
        for weg in ("--grund", "--verantwortlich", "--frist", "--punkt"):
            with self.subTest(ohne=weg):
                rc, text = self.amw(*[s for k, v in voll.items() if k != weg for s in (k, v)])
                self.assertNotEqual(rc, 0, text)
        rc, text = self.amw(*[s for k, v in voll.items() if k != "--frist" for s in (k, v)], "--frist", "morgen")
        self.assertIn("keine UTC-Zeit", text)
        self.assertEqual(abnahme_frist.offen(self.con, self.m), [])

    def test_nur_lead_oder_mensch(self):
        rc, text = self.amw("--punkt", "P", "--grund", "G", "--verantwortlich", "CC1", "--frist", FRIST, von="CC1")
        self.assertIn("nur der Lead oder der Mensch", text)
        self.assertEqual(abnahme_frist.offen(self.con, self.m), [])

    def test_eintragen_und_erledigen(self):
        rc, text = self.amw("--punkt", "Ziel nicht prüfbar", "--grund", "Beleg fehlt", "--verantwortlich", "CC1", "--frist", FRIST)
        self.assertEqual((rc, text), (0, f"M1: „Ziel nicht prüfbar“ hängt – CC1 bis {FRIST}, danach fragt die AMW den Menschen · noch 1 offen"))
        [p] = abnahme_frist.offen(self.con, self.m)
        self.assertEqual((p["grund"], p["verantwortlich"], p["frist_utc"]), ("Beleg fehlt", "CC1", FRIST))
        self.assertIn("hängt nicht", self.amw("--erledigt", "--punkt", "Anderes")[1])
        rc, text = self.amw("--erledigt", "--punkt", "Ziel nicht prüfbar")
        self.assertEqual((rc, text), (0, "M1: „Ziel nicht prüfbar“ erledigt · nichts mehr offen – die Abnahme kann kommen"))
        self.assertEqual(abnahme_frist.offen(self.con, self.m), [])

    def test_ohne_punkt_nennt_den_befehl(self):
        self.assertIn("amw bogen haengt M<n> --punkt", self.amw("--grund", "G")[1])


class Dienst(Grund):
    def test_runde_je_projekt_neben_dem_nachholen(self):
        quelle = inspect.getsource(dienst)
        self.assertIn("abnahme_frist.runde(self.con, p[\"id\"])", quelle)
        self.assertLess(quelle.index("abschluss.nachholen(self.con, p[\"id\"])"), quelle.index("abnahme_frist.runde(self.con, p[\"id\"])"))

    def test_runde_stellt_die_frage_nach_ablauf(self):
        abnahme_frist.haengen(self.con, self.pid, "TL", self.m, "Ziel nicht prüfbar", "Beleg fehlt", "TL", FRIST)
        [fid] = abnahme_frist.runde(self.con, self.pid, "2026-12-14T10:00:01Z")
        self.assertEqual(self.con.execute("SELECT an FROM frage WHERE id = ?", (fid,)).fetchone()[0], "entwickler")


if __name__ == "__main__":
    import unittest
    unittest.main()
