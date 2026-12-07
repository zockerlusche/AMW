"""A2653 (Marcel 07.12. 14:46, gesehen an F5490): eine offene Rückfrage sperrt nichts. Nach einer Rückfrage des Menschen steht
„wartet auf …“ als Hinweis an der Frage – der Mensch kann trotzdem jederzeit eine zweite Rückfrage stellen, selbst antworten oder
eine Option wählen (KR12), am PC und am Handy, auch auf dem Server. Jede Rückfrage geht als Frage (weckt) an den Fragesteller.
Gesperrt ist eine Karte nur, bis die eigene Antwort im Verlauf steht (eins zur Zeit, kein doppeltes Senden – A2146)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import db, kern
from tests.rundgang import Rundgang
from tests.test_leitstand_daten import Grund


def neue_frage(con, pid, von="CC1"):
    if von != "AMW" and not con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ?", (pid, von)).fetchone():
        kern.agent_neu(con, pid, von)
    fid = kern.frage_neu(con, pid, von, "entwickler", "Welche Farbe?", [("A", "blau"), ("B", "grün")], "A", "weil", pruefen=False)
    with db.schreiben(con):
        con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (fid,))
    kern.frage_antworten(con, pid, fid, "rueckfrage", "Was heißt grün genau?", "workbench")   # die erste Rückfrage ist offen
    return fid


class Server(Grund):
    def setUp(self):
        super().setUp()
        self.fid = neue_frage(self.con, self.pid)

    def an_cc1(self):
        return [tuple(r) for r in self.con.execute(
            "SELECT n.art, n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'CC1' ORDER BY n.id")]

    def verlauf(self):
        return [tuple(r) for r in self.con.execute("SELECT von, art, text FROM frage_verlauf WHERE frage_id = ? ORDER BY id", (self.fid,))]

    def test_zweite_rueckfrage_dann_eigene_antwort(self):
        kern.frage_antworten(self.con, self.pid, self.fid, "rueckfrage", "Und welches Blau?", "workbench")
        self.assertEqual(self.con.execute("SELECT status FROM frage WHERE id = ?", (self.fid,)).fetchone()[0], "offen")
        self.assertEqual([a for a, _ in self.an_cc1()], ["frage", "frage"])                 # beide wecken den Fragesteller
        self.assertIn("Und welches Blau?", self.an_cc1()[-1][1])
        kern.frage_antworten(self.con, self.pid, self.fid, "text", "Nimm Blau.", "workbench")
        f = self.con.execute("SELECT status, antwort_art, antwort FROM frage WHERE id = ?", (self.fid,)).fetchone()
        self.assertEqual(tuple(f), ("beantwortet", "text", "Nimm Blau."))
        self.assertEqual([a for _, a, _ in self.verlauf()], ["rueckfrage", "rueckfrage", "antwort"])
        self.assertEqual(self.an_cc1()[-1][0], "antwort")

    def test_option_trotz_offener_rueckfrage(self):
        kern.frage_antworten(self.con, self.pid, self.fid, "option", "B", "workbench")
        self.assertEqual(tuple(self.con.execute("SELECT status, antwort FROM frage WHERE id = ?", (self.fid,)).fetchone()), ("beantwortet", "B"))


class Planerfrage(Grund):
    """F5490: fragt die AMW (Planer), antwortet niemand auf die Rückfrage – sie geht als Frage (weckt) an den Lead des Projekts."""

    def an(self, wer):
        return [tuple(r) for r in self.con.execute(
            "SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? ORDER BY n.id", (wer,))]

    def test_rueckfrage_weckt_den_lead(self):
        fid = neue_frage(self.con, self.pid, von="AMW")                                     # Grund: TL ist der Lead
        ((art, kurz, text),) = self.an("TL")
        self.assertEqual(art, "frage")
        self.assertIn(f"Rückfrage zu F{fid}", kurz)
        self.assertIn("Was heißt grün genau?", text)
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "workbench")           # die Antwort selbst liest der Planer – Lead als Info
        self.assertEqual([a for a, _, _ in self.an("TL")], ["frage", "info"])

    def test_ohne_lead_rueckfrage_eines_agenten_an_den_menschen(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET rolle = NULL WHERE projekt_id = ? AND kennung = 'TL'", (self.pid,))
        fid = kern.frage_neu(self.con, self.pid, "AMW", "entwickler", "Welche Farbe?", [("A", "blau"), ("B", "grün")], "A", "weil", pruefen=False)
        kern.frage_antworten(self.con, self.pid, fid, "rueckfrage", "Gilt das auch für M2?", "cli", von="CC1")
        self.assertEqual([a for a, _, _ in self.an(kern.ENTWICKLER)], ["frage"])


class Seite(Rundgang):
    def daten(self):
        self.fid = neue_frage(self.con, self.pid)

    @property
    def karte(self):
        return f"[...document.querySelectorAll('.karte.frage')].find(k => k.querySelector('.ref')?.textContent === 'F{self.fid}')"

    def auf(self, g):
        self.groesse(g)
        self.oeffnen("fuerdich", f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.fid}]')")
        self.tippen(f"#fuer-dich .fd-zeile[data-id=F{self.fid}]")
        self.warten(f"{self.karte} && {self.karte}.querySelector('.optionen button')")

    def frei(self):
        """Hinweis „wartet auf CC1“ steht, aber Feld, Optionen, Eigene Antwort, Rückfrage und Anhängen sind frei."""
        self.warten(f"[...{self.karte}.querySelectorAll('button')].every(b => !b.disabled) && !{self.karte}.querySelector('textarea').disabled", 10)
        self.assertIn(self.tab.js("t('wartet_auf_x', { x: 'CC1' })"), self.tab.js(f"{self.karte}.querySelector('.meta').textContent"))

    def knopf(self, schluessel):
        return f"[...{self.karte}.querySelectorAll('.aktionen button')].find(b => b.textContent === t({schluessel!r}))"

    def schreiben(self, text, schluessel):
        self.warten(f"!einmalLaeuft.has('frage/{self.fid}')")                                 # A2146: die Doppelklick-Sperre (1,5 s) ist frei
        self.tab.js(f"{{ const n = {self.karte}.querySelector('textarea'); n.value = {text!r}; }} {self.knopf(schluessel)}.click(); true")

    def status(self):
        self.con.commit()
        return self.con.execute("SELECT status, antwort_art FROM frage WHERE id = ?", (self.fid,)).fetchone()

    def rueckfragen(self):
        self.con.commit()
        return self.con.execute("SELECT count(*) FROM frage_verlauf WHERE frage_id = ? AND art = 'rueckfrage'", (self.fid,)).fetchone()[0]

    def test_pc_zweite_rueckfrage_und_eigene_antwort(self):
        self.auf("pc")
        self.frei()
        self.schreiben("Und welches Blau?", "rueckfrage")
        self.warten_auf_db(lambda: self.rueckfragen() == 2)
        self.tab.js("void zeige('fuerdich', true)")                                            # neu gezeichnet: die Karte ist wieder frei
        self.warten(f"{self.karte} && {self.karte}.querySelectorAll('.verlauf .blase').length === 2")
        self.frei()
        self.schreiben("Nimm Blau.", "eigene_antwort")
        self.warten_auf_db(lambda: tuple(self.status()) == ("beantwortet", "text"))

    def test_handy_eigene_antwort_trotz_rueckfrage(self):
        self.auf("handy")
        self.frei()
        self.assertEqual(self.pruefen("fragen-rueckfrage-offen", "handy", "hell"), [])
        self.schreiben("Nimm Grün.", "eigene_antwort")
        self.warten_auf_db(lambda: tuple(self.status()) == ("beantwortet", "text"))

    def warten_auf_db(self, bedingung, sekunden=10):
        import time
        ende = time.time() + sekunden
        while time.time() < ende:
            if bedingung():
                return
            time.sleep(0.2)
        self.fail("in der Datenbank nicht angekommen")


if __name__ == "__main__":
    import unittest
    unittest.main()
