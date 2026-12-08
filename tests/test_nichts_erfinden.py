"""Nichts dazu erfinden (Paket 2708, Marcel 08.12. 19:00, TL #43660): (1) der Auftrag eines p-Pakets sagt, dass nur gebaut wird, was im
Ziel steht, und Klarstellungen im Ziel vor dem Titel gehen; (2) der Pflichtkontext nennt KR9 und KR10 im Wortlaut – je Projekt die dort
geltende Fassung aus der Regel-Tabelle, die übrigen Regeln bleiben Titel; (3) eine Prüfbitte mit Oberflächen-Dateien trägt die feste
Frage für den Prüfer, und der Bauer beantwortet sie („Sichtbar außerhalb des Auftrags: nein | ja: …“) – sonst nimmt die AMW sie nicht an."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import betrieb, db, kern, rueckmeldung, testlauf
from tests.test_pruefbitte_laeufe import Grund as PruefGrund
from tests.test_projekte import ZweiProjekte

FRAGE = "Ändert das Paket etwas Sichtbares, das nicht im Auftrag steht, oder entfernt es etwas, das bleiben soll?"


class Vorlage(ZweiProjekte):
    def test_auftrag_sagt_nur_was_im_ziel_steht(self):
        aid = kern.aufgabe_neu(self.con, self.a, "TL", "Knopf", None, "Knopf rechts oben")
        text = rueckmeldung.auftrag(self.con, self.a, aid)
        self.assertIn("Baue nur, was im Ziel steht – nichts Sichtbares dazu, nichts weglassen, was nicht ausdrücklich weg soll.", text)
        self.assertIn("Klarstellungen und Nachträge im Ziel gehen vor dem Titel.", text)


class Pflichtkontext(ZweiProjekte):
    def regel(self, pid, nr, text, vorlage):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene="arbeit", projekt_id=pid, nr=nr, text=text, vorlage=vorlage, stand_utc=db.jetzt())

    def test_kr9_und_kr10_im_wortlaut_je_projekt(self):
        for pid, wer in ((self.a, "Shop"), (self.b, "Spiel")):
            self.regel(pid, 1, f"Versionen. {wer}: lange Erklärung, die nur als Titel kommt.", "G1/5")
            self.regel(pid, 9, f"Das Wort des Menschen gilt wörtlich. {wer}: seine Aussagen wörtlich erfassen.", "G9/5")
            self.regel(pid, 10, f"Nichts nebenbei erfinden. {wer}: Umfang entscheidet der Mensch.", "G10/5")
        for pid, k, wer, fremd in ((self.a, "Shop1", "Shop", "Spiel"), (self.b, "Spiel1", "Spiel", "Shop")):
            t = kern.kontext(self.con, pid, k)
            t = "\n".join(t) if isinstance(t, list) else str(t)
            self.assertIn(f"Das Wort des Menschen gilt wörtlich. {wer}: seine Aussagen wörtlich erfassen.", t)
            self.assertIn(f"Nichts nebenbei erfinden. {wer}: Umfang entscheidet der Mensch.", t)
            self.assertNotIn(f"{fremd}:", t)                                   # nur die Fassung des eigenen Projekts
            self.assertNotIn("lange Erklärung", t)                             # die übrigen Regeln bleiben Titel


class Pruefbitte(PruefGrund):
    def oberflaeche(self, punkte):
        self.schreiben("web/seite.html", "<p>neu</p>\n")
        sha = self.commit("A1: Seite")
        gruen = self.lauf(sha)
        self.lauf(sha, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        return betrieb.pruefbitte(self.con, self.a, "Shop1", "TL", "a1", sha, punkte, self.aid, ohne_bild="Test", belege=True,
                                  gruen=f"L{gruen}")

    def an_tl(self):
        return self.con.execute("SELECT n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL'"
                                " AND n.art = 'pruefbitte' ORDER BY n.id DESC LIMIT 1").fetchone()

    def test_ohne_antwort_abgewiesen(self):
        with self.assertRaises(kern.AmwFehler) as e:
            self.oberflaeche("Seite neu")
        self.assertIn("Sichtbar außerhalb des Auftrags: nein", str(e.exception))
        self.assertIsNone(self.an_tl())

    def test_mit_antwort_angenommen_und_frage_fuer_den_pruefer(self):
        self.oberflaeche("Seite neu · Sichtbar außerhalb des Auftrags: nein")
        self.assertIn(FRAGE, self.an_tl()["text"])

    def test_ohne_oberflaeche_keine_frage(self):
        test, fix = self.code_paket()
        rot, gruen = self.lauf(test, rc=1), self.lauf(fix)
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        betrieb.pruefbitte(self.con, self.a, "Shop1", "TL", "a1", fix, "nur Code", self.aid, ohne_bild="nur Code", belege=True,
                           rot=f"L{rot}", gruen=f"L{gruen}")
        self.assertNotIn(FRAGE, self.an_tl()["text"])
