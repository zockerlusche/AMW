"""A3014 (TL, 15.12.: Klick-Test der Nacht lief nicht – L9499 beim Live abgebrochen, L9504 vom Dienst übernommen und „nicht ausgeführt:
Ordner … liegt nicht im Arbeitsordner von CCamwTL“).

1. Ein Lauf der AMW selbst (betrieb.selbst_gestartet: Nachtlauf, Bündel-Gesamtlauf, Kurztest der Prüfbitte), dessen Warte-Prozess weg
   ist, rechnet der Dienst nicht wie den Lauf eines Agenten (keine Ordner-Prüfung, kein Befehl ohne den Besitzer, der das Ergebnis
   verwertet): er wird als „Warte-Prozess weg“ abgebrochen, die AMW setzt ihn auf ihrem eigenen Weg neu an. Agenten-Läufe außerhalb
   ihres Ordners bleiben abgelehnt.
2. Nachtlauf: ein Versuch, der nur am Neustart des Dienstes starb (Warte-Prozess weg, Rechner-Neustart, Faden weg), zählt nicht zu den
   zwei Versuchen je Nacht – die nächste Runde setzt ihn bis 06:00 neu an. Die Versuche stehen alle unter „vorher“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import tempfile

from amw import betrieb, db, laufabbruch, nachtlauf
from tests import test_laufdienst as _ld
from tests import test_nachtlauf_klick as _nk


class Uebernahme(_ld.Grund):
    def selbst_lauf(self, ordner):
        return betrieb.lauf_start(self.con, self.pid, "TL", nachtlauf.titel("a" * 40), warten=True, speicher_frei=32.0, braucht_gb=1,
                                  befehl=self.py("print('gerechnet')"), ordner=ordner, waechter=_ld.TOT, selbst=True, ohne_klon=True)

    def test_lauf_der_amw_ohne_besitzer_wird_abgebrochen_nicht_abgelehnt(self):
        with tempfile.TemporaryDirectory() as nachtbaum:                    # wie <platz_wurzel>/nachtlauf – nicht im Ordner des Leads
            lid = self.selbst_lauf(nachtbaum)
            self.assertEqual(self.zeile(lid)["status"], "laeuft")
            gestartet = []
            self.dienst.starten = lambda ziel, *args: gestartet.append(args)
            self.dienst.runde()
        z = self.zeile(lid)
        self.assertEqual(z["status"], "abgebrochen")
        self.assertTrue(z["ergebnis"].startswith(f"abgebrochen: {laufabbruch.WARTE_WEG}"), z["ergebnis"])
        self.assertNotIn("nicht ausgeführt", z["ergebnis"])
        self.assertNotIn("Arbeitsordner", z["ergebnis"])
        self.assertEqual(gestartet, [])                                       # nie ohne den Besitzer gerechnet

    def test_agenten_lauf_ausserhalb_seines_ordners_bleibt_abgelehnt(self):
        with tempfile.TemporaryDirectory() as fremd:
            lid, _ = self.lauf(self.py("print('nie')"), ordner=fremd)
            self.dienst.runde()
        z = self.zeile(lid)
        self.assertEqual(z["status"], "abgebrochen")
        self.assertIn("nicht ausgeführt", z["ergebnis"])
        self.assertIn("liegt nicht im Arbeitsordner", z["ergebnis"])


class Versuche(_nk.Basis):
    abgebrochen, rechnen = _nk.Neustart.abgebrochen, _nk.Neustart.rechnen   # nur die Helfer – die Klasse nicht (sonst liefen ihre Tests)

    def lauf(self, status, sha="a" * 40, ergebnis=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung=nachtlauf.titel(sha), status=status,
                                angemeldet_utc=db.jetzt(), ergebnis=ergebnis)

    def neustart_lauf(self, sha="a" * 40):
        return self.lauf("abgebrochen", sha, f"abgebrochen: {laufabbruch.WARTE_WEG} · Ausgabe: x")

    def test_versuch_am_neustart_gestorben_zaehlt_nicht(self):
        eins = self.neustart_lauf()
        self.abgebrochen(lauf=eins)
        self.rechnen(zeit(3), rc=None, lid=None)                               # zweiter Versuch …
        zwei = self.neustart_lauf("c" * 40)                                     # … stirbt beim nächsten Live ebenso
        with db.schreiben(self.con):
            e = nachtlauf._ereignisse(self.con, self.pid)[0]
            self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(dict(nachtlauf._ohne(e), lauf=zwei)), e["id"]))
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(4)))       # dritter Versuch in derselben Nacht
        self.rechnen(zeit(4), rc=0, lid=30)
        e, = nachtlauf._ereignisse(self.con, self.pid)
        self.assertEqual(e["rc"], 0)
        self.assertEqual([v["lauf"] for v in e["vorher"]], [eins, zwei])      # alle Versuche stehen da
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(4, 30)))

    def test_faden_weg_ohne_lauf_zaehlt_nicht(self):
        self.abgebrochen(fehler="abgebrochen (Dienst neu)")
        self.rechnen(zeit(3), rc=None, lid=None)
        with db.schreiben(self.con):
            e = nachtlauf._ereignisse(self.con, self.pid)[0]
            self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                             (json.dumps(dict(nachtlauf._ohne(e), fehler="abgebrochen (Dienst neu)")), e["id"]))
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(4)))

    def test_zwei_echte_abbrueche_dann_keiner_mehr(self):
        eins = self.lauf("abgebrochen", ergebnis="abgebrochen: von CCamwTL beendet")
        self.abgebrochen(lauf=eins)
        self.rechnen(zeit(3), rc=None, lid=None)
        zwei = self.lauf("abgebrochen", "c" * 40, "abgebrochen: von CCamwTL beendet")
        with db.schreiben(self.con):
            e = nachtlauf._ereignisse(self.con, self.pid)[0]
            self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(dict(nachtlauf._ohne(e), lauf=zwei)), e["id"]))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(4)))

    def test_neustart_zaehlt_nicht_echter_schon(self):
        eins = self.neustart_lauf()
        self.abgebrochen(lauf=eins)
        self.rechnen(zeit(3), rc=None, lid=None)
        zwei = self.lauf("abgebrochen", "c" * 40, "abgebrochen: von CCamwTL beendet")
        with db.schreiben(self.con):
            e = nachtlauf._ereignisse(self.con, self.pid)[0]
            self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(dict(nachtlauf._ohne(e), lauf=zwei)), e["id"]))
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(4)))       # ein echter Abbruch: ein Versuch bleibt
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(6, 1)))  # ab 06:00 keiner mehr


class UeberlebtNeustart(_nk.Basis):
    """Lead #49899: der echte Weg – Versuch der Nacht wartet unter dem alten Dienst in der Schlange, der Dienst startet neu, laufdienst
    bricht den verwaisten Lauf ab, die nächste Runde setzt den Nachtlauf neu an, das Ergebnis landet in klick_nacht."""
    rechnen = _nk.Neustart.rechnen

    def test_nachtlauf_nach_dienst_neustart_neu_angesetzt_ergebnis_im_ereignis(self):
        from amw import laufdienst
        with tempfile.TemporaryDirectory() as nachtbaum:
            lid = betrieb.lauf_start(self.con, self.pid, "TL", nachtlauf.titel("a" * 40), warten=True, speicher_frei=32.0, braucht_gb=1,
                                     befehl=["python", "-c", "print(1)"], ordner=nachtbaum, waechter=_ld.TOT, selbst=True, ohne_klon=True)
            self.ereignis(datum=nachtlauf._nacht(zeit(2, 30)), sha="a" * 40, lauf=None, rc=None)   # erster Versuch, Faden mit dem Dienst weg
            laufdienst.Laufdienst(self.con, starten=lambda ziel, *args: self.fail("nie vom Dienst gerechnet")).runde()
        z = self.con.execute("SELECT status, ergebnis FROM lauf WHERE id = ?", (lid,)).fetchone()
        self.assertEqual(z["status"], "abgebrochen")
        self.assertNotIn("Arbeitsordner", z["ergebnis"])
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(3)))
        self.rechnen(zeit(3), rc=1, lid=40)
        e, = nachtlauf._ereignisse(self.con, self.pid)
        self.assertEqual((e["rc"], e["lauf"]), (1, 40))                        # Ergebnis im Ereignis der Nacht
        self.assertEqual([v["lauf"] for v in e["vorher"]], [lid])
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(3, 30)) is False)


zeit = _nk.zeit


if __name__ == "__main__":
    import unittest
    unittest.main()
