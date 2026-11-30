"""Ergänzte Tests (A2327) für amw/anlass.py: art_mit_kennung (jedes Muster aus AMW_ARTEN, Agent-Absender, leerer/fehlender
Text) und zeitraum (1, 7, 0 = wie 1, Format …Z) – mit fester Zeit, damit nichts von der Uhr abhängt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import types
import unittest
from unittest import mock

from amw import anlass

HEUTE = datetime.date(2026, 11, 30)


class _FesterTag(datetime.date):
    @classmethod
    def today(cls):
        return HEUTE


def _feste_zeit():
    """Ersatz für das Modul datetime in anlass: wie das echte, nur date.today() liefert immer HEUTE."""
    return types.SimpleNamespace(date=_FesterTag, timedelta=datetime.timedelta, datetime=datetime.datetime,
                                 time=datetime.time, timezone=datetime.timezone)


def _utc_mitternacht(tag):
    return datetime.datetime(tag.year, tag.month, tag.day).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Abgeschottet(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        umgebung = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        for k in ("AMW_PROJEKT", "AMW_AGENT"):
            os.environ.pop(k, None)


class ArtMitKennung(Abgeschottet):
    def test_jedes_amw_muster(self):
        for muster, kennung, name, vermeidbar in anlass.AMW_ARTEN:
            with self.subTest(muster=muster):
                self.assertEqual(anlass.art_mit_kennung("AMW", "meldung", f"Hinweis: {muster} – Text"),
                                 (kennung, name, vermeidbar))

    def test_amw_ohne_muster(self):
        self.assertEqual(anlass.art_mit_kennung("AMW", "freigabe", "irgendwas"), ("amw_freigabe", "AMW: Freigabe", False))
        self.assertEqual(anlass.art_mit_kennung("AMW", "unbekannt", "irgendwas"), ("amw_unbekannt", "AMW: unbekannt", False))

    def test_agent_absender(self):
        self.assertEqual(anlass.art_mit_kennung("CC1", "auftrag", "Bitte bauen"), ("auftrag", "Auftrag", False))
        self.assertEqual(anlass.art_mit_kennung("TL", "frage", "Wie weiter?"), ("frage", "Frage", False))
        self.assertEqual(anlass.art_mit_kennung("CC2", "neuart", "x"), ("neuart", "neuart", False))
        # Muster aus AMW_ARTEN zählen nur beim Absender AMW
        self.assertEqual(anlass.art_mit_kennung("CC1", "info", "L5 ist dran"), ("info", "Info", False))

    def test_agent_pruefergebnis(self):
        self.assertEqual(anlass.art_mit_kennung("CC2", "meldung", "P7 GRUEN: x@1"), ("pruefergebnis", "Prüfergebnis", False))
        self.assertEqual(anlass.art_mit_kennung("CC2", "meldung", "P7 ROT: x@1"), ("pruefergebnis", "Prüfergebnis", False))
        self.assertEqual(anlass.art_mit_kennung("CC2", "info", "P7 GRUEN: x@1"), ("info", "Info", False))

    def test_entwickler(self):
        self.assertEqual(anlass.art_mit_kennung("Entwickler", "stopp", "HALT"), ("mensch_stopp", "vom Menschen: Halt", False))

    def test_kurz_leer_oder_none(self):
        for kurz in ("", None):
            with self.subTest(kurz=kurz):
                self.assertEqual(anlass.art_mit_kennung("AMW", "meldung", kurz), ("amw_meldung", "AMW: Meldung", False))
                self.assertEqual(anlass.art_mit_kennung("CC1", "meldung", kurz), ("meldung", "Meldung", False))
                self.assertEqual(anlass.art_mit_kennung("Entwickler", "frage", kurz), ("mensch_frage", "vom Menschen: Frage", False))

    def test_art_ist_ohne_kennung(self):
        self.assertEqual(anlass.art("AMW", "meldung", "Leerlauf: seit 30 min frei"), ("Leerlauf-Hinweis", True))


class Zeitraum(Abgeschottet):
    def setUp(self):
        super().setUp()
        uhr = mock.patch.object(anlass, "datetime", _feste_zeit())
        uhr.start()
        self.addCleanup(uhr.stop)

    def test_ein_tag_ist_heute_mitternacht(self):
        self.assertEqual(anlass.zeitraum(1), _utc_mitternacht(HEUTE))

    def test_sieben_tage(self):
        self.assertEqual(anlass.zeitraum(7), _utc_mitternacht(datetime.date(2026, 11, 24)))

    def test_null_wie_eins(self):
        self.assertEqual(anlass.zeitraum(0), anlass.zeitraum(1))
        self.assertEqual(anlass.zeitraum(-3), anlass.zeitraum(1))

    def test_format(self):
        for tage in (0, 1, 7, 30):
            with self.subTest(tage=tage):
                self.assertRegex(anlass.zeitraum(tage), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_abstand_sieben_tage(self):
        eins = datetime.datetime.strptime(anlass.zeitraum(1), "%Y-%m-%dT%H:%M:%SZ")
        sieben = datetime.datetime.strptime(anlass.zeitraum(7), "%Y-%m-%dT%H:%M:%SZ")
        # 6 Tage, ± 1 h falls dazwischen die Sommerzeit wechselt
        self.assertLessEqual(abs((eins - sieben) - datetime.timedelta(days=6)), datetime.timedelta(hours=1))


if __name__ == "__main__":
    unittest.main()
