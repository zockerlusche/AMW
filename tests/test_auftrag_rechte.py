"""A2673 (Marcel 08.12. 05:40 über TL #43052, TH157): „Darf ich nicht“ ist eine Warnung – ein Auftrag, der einen amw-Befehl nennt, den der
Empfänger nicht darf, wird gar nicht erst angenommen; der Absender erfährt sofort, wer es darf (nur der Mensch: gleich die Frage mit Knopf).
Nur erkennbare Befehle mit Nummer bzw. Kennung, kein Raten in freiem Text."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, rechte


class Basis(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "PR")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Etwas", "CC1")

    def auftrag(self, an, kurz, von="TL", text=None):
        return kern.posten(self.con, self.pid, von, an, "auftrag", kurz, text=text)

    def anzahl(self):
        return self.con.execute("SELECT count(*) FROM nachricht WHERE art = 'auftrag'").fetchone()[0]


class Vorab(Basis):
    def test_paket_zustand_an_einen_coder_abgewiesen(self):
        with self.assertRaisesRegex(kern.AmwFehler, r"CC1 darf „paket zustand“ nicht – darf: Lead, Mensch"):
            self.auftrag("CC1", f"bitte amw paket zustand {self.aid} startklar")
        self.assertEqual(self.anzahl(), 0)                                   # nicht angenommen: keine Nachricht, kein Empfang

    def test_auch_im_text_und_vom_menschen(self):
        with self.assertRaisesRegex(kern.AmwFehler, "darf: Lead, Mensch"):
            self.auftrag("CC1", "nochmal frisch", text="Bitte: paket zustand <nr> startklar für die vier", von=kern.ENTWICKLER)

    def test_an_den_lead_geht_es(self):
        self.auftrag("TL", f"paket zustand {self.aid} startklar", von="CC1")
        self.auftrag("TL", f"paket starten {self.aid}", von="CC1")
        self.assertEqual(self.anzahl(), 2)

    def test_merge_ok_der_pruefer_erst_mit_gruener_pruefung(self):
        with self.assertRaisesRegex(kern.AmwFehler, r"PR darf „freigabe merge“ nicht – darf: Lead, Mensch, Prüfer der grünen Prüfung"):
            self.auftrag("PR", f"amw freigabe merge A{self.aid}")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=self.aid, zweig="a1", sha="a" * 40, bauer="CC1",
                         pruefer="PR", ergebnis="gruen", angefragt_utc=db.jetzt())
        self.auftrag("PR", f"amw freigabe merge A{self.aid}")
        with self.assertRaisesRegex(kern.AmwFehler, "CC1 darf „freigabe merge“ nicht"):
            self.auftrag("CC1", f"amw freigabe merge {self.aid}")

    def test_nur_der_mensch_bietet_die_frage_mit_knopf_an(self):
        with self.assertRaises(kern.AmwFehler) as f:
            self.auftrag("TL", "Neustart: amw agent starten CC1 --neu", von="CC1")
        self.assertIn("darf: Mensch", str(f.exception))
        self.assertIn("amw frage neu --an entwickler", str(f.exception))
        with self.assertRaisesRegex(kern.AmwFehler, "TL darf „agent beenden“ nicht – darf: Mensch"):
            self.auftrag("TL", "amw agent beenden CC1", von="PR")
        self.auftrag("CC1", "amw agent beenden CC1")                         # die eigene Sitzung beendet jeder selbst
        self.assertEqual(self.anzahl(), 1)

    def test_kein_raten_in_freiem_text(self):
        self.auftrag("CC1", "baue die Prüfung für paket zustand und freigabe merge")       # ohne Nummer: kein Befehl
        kern.posten(self.con, self.pid, "TL", "CC1", "frage", f"paket zustand {self.aid} startklar – geht das bei dir?")
        self.assertEqual(self.anzahl(), 1)

    def test_rechte_kennt_die_befehle(self):
        self.assertEqual(rechte.auftrag_verboten(self.con, self.pid, "CC1", f"paket annehmen {self.aid} --grund x"),
                         [("paket annehmen", "Lead, Mensch", False)])
        self.assertEqual(rechte.auftrag_verboten(self.con, self.pid, "TL", f"paket annehmen {self.aid}"), [])
        self.assertEqual(rechte.auftrag_verboten(self.con, self.pid, kern.ENTWICKLER, "amw agent starten CC1"), [])


if __name__ == "__main__":
    unittest.main()
