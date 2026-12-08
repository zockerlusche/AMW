"""A2706: „amw zeige D<n>“ nennt für den Inhalt einen Befehl, den der Parser annimmt – „amw dokument zeigen <n> --inhalt“ (vorher
„dokument zeige <n>“, das argparse ablehnt). Kein zweiter Weg „zeige“ (TH156 Regel 13)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import os
import re
import shlex
import tempfile
import unittest
from unittest import mock

from amw import cli, db, kern


class ZeigeDokument(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
            self.d = db.einfuegen(self.con, "dokument", projekt_id=self.pid, titel="Bericht Messung", art="bericht",
                                  angelegt_von="TL", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")

    def zeige(self):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            cli.main(["--projekt", "P", "zeige", f"D{self.d}", "--von", "TL"])
        return aus.getvalue()

    def test_hinweis_nennt_einen_befehl_den_der_parser_annimmt(self):
        text = self.zeige()
        m = re.search(r"Inhalt: amw (.+)$", text, re.M)
        self.assertIsNotNone(m, text)
        assert m is not None
        befehl = shlex.split(m.group(1))
        self.assertEqual(befehl, ["dokument", "zeigen", str(self.d), "--inhalt"])
        fehler = io.StringIO()
        with contextlib.redirect_stderr(fehler):
            try:
                a = cli.parser().parse_args(["--projekt", "P", *befehl, "--von", "TL"])
            except SystemExit:
                self.fail(f"der Parser lehnt „{m.group(1)}“ ab: {fehler.getvalue()}")
        self.assertTrue(a.inhalt)

    def test_kein_zweiter_weg_zeige(self):
        fehler = io.StringIO()
        with contextlib.redirect_stderr(fehler), self.assertRaises(SystemExit):
            cli.parser().parse_args(["--projekt", "P", "dokument", "zeige", str(self.d), "--von", "TL"])


if __name__ == "__main__":
    unittest.main()
