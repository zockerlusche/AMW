"""A2319 (D2099): Vorgaben neuer Projekte – takt_min 0, versionen pflicht, verteilen an, meilenstein_fertig automatisch. Seit A3021
(B3091) gelten versionen, verteilen und meilenstein_fertig für ALLE Projekte gleich (kern.GLEICH_FUER_ALLE, erster Wert in PROJEKT_WAHL);
ein neues Projekt speichert nur noch seine Anlegewerte (takt_min 0, nummern je_projekt) über kern.neue_projekt_einstellungen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import argparse
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import cli, db, kern
from amw import projekt_assistent_regeln as par

SOLL = {"takt_min": 0, "versionen": "pflicht", "verteilen": "an", "meilenstein_fertig": "automatisch"}
ANLEGEN = {"takt_min": 0, "nummern": "je_projekt"}                     # A3021: was ein neues Projekt speichert
WAHLEN = ("versionen", "verteilen", "meilenstein_fertig")


class Vorgaben(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.alt = db.einfuegen(self.con, "projekt", name="Alt", angelegt_utc=db.jetzt())
            self.alt_mit = db.einfuegen(self.con, "projekt", name="AltMit", angelegt_utc=db.jetzt(),
                                        einstellungen=json.dumps({"takt_min": 60, "versionen": "empfohlen"}))
        self.vorher = {pid: self.einst(pid) for pid in (self.alt, self.alt_mit)}

    def einst(self, pid):
        r = self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
        return r[0]

    def test_anlegewerte_und_vorgaben_fuer_alle(self):
        self.assertEqual(json.loads(kern.neue_projekt_einstellungen()), ANLEGEN)
        for k in WAHLEN:                                          # A3021: die Vorgabe für alle ist der erste Wert
            self.assertEqual(kern.PROJEKT_WAHL[k][0], SOLL[k], k)

    def test_neues_projekt_ueber_cli_hat_alle_fuenf(self):
        a = argparse.Namespace(aktion="neu", name="Neu", beschreibung=None, regeln_von=None, ordner=None)
        with contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_projekt(a, self.con)
        pid = db.projekt_id(self.con, "Neu")
        self.assertEqual(json.loads(self.einst(pid)), ANLEGEN)
        for k in WAHLEN:
            self.assertEqual(kern.projekt_wahl(self.con, pid, k), SOLL[k])
        for pid, alt in self.vorher.items():                      # bestehende Projekte unverändert
            self.assertEqual(self.einst(pid), alt)

    def test_bestehende_projekte_unveraendert(self):
        kern.neue_projekt_einstellungen()
        self.assertEqual(self.einst(self.alt), self.vorher[self.alt])
        for k in WAHLEN:                                          # A3021: ohne Eintrag dieselbe Vorgabe wie neue Projekte
            self.assertEqual(kern.projekt_wahl(self.con, self.alt, k), SOLL[k], k)
        self.assertEqual(json.loads(self.einst(self.alt_mit)), {"takt_min": 60, "versionen": "empfohlen"})

    def test_assistent_liest_dieselbe_konstante(self):
        v = par.vorgaben_neu()
        for k, wert in ANLEGEN.items():
            self.assertEqual(v[k], wert, k)


if __name__ == "__main__":
    unittest.main()
