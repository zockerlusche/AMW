"""A2197 (TH161, Lead+Co #34944 a/f): aufgabe neu stuft selbst ein – jede neue Aufgabe in einem Meilenstein bekommt eine
Paketzeile: p (und im laufenden Meilenstein startklar), wenn planer.p_vorgabe erfüllt ist und Abnahme-Befehl und Bereiche da
sind, sonst agent. agent ohne „Interaktiv, Grund: …“ wird abgelehnt (außer Art oberflaeche/konzept/text), ohne Abnahme-Befehl
ebenso (außer Art text/konzept). Ohne Meilenstein (Eingang) bleibt alles wie bisher; der Hinweis „p möglich“ entfällt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import arbeitspaket, kern, planung, themen
from tests.test_planung_stand import Grund

PRUEF = ["--pruefbefehl", "python -m unittest tests.test_x"]


class Einstufung(Grund):
    def setUp(self):
        super().setUp()
        self.bid = planung.bogen_neu(self.con, self.pid, "TL", "Karten-Look", ziel="z", abnahme="a")
        self.tid = themen.neu(self.con, self.pid, "TL", "Karten")

    def neu(self, titel, *args, von="TL"):
        return self.cli("aufgabe", "neu", "--titel", titel, "--agent", "CC1", "--bogen", str(self.bid), "--von", von,
                        "--projekt", "Eins", "--thema", f"TH{self.tid}", *args)

    def zeile(self, titel):
        a = self.con.execute("SELECT id FROM aufgabe WHERE titel = ?", (titel,)).fetchone()
        return a and arbeitspaket.lesen(self.con, a["id"])

    def gespeichert(self, titel):
        return self.con.execute("SELECT 1 FROM paket p JOIN aufgabe a ON a.id = p.aufgabe_id WHERE a.titel = ?", (titel,)).fetchone()

    def test_s_mechanisch_mit_bereichen_und_abnahme_befehl_wird_p_startklar(self):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.bid, "aktiv")
        rc, aus = self.neu("Klein", "--groesse", "S", "--art", "mechanisch", "--auftrag", "Ziel: x", "--dateien", "amw/x.py",
                           "--fertig-wenn", "commit", *PRUEF)
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.gespeichert("Klein"))                                   # eine echte Paketzeile
        f = self.zeile("Klein")
        self.assertEqual((f["art"], f["zustand"]), ("p", "startklar"), aus)
        self.assertIn("Paket p · startklar", aus)
        self.assertNotIn("p möglich", aus)

    def test_p_im_geplanten_meilenstein_bleibt_entwurf(self):
        rc, aus = self.neu("Später", "--groesse", "M", "--art", "mechanisch", "--auftrag", "Ziel", "--dateien", "amw/x.py", *PRUEF)
        self.assertEqual(rc, 0, aus)
        self.assertEqual((self.zeile("Später")["art"], self.zeile("Später")["zustand"]), ("p", "entwurf"))
        self.assertIn("startklar, sobald M1 startet", aus)

    def test_oberflaeche_wird_agent_ohne_grund(self):
        rc, aus = self.neu("Seite", "--groesse", "S", "--art", "oberflaeche", "--dateien", "amw/x.py", *PRUEF)
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.gespeichert("Seite"))
        self.assertEqual(self.zeile("Seite")["art"], "agent")
        self.assertIn("Paket agent", aus)

    def test_agent_ohne_grund_wird_abgelehnt(self):
        for titel, args in (("Ohne Bereiche", ["--groesse", "S", "--art", "mechanisch"]),                    # p ginge, Bereiche fehlen
                            ("Bewusst agent", ["--groesse", "S", "--art", "mechanisch", "--paket", "agent"])):
            with self.subTest(titel):
                rc, aus = self.neu(titel, *args, *PRUEF)
                self.assertNotEqual(rc, 0, aus)
                self.assertIn("Interaktiv, Grund: …", aus)
                self.assertIn("Nichts angelegt", aus)
                self.assertIsNone(self.zeile(titel))                                 # nichts angelegt
        rc, aus = self.neu("Groß", "--groesse", "L", "--art", "mechanisch", "--dateien", "amw/x.py", *PRUEF)
        self.assertEqual(rc, 0, aus)                                                 # seit A2262: Abnahme-Befehl + Bereiche → p, gleich welche Größe
        self.assertEqual(self.zeile("Groß")["art"], "p", aus)
        rc, aus = self.neu("Mit Grund", "--groesse", "L", "--art", "mechanisch", "--auftrag", "Ziel\n\nInteraktiv, Grund: Bildschirm-Lauf",
                           *PRUEF)
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.zeile("Mit Grund")["art"], "agent")
        rc, aus = self.neu("Konzept", "--groesse", "M", "--art", "konzept")           # Art ist Grund, Abnahme-Befehl nicht nötig
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.zeile("Konzept")["art"], "agent")

    def test_ohne_abnahme_befehl_wird_abgelehnt(self):
        rc, aus = self.neu("Ohne Befehl", "--groesse", "S", "--art", "mechanisch", "--dateien", "amw/x.py")
        self.assertNotEqual(rc, 0, aus)
        self.assertIn("braucht einen Abnahme-Befehl", aus)
        self.assertIsNone(self.zeile("Ohne Befehl"))
        rc, aus = self.neu("Hilfetext", "--groesse", "S", "--art", "text")             # Art text: ohne Befehl erlaubt
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.zeile("Hilfetext")["art"], "agent")

    def test_ohne_meilenstein_unveraendert(self):
        rc, aus = self.cli("aufgabe", "neu", "--titel", "Eingang", "--von", "CC1", "--agent", "CC1", "--projekt", "Eins", "--thema", f"TH{self.tid}", "--groesse", "S", "--art",
                           "mechanisch")
        self.assertEqual(rc, 0, aus)
        self.assertIsNone(self.gespeichert("Eingang"))                              # keine Paketzeile, keine Ablehnung
        self.assertNotIn("p möglich", aus)
        rc, aus = self.cli("aufgabe", "neu", "--titel", "Bewusst ohne", "--von", kern.ENTWICKLER, "--projekt", "Eins", "--thema", f"TH{self.tid}", "--ohne-bogen")
        self.assertEqual(rc, 0, aus)
        self.assertIsNone(self.gespeichert("Bewusst ohne"))
