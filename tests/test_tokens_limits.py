"""A2237 (TH168 MESSEN): Limit- und Rate-Limit-Ereignisse nur aus den Protokollen der Sitzungen DIESES Projekts – ein
fremder Projektordner wird nicht gelesen, kein Text kommt heraus, Zusammenfassung je Zeitraum."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import builtins
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from amw import db, tokens_limits as tl

S1 = "11111111-1111-1111-1111-111111111111"
S2 = "22222222-2222-2222-2222-222222222222"
S3 = "33333333-3333-3333-3333-333333333333"   # Sitzung dieses Projekts, Protokoll liegt nur im fremden Ordner
SF = "ffffffff-ffff-ffff-ffff-ffffffffffff"   # Sitzung des fremden Projekts
GEHEIM = "Gesprächstext des Menschen"


def fehler(zeit, text, **mehr):
    d = {"type": "assistant", "timestamp": zeit, "isApiErrorMessage": True,
         "message": {"model": "<synthetic>", "role": "assistant", "content": [{"type": "text", "text": text}]}}
    d.update(mehr)
    return d


def gespraech(zeit, text):
    return {"type": "user", "timestamp": zeit, "message": {"role": "user", "content": text}}


class Grundlage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amw-limits-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.basis = os.path.join(self.tmp, "claude")
        self.con = db.anlegen(os.path.join(self.tmp, "amw.db"))
        self.addCleanup(self.con.close)
        self.eigen = os.path.join(self.tmp, "arbeit", "eigen")
        self.fremd = os.path.join(self.tmp, "arbeit", "fremd")
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Eigen", pfad_arbeit=self.eigen, angelegt_utc=db.jetzt())
            self.fid = db.einfuegen(self.con, "projekt", name="Fremd", pfad_arbeit=self.fremd, angelegt_utc=db.jetzt())
            a = db.einfuegen(self.con, "agent", projekt_id=self.pid, kennung="CC1", angelegt_utc=db.jetzt())
            f = db.einfuegen(self.con, "agent", projekt_id=self.fid, kennung="CC1", angelegt_utc=db.jetzt())
            for aid, sid, ordner in ((a, S1, self.eigen), (a, S2, None), (a, S3, self.eigen), (f, SF, self.fremd)):
                db.einfuegen(self.con, "sitzung", agent_id=aid, claude_sitzung=sid, arbeitsordner=ordner, gestartet_utc=db.jetzt())

    def protokoll(self, ordner, sid, zeilen):
        o = os.path.join(self.basis, "projects", tl.ordnername(ordner))
        os.makedirs(o, exist_ok=True)
        p = os.path.join(o, sid + ".jsonl")
        with open(p, "w", encoding="utf-8") as f:
            for z in zeilen:
                f.write((json.dumps(z) if isinstance(z, dict) else z) + "\n")
        return p


class NurDiesesProjekt(Grundlage):
    def test_fremder_projektordner_wird_nicht_gelesen(self):
        eigen = self.protokoll(self.eigen, S1, [fehler("2026-11-20T10:00:00Z", "5-hour limit reached ∙ resets 3pm (UTC)")])
        fremd_f = self.protokoll(self.fremd, SF, [fehler("2026-11-20T11:00:00Z", "Claude AI usage limit reached|1795000000")])
        fremd_s3 = self.protokoll(self.fremd, S3, [fehler("2026-11-20T12:00:00Z", "Weekly limit reached")])
        geoeffnet = []
        echt = builtins.open

        def merken(pfad, *a, **k):
            geoeffnet.append(os.path.abspath(str(pfad)))
            return echt(pfad, *a, **k)
        with mock.patch("builtins.open", merken), mock.patch("os.listdir", side_effect=AssertionError("kein Durchsuchen")), \
                mock.patch("os.scandir", side_effect=AssertionError("kein Durchsuchen")):
            liste = tl.ereignisse(self.con, self.pid, basis=self.basis)
        self.assertEqual([e["sitzung"] for e in liste], [S1])
        self.assertIn(os.path.abspath(eigen), geoeffnet)
        self.assertNotIn(os.path.abspath(fremd_f), geoeffnet)
        self.assertNotIn(os.path.abspath(fremd_s3), geoeffnet)    # auch die eigene Sitzung nicht aus einem fremden Ordner
        self.assertFalse([p for p in geoeffnet if tl.ordnername(self.fremd) in p])

    def test_ohne_arbeitsordner_der_ordner_des_projekts(self):
        self.protokoll(self.eigen, S2, [fehler("2026-11-21T09:00:00Z", "API Error: 429 rate_limit_error", error="rate_limit")])
        liste = tl.ereignisse(self.con, self.pid, basis=self.basis)
        self.assertEqual([(e["sitzung"], e["art"]) for e in liste], [(S2, "rate_limit")])

    def test_fremdes_projekt_sieht_nur_seine_sitzungen(self):
        self.protokoll(self.eigen, S1, [fehler("2026-11-20T10:00:00Z", "5-hour limit reached")])
        self.protokoll(self.fremd, SF, [fehler("2026-11-20T11:00:00Z", "5-hour limit reached")])
        self.assertEqual([e["sitzung"] for e in tl.ereignisse(self.con, self.fid, basis=self.basis)], [SF])

    def test_nichts_wird_geschrieben(self):
        p = self.protokoll(self.eigen, S1, [fehler("2026-11-20T10:00:00Z", "5-hour limit reached")])
        vorher = (os.path.getmtime(p), os.path.getsize(p), sorted(os.listdir(os.path.dirname(p))))
        tl.daten(self.con, self.pid, basis=self.basis)
        self.assertEqual(vorher, (os.path.getmtime(p), os.path.getsize(p), sorted(os.listdir(os.path.dirname(p)))))


class Ereignisse(Grundlage):
    def test_werte_ohne_text(self):
        self.protokoll(self.eigen, S1, [
            gespraech("2026-11-20T09:00:00Z", GEHEIM + " – usage limit reached, 429 rate limit"),   # Gespräch zählt nie
            fehler("2026-11-20T10:00:00Z", "5-hour limit reached ∙ resets 2pm (UTC)"),
            fehler("2026-11-20T10:00:00Z", "5-hour limit reached ∙ resets 2pm (UTC)"),    # doppelt: einmal
            fehler("2026-11-23T08:30:00Z", "Weekly limit reached ∙ resets Nov 30, 9am (UTC)"),
            fehler("2026-11-24T07:00:00Z", "Claude AI usage limit reached|1795000000"),
            fehler("2026-11-24T08:00:00Z", 'API Error: 429 {"type":"error","error":{"type":"rate_limit_error"}}'),
            fehler("2026-11-24T08:05:00Z", "API Error: 529 Overloaded"),                             # kein Limit
            "kaputte Zeile Error {",
        ])
        liste = tl.ereignisse(self.con, self.pid, basis=self.basis)
        self.assertEqual([(e["zeit_utc"], e["art"], e["fenster"], e["reset_utc"]) for e in liste], [
            ("2026-11-20T10:00:00Z", "limit", "5h", "2026-11-20T14:00:00Z"),
            ("2026-11-23T08:30:00Z", "limit", "7t", "2026-11-30T09:00:00Z"),
            ("2026-11-24T07:00:00Z", "limit", None, "2026-11-18T11:06:40Z"),
            ("2026-11-24T08:00:00Z", "rate_limit", None, None),
        ])
        for e in liste:
            self.assertEqual(set(e), {"zeit_utc", "art", "fenster", "reset_utc", "sitzung", "kennung"})
            self.assertEqual(e["sitzung"], S1)
        roh = json.dumps(tl.daten(self.con, self.pid, basis=self.basis), ensure_ascii=False)
        for wort in ("reached", "API Error", GEHEIM, "Overloaded"):
            self.assertNotIn(wort, roh)

    def test_reset_in_zeitzone(self):
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo("Europe/Berlin")
        except Exception:
            self.skipTest("keine Zeitzonen-Daten")
        e = tl.ereignis_aus(fehler("2026-11-20T10:00:00Z", "5-hour limit reached ∙ resets 3pm (Europe/Berlin)"), S1)
        self.assertIsNotNone(e)
        assert e is not None
        self.assertEqual(e["reset_utc"], "2026-11-20T14:00:00Z")

    def test_kaputte_zeit_bricht_nichts_ab(self):
        """A2299: Ein Ereignis mit unlesbarer Zeit wird übersprungen (Lücke), die anderen kommen durch."""
        for roh in ("gestern", "", None, 12345, "2026-13-40T99:00:00Z"):
            self.assertIsNone(tl.ereignis_aus(fehler(roh, "5-hour limit reached"), S1))
        self.assertIsNone(tl.ereignis_aus(fehler("kaputt", "API Error: 429", error={"type": "rate_limit_error"}), S1))
        self.protokoll(self.eigen, S1, [fehler("2026-11-20T10:00:00Z", "5-hour limit reached"),
                                        fehler("kaputt", "5-hour limit reached"),
                                        fehler(None, "API Error: 429 rate_limit_error", error="rate_limit"),
                                        fehler("2026-11-22T10:00:00Z", "Weekly limit reached")])
        liste = tl.ereignisse(self.con, self.pid, ab="2026-11-01T00:00:00Z", bis="2026-12-01T00:00:00Z", basis=self.basis)
        self.assertEqual([e["zeit_utc"] for e in liste], ["2026-11-20T10:00:00Z", "2026-11-22T10:00:00Z"])
        # auch wenn ein gelesenes Ereignis eine unlesbare Zeit trägt: übersprungen, kein TypeError beim Vergleich mit ab/bis
        kaputt = {"zeit_utc": "kaputt", "art": "limit", "fenster": None, "reset_utc": None, "sitzung": S1}
        gut = {"zeit_utc": "2026-11-21T10:00:00Z", "art": "limit", "fenster": None, "reset_utc": None, "sitzung": S1}
        with mock.patch.object(tl, "lesen", return_value=[dict(kaputt), dict(gut)]):
            liste = tl.ereignisse(self.con, self.pid, ab="2026-11-01T00:00:00Z", bis="2026-12-01T00:00:00Z",
                                  basis=self.basis)
        self.assertEqual([e["zeit_utc"] for e in liste], ["2026-11-21T10:00:00Z"])
        z = tl.zusammenfassen([kaputt, dict(kaputt, zeit_utc=None), gut], "tag")
        self.assertEqual([(x["beginn_utc"], x["gesamt"]) for x in z], [("2026-11-21T00:00:00Z", 1)])

    def test_ab_bis(self):
        self.protokoll(self.eigen, S1, [fehler("2026-11-20T10:00:00Z", "5-hour limit reached"),
                                        fehler("2026-11-22T10:00:00Z", "5-hour limit reached")])
        liste = tl.ereignisse(self.con, self.pid, ab="2026-11-21T00:00:00Z", bis="2026-11-23T00:00:00Z", basis=self.basis)
        self.assertEqual([e["zeit_utc"] for e in liste], ["2026-11-22T10:00:00Z"])


class Zusammenfassen(unittest.TestCase):
    LISTE = [{"zeit_utc": "2026-11-23T08:00:00Z", "art": "limit", "fenster": "5h", "reset_utc": None, "sitzung": "a"},
             {"zeit_utc": "2026-11-23T09:30:00Z", "art": "rate_limit", "fenster": None, "reset_utc": None, "sitzung": "b"},
             {"zeit_utc": "2026-11-25T12:00:00Z", "art": "limit", "fenster": "7t", "reset_utc": None, "sitzung": "a"},
             {"zeit_utc": "2026-12-01T00:10:00Z", "art": "limit", "fenster": "5h", "reset_utc": None, "sitzung": "a"}]

    def test_je_tag(self):
        z = tl.zusammenfassen(self.LISTE, "tag")
        self.assertEqual([(x["beginn_utc"], x["limit"], x["rate_limit"], x["gesamt"], x["sitzungen"]) for x in z],
                         [("2026-11-23T00:00:00Z", 1, 1, 2, 2), ("2026-11-25T00:00:00Z", 1, 0, 1, 1),
                          ("2026-12-01T00:00:00Z", 1, 0, 1, 1)])
        self.assertEqual(z[0]["fenster"], {"5h": 1})
        self.assertEqual((z[0]["erstes_utc"], z[0]["letztes_utc"]), ("2026-11-23T08:00:00Z", "2026-11-23T09:30:00Z"))

    def test_je_woche_monat_stunde(self):
        self.assertEqual([(x["beginn_utc"], x["gesamt"]) for x in tl.zusammenfassen(self.LISTE, "woche")],
                         [("2026-11-23T00:00:00Z", 3), ("2026-11-30T00:00:00Z", 1)])
        self.assertEqual([(x["beginn_utc"], x["gesamt"], x["fenster"]) for x in tl.zusammenfassen(self.LISTE, "monat")],
                         [("2026-11-01T00:00:00Z", 3, {"5h": 1, "7t": 1}), ("2026-12-01T00:00:00Z", 1, {"5h": 1})])
        self.assertEqual(len(tl.zusammenfassen(self.LISTE, "stunde")), 4)
        self.assertEqual(tl.zusammenfassen([], "tag"), [])
        with self.assertRaises(ValueError):
            tl.zusammenfassen(self.LISTE, "jahr")


if __name__ == "__main__":
    unittest.main()
