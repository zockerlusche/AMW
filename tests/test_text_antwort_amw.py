"""Text-Antwort auf eine Frage der AMW (Paket 2710, Befund Lead 08.12. 19:30: F5537 „Heute weiter mit max 20$“ blieb ohne Wirkung):
Die Handlung einer Frage der AMW lief nur bei einer gewählten Option. Jetzt deutet die AMW eine Text-Antwort des Menschen: bei der
Planer-Tagesgrenze ein Betrag („max 20$“, „20 Dollar“, „auf 20“) → Grenze heute auf den Betrag, „ja/weiter“ → A, „morgen“ → B; sonst
der Text einer Option bzw. ihr Kennbuchstabe. Was sich nicht eindeutig zuordnen lässt, geht sofort als Meldung an den Lead – nie still
verworfen. Unverarbeitete Text-Antworten von heute holt die AMW einmal nach."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import db, kern, menschfrage, planer
from tests.test_menschfrage import Grund


class TextAntwort(Grund):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(planer, "weiter_heute", return_value=[])       # die wartenden Planer anzustoßen ist nicht Teil dieses Tests
        p.start()
        self.addCleanup(p.stop)

    def grenze_frage(self):
        return menschfrage.stellen(self.con, self.pid, menschfrage.PLANER_GRENZE, "Planer: Tagesgrenze 5 $ erreicht – heute weiter?",
                                   [("A", "Grenze heute auf 10 $"), ("B", "Morgen weiter")], "A", "Es warten Planer.",
                                   daten={"tag": planer._tag(), "grenze": 5.0, "neu": 10.0})

    def antworten(self, fid, text):
        kern.frage_antworten(self.con, self.pid, fid, "text", text, "workbench")      # der echte Weg: Antwort als TEXT

    def an_tl(self):
        return [r["kurz"] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                    " WHERE e.agent = 'TL' AND n.von = 'AMW' ORDER BY n.id")]

    def test_betrag_setzt_die_grenze_heute(self):
        for text, usd in (("Heute weiter mit max 20$", 20), ("20 Dollar", 20), ("auf 12,5", 12.5)):
            with self.subTest(text=text):
                self.antworten(self.grenze_frage(), text)
                self.assertEqual(planer.tagesgrenze(self.con, self.pid), usd)

    def test_ja_ist_option_a_morgen_ist_b(self):
        self.antworten(self.grenze_frage(), "ja, weiter")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), 10)
        with db.schreiben(self.con):
            self.con.execute("DELETE FROM plan_ereignis WHERE art = ?", (planer.GRENZE_HEUTE,))
        self.antworten(self.grenze_frage(), "lieber morgen")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        self.assertEqual(self.an_tl(), [])                                     # beides zugeordnet – keine Meldung

    def test_unklar_geht_an_den_lead(self):
        fid = self.grenze_frage()
        self.antworten(fid, "keine Ahnung, frag mich später")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        self.assertTrue(any(k.startswith(f"F{fid} per Text beantwortet, nicht ausgeführt") for k in self.an_tl()), self.an_tl())

    def test_heutige_text_antwort_wird_einmal_nachgeholt(self):
        fid = self.grenze_frage()
        with mock.patch.object(menschfrage, "text_beantwortet", return_value=None, create=True):   # wie vor dem Paket: nichts geschah
            with mock.patch.object(kern, "_text_an_lead", return_value=None, create=True):
                self.antworten(fid, "Heute weiter mit max 20$")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        self.assertEqual(menschfrage.text_nachholen(self.con, self.pid), [fid])
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), 20)
        self.assertEqual(menschfrage.text_nachholen(self.con, self.pid), [])   # nur einmal
