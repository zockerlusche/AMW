"""A3029 (#50110 M32, #50113 M28): „Meilenstein N: Nacharbeit“ sagte „Die Abschlussprüfung … ergab: . Die AMW hat …“, wenn die Nacharbeit
nur aus Vorbehalten des Prüfers kam (alle Themen erfüllt, Gesamttest grün). Der Grund nennt jetzt die Vorbehalte mit ihrem Paket –
für die Meldung an den Lead und die Info an den Entwickler; nie leer."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import abschluss, kern
from tests.test_abschluss_ohne_vorbehalt import Grund, V


class NacharbeitGrund(Grund):
    def post(self, wer):
        return [r["text"] for r in self.con.execute(
            "SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? AND n.von = 'AMW'"
            " AND n.kurz LIKE '%Nacharbeit –%' ORDER BY n.id", (wer,))]

    def test_grund_nennt_den_vorbehalt_mit_paket(self):
        e = self.pruefen({"text": V, "nacharbeit": "N1"}, nacharbeit=[self.p("N1", "Zweiten Anbieter zeigen")])
        paket = e["angelegt"]["N1"]
        for wer in ("TL", kern.ENTWICKLER):
            texte = self.post(wer)
            self.assertEqual(len(texte), 1, wer)
            self.assertNotIn("ergab: .", texte[0])
            self.assertIn(f"ergab: Vorbehalte des Prüfers – {paket}: {V}.", texte[0])

    def test_langer_vorbehalt_gekuerzt(self):
        lang = "Ein sehr langer Vorbehalt " + "x" * 124          # 150 Zeichen: unter VORBEHALT_ZEICHEN (160), über VORBEHALT_KURZ
        e = self.pruefen({"text": lang, "nacharbeit": "N1"}, nacharbeit=[self.p("N1", "Zweiten Anbieter zeigen")])
        text = self.post("TL")[0]
        self.assertIn(f"{e['angelegt']['N1']}: {lang[:abschluss.VORBEHALT_KURZ - 1]}…", text)
        self.assertNotIn(lang, text)


if __name__ == "__main__":
    import unittest
    unittest.main()
