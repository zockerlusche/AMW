"""A2938: Daten für Schritt 3 Feinplanung und Schritt 4 Umsetzung (amw/fein_umsetzung_daten.py) und kette.erstes_thema.

Feinplanung: Arbeitsgänge in Stufen, Summe aus Anzahl, Headless-Anteil (nach Agentenzeit), Agentenzeit und Kosten. Umsetzung: nur
laufende Meilensteine, Fortschritt „x von y“ (x im Zustand live), Hinweis ⚠ mit Grund, erstes Thema plus Anzahl weiterer. Zustände
aus der gemeinsamen Zustandsfunktion (zustand.zustand)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, fein_umsetzung_daten as fu, kette, reihenfolge, verknuepfung as vk, zustand as zs
from tests.test_kette import Grund as KettenGrund


class Grund(KettenGrund):
    def bogen(self, titel, nr, status="geplant"):
        bid = super().bogen(titel, nr)
        if status != "geplant":
            with db.schreiben(self.con):
                self.con.execute("UPDATE bogen SET status = ? WHERE id = ?", (status, bid))
        return bid

    def ag(self, titel, bid, status="wartet", groesse=None, p=False, nach=()):
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=titel, angelegt_von="TL", angelegt_utc=db.jetzt(),
                               bogen_id=bid, status=status, groesse=groesse)
            if p:
                db.einfuegen(self.con, "paket", aufgabe_id=aid, art="p", geaendert_utc=db.jetzt())
            for v in nach:
                db.einfuegen(self.con, "abhaengigkeit", vor=v, nach=aid)
        return aid

    def pruefung(self, aid, ergebnis):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="z", sha="abc", bauer="CC1", pruefer="CC2",
                         ergebnis=ergebnis, angefragt_utc=db.jetzt())

    def sperre(self, aid, bezug):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=aid, art="frage", bezug=bezug,
                         angelegt_utc=db.jetzt(), angelegt_von="TL")


class ErstesThema(Grund):
    def test_erstes_plus_weitere_und_ohne(self):
        t1, t2, t3 = self.thema("Anmeldung"), self.thema("Kasse"), self.thema("Sicherung")
        m, leer = self.bogen("Grundform", 1), self.bogen("Ohne", 2)
        vk.meilenstein_verknuepfen(self.con, m, t2, "TL")
        vk.meilenstein_verknuepfen(self.con, m, t1, "TL")
        vk.meilenstein_verknuepfen(self.con, m, t3, "TL")
        e = kette.erstes_thema(self.con, "M", m)
        self.assertEqual((e["th"], e["name"], e["weitere"], e["text"]), (t1, "Anmeldung", 2, f"TH{t1} +2"))
        self.assertEqual(kette.erstes_thema(self.con, "M", leer), {"th": None, "name": None, "weitere": 0, "text": "–"})
        a = self.aufgabe("x", m)
        self.assertEqual(kette.erstes_thema(self.con, "A", a)["th"], t1)
        with self.assertRaises(ValueError):
            kette.erstes_thema(self.con, "TH", t1)


class Feinplanung(Grund):
    def test_stufen_summe_headless_anteil(self):
        m = self.bogen("Kasse", 1)
        a1 = self.ag("Grund", m, groesse="S", p=True)                 # Vorgabe S 1 h
        a2 = self.ag("Knopf", m, groesse="M", nach=(a1,))             # Vorgabe M 3 h, Fenster
        a3 = self.ag("Text", m, groesse="S", p=True, nach=(a1,))
        a4 = self.ag("Ende", m, groesse="S", p=True, nach=(a2, a3))
        self.ag("weg", m, status="verworfen")
        d = fu.feinplanung(self.con, self.pid)
        ms = d["meilensteine"][0]
        self.assertEqual([(s["stufe"], [x["id"] for x in s["arbeitsgaenge"]]) for s in ms["stufen"]],
                         [(1, [a1]), (2, [a2, a3]), (3, [a4])])
        s = ms["summe"]
        self.assertEqual((s["anzahl"], s["headless"], s["agentenzeit_h"]), (4, 3, 6.0))
        self.assertEqual(s["headless_anteil"], 0.5)                  # 3 von 6 h – nach Zeit, nicht nach Anzahl
        self.assertIsNone(s["usd"])                                  # keine Messung – keine Kosten erfunden
        self.assertEqual(d["summe"]["anzahl"], 4)
        zeile = ms["stufen"][0]["arbeitsgaenge"][0]
        self.assertEqual((zeile["headless"], zeile["agentenzeit_h"], zeile["zustand"]), (True, 1.0, zs.WARTET))

    def test_kosten_summe_aus_den_arbeitsgaengen(self):
        m = self.bogen("Kasse", 1)
        a1, a2 = self.ag("eins", m), self.ag("zwei", m)
        kosten = {a1: (1.25, True), a2: (None, False)}
        from unittest import mock
        with mock.patch("amw.planansicht._kosten", lambda con, pid, a, z: kosten[a["id"]]):
            s = fu.feinplanung(self.con, self.pid)["meilensteine"][0]["summe"]
        self.assertEqual(s["usd"], 1.25)

    def test_agentenzeit_wie_reihenfolge_ohne_groesse(self):
        m = self.bogen("Kasse", 1)
        self.ag("eins", m)
        s = fu.feinplanung(self.con, self.pid)["meilensteine"][0]["summe"]
        self.assertEqual((s["agentenzeit_h"], s["headless_anteil"]), (reihenfolge.OHNE_H, 0.0))

    def test_ohne_arbeitsgaenge_und_verworfene_meilensteine_fehlen(self):
        self.bogen("leer", 1)
        w = self.bogen("weg", 2, status="verworfen")
        self.ag("x", w)
        d = fu.feinplanung(self.con, self.pid)
        self.assertEqual(d["meilensteine"], [])
        self.assertEqual(d["summe"], {"anzahl": 0, "headless": 0, "headless_anteil": None, "agentenzeit_h": 0, "usd": None})

    def test_thema_am_meilenstein(self):
        t = self.thema("Kasse")
        m = self.bogen("Kasse", 1)
        vk.meilenstein_verknuepfen(self.con, m, t, "TL")
        self.ag("x", m)
        self.assertEqual(fu.feinplanung(self.con, self.pid)["meilensteine"][0]["thema"]["text"], f"TH{t}")


class Umsetzung(Grund):
    def test_nur_laufende_fortschritt_x_von_y(self):
        self.ag("g", self.bogen("geplant", 1))
        self.ag("f", self.bogen("fertig", 2, status="fertig"), status="fertig")
        m = self.bogen("läuft", 3, status="aktiv")
        a1 = self.ag("fertig", m, status="fertig")
        a2 = self.ag("grün", m)
        self.pruefung(a2, "gruen")
        self.ag("offen", m)
        self.ag("weg", m, status="verworfen")
        d = fu.umsetzung(self.con, self.pid)
        self.assertEqual([x["bogen"] for x in d["meilensteine"]], [m])
        f = d["meilensteine"][0]["fortschritt"]
        self.assertEqual(f, {"x": 2, "y": 3, "text": "2 von 3"})
        self.assertIsNone(d["meilensteine"][0]["hinweis"])
        self.assertEqual(fu.zustaende(self.con, self.pid, [{"id": a1, "status": "fertig"}])[a1]["zustand"], zs.LIVE)

    def test_hinweis_mit_grund_gesperrt_und_nachbessern(self):
        m = self.bogen("läuft", 1, status="aktiv")
        a1, a2, a3 = self.ag("gesperrt", m), self.ag("rot", m), self.ag("läuft", m, status="laeuft")
        self.sperre(a1, "F12")
        self.pruefung(a2, "rot")
        h = fu.umsetzung(self.con, self.pid)["meilensteine"][0]["hinweis"]
        self.assertEqual(h["zeichen"], "⚠")
        self.assertEqual(h["pakete"], [a1, a2])
        self.assertEqual(h["grund"], f"A{a1}: wartet auf F12; A{a2}: rot")
        z = fu.zustaende(self.con, self.pid, self.con.execute("SELECT id, status FROM aufgabe WHERE bogen_id = ?", (m,)).fetchall())
        self.assertEqual(z[a3], {"zustand": zs.PROGRAMMIERT, "grund": None})

    def test_ruecknahme_nachbessern_mit_grund(self):
        m = self.bogen("läuft", 1, status="aktiv")
        a = self.ag("zurück", m)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="fehlerweg",
                         text=json.dumps({"zurueck": [a], "grund": "Gesamtlauf rot"}))
        d = fu.umsetzung(self.con, self.pid)["meilensteine"][0]
        self.assertEqual(d["hinweis"]["grund"], f"A{a}: Gesamtlauf rot")
        self.assertEqual(d["fortschritt"]["text"], "0 von 1")

    def test_testlauf_testet(self):
        m = self.bogen("läuft", 1, status="aktiv")
        a, b = self.ag("eigen", m), self.ag("gesamt", m)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Kurztest", angemeldet_utc=db.jetzt(), aufgabe_id=a)
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Gesamtlauf", angemeldet_utc=db.jetzt(), aufgabe_id=b)
        z = fu.zustaende(self.con, self.pid, [{"id": a, "status": "wartet"}, {"id": b, "status": "wartet"}])
        self.assertEqual((z[a]["zustand"], z[b]["zustand"]), (zs.TESTET, zs.WARTET))

    def test_erstes_thema_plus_weitere(self):
        t1, t2 = self.thema("A-Thema"), self.thema("B-Thema")
        m = self.bogen("läuft", 1, status="aktiv")
        vk.meilenstein_verknuepfen(self.con, m, t1, "TL")
        vk.meilenstein_verknuepfen(self.con, m, t2, "TL")
        d = fu.umsetzung(self.con, self.pid)["meilensteine"][0]
        self.assertEqual((d["thema"]["th"], d["thema"]["weitere"], d["thema"]["text"]), (t1, 1, f"TH{t1} +1"))
        self.assertEqual(d["fortschritt"]["text"], "0 von 0")


if __name__ == "__main__":
    unittest.main()
