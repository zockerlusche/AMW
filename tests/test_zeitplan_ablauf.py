"""A2558: zeitplan.berechnen legt Pakete mit „nie gleichzeitig“ oder derselben „gleichen Ressource“ nacheinander (dieselbe Regel wie
Verteilen/Disponent) und liefert Zeilen für den Ablauf – Pakete mit gleicher geplanter Startminute – mit der Stufe je Paket.
Feste Uhr, Dauer nach Vorgabe (S 1 h, M 3 h)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import arbeitspaket as ap, zeitplan
from tests.test_zeitplan import Grund, um


class NieGleichzeitigUndRessource(Grund):
    def test_ohne_regel_gleichzeitig(self):
        a = self.paket("eins")
        b = self.paket("zwei")
        z = self.plan()
        self.assertEqual((z[a]["start_utc"], z[b]["start_utc"]), (um(0), um(0)))
        self.assertEqual(z[a]["gleichzeitig"], [b])

    def test_nie_gleichzeitig_in_einer_liste_reicht(self):
        a = self.paket("eins")
        b = self.paket("zwei")
        ap.setzen(self.con, self.pid, "TL", b, nie_gleichzeitig=[a])       # nur in der Liste von B – gilt für beide
        z = self.plan()
        self.assertEqual((z[a]["start_utc"], z[a]["ende_utc"]), (um(0), um(60)))
        self.assertEqual(z[b]["start_utc"], um(60))
        self.assertEqual((z[a]["gleichzeitig"], z[b]["gleichzeitig"]), ([], []))

    def test_nie_gleichzeitig_andersherum(self):
        a = self.paket("eins")
        b = self.paket("zwei")
        ap.setzen(self.con, self.pid, "TL", a, nie_gleichzeitig=[b])
        z = self.plan()
        self.assertEqual({z[a]["start_utc"], z[b]["start_utc"]}, {um(0), um(60)})

    def test_gleiche_ressource_ohne_gross_klein(self):
        a = self.paket("eins", "CC1")
        b = self.paket("zwei", "CC2", groesse="M")
        c = self.paket("drei")
        ap.setzen(self.con, self.pid, "TL", a, gleiche_ressource="GPU")
        ap.setzen(self.con, self.pid, "TL", b, gleiche_ressource=" gpu ")
        ap.setzen(self.con, self.pid, "TL", c, gleiche_ressource="Bildschirm")
        z = self.plan()
        starts = sorted([(z[a]["start_utc"], a), (z[b]["start_utc"], b)])
        erst, dann = starts[0][1], starts[1][1]
        self.assertEqual(z[erst]["start_utc"], um(0))
        self.assertEqual(z[dann]["start_utc"], z[erst]["ende_utc"])        # nacheinander, obwohl verschiedene Agenten
        self.assertEqual(z[c]["start_utc"], um(0))                          # andere Ressource: frei

    def test_laufendes_haelt_auf(self):
        a = self.paket("läuft", "CC1", laeuft_seit=20)                     # S: endet in 40 min
        b = self.paket("wartet", "CC2")
        ap.setzen(self.con, self.pid, "TL", a, nie_gleichzeitig=[b])
        z = self.plan()
        self.assertEqual(z[b]["start_utc"], um(40))

    def test_headless_auf_freiem_platz_wartet_trotzdem(self):
        import json
        import os
        from amw import db
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?",
                             (json.dumps({"platz_wurzel": os.path.join(self.ordner.name, "plaetze"), "plaetze": 2}), self.pid))
        c = self.paket("H1", p=True)
        d = self.paket("H2", p=True)
        ap.setzen(self.con, self.pid, "TL", d, gleiche_ressource="Testdatenbank")
        ap.setzen(self.con, self.pid, "TL", c, gleiche_ressource="testdatenbank")
        z = self.plan()
        self.assertEqual(sorted([z[c]["start_utc"], z[d]["start_utc"]]), [um(0), um(60)])


class Zeilen(Grund):
    def ergebnis(self):
        from tests.test_zeitplan import JETZT
        return zeitplan.berechnen(self.con, self.pid, jetzt=JETZT)

    def test_zeilen_je_startminute_und_stufe(self):
        a = self.paket("läuft", "CC1", laeuft_seit=30)                     # endet um +30
        b = self.paket("danach bei CC1", "CC1")                             # +30
        c = self.paket("frei 1")                                            # 0
        d = self.paket("frei 2")                                            # 0, aber nie mit C → eins von beiden +60
        ap.setzen(self.con, self.pid, "TL", d, nie_gleichzeitig=[c])
        e = self.paket("nach C", nach=[c])
        r = self.ergebnis()
        z = {x["aid"]: x for x in r["pakete"]}
        erst, dann = (c, d) if z[c]["start_utc"] == um(0) else (d, c)
        self.assertEqual(z[e]["start_utc"], z[c]["ende_utc"])
        erwartet = sorted([(um(0), erst), (um(30), b), (um(60), dann), (z[e]["start_utc"], e)])
        je = {}
        for s, x in erwartet:
            je.setdefault(s, []).append(x)
        self.assertEqual([(x["stufe"], x["start_utc"], sorted(x["pakete"])) for x in r["zeilen"]],
                         [(n, s, sorted(xs)) for n, (s, xs) in enumerate(sorted(je.items()), 1)])
        stufe = {x: n for n, (s, xs) in enumerate(sorted(je.items()), 1) for x in xs}
        self.assertEqual({k: z[k]["stufe"] for k in z}, {a: 0, **stufe})
        self.assertEqual((stufe[erst], stufe[b], stufe[dann]), (1, 2, 3))

    def test_mehrere_in_einer_zeile(self):
        a = self.paket("eins", "CC1")
        b = self.paket("zwei", "CC2")
        c = self.paket("drei", "CC1")
        r = self.ergebnis()
        self.assertEqual([sorted(x["pakete"]) for x in r["zeilen"]], [sorted([a, b]), [c]])
        z = {x["aid"]: x for x in r["pakete"]}
        self.assertEqual((z[a]["stufe"], z[b]["stufe"], z[c]["stufe"]), (1, 1, 2))

    def test_leer(self):
        r = self.ergebnis()
        self.assertEqual((r["zeilen"], r["pakete"]), ([], []))

    def test_wartet_auf_letzte_zeile_ohne_zeit(self):
        a = self.paket("eins", "CC1")
        b = self.paket("zwei", "CC2")
        from tests.test_zeitplan import JETZT
        with mock.patch.object(zeitplan, "pause_lage", return_value=(True, None)):
            r = zeitplan.berechnen(self.con, self.pid, jetzt=JETZT)
        self.assertEqual(len(r["zeilen"]), 1)
        self.assertEqual((r["zeilen"][0]["stufe"], r["zeilen"][0]["start_utc"], sorted(r["zeilen"][0]["pakete"])), (1, None, sorted([a, b])))
        self.assertEqual({x["stufe"] for x in r["pakete"]}, {1})


if __name__ == "__main__":
    unittest.main()
