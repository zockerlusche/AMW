"""A2333 (Nachtrag A2323, Marcel 30.11. 15:26): Die Kosten-Notiz eines p-Laufs nennt den tatsächlichen Motor („p cli …“/„p sdk …“),
und amw messung --p zeigt Kosten und Anteil sofort grün (E7) je Motor nebeneinander. Alte Notizen („claude -p …“) zählen als cli."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import unittest

from amw import arbeiter, arbeitspaket, cli, db, kern, messung
from tests import gleich_schalter
from tests.test_planer import Grund


class Motor(Grund):
    def paket(self, motor=None):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket", "CC1")
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p", **({"motor": motor} if motor else {}))
        return aid

    def lauf(self, aid, usd=None, sitzung="s1"):
        """Wie nach arbeiter.laufen: mit Ergebnis-Ereignis (Kosten) oder ohne (Lücke)."""
        r = {"ergebnis": {"total_cost_usd": usd, "num_turns": 3, "session_id": sitzung} if usd is not None else None, "sitzung": sitzung}
        arbeiter.nachbereiten(self.con, self.pid, aid, r)

    def entscheidung(self, aid, zeile):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="paket_entscheidung",
                         aufgabe_id=aid, text=json.dumps({"zeile": zeile, "code": "x"}))

    def notizen(self, aid):
        return [e.get("notiz") for e in messung.erfasst(self.con, self.pid, aid)]

    def test_notiz_nennt_den_motor(self):
        a_cli, a_sdk = self.paket(), self.paket("sdk")
        self.lauf(a_cli, 1.0, "s-cli")
        self.lauf(a_sdk, 0.5, "s-sdk")
        self.lauf(a_sdk)
        self.assertEqual(self.notizen(a_cli), ["p cli Platz-Lauf s-cli"])
        self.assertEqual(self.notizen(a_sdk), ["p sdk Platz-Lauf s-sdk", "p sdk ohne Ergebnis-Ereignis"])
        gleich_schalter.sdk_python(self.con, self.pid)   # A3021: Vorgabe sdk gilt mit sdk_python (sonst cli)
        a_vorgabe = self.paket()
        self.lauf(a_vorgabe, 2.0, "s-v")
        self.assertEqual(self.notizen(a_vorgabe), ["p sdk Platz-Lauf s-v"])

    def test_motor_aus_notiz(self):
        for notiz, motor in (("p sdk Platz-Lauf s", "sdk"), ("p cli ohne Ergebnis-Ereignis", "cli"), ("claude -p Platz-Lauf s", "cli"),
                             ("claude -p ohne Ergebnis-Ereignis", "cli"), (None, None), ("von Hand", None)):
            with self.subTest(notiz=notiz):
                self.assertEqual(messung.motor_aus_notiz(notiz), motor)

    def test_p_trennt_die_motoren(self):
        a1, a2, a3, a4, a5 = self.paket(), self.paket(), self.paket("sdk"), self.paket("sdk"), self.paket()
        self.lauf(a1, 1.0)
        self.entscheidung(a1, "E7")                                                    # cli sofort grün
        messung.erfassen(self.con, self.pid, "AMW", a2, usd=3.0, notiz="claude -p Platz-Lauf alt")   # alte Notiz → cli
        self.entscheidung(a2, "E4")
        self.lauf(a3, 0.5)
        self.entscheidung(a3, "E7")
        self.lauf(a4)                                                                  # sdk ohne Kostenangabe, danach E5
        self.entscheidung(a4, "E5")
        messung.erfassen(self.con, self.pid, "AMW", a5, usd=9.0)                       # von Hand erfasst: kein p-Lauf
        self.entscheidung(a1, "E4")                                                    # spätere Entscheidung zählt nicht
        m = messung.p_quote(self.con, self.pid)["motoren"]
        self.assertEqual({k: (w["laeufe"], w["n"], w["median"], w["unbekannt"], w["sofort_gruen"], w["anteil_gruen"]) for k, w in m.items()},
                         {"cli": (2, 2, 2.0, 0, 1, 0.5), "sdk": (2, 1, 0.5, 1, 1, 0.5)})
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = cli.main(["--projekt", "Produkt", "--von", "TL", "messung", "--p"])
        self.assertEqual(rc or 0, 0)
        text = aus.getvalue()
        self.assertIn("p-Läufe cli: Median 2.00 $/Lauf · n = 2 · sofort grün (E7) 1 von 2 (50 %)", text)
        self.assertIn("p-Läufe sdk: Median 0.50 $/Lauf · n = 1 · 1 ohne Kostenangabe · sofort grün (E7) 1 von 2 (50 %)", text)

    def test_ohne_p_laeufe_ein_strich(self):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            cli.main(["--projekt", "Produkt", "--von", "TL", "messung", "--p"])
        self.assertIn("p-Läufe cli: –", aus.getvalue())
        self.assertIn("p-Läufe sdk: –", aus.getvalue())


if __name__ == "__main__":
    unittest.main()
