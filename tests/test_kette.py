"""A2923 (TH200): die Kette TH › M › A in einer Funktion (amw/kette.py) – für Thema, Meilenstein und Arbeitsgang nach oben und nach
unten, in der Reihenfolge Thema › Meilenstein › Arbeitsgang, aus den gespeicherten Verknüpfungen (A2922). Mehrere Themen je
Meilenstein: das erste plus die Anzahl der weiteren."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kette, verknuepfung as vk


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"AMW_WORK": os.path.join(self.tmp.name, "work")})
        p.start()
        self.addCleanup(p.stop)
        self.pfad = os.path.join(self.tmp.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(lambda: self.con.close())
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Shop", angelegt_utc=db.jetzt())

    def thema(self, name):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "thema", projekt_id=self.pid, name=name, angelegt_von="TL", angelegt_utc=db.jetzt())

    def bogen(self, titel, nr):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=titel, angelegt_von="TL", angelegt_utc=db.jetzt())

    def aufgabe(self, titel, bogen_id=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=titel, angelegt_von="TL", angelegt_utc=db.jetzt(),
                                bogen_id=bogen_id)

    def texte(self, ketten):
        return [k["text"] for k in ketten]


class Reihenfolge(Grund):
    def test_arbeitsgang_nach_oben_th_m_a(self):
        th, m = self.thema("Kasse"), self.bogen("Kasse Grundform", 3)
        vk.meilenstein_verknuepfen(self.con, m, th, "TL")
        a = self.aufgabe("Knopf", m)
        k = kette.kette(self.con, "A", a)
        self.assertEqual(k["oben"]["text"], f"TH{th} › M3 › A{a}")                  # nicht mehr M › TH › A
        self.assertEqual((k["oben"]["th"], k["oben"]["m"], k["oben"]["bogen_id"], k["oben"]["a"]), (th, 3, m, a))
        self.assertEqual(k["unten"], [])

    def test_meilenstein_oben_und_unten(self):
        th, m = self.thema("Kasse"), self.bogen("Kasse", 2)
        vk.meilenstein_verknuepfen(self.con, m, th, "TL")
        a1, a2 = self.aufgabe("eins", m), self.aufgabe("zwei", m)
        k = kette.kette(self.con, "M", m)
        self.assertEqual(k["oben"]["text"], f"TH{th} › M2 › –")
        self.assertEqual(self.texte(k["unten"]), [f"TH{th} › M2 › A{a1}", f"TH{th} › M2 › A{a2}"])

    def test_meilenstein_ohne_arbeitsgang_unten_er_selbst(self):
        th, m = self.thema("Kasse"), self.bogen("Kasse", 1)
        vk.meilenstein_verknuepfen(self.con, m, th, "TL")
        self.assertEqual(self.texte(kette.kette(self.con, "M", m)["unten"]), [f"TH{th} › M1 › –"])

    def test_thema_oben_und_unten_nach_stufe(self):
        th = self.thema("Kasse")
        m1, m2 = self.bogen("Grundform", 5), self.bogen("Gutschein", 4)
        vk.meilenstein_verknuepfen(self.con, m1, th, "TL", stufe=1)
        vk.meilenstein_verknuepfen(self.con, m2, th, "TL", stufe=2)
        a = self.aufgabe("Knopf", m1)
        k = kette.kette(self.con, "TH", th)
        self.assertEqual(k["oben"]["text"], f"TH{th} › – › –")
        self.assertEqual(self.texte(k["unten"]), [f"TH{th} › M5 › A{a}", f"TH{th} › M4 › –"])   # Stufe vor Nummer

    def test_ohne_verknuepfung_striche(self):
        a = self.aufgabe("lose")
        self.assertEqual(kette.kette(self.con, "A", a)["oben"]["text"], f"– › – › A{a}")
        m = self.bogen("ohne Thema", 7)
        self.assertEqual(kette.kette(self.con, "M", m)["oben"]["text"], "– › M7 › –")


class MehrereThemen(Grund):
    def test_erstes_thema_plus_anzahl_weiterer(self):
        kasse, versand, lager = self.thema("Kasse"), self.thema("Versand"), self.thema("Lager")
        m = self.bogen("Bestellung", 2)
        vk.meilenstein_verknuepfen(self.con, m, versand, "TL", stufe=1)
        vk.meilenstein_verknuepfen(self.con, m, kasse, "TL", stufe=2)
        vk.meilenstein_verknuepfen(self.con, m, lager, "TL", stufe=2)
        a = self.aufgabe("Knopf", m)
        o = kette.kette(self.con, "M", m)["oben"]
        self.assertEqual((o["th"], o["th_weitere"], o["th_alle"]), (versand, 2, [versand, kasse, lager]))
        self.assertEqual(o["text"], f"TH{versand} +2 › M2 › –")
        self.assertEqual(kette.kette(self.con, "A", a)["oben"]["text"], f"TH{versand} +2 › M2 › A{a}")

    def test_eigenes_thema_des_arbeitsgangs_geht_vor(self):
        kasse, versand = self.thema("Kasse"), self.thema("Versand")
        m = self.bogen("Bestellung", 2)
        vk.meilenstein_verknuepfen(self.con, m, kasse, "TL")
        vk.meilenstein_verknuepfen(self.con, m, versand, "TL")
        a_versand, a_offen = self.aufgabe("Paket", m), self.aufgabe("Beides", m)
        vk.arbeitsgang_verknuepfen(self.con, a_versand, versand, "TL")
        self.assertEqual(kette.kette(self.con, "A", a_versand)["oben"]["text"], f"TH{versand} › M2 › A{a_versand}")
        self.assertEqual(kette.kette(self.con, "A", a_offen)["oben"]["text"], f"TH{kasse} +1 › M2 › A{a_offen}")
        # nach unten: je Thema nur, was in der Kette nach oben dieses Thema trägt – das Thema vorn
        self.assertEqual(self.texte(kette.kette(self.con, "TH", kasse)["unten"]), [f"TH{kasse} › M2 › A{a_offen}"])
        self.assertEqual(self.texte(kette.kette(self.con, "TH", versand)["unten"]),
                         [f"TH{versand} › M2 › A{a_versand}", f"TH{versand} › M2 › A{a_offen}"])

    def test_arbeitsgang_mit_thema_am_fremden_meilenstein(self):
        kasse, versand = self.thema("Kasse"), self.thema("Versand")
        m = self.bogen("Kasse", 1)
        vk.meilenstein_verknuepfen(self.con, m, kasse, "TL")
        a = self.aufgabe("Etikett", m)
        vk.arbeitsgang_verknuepfen(self.con, a, versand, "TL")
        self.assertEqual(self.texte(kette.kette(self.con, "TH", versand)["unten"]), [f"TH{versand} › M1 › A{a}"])
        self.assertEqual(self.texte(kette.kette(self.con, "TH", kasse)["unten"]), [f"TH{kasse} › M1 › –"])


class Lesen(Grund):
    def test_arbeitsgaenge_meilenstein(self):
        m, n = self.bogen("eins", 1), self.bogen("zwei", 2)
        a1, _, a3 = self.aufgabe("a", m), self.aufgabe("b", n), self.aufgabe("c", m)
        self.assertEqual([a["aufgabe_id"] for a in vk.arbeitsgaenge_meilenstein(self.con, m)], [a1, a3])

    def test_unbekanntes(self):
        for art in ("TH", "M", "A"):
            with self.assertRaises(ValueError):
                kette.kette(self.con, art, 999)
        with self.assertRaises(ValueError):
            kette.kette(self.con, "X", 1)


if __name__ == "__main__":
    unittest.main()
