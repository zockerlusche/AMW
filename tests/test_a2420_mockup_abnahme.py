"""A2420 (B29): Mockup zur Abnahme – die AMW legt selbst eine Frage an den Menschen an (Knöpfe Abnehmen / Ändern, Anhang das Mockup).
Neue Fassung ersetzt die offene Frage; Abnehmen hakt den Wartegrund Entwickler ab und weckt den Agenten, Ändern geht als Auftrag an
den Agenten und der Wartegrund bleibt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from amw import cli, db, dokumente, kern, wartegrund


class Abnahme(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        umgebung = mock.patch.dict(os.environ)            # unabhängig von AMW_PROJEKT/AMW_AGENT der Sitzung, die testet
        umgebung.start()
        self.addCleanup(umgebung.stop)
        os.environ["AMW_DB"] = os.path.join(self.ordner.name, "amw.db")
        for k in ("AMW_PROJEKT", "AMW_AGENT"):
            os.environ.pop(k, None)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC1", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", "Projektweg als Baum", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "start")

    def datei(self, name, inhalt):
        p = os.path.join(self.ordner.name, "quelle", name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(inhalt)
        return p

    def warten(self):
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "wartet", auf="Entwickler")

    def fragen(self, status="offen"):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? AND aufgabe_id = ? AND status = ? ORDER BY id",
                                (self.pid, self.a, status)).fetchall()

    def post(self, agent="CC1"):
        """Offene Nachrichten an den Agenten: [(kurz, text)] (kern.offene liefert den Text nicht)."""
        return [(r["kurz"], r["text"] or "") for r in self.con.execute(
            "SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE n.projekt_id = ? AND e.agent = ?"
            " AND e.status != 'erledigt' ORDER BY n.id", (self.pid, agent))]

    def entwickler_offen(self):
        return [g for g in wartegrund.offene(self.con, self.a) if g["art"] == "entwickler"]

    def mockup(self, text="<html><body>Fassung 1</body></html>"):
        return dokumente.ablegen(self.con, self.pid, "CC1", self.datei("baum.html", text), titel="Projektweg-Baum", art="mockup",
                                 aufgabe=self.a)

    def test_vorgelegt_legt_frage_mit_knoepfen_und_anhang_an(self):
        self.warten()
        did = self.mockup()
        f = self.fragen()
        self.assertEqual(len(f), 1)
        f = f[0]
        self.assertEqual((f["an"], f["von"]), ("entwickler", "AMW"))
        self.assertIn(f"A{self.a}", f["kurz"])
        self.assertIn("Projektweg-Baum", f["kurz"])
        opt = json.loads(f["optionen"])
        self.assertEqual([o["kenn"] for o in opt], ["A", "B"])
        self.assertIn("Abnehmen", opt[0]["text"])
        self.assertIn("Ändern", opt[1]["text"])
        self.assertEqual(opt[0].get("dokument"), did)            # Anhang: das Mockup öffnet im Seitenfenster
        self.assertEqual(f["empfehlung"], "A")

    def test_erst_ablegen_dann_warten(self):
        """Übliche Reihenfolge der Agenten: erst dokument version, dann aufgabe wartet --auf Entwickler."""
        self.mockup()
        self.assertEqual(self.fragen(), [])                      # Aufgabe läuft noch – nichts vorgelegt
        self.warten()
        self.assertEqual(len(self.fragen()), 1)

    def test_neue_fassung_ersetzt_die_offene_frage(self):
        self.warten()
        did = self.mockup()
        alt = self.fragen()[0]["id"]
        dokumente.version(self.con, self.pid, "CC1", did, self.datei("baum2.html", "<html><body>Fassung 2</body></html>"))
        offen = self.fragen()
        self.assertEqual(len(offen), 1)
        self.assertNotEqual(offen[0]["id"], alt)
        self.assertIn("Fassung 2", offen[0]["kurz"])
        self.assertEqual([r["id"] for r in self.fragen("verworfen")], [alt])
        self.warten()                                            # noch einmal warten: keine Doppel-Frage
        self.assertEqual(len(self.fragen()), 1)

    def test_abnehmen_hakt_wartegrund_ab_und_weckt(self):
        self.warten()
        self.mockup()
        fid = self.fragen()[0]["id"]
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")
        self.assertEqual(self.entwickler_offen(), [])
        self.assertTrue(any("abgenommen" in k for k, _ in self.post()), self.post())

    def test_aendern_geht_an_den_agenten_wartegrund_bleibt(self):
        self.warten()
        self.mockup()
        fid = self.fragen()[0]["id"]
        kern.frage_antworten(self.con, self.pid, fid, "option", "B", "seite", anmerkung="Knopf größer, Text kürzer")
        self.assertEqual(len(self.entwickler_offen()), 1)
        self.assertTrue(any("Knopf größer" in k + t for k, t in self.post()), self.post())

    def test_freitext_ist_aendern(self):
        self.warten()
        self.mockup()
        fid = self.fragen()[0]["id"]
        kern.frage_antworten(self.con, self.pid, fid, "text", "Bitte dunkler", "seite")
        self.assertEqual(len(self.entwickler_offen()), 1)
        self.assertTrue(any("Bitte dunkler" in k + t for k, t in self.post()), self.post())

    def test_nur_mockup_an_wartender_aufgabe(self):
        self.warten()
        dokumente.ablegen(self.con, self.pid, "CC1", self.datei("bericht.md", "# Bericht"), art="ergebnis", aufgabe=self.a)
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Andere", agent="CC1")
        dokumente.ablegen(self.con, self.pid, "CC1", self.datei("x.html", "<html>x</html>"), art="mockup", aufgabe=b)
        self.assertEqual(self.con.execute("SELECT count(*) FROM frage").fetchone()[0], 0)

    def test_offene_punkte_als_nummerierte_liste(self):
        """TL #40032 (2): offene Fragen des Agenten zur selben Aufgabe stehen nummeriert in der Abnahme-Frage."""
        f1 = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Begleiter auf allen Schritten?", [("A", "ja"), ("B", "nein")],
                            "A", "weil", aufgabe_id=self.a, pruefen=False)
        f2 = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Farbe der Freigabe?", [("A", "grün"), ("B", "blau")],
                            "A", "weil", aufgabe_id=self.a, pruefen=False)
        self.warten()
        self.mockup()
        g = [r for r in self.fragen() if r["von"] == "AMW"][0]["grund"]
        self.assertIn(f"1) F{f1} Begleiter auf allen Schritten?", g)
        self.assertIn(f"2) F{f2} Farbe der Freigabe?", g)

    def test_echter_weg_ueber_den_befehl(self):
        self.warten()
        did = self.mockup()
        aus = io.StringIO()
        with redirect_stdout(aus):
            rc = cli.main(["dokument", "version", f"D{did}", self.datei("baum3.html", "<html><body>Fassung 2b</body></html>"),
                           "--notiz", "Knöpfe größer", "--von", "CC1", "--projekt", "P"])
        self.assertIn(rc, (0, None), aus.getvalue())
        offen = self.fragen()
        self.assertEqual(len(offen), 1)
        self.assertIn("Fassung 2", offen[0]["kurz"])


if __name__ == "__main__":
    unittest.main()
