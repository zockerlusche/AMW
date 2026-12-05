"""A2390 (B2967 P7): feine Mitschrift je Arbeitsschritt (Bündel, Lauf, Wecken, Verteilen, Prüfung, Aufsicht-Runde) in einer
rotierenden Datei unter daten/, Schalter „Mitschrift fein“; das Symbol im Infobereich zeigt Mitschrift und laufende Lauf-Logs –
nur Dateien, keine Datenbank. Stichwörter, keine Sätze (B2953)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import betrieb, db, einstellungen, kern, mitschrift, tray
from tests.test_a2123_buendel_ohne_agent import T1, T2, Grund as BGrund


def zeilen(pfad=None):
    try:
        with open(pfad or mitschrift.pfad(), encoding="utf-8") as f:
            return [z.rstrip("\n") for z in f]
    except FileNotFoundError:
        return []


class Basis(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.addCleanup(mitschrift.schliessen)


class Zeile(Basis):
    def test_eine_zeile_stichwoerter_unter_daten(self):
        t = mitschrift.zeile("bündel", "merge A2386", "ok")
        self.assertEqual(t, "bündel   merge A2386 · ok")
        self.assertEqual(os.path.dirname(mitschrift.pfad()), self.ordner.name)
        z, = zeilen()
        self.assertTrue(z.endswith("bündel   merge A2386 · ok"), z)
        self.assertRegex(z, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ")

    def test_leere_teile_fallen_weg(self):
        self.assertEqual(mitschrift.zeile("lauf", "L7", None, "", "rc 0"), "lauf     L7 · rc 0")

    def test_schalter_aus_keine_zeile(self):
        echt = einstellungen.wert
        with mock.patch.object(einstellungen, "wert", side_effect=lambda k: False if k == "mitschrift_fein" else echt(k)):
            self.assertIsNone(mitschrift.zeile("bündel", "merge A1", "ok"))
        self.assertEqual(zeilen(), [])
        self.assertFalse(os.path.exists(mitschrift.pfad()))

    def test_einstellung_vorgabe_an_und_nur_ja_nein(self):
        self.assertIs(einstellungen.FELDER["mitschrift_fein"][0], True)
        self.assertIs(einstellungen.FELDER["mitschrift_fein"][1](False), False)

    def test_rotiert_mit_groessengrenze(self):
        with mock.patch.object(mitschrift, "GROESSE", 400):
            mitschrift.schliessen()
            for i in range(40):
                mitschrift.zeile("aufsicht", f"Runde {i}", "0.1 s")
        self.assertTrue(os.path.exists(mitschrift.pfad() + ".1"))
        self.assertLess(os.path.getsize(mitschrift.pfad()), 1000)

    def test_zwei_prozesse_ueber_die_grenze_keine_zeile_fehlt(self):
        """P1247: Dienst und Befehlszeile schreiben dieselbe Datei – auch über das Rotieren hinweg fehlt keine Zeile, keine zerrissen."""
        import re
        import subprocess
        import sys
        kind = ("import tests.abschotten, sys\nfrom amw import mitschrift\nmitschrift.GROESSE = 3000\n"
                "for i in range(60):\n    mitschrift.zeile('lauf', f'P{sys.argv[1]} Zeile {i}')\n")
        baum = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = {k: v for k, v in os.environ.items() if k not in ("AMW_AGENT", "AMW_PROJEKT")}
        p = [subprocess.Popen([sys.executable, "-c", kind, str(n)], cwd=baum, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
             for n in (1, 2)]
        for x in p:
            self.assertEqual(x.wait(120), 0)
        alle = [z for n in ("", ".1", ".2", ".3") for z in zeilen(mitschrift.pfad() + n)]
        self.assertTrue(os.path.exists(mitschrift.pfad() + ".1"))                          # es wurde rotiert
        self.assertEqual(sorted(z.split("lauf     ")[1] for z in alle),
                         sorted(f"P{n} Zeile {i}" for n in (1, 2) for i in range(60)))
        self.assertTrue(all(re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d lauf     P[12] Zeile \d+", z) for z in alle))

    def test_nie_ein_fehler_nach_aussen(self):
        with mock.patch.object(mitschrift, "_schreiben", side_effect=OSError("voll")):
            self.assertIsNone(mitschrift.zeile("lauf", "L1"))

    def test_buendel_schritt_mit_drauszen(self):
        self.assertEqual(mitschrift.buendel_schritt("zusammengesetzt 1.215.2", {"schritt": "zusammengesetzt", "aufgaben": [2376, 2386],
                                                                                 "raus": [{"id": 2208, "grund": "Merge-OK fehlt"}]}),
                         ["zusammengesetzt 1.215.2 · A2376 A2386", "A2208 draußen · Merge-OK fehlt"])
        self.assertEqual(mitschrift.buendel_schritt("Gesamtlauf L5350 rc 0", {"lauf": 5350, "rc": 0}), ["Gesamtlauf L5350 rc 0"])


class Buendel(BGrund):
    """Bündel-Attrappe über den echten Weg (A2123: temporäres Repo, Gesamtlauf über die Schlange) schreibt die Schritt-Zeilen."""

    def test_schritte_eines_gruenen_buendels(self):
        self.addCleanup(mitschrift.schliessen)
        self.an()
        a = self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        b = self.p_paket("Minus", T2, {"lib/b.py": "B = 1\n"})
        self.assertEqual(self.los(), "ausgeliefert")
        text = "\n".join(zeilen())
        for teil in (f"bündel   zusammengesetzt 1.2.4 · A{a} A{b}", "bündel   ausgeliefert 1.2.4"):
            self.assertIn(teil, text)
        self.assertRegex(text, r"lauf     L\d+ angemeldet · Gesamtlauf Bündel 1.2.4 @[0-9a-f]{8}")
        self.assertRegex(text, r"bündel   Gesamtlauf L\d+ rc 0")
        self.assertRegex(text, r"lauf     L\d+ fertig · rc 0")


class Pruefung(Basis):
    def test_ergebnis_einer_pruefung(self):
        con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(con.close)
        with db.schreiben(con):
            pid = db.einfuegen(con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(con, pid, "TL", rolle="lead")
        kern.agent_neu(con, pid, "CC1")
        aid = kern.aufgabe_neu(con, pid, "TL", "Eins", "CC1")
        with db.schreiben(con):
            prid = db.einfuegen(con, "pruefung", projekt_id=pid, aufgabe_id=aid, zweig="a1", sha="a" * 40, bauer="CC1", pruefer="TL",
                                punkte="x", angefragt_utc=db.jetzt())
        betrieb.pruefung_ergebnis(con, pid, "TL", prid, "rot", "fehlt")
        self.assertTrue(any(z.endswith(f"prüfung  P{prid} · A{aid} · rot · TL") for z in zeilen()), zeilen())


class Leser(Basis):
    """Das Fenster am Symbol: neue Zeilen aus der Mitschrift und den laufenden Lauf-Logs – nur Dateien, keine Datenbank."""

    def setUp(self):
        super().setUp()
        self.laeufe = os.path.join(self.ordner.name, "laeufe")
        os.makedirs(self.laeufe)
        self.schreiben("L6.txt", "# AMW L6\nalt\n# Ende: 2026-12-05 01:00:00 · rc 0 · gerechnet vom Dienst\n")
        self.schreiben("L7.txt", "# AMW L7\nRan 3 tests\n")
        mitschrift.zeile("bündel", "merge A1", "ok")

    def schreiben(self, name, text, art="w"):
        with open(os.path.join(self.laeufe, name), art, encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_neue_zeilen_aus_zwei_dateien_ohne_datenbank(self):
        with mock.patch.object(db, "verbinde", side_effect=AssertionError("keine Datenbank")), \
                mock.patch.object(db, "anlegen", side_effect=AssertionError("keine Datenbank")):
            le = mitschrift.Leser(self.ordner.name)
            erste = le.neue()
            self.assertTrue(any(q == "mitschrift" and z.endswith(" bündel   merge A1 · ok") for q, z in erste), erste)
            self.assertIn(("L7", "Ran 3 tests"), erste)
            self.assertNotIn("L6", {q for q, _ in erste})                              # beendet: nicht mehr laufend
            self.assertEqual(le.neue(), [])                                             # nichts Neues
            mitschrift.zeile("lauf", "L7", "läuft")
            self.schreiben("L7.txt", "OK\n", "a")
            zweite = le.neue()
            self.assertIn(("L7", "OK"), zweite)
            self.assertTrue(any(q == "mitschrift" and z.endswith("lauf     L7 · läuft") for q, z in zweite), zweite)
            self.assertEqual(len(zweite), 2)

    def test_halbe_zeile_wartet_auf_ihr_ende(self):
        le = mitschrift.Leser(self.ordner.name)
        le.neue()
        self.schreiben("L7.txt", "halb", "a")
        self.assertEqual(le.neue(), [])
        self.schreiben("L7.txt", "e Zeile\n", "a")
        self.assertEqual(le.neue(), [("L7", "halbe Zeile")])


class Symbol(unittest.TestCase):
    def test_menuepunkt_mitschrift_in_jedem_zustand(self):
        for art in ("zu", "frei", "kurz"):
            self.assertIn(("mitschrift", "Mitschrift"), tray.menue(art))

    def test_fenster_ohne_bildbibliothek(self):
        """P1250 (b): Pillow ist keine Abhängigkeit – die Aufnahme macht nur das Bild-Skript der Prüfbitte."""
        with open(mitschrift.__file__, encoding="utf-8") as f:
            self.assertNotIn("PIL", f.read())
        self.assertEqual(list(__import__("inspect").signature(mitschrift.fenster).parameters), ["ordner"])

    def test_fenster_in_eigenem_prozess_ohne_konsole(self):
        with mock.patch("subprocess.Popen") as p:
            tray.mitschrift_oeffnen()
        (befehl,), k = p.call_args
        self.assertEqual(befehl[1:], ["-m", "amw.mitschrift"])
        self.assertTrue(os.path.basename(befehl[0]).lower().startswith("pythonw"))
        self.assertEqual(k["creationflags"] & 0x08000000, 0x08000000)                 # CREATE_NO_WINDOW


if __name__ == "__main__":
    unittest.main()
