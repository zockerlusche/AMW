"""A2933 (TH200 D „Änderungen“): Block „Änderungen“ – je geändertem Thema eine Karte mit Übernehmen oder Nein, je Meilenstein
„betroffen durch TH… Fassung …“ und dem Stand nach TH200 D; Übernehmen stößt den Feinplaner je Stand an, nie den Themen-Planer."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import aenderungen_karten as ak, db, feinplanung, kern, planer, themen, verknuepfung as vk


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
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.angestossen = []
        p = mock.patch.object(feinplanung, "anstossen", lambda con, pid, boegen, **k: self.angestossen.append((boegen, k)) or {})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(planer, "anstossen", side_effect=AssertionError("nie der Themen-Planer"))
        p.start()
        self.addCleanup(p.stop)

    def thema(self, name):
        with db.schreiben(self.con):
            tid = db.einfuegen(self.con, "thema", projekt_id=self.pid, name=name, angelegt_von="TL", angelegt_utc=db.jetzt())
        assert tid is not None
        return tid

    def fassung(self, tid, nr, frei=True):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "thema_fassung", thema_id=tid, nr=nr, text=f"Text {nr}", von=kern.ENTWICKLER, zeit_utc=db.jetzt())
            if frei:
                themen._ereignis(self.con, self.pid, kern.ENTWICKLER, "freigegeben", tid, fassung=nr)

    def geaendert(self, name):
        t = self.thema(name)
        self.fassung(t, 1)
        self.fassung(t, 2)
        return t

    def bogen(self, titel, *themen_, status="geplant", nr=1):
        with db.schreiben(self.con):
            b = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=titel, status=status, angelegt_von="TL",
                             angelegt_utc=db.jetzt())
        for t in themen_:
            vk.meilenstein_verknuepfen(self.con, b, t, "TL")
        return b

    def aufgabe(self, bogen_id):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Paket", angelegt_von="TL", angelegt_utc=db.jetzt(),
                                bogen_id=bogen_id, status="wartet", agent="CC1")


class Karten(Grund):
    def test_karte_mit_wahlen_und_betroffen_durch(self):
        t = self.geaendert("Kasse")
        b = self.bogen("Kasse bauen", t)
        k = ak.karten(self.con, self.pid)
        self.assertEqual(len(k), 1)
        k = k[0]
        self.assertEqual((k["thema"], k["name"], k["fassung"]), (t, "Kasse", 2))
        self.assertEqual(k["betroffen_durch"], f"betroffen durch TH{t} Fassung 2")
        self.assertEqual([w["wahl"] for w in k["wahlen"]], ["uebernehmen", "nein"])
        self.assertEqual([w["text"] for w in k["wahlen"]], ["Übernehmen", "Nein"])
        self.assertEqual([m["bogen"] for m in k["meilensteine"]], [b])
        self.assertEqual(k["meilensteine"][0]["betroffen_durch"], f"betroffen durch TH{t} Fassung 2")

    def test_keine_karte_ohne_aenderung(self):
        nie = self.thema("Nie frei")
        self.fassung(nie, 1, frei=False)
        erst = self.thema("Erste Freigabe")
        self.fassung(erst, 1)
        offen = self.thema("Neue Fassung offen")
        self.fassung(offen, 1)
        self.fassung(offen, 2, frei=False)                    # noch nicht freigegeben → noch keine Änderung zum Übernehmen
        for x in (nie, erst, offen):
            self.bogen(f"M zu {x}", x, nr=x)
        self.assertEqual(ak.karten(self.con, self.pid), [])

    def test_je_thema_eine_karte(self):
        a, b = self.geaendert("Kasse"), self.geaendert("Lager")
        m = self.bogen("Gemeinsam", a, b)
        k = ak.karten(self.con, self.pid)
        self.assertEqual([x["thema"] for x in k], [a, b])
        self.assertEqual([x["meilensteine"][0]["bogen"] for x in k], [m, m])
        self.assertEqual(k[1]["meilensteine"][0]["betroffen_durch"], f"betroffen durch TH{b} Fassung 2")

    def test_abgeloestes_thema_und_ohne_meilenstein(self):
        t = self.geaendert("Alt")
        self.bogen("M", t)
        with db.schreiben(self.con):
            self.con.execute("UPDATE thema SET status = 'abgeloest' WHERE id = ?", (t,))
        self.geaendert("Ohne Meilenstein")
        v = self.geaendert("Nur verworfen")
        self.bogen("weg", v, status="verworfen", nr=2)
        self.assertEqual(ak.karten(self.con, self.pid), [])


class Staende(Grund):
    def test_staende_nach_th200_d(self):
        t = self.geaendert("Kasse")
        nicht_fein = self.bogen("nicht fein", t, nr=1)
        fein = self.bogen("fein", t, nr=2)
        self.aufgabe(fein)
        laeuft = self.bogen("läuft", t, status="aktiv", nr=3)
        zurueck = self.bogen("zurück", t, status="zurueckgestellt", nr=4)
        fertig = self.bogen("fertig", t, status="fertig", nr=5)
        weg = self.bogen("weg", t, status="verworfen", nr=6)
        k = ak.karte(self.con, self.pid, t)
        assert k is not None
        st ={m["bogen"]: m["stand"] for m in k["meilensteine"]}
        self.assertEqual(st, {nicht_fein: "nicht_fein", fein: "neu_planen", laeuft: "nacharbeit", zurueck: "zurueckgestellt",
                              fertig: "fertig"})
        self.assertNotIn(weg, st)
        for m in k["meilensteine"]:
            self.assertEqual(m["stand_text"], ak.STAND_TEXT[m["stand"]])


class Entscheiden(Grund):
    def aufbau(self):
        t = self.geaendert("Kasse")
        self.nicht_fein = self.bogen("nicht fein", t, nr=1)
        self.fein = self.bogen("fein", t, nr=2)
        self.aufgabe(self.fein)
        self.laeuft = self.bogen("läuft", t, status="aktiv", nr=3)
        self.fertig = self.bogen("fertig", t, status="fertig", nr=4)
        return t

    def test_uebernehmen_stoesst_feinplaner_je_stand_an(self):
        t = self.aufbau()
        d = ak.entscheiden(self.con, self.pid, kern.ENTWICKLER, t, "uebernehmen", fassung=2)
        self.assertEqual((d["neu_geplant"], d["nacharbeit"]), ([self.fein], [self.laeuft]))
        self.assertEqual([b for b, _ in self.angestossen], [[self.fein], [self.laeuft]])
        self.assertFalse(self.angestossen[0][1].get("nacharbeit"))
        self.assertTrue(self.angestossen[1][1]["nacharbeit"])
        self.assertIn(f"TH{t} Fassung 2", self.angestossen[1][1]["hinweis"])
        e = self.con.execute("SELECT von, text FROM plan_ereignis WHERE art = ?", (ak.WAHL,)).fetchone()
        self.assertEqual(e["von"], kern.ENTWICKLER)
        self.assertEqual(json.loads(e["text"])["wahl"], "uebernehmen")
        self.assertEqual(ak.karten(self.con, self.pid), [])                     # entschieden → keine Karte mehr

    def test_nein_aendert_nichts(self):
        t = self.aufbau()
        d = ak.entscheiden(self.con, self.pid, "TL", t, "nein")
        self.assertEqual((d["wahl"], d["neu_geplant"], d["nacharbeit"]), ("nein", [], []))
        self.assertEqual(self.angestossen, [])
        self.assertEqual(ak.karten(self.con, self.pid), [])

    def test_neue_fassung_bringt_neue_karte(self):
        t = self.aufbau()
        ak.entscheiden(self.con, self.pid, "TL", t, "nein")
        self.fassung(t, 3)
        k = ak.karten(self.con, self.pid)
        self.assertEqual([(x["thema"], x["fassung"]) for x in k], [(t, 3)])
        self.assertEqual(k[0]["betroffen_durch"], f"betroffen durch TH{t} Fassung 3")

    def test_rechte_wahl_und_fassung(self):
        t = self.aufbau()
        with self.assertRaises(kern.AmwFehler):
            ak.entscheiden(self.con, self.pid, "CC1", t, "uebernehmen")
        with self.assertRaises(kern.AmwFehler):
            ak.entscheiden(self.con, self.pid, "TL", t, "vielleicht")
        with self.assertRaises(kern.AmwFehler):
            ak.entscheiden(self.con, self.pid, "TL", t, "uebernehmen", fassung=1)
        ak.entscheiden(self.con, self.pid, "TL", t, "nein")
        with self.assertRaises(kern.AmwFehler):                                  # schon entschieden
            ak.entscheiden(self.con, self.pid, "TL", t, "uebernehmen")
        self.assertEqual(self.angestossen, [])


if __name__ == "__main__":
    unittest.main()
