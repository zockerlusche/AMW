"""A2294: Höchstens EIN Bündel-Ablauf je Projekt. Am 28.11. stieß runde() ein zweites Bündel an, während das erste zwischen zwei
Teil-Läufen stand – beide liefen im selben Arbeitsbaum und brachen ab, und die Meldungen des Gesamtlaufs gingen an die Pakete der
letzten Auslieferung. Jetzt: eine Sperre mit Prozess und Herzschlag (tot wird sie frei), und Meldungen eines Bündel-Laufs nur an dessen
Pakete."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
from unittest import mock

from amw import buendel_auslieferung as ba, db, freigabereif, kern
from tests.test_a2123_buendel_ohne_agent import Grund
from tests.test_buendel_zusammensetzen import T1, T2


class EinAblauf(Grund):
    def pakete(self):
        a = self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        b = self.p_paket("Minus", T2, {"lib/b.py": "B = 1\n"})
        return a, b

    def angestossen(self):
        return sum(1 for e in self.ereignisse() if e.get("schritt") == "angestossen")

    def test_zwischen_zwei_teil_laeufen_stoesst_runde_nichts_an(self):
        self.an()
        a, b = self.pakete()
        runden, gestartet = [], []

        def rechnen(stand):                                  # der Gesamtlauf (Attrappe): rot, solange B drin ist
            runden.append((tuple(stand["aufgaben"]), ba.runde(self.con, starten=gestartet.append), ba.hindernis(self.con, self.pid)))
            return (1 if b in stand["aufgaben"] else 0), 900 + len(runden), None
        self.assertEqual(self.los(rechnen=rechnen, kette=lambda zweig, lid: None), "ausgeliefert")
        self.assertGreaterEqual(len(runden), 2)              # der ganze Lauf und mindestens ein Teil-Lauf
        self.assertEqual([r[1] for r in runden], [[]] * len(runden))
        self.assertTrue(all(r[2].startswith("Ablauf läuft (seit ") for r in runden), runden)
        self.assertEqual((gestartet, self.angestossen()), ([], 0))
        self.assertIn("teil", [e.get("schritt") for e in self.ereignisse()])

    def test_nach_dem_ende_stoesst_runde_wieder_an(self):
        self.an()
        self.pakete()
        self.assertEqual(self.los(rechnen=lambda stand: (None, None, "kein Platz")), "abgebrochen")
        self.assertIsNone(ba.ablauf_sperre(self.con, self.pid))
        sperren = self.ereignisse(ba.SPERRE)
        self.assertEqual((len(sperren), sperren[-1]["grund"]), (1, "abgebrochen"))
        gestartet = []
        from tests.test_a2438_teststufen_nacht import NACHT                                  # A2438: gebündelt wird nachts
        self.assertEqual(len(ba.runde(self.con, jetzt=NACHT, starten=gestartet.append)), 1)
        self.assertEqual(gestartet, [self.pid])
        self.assertTrue((ba.hindernis(self.con, self.pid) or "").startswith("Ablauf läuft"))   # angestoßen, der Prozess startet gerade
        self.assertEqual(ba.runde(self.con, starten=gestartet.append), [])

    def test_anstossen_zweimal(self):
        self.pakete()
        self.assertEqual(ba.anstossen(self.con, self.pid, kern.ENTWICKLER, "x", starten=lambda pid: 4711)["starter"], 4711)
        with mock.patch.object(ba, "_lebt", return_value=True):
            with self.assertRaisesRegex(kern.AmwFehler, r"Ablauf läuft \(seit \d\d:\d\d\)"):
                ba.anstossen(self.con, self.pid, kern.ENTWICKLER, "y", starten=lambda pid: 4712)
        self.assertEqual(self.angestossen(), 1)

    def test_toter_ablauf_gibt_die_sperre_frei(self):
        self.pakete()
        sid = ba.sperre_setzen(self.con, self.pid, prozess=4711)
        with mock.patch.object(ba, "_lebt", return_value=True):
            self.assertTrue((ba.hindernis(self.con, self.pid) or "").startswith("Ablauf läuft"))
        with mock.patch.object(ba, "_lebt", return_value=False):                       # Prozess weg
            self.assertIsNone(ba.hindernis(self.con, self.pid))
        self.assertEqual(self.ereignisse(ba.SPERRE)[-1]["grund"], "Prozess tot")
        sid = ba.sperre_setzen(self.con, self.pid, prozess=4712)                         # lebt, aber ohne Herzschlag seit 20 min
        ba._sperre_schreiben(self.con, sid, puls="2000-01-01T00:00:00Z")
        with mock.patch.object(ba, "_lebt", return_value=True):
            self.assertIsNone(ba.ablauf_sperre(self.con, self.pid))
        ba.sperre_setzen(self.con, self.pid)                                             # angestoßen, aber nie gestartet
        self.assertIsNotNone(ba.ablauf_sperre(self.con, self.pid))
        with mock.patch.object(ba.time, "time", return_value=ba._sek(db.jetzt()) + ba.START_S + 5):
            self.assertIsNone(ba.ablauf_sperre(self.con, self.pid))
        self.assertEqual(self.ereignisse(ba.SPERRE)[-1]["grund"], "nicht gestartet")

    def test_fremder_lebender_ablauf_fasst_nichts_an(self):
        self.an()
        self.pakete()
        ba.sperre_setzen(self.con, self.pid, prozess=4711)
        with mock.patch.object(ba, "_lebt", return_value=True), mock.patch.object(ba.Lauf, "aufraeumen") as aufraeumen:
            self.assertEqual(self.los(), "besetzt")
        aufraeumen.assert_not_called()
        self.assertEqual([e.get("schritt") for e in self.ereignisse()], ["besetzt"])
        self.assertEqual(self.git("rev-parse", "main"), self.main)

    def test_eigene_sperre_vom_anstossen_wird_uebernommen(self):
        self.an()
        self.pakete()
        ba.anstossen(self.con, self.pid, kern.ENTWICKLER, "x", starten=lambda pid: None)
        self.assertEqual(self.los(rechnen=lambda stand: (None, None, "kein Platz")), "abgebrochen")
        s = self.ereignisse(ba.SPERRE)
        self.assertEqual(len(s), 1)
        self.assertTrue(s[0]["frei"])


class MeldungNurAnDiePakete(Grund):
    def test_meldung_eines_teil_laufs_nur_an_dessen_pakete(self):
        a, b = self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"}), self.p_paket("Minus", T2, {"lib/b.py": "B = 1\n"})
        alt = kern.aufgabe_neu(self.con, self.pid, "TL", "schon live", "CC1")
        live, buendel, teil = "e" * 40, "4" * 40, "7" * 40
        self.pruefung(alt, "st81", live, db.jetzt(), pruefer="TL")                   # die letzte Auslieferung, auf deren Stand der Baum stand
        self.pruefung(a, "paket-a", live, db.jetzt(), pruefer="TL")
        self.pruefung(b, "paket-b", teil, db.jetzt(), pruefer="TL")
        for schritt, sha, auf in (("zusammengesetzt", buendel, [a, b]), ("teil", teil, [b])):
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=ba.ART,
                             text=json.dumps({"schritt": schritt, "sha": sha, "aufgaben": auf, "version": "1.3.0"}))

        def lauf(beschreibung, stand):
            with db.schreiben(self.con):
                return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung=beschreibung, status="fertig", rc=1,
                                    ergebnis=f"rot · Stand {stand} sauber", angemeldet_utc=db.jetzt(), start_utc=db.jetzt(), ende_utc=db.jetzt())
        an = lambda: {(r[0], r[1]) for r in self.con.execute("SELECT n.aufgabe_id, e.agent FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                               " WHERE n.kurz LIKE '%kein Merge'")}
        with mock.patch.object(freigabereif, "ist_gesamtlauf", return_value=True):
            # Bündel-Lauf, der Baum stand aber auf dem Stand der letzten Auslieferung: niemand von dort bekommt eine Meldung
            self.assertEqual(freigabereif.nach_lauf(self.con, self.pid, lauf(f"Gesamtlauf Bündel 1.3.0 @{buendel[:8]}", live)), [])
            self.assertEqual(an(), set())
            # Teil-Lauf: nur das Paket dieses Teils
            t = freigabereif.nach_lauf(self.con, self.pid, lauf(f"Gesamtlauf Bündel 1.3.0 @{teil[:8]}", teil))
            self.assertEqual([x.split(":")[0] for x in t], [f"A{b}"])
            # ein gewöhnlicher Gesamtlauf (Stapel eines Agenten) meldet wie bisher allen auf dem Stand
            t = freigabereif.nach_lauf(self.con, self.pid, lauf("Gesamtlauf Stapel st81@eeeeeee", live))
            self.assertEqual(sorted(x.split(":")[0] for x in t), sorted([f"A{alt}", f"A{a}"]))


if __name__ == "__main__":
    import unittest
    unittest.main()
