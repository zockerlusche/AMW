"""A2238 (TH168 MESSEN): Eignungstabelle als Werte für die Tokens-Ansicht – je Modell und Pakettyp aus den Messzeilen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from typing import Any, Optional

from amw import arbeitspaket, db, eignung, kern, tokens_eignung
from tests import test_empfehlung as te


def zeile(paar: str, ohne: bool, usd: Optional[float], dauer: Optional[float] = 60.0, typ: str = "normal",
          zelle: Optional[tuple] = ("einfach", "S")) -> dict:
    return {"aufgabe": 0, "quelle": "p", "zelle": zelle, "paar": paar, "pakettyp": typ, "usd": usd, "dauer_s": dauer, "ohne": ohne}


def hole(test: unittest.TestCase, w: dict, modell: str, pakettyp: str) -> dict:
    z = tokens_eignung.zeile(w, modell, pakettyp)
    test.assertIsNotNone(z, (modell, pakettyp))
    assert z is not None
    return z


class Werte(unittest.TestCase):
    def test_je_modell_und_pakettyp(self):
        zs = [zeile("sonnet/medium", i < 4, float(i + 1), 600.0 * (i + 1)) for i in range(5)] \
            + [zeile("sonnet/high", False, 2.0, typ="test-schreiben"), zeile("opus/high", True, None, None, zelle=None),
               zeile("minimax@m2/?", True, 0.1, typ="interaktiv")]
        w = tokens_eignung.werte(None, None, zs)
        self.assertEqual((w["n"], w["min_n"]), (8, eignung.MIN_N))
        self.assertEqual([(z["modell"], z["pakettyp"]) for z in w["zeilen"]],
                         [("minimax@m2", "interaktiv"), ("opus", "normal"), ("sonnet", "normal"), ("sonnet", "test-schreiben")])
        s = hole(self, w, "sonnet", "normal")
        self.assertEqual({k: s[k] for k in ("n", "genug", "ohne_anteil", "kosten_median", "kosten_p85", "kosten_summe",
                                             "dauer_median_s", "dauer_p85_s", "efforts")},
                         {"n": 5, "genug": True, "ohne_anteil": 0.8, "kosten_median": 3.0, "kosten_p85": 4.4, "kosten_summe": 15.0,
                          "dauer_median_s": 1800.0, "dauer_p85_s": 2640.0, "efforts": {"medium": 5}})
        o = hole(self, w, "opus", "normal")                                 # ohne Zelle zählt es trotzdem
        self.assertEqual((o["n"], o["genug"], o["kosten_median"], o["kosten_summe"], o["dauer_median_s"]), (1, False, None, None, None))
        self.assertIsNone(tokens_eignung.zeile(w, "haiku", "normal"))
        m = {x["modell"]: x for x in w["modelle"]}
        self.assertEqual(list(m), ["minimax@m2", "opus", "sonnet"])
        self.assertEqual((m["sonnet"]["n"], m["sonnet"]["ohne_anteil"], m["sonnet"]["pakettypen"], m["sonnet"]["efforts"]),
                         (6, 0.67, {"normal": 5, "test-schreiben": 1}, {"medium": 5, "high": 1}))

    def test_leer(self):
        self.assertEqual(tokens_eignung.werte(None, None, []), {"zeilen": [], "modelle": [], "min_n": eignung.MIN_N, "n": 0})

    def test_nur_werte_keine_texte(self):
        w = tokens_eignung.werte(None, None, [zeile("haiku/low", True, 0.2)])
        for z in w["zeilen"] + w["modelle"]:
            for k, v in z.items():
                if k not in ("modell", "pakettyp"):
                    self.assertNotIsInstance(v, str, k)


class AusDerDatenbank(unittest.TestCase):
    con: Any
    pid: Any
    setUp = te.Empfehlung.setUp

    def test_p_paket_aus_den_ereignissen(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket", "TL")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET groesse = 'S', art = 'text' WHERE id = ?", (aid,))
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p", modell="claude-sonnet-5-5", effort="medium")
        with db.schreiben(self.con):
            for art, text in (("paket_entscheidung", {"zeile": "E7", "code": "grün"}), ("kosten", {"usd": 0.4, "dauer_s": 120})):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=art, aufgabe_id=aid,
                             text=json.dumps(text))
        z = hole(self, tokens_eignung.werte(self.con, self.pid), "sonnet", "normal")
        self.assertEqual((z["n"], z["ohne_anteil"], z["kosten_median"], z["dauer_median_s"], z["efforts"]),
                         (1, 1.0, 0.4, 120.0, {"medium": 1}))


if __name__ == "__main__":
    unittest.main()
