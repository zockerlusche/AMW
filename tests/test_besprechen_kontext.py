"""A2934: Besprechen je Stück – zu Thema, Meilenstein, Arbeitsgang die Kette nach oben und unten und der gespeicherte Verlauf;
neue Beiträge werden in der Begleiter-Sitzung des Projekts (TH177) gespeichert, im Wortlaut, nur im eigenen Projekt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import besprechen, db, kern, onboarding_agent as oa, verknuepfung as vk
from tests.test_kette import Grund


class Kontext(Grund):
    def setUp(self):
        super().setUp()
        self.th, self.m = self.thema("Kasse"), self.bogen("Kasse Grundform", 3)
        vk.meilenstein_verknuepfen(self.con, self.m, self.th, "TL")
        self.a1, self.a2 = self.aufgabe("Knopf", self.m), self.aufgabe("Beleg", self.m)

    def test_kette_je_art(self):
        k = besprechen.kontext(self.con, self.pid, "A", self.a1)
        self.assertEqual(k["stueck"], {"art": "A", "nr": self.a1, "kennung": f"A{self.a1}"})
        self.assertEqual(k["kette"]["oben"]["text"], f"TH{self.th} › M3 › A{self.a1}")
        self.assertEqual(k["kette"]["unten"], [])
        k = besprechen.kontext(self.con, self.pid, "M", self.m)
        self.assertEqual(k["kette"]["oben"]["text"], f"TH{self.th} › M3 › –")
        self.assertEqual(self.texte(k["kette"]["unten"]), [f"TH{self.th} › M3 › A{self.a1}", f"TH{self.th} › M3 › A{self.a2}"])
        k = besprechen.kontext(self.con, self.pid, "TH", self.th)
        self.assertEqual(k["kette"]["oben"]["text"], f"TH{self.th} › – › –")
        self.assertEqual(len(k["kette"]["unten"]), 2)

    def test_lesen_ohne_sitzung_legt_nichts_an(self):
        k = besprechen.kontext(self.con, self.pid, "M", self.m)
        self.assertEqual((k["verlauf"], k["sitzung"]), ([], None))
        self.assertIsNone(oa.begleiter_sitzung(self.con, self.pid))

    def test_beitrag_gespeichert_im_wortlaut_je_stueck(self):
        text = "  Der Knopf soll grün sein – „sofort“.\n"
        k = besprechen.beitrag(self.con, self.pid, "A", self.a1, text)
        self.assertIsNotNone(k["sitzung"])
        self.assertEqual([(v["wer"], v["text"]) for v in k["verlauf"]], [("mensch", text)])
        self.assertTrue(k["verlauf"][0]["zeit_utc"].endswith("Z"))
        besprechen.beitrag(self.con, self.pid, "A", self.a1, "Ja, grün.", wer="agent")
        k = besprechen.kontext(self.con, self.pid, "A", self.a1)
        self.assertEqual([v["text"] for v in k["verlauf"]], [text, "Ja, grün."])        # älteste zuerst, nach erneutem Lesen
        self.assertEqual(besprechen.kontext(self.con, self.pid, "A", self.a2)["verlauf"], [])   # je Stück getrennt
        self.assertEqual(besprechen.kontext(self.con, self.pid, "M", self.m)["verlauf"], [])

    def test_in_der_begleiter_sitzung_ohne_den_begleiter_verlauf_zu_aendern(self):
        besprechen.beitrag(self.con, self.pid, "TH", self.th, "Erst die Kasse.")
        z = oa.begleiter_sitzung(self.con, self.pid)
        assert z is not None
        self.assertEqual(z["rolle"], "co")
        self.assertEqual(z["verlauf"], [])
        self.assertEqual([v["text"] for v in z["besprechen"][f"TH{self.th}"]], ["Erst die Kasse."])
        besprechen.beitrag(self.con, self.pid, "M", self.m, "Zweiter")
        z2 = oa.begleiter_sitzung(self.con, self.pid)
        assert z2 is not None
        self.assertEqual(z2["id"], z["id"])         # dieselbe Sitzung, keine zweite

    def test_falsches_wird_abgewiesen(self):
        with self.assertRaises(kern.AmwFehler):
            besprechen.kontext(self.con, self.pid, "X", self.m)
        with self.assertRaises(kern.AmwFehler):
            besprechen.kontext(self.con, self.pid, "A", 99999)
        with self.assertRaises(kern.AmwFehler):
            besprechen.beitrag(self.con, self.pid, "A", self.a1, "   ")
        with self.assertRaises(kern.AmwFehler):
            besprechen.beitrag(self.con, self.pid, "A", self.a1, "Hallo", wer="jemand")
        self.assertIsNone(oa.begleiter_sitzung(self.con, self.pid))                        # nichts angelegt

    def test_nur_im_eigenen_projekt(self):
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        for art, nr in (("TH", self.th), ("M", self.m), ("A", self.a1)):
            with self.assertRaises(kern.AmwFehler):
                besprechen.kontext(self.con, anderes, art, nr)
            with self.assertRaises(kern.AmwFehler):
                besprechen.beitrag(self.con, anderes, art, nr, "fremd")
        self.assertIsNone(oa.begleiter_sitzung(self.con, anderes))


if __name__ == "__main__":
    unittest.main()
