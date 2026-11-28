"""A2231: Abschlussprüfungen der Meilensteine als Einträge für „Zuletzt“ (amw/leitstand_abschluss.py) – Werte, keine Texte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import abschluss, db, kern, leitstand_abschluss as la, planung


class Abschluss(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        self.pid = self.projekt("Laden")

    def projekt(self, name):
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt(), einstellungen="{}")
        kern.agent_neu(self.con, pid, "TL", rolle="lead")
        return pid

    def meilenstein(self, titel, pid=None):
        return planung.bogen_neu(self.con, pid or self.pid, "TL", titel, ziel="Z", abnahme="Vorführung")

    def pruefung(self, bid, zeit, pid=None, text=None, **werte):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "plan_ereignis", projekt_id=pid or self.pid, zeit_utc=zeit, von="AMW", art=abschluss.ERGEBNIS,
                                bogen_id=bid, text=text if text is not None else json.dumps({"bogen": bid, **werte}, ensure_ascii=False))

    def nr(self, bid):
        return self.con.execute("SELECT nr FROM bogen WHERE id = ?", (bid,)).fetchone()[0]

    def test_leer(self):
        self.assertEqual(la.eintraege(self.con, self.pid), [])

    def test_felder_und_werte(self):
        a, b = self.meilenstein("Kasse"), self.meilenstein("Lager")
        self.pruefung(a, "2026-11-20T10:00:00Z", ok=True, test={"lauf": 4, "rc": 0, "befehl": "pytest"}, themen=[{"thema": "TH1", "erfuellt": True}], angelegt={})
        self.pruefung(b, "2026-11-21T10:00:00Z", ok=False, test={"lauf": 5, "rc": 1, "befehl": "pytest"},
                      themen=[{"thema": "TH2", "erfuellt": False}], angelegt={"N1": "A7", "N2": "A8"})
        e = la.eintraege(self.con, self.pid)
        self.assertEqual([x["titel"] for x in e], ["Kasse", "Lager"])                       # älteste zuerst
        self.assertEqual(e[0], {"zeit_utc": "2026-11-20T10:00:00Z", "art": "abschluss", "titel": "Kasse", "nummer": None, "wer": "Prüfer",
                                "nr": self.nr(a), "bogen_id": a, "ergebnis": "erfuellt", "test": "gruen", "nacharbeit": 0, "gruende": []})
        self.assertEqual((e[1]["nr"], e[1]["ergebnis"], e[1]["test"], e[1]["nacharbeit"]), (self.nr(b), "nicht_erfuellt", "rot", 2))
        self.assertNotEqual(e[0]["nr"], e[1]["nr"])

    def test_nicht_pruefbar_und_fehler(self):
        a = self.meilenstein("Kasse")
        self.pruefung(a, "2026-11-20T10:00:00Z", ok=False, test={"befehl": None, "rc": None},
                      themen=[{"thema": "TH1", "erfuellt": False, "zustand": "nicht_pruefbar"}])
        self.pruefung(a, "2026-11-20T11:00:00Z", ok=False, test={"befehl": None, "rc": None}, fehler="Frist von 1200 s überschritten")
        e = la.eintraege(self.con, self.pid)
        self.assertEqual([(x["ergebnis"], x["test"]) for x in e], [("nicht_pruefbar", None), ("fehler", None)])
        self.assertEqual(e[1]["gruende"], ["frist"])
        self.assertEqual(e[0]["gruende"], [])

    def test_jede_pruefung_ein_eintrag_und_grenze(self):
        a = self.meilenstein("Kasse")
        for i in range(la.LETZTE + 3):
            self.pruefung(a, f"2026-11-{10 + i:02d}T10:00:00Z", ok=i % 2 == 0)
        e = la.eintraege(self.con, self.pid)
        self.assertEqual(len(e), la.LETZTE)
        self.assertEqual(e[0]["zeit_utc"], "2026-11-13T10:00:00Z")                         # die jüngsten, älteste zuerst
        self.assertEqual(e[-1]["zeit_utc"], f"2026-11-{10 + la.LETZTE + 2:02d}T10:00:00Z")
        self.assertEqual(len(la.eintraege(self.con, self.pid, letzte=2)), 2)

    def test_gleiche_sekunde_nach_ereignis(self):
        a, b = self.meilenstein("Kasse"), self.meilenstein("Lager")
        self.pruefung(b, "2026-11-20T10:00:00Z", ok=True)
        self.pruefung(a, "2026-11-20T10:00:00Z", ok=False)
        self.assertEqual([x["titel"] for x in la.eintraege(self.con, self.pid)], ["Lager", "Kasse"])

    def test_nur_eigenes_projekt_und_kaputtes_json(self):
        anderes = self.projekt("Fremd")
        x = self.meilenstein("Fremder", pid=anderes)
        self.pruefung(x, "2026-11-20T10:00:00Z", pid=anderes, ok=True)
        a = self.meilenstein("Kasse")
        self.pruefung(a, "2026-11-20T10:00:00Z", text="kein json")
        self.pruefung(a, "2026-11-20T11:00:00Z", ok=True)
        self.assertEqual([x["titel"] for x in la.eintraege(self.con, self.pid)], ["Kasse"])
        self.assertEqual([x["titel"] for x in la.eintraege(self.con, anderes)], ["Fremder"])

    def test_fuer_zuletzt_inneres_format(self):
        a = self.meilenstein("Kasse")
        eid = self.pruefung(a, "2026-11-20T10:00:00Z", ok=True)
        (z, rang, aufgabe, e), = la.fuer_zuletzt(self.con, self.pid)
        self.assertEqual((z, aufgabe, e["titel"]), ("2026-11-20T10:00:00Z", None, "Kasse"))
        self.assertEqual(rang[1], eid)

    def test_nur_lesend(self):
        a = self.meilenstein("Kasse")
        self.pruefung(a, "2026-11-20T10:00:00Z", ok=True)
        vorher = self.con.total_changes
        la.eintraege(self.con, self.pid)
        self.assertEqual(self.con.total_changes, vorher)


if __name__ == "__main__":
    unittest.main()
