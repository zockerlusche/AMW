"""A2681 (TL #43116 Punkt 4, B3034 – die AMW entscheidet bei Hindernissen selbst): scheitert eine Abschlussprüfung oder die Feinplanung
eines fälligen Meilensteins an der Tagesgrenze der Planer, merkt die AMW sie vor und startet sie selbst neu, sobald die Grenze wieder Luft
hat (neuer Tag oder höhere Grenze). Der Lead bekommt nur eine Info. Erst ein anderer Grund legt sie zum Lead."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import abschluss, abschlusslage, feinplanung, kern, planer, planung
from tests import mit_thema
from tests.test_a2029_abschluss import Grund

FREI = mock.patch.object(planer, "heute_usd", lambda *_a, **_k: 0.0)   # der Tag hat gewechselt: heute noch nichts verbraucht


class Abschluss(Grund):
    def voll(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", planer_tagesgrenze_usd="0.5")
        abschluss.eintragen(self.con, self.pid, self.m, "[alter Stand]", {"befehl": None, "rc": None}, self.urteil(), usd=0.7)
        self.vorher = self.post("TL")

    def test_an_der_grenze_vorgemerkt_und_am_naechsten_tag_neu(self):
        self.voll()
        self.assertEqual(self.runde(), [])                                     # nicht „bereit“ – es liegt nicht beim Lead
        self.assertEqual(self.gestartet, [])
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m,)).fetchone()
        self.assertEqual(abschlusslage.lage(self.con, self.pid, b), "grenze")
        neu = self.post("TL")[len(self.vorher):]
        self.assertEqual([a for a, _ in neu], ["info"])                        # nur eine Info
        self.assertIn("Tagesgrenze", neu[0][1])
        self.assertEqual(abschlusslage.melden(self.con, self.pid, b), None)    # keine „Prüfung fehlt/ging nicht“-Meldung
        self.assertEqual(abschluss.nachholen(self.con, self.pid), [])          # heute noch voll: wartet weiter
        with FREI:
            self.assertEqual(len(abschluss.nachholen(self.con, self.pid)), 1)
        self.assertEqual([x[0] for x in self.gestartet], [self.m])             # neu angestoßen
        self.assertEqual(self.post("TL")[len(self.vorher) + 1:], [])           # ohne Nachricht an den Lead
        self.assertEqual(abschlusslage.lage(self.con, self.pid, b), "laeuft")

    def test_hoehere_grenze_reicht(self):
        self.voll()
        self.runde()
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, planer_tagesgrenze_usd="5")
        self.assertEqual(len(abschluss.nachholen(self.con, self.pid)), 1)
        self.assertEqual(len(self.gestartet), 1)

    def test_anderer_grund_liegt_beim_lead(self):
        st = abschlusslage.stand(self.con, self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m,)).fetchone())
        abschluss.eintragen(self.con, self.pid, self.m, st, None, None, fehler="Prüfer ließ sich nicht starten: kaputt")
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m,)).fetchone()
        self.assertEqual(abschlusslage.lage(self.con, self.pid, b), "fehler")
        self.assertIn(("meldung", "Meilenstein 1: Abschlussprüfung ging nicht"), self.post("TL"))
        with FREI:
            self.assertEqual(abschluss.nachholen(self.con, self.pid), [])
        self.assertEqual(self.gestartet, [])


class Feinplan(Grund):
    def test_feinplan_an_der_grenze_vorgemerkt_statt_lead_auftrag(self):
        m2 = mit_thema.bogen_neu(self.con, self.pid, "TL", "Weiter", ziel="mehr")
        b2 = self.con.execute("SELECT * FROM bogen WHERE id = ?", (m2,)).fetchone()
        kern.projekt_einstellen(self.con, self.pid, "TL", planer_tagesgrenze_usd="0.5")
        abschluss.eintragen(self.con, self.pid, self.m, "[alter Stand]", {"befehl": None, "rc": None}, self.urteil(), usd=0.7)
        vorher = self.post("TL")
        feinplanung._planer_anstossen(self.con, self.pid, [b2], "Im laufenden Meilenstein läuft das letzte Paket")
        neu = self.post("TL")[len(vorher):]
        self.assertEqual(neu, [])                                              # A2950 (F5660): kein Auftrag und keine Info an den Lead –
        self.assertTrue(self.con.execute("SELECT 1 FROM frage WHERE projekt_id = ? AND an = 'entwickler'", (self.pid,)).fetchone())  # die Frage an den Menschen
        self.assertEqual(self.gestartet, [])
        self.assertEqual(feinplanung.nachholen(self.con, self.pid), [])        # heute noch voll
        with FREI:
            self.assertEqual(len(feinplanung.nachholen(self.con, self.pid)), 1)
            self.assertEqual(feinplanung.nachholen(self.con, self.pid), [])    # nur einmal
        self.assertEqual([x[:2] for x in self.gestartet], [("fein", [m2])])
        self.assertEqual(self.post("TL")[len(vorher):], [])


class Dienst(unittest.TestCase):
    def test_die_dienst_runde_holt_nach(self):
        import inspect
        from amw import dienst
        quelle = inspect.getsource(dienst)
        self.assertIn("abschluss.nachholen(", quelle)
        self.assertIn("feinplanung.nachholen(", quelle)


if __name__ == "__main__":
    unittest.main()
