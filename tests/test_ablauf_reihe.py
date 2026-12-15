"""A2956 (Marcels Hinweis 13.12., Punkte 1, 3, 4 – KR28): die Ablauf-Reihe richtig rechnen.
1. Konflikte in der Zone „offen“ löst die AMW selbst (Abhängigkeit, gleicher Bereich, gleicher Agent in einer Zeile, nie gleichzeitig,
   gleiche Ressource, zu viele Headless) – sie ordnet um oder legt Pakete nacheinander; die Prüfung der Ansicht meldet danach nichts mehr.
   Was sich nicht lösen lässt, steht mit welcher und warum in „konflikte“.
2. Pakete aus nicht gestarteten Meilensteinen: Zustand „nicht_gestartet“, keine Uhrzeit; Verteilen/Disponent (Reihenfolge) unverändert.
3. Aufgaben ohne Agentenarbeit (Aufgabenart „Erledigung“): nicht als Agentenarbeit mit Zeiten in der Reihe, sondern in der eigenen Gruppe
   „ohne_agentenarbeit“ ohne Zeiten; sie belegen ihren Agenten nicht."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import unittest

from amw import ablauf_api, arbeitspaket, db, haltepunkte, kern, planung, reihenfolge, verteilen, zeitplan
from tests.test_eingriff_verschieben import MENSCH, Grund

JETZT = datetime.datetime(2026, 12, 13, 10, 0, tzinfo=datetime.timezone.utc)
UM_JETZT = "2026-12-13T10:00:00Z"


class Reihe(Grund):
    def ansicht(self):
        return ablauf_api.ansicht(self.con, self.pid, jetzt=JETZT)

    def zeilen(self, d=None):
        return [[c["aid"] for c in z] for z in (d or self.ansicht())["offen"]]

    def rot(self, d):
        """Die Prüfung der Seite (pruefen) über die Zeilen der Ansicht – nach A2956 immer leer, solange sich alles lösen ließ."""
        return ablauf_api.pruefen(self.zeilen(d), {c["aid"]: c for z in d["offen"] for c in z}, d["kopf"]["plaetze"])

    def ordnung(self, zeilen):
        """Eine von Hand gespeicherte Ordnung, wie sie in der Datenbank steht (z. B. aus der Zeit vor einer neuen Abhängigkeit)."""
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=MENSCH, art=reihenfolge.ORDNUNG,
                         text=json.dumps({"zeilen": zeilen}))

    def bereich(self, aid, text):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET dateibereich = ? WHERE id = ?", (text, aid))

    def plan(self):
        return {x["aid"]: x for x in zeitplan.berechnen(self.con, self.pid, jetzt=JETZT)["pakete"]}


class Konflikte(Reihe):
    def test_gleicher_bereich_nacheinander(self):
        a, b = self.paket("A", agent="CC1"), self.paket("B", agent="CC2")
        self.bereich(a, "amw/x.py")
        self.bereich(b, "AMW/x.py, web/")
        self.assertEqual(self.plan()[a]["start_utc"], self.plan()[b]["start_utc"])                 # der Zeitplan legt sie zusammen
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[a], [b]])
        self.assertEqual((self.rot(d), d["konflikte"]), ({}, []))
        c = {c["aid"]: c for z in d["offen"] for c in z}
        self.assertEqual(c[b]["start_utc"], c[a]["ende_utc"])                                     # nacheinander: B beginnt, wenn A endet

    def test_gleicher_agent_in_einer_zeile_der_handordnung(self):
        a, b, c = self.paket("A"), self.paket("B"), self.paket("C", agent="CC2")
        self.ordnung([[a, b, c]])
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[a, c], [b]])
        self.assertEqual((self.rot(d), d["konflikte"]), ({}, []))

    def test_nie_gleichzeitig_und_gleiche_ressource(self):
        a, b = self.paket("A", agent="CC1"), self.paket("B", agent="CC2")
        x, y = self.paket("X", agent=None), self.paket("Y", agent=None)
        arbeitspaket.setzen(self.con, self.pid, "TL", b, nie_gleichzeitig=[a])
        arbeitspaket.setzen(self.con, self.pid, "TL", x, gleiche_ressource="GPU")
        arbeitspaket.setzen(self.con, self.pid, "TL", y, gleiche_ressource=" gpu ")
        self.ordnung([[a, b, x, y]])
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[a, x], [b, y]])
        self.assertEqual((self.rot(d), d["konflikte"]), ({}, []))

    def test_verletzte_abhaengigkeit_wird_umgeordnet(self):
        a = self.paket("A", agent="CC1")
        b = self.paket("B", agent="CC2", nach=[a])
        c = self.paket("C", agent="CC2")
        self.ordnung([[b, c], [a]])
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[c], [a], [b]])                                         # B rückt hinter A, sonst bleibt die Folge
        self.assertEqual((self.rot(d), d["konflikte"]), ({}, []))
        gespeichert = reihenfolge.ordnung(self.con, self.pid)
        self.assertIsNotNone(gespeichert)
        assert gespeichert is not None
        self.assertEqual(gespeichert["zeilen"], [[b, c], [a]])                                    # gespeichert bleibt, was gespeichert ist

    def test_zu_viele_headless_in_einer_zeile(self):
        a, b, c = self.p_paket("A"), self.p_paket("B"), self.p_paket("C")
        self.ordnung([[a, b, c]])
        d = self.ansicht()
        self.assertEqual(d["kopf"]["plaetze"], 0)                                                 # kein Platz: höchstens einer je Zeile
        self.assertEqual(self.zeilen(d), [[a], [b], [c]])
        self.assertEqual(self.rot(d), {})

    def test_kreis_bleibt_als_konflikt_mit_welcher_und_warum(self):
        a, b = self.paket("A"), self.paket("B", agent="CC2")
        with db.schreiben(self.con):                                         # ein Kreis, wie ihn nur eine alte Sicherung kennt
            self.con.execute("INSERT INTO abhaengigkeit (vor, nach, art) VALUES (?, ?, 'FS'), (?, ?, 'FS')", (a, b, b, a))
        d = self.ansicht()
        self.assertEqual(len(d["konflikte"]), 1, d["konflikte"])
        k = d["konflikte"][0]
        anderer = b if k["aid"] == a else a
        self.assertEqual(k, {"aid": k["aid"], "code": "vor", "werte": {"a": anderer},
                             "grund": f"wartet auf A{anderer} – steht nicht davor"})
        self.assertEqual(self.rot(d), {k["aid"]: [["vor", {"a": anderer}]]})                   # dieselbe Aussage wie die Prüfung

    def test_ohne_konflikt_bleibt_alles_wie_es_war(self):
        a, b = self.paket("A", agent="CC1"), self.paket("B", agent="CC2")
        c = self.paket("C", agent="CC1", nach=[a])
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[a, b], [c]])
        self.assertEqual(d["konflikte"], [])


class Aufloesen(unittest.TestCase):
    """aufloesen ohne Datenbank: Folge bleibt, neue Zeilen nur hinter dem, was schon steht."""
    def chips(self, **mehr):
        basis = {1: {"agent": "CC1"}, 2: {"agent": "CC1"}, 3: {"agent": "CC2"}, 4: {"agent": "CC2", "nach": [1]}}
        return {k: {"aid": k, "art": "fenster", **v, **mehr.get(f"a{k}", {})} for k, v in basis.items()}

    def test_folge_und_neue_zeilen(self):
        c = self.chips()
        neu, rest = ablauf_api.aufloesen([[c[1], c[2], c[3]], [c[4]]], 1)
        self.assertEqual(([[x["aid"] for x in z] for z in neu], rest), ([[1, 3], [2], [4]], {}))

    def test_vorgaenger_hinten_rueckt_vor(self):
        c = self.chips()
        neu, rest = ablauf_api.aufloesen([[c[4]], [c[2]], [c[1]]], 1)
        self.assertEqual(([[x["aid"] for x in z] for z in neu], rest), ([[2], [1], [4]], {}))

    def test_kreis_als_rest(self):
        c = self.chips(a1={"nach": [4]})
        neu, rest = ablauf_api.aufloesen([[c[1], c[4]]], 1)
        self.assertEqual(rest, {1: [["vor", {"a": 4}]]})
        self.assertEqual(sorted(x["aid"] for z in neu for x in z), [1, 4])                     # nichts geht verloren


class NichtGestartet(Reihe):
    def setUp(self):
        super().setUp()
        self.b2 = planung.bogen_neu(self.con, self.pid, "TL", "Lieferung 2")              # geplant, nicht gestartet

    def chips(self, d):
        return {c["aid"]: c for z in d["offen"] for c in z}

    def test_ohne_uhrzeit_mit_zustand_hinter_den_zeilen_mit_zeit(self):
        a = self.paket("Aktiv", agent="CC1")
        n = self.paket("Später", agent="CC2", groesse="XL", bogen=self.b2)
        m = self.paket("Später auch", agent="CC2", bogen=self.b2)
        o = self.paket("Ohne Meilenstein", agent="CC1", groesse="S")
        d = self.ansicht()
        zeilen = self.zeilen(d)
        self.assertEqual(zeilen[-2:], [[n], [m]])                                                 # zuletzt; derselbe Agent: nacheinander
        self.assertEqual([x for z in zeilen[:-2] for x in z], [a, o])
        c = self.chips(d)
        self.assertEqual({k: (c[k]["zustand"], c[k]["start_utc"], c[k]["ende_utc"]) for k in (n, m)},
                         {n: (zeitplan.NICHT_GESTARTET, None, None), m: (zeitplan.NICHT_GESTARTET, None, None)})
        self.assertTrue(c[a]["start_utc"] and c[o]["start_utc"])
        self.assertNotEqual(c[a]["zustand"], zeitplan.NICHT_GESTARTET)
        self.assertEqual((self.rot(d), d["konflikte"]), ({}, []))

    def test_verteilen_disponent_und_zeitplan_unveraendert(self):
        self.paket("Aktiv", agent="CC1")
        n = self.paket("Später", agent="CC2", bogen=self.b2)
        z = {x["aid"]: x for x in reihenfolge.berechnen(self.con, self.pid)}                     # die Grundlage für Verteilen und Disponent
        self.assertIn(z[n]["zustand"], ("startklar", "wartet"))
        p = self.plan()[n]
        self.assertEqual((p["start_utc"], p["nicht_gestartet"]), (UM_JETZT, True))               # der Zeitplan rechnet weiter, kennzeichnet nur
        planung.bogen_status(self.con, self.pid, "TL", self.b2, "aktiv")
        c = self.chips(self.ansicht())[n]
        self.assertEqual((c["start_utc"], c["zustand"]), (UM_JETZT, "startklar"))              # gestartet: wieder mit Uhrzeit

    def test_laufendes_aus_nicht_gestartetem_meilenstein_laeuft(self):
        n = self.paket("Schon angefangen", agent="CC2", bogen=self.b2)
        kern.aufgabe_status(self.con, self.pid, "CC2", n, "start")
        d = self.ansicht()
        self.assertEqual(([c["aid"] for c in d["laeuft"]], self.zeilen(d)), ([n], []))
        self.assertTrue(d["laeuft"][0]["start_utc"])


class OhneAgentenarbeit(Reihe):
    def erledigung(self, titel, **k):
        aid = self.paket(titel, **k)
        kern.merkmal_setzen(self.con, self.pid, "TL", aid, erledigung=True)                      # Aufgabenart „Erledigung“ (nur gelesen)
        return aid

    def test_eigene_gruppe_ohne_zeiten(self):
        e = self.erledigung("Merkposten", groesse="XL")
        a = self.paket("Arbeit", agent="CC1")
        z = self.plan()
        self.assertEqual((z[e]["gruppe"], z[a]["gruppe"]), (zeitplan.OHNE_ARBEIT, None))
        self.assertEqual(z[a]["start_utc"], UM_JETZT)                                             # belegt CC1 nicht
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[a]])
        self.assertNotIn(e, [c["aid"] for c in d["laeuft"]])
        self.assertEqual([(c["aid"], c["start_utc"], c["ende_utc"], c["dauer_min"]) for c in d["ohne_agentenarbeit"]], [(e, None, None, None)])
        self.assertEqual(d["ohne_agentenarbeit"][0]["titel"], "Merkposten")

    def test_auch_wenn_sie_laeuft(self):
        e = self.erledigung("Interaktiv mit Marcel")
        kern.aufgabe_status(self.con, self.pid, "CC1", e, "start")
        d = self.ansicht()
        self.assertEqual(([c["aid"] for c in d["laeuft"]], self.zeilen(d)), ([], []))
        self.assertEqual([c["aid"] for c in d["ohne_agentenarbeit"]], [e])

    def test_ohne_merkmal_bleibt_es_agentenarbeit(self):
        a = self.paket("Arbeit")
        kern.merkmal_setzen(self.con, self.pid, "TL", a, erledigung=False)
        d = self.ansicht()
        self.assertEqual((self.zeilen(d), d["ohne_agentenarbeit"]), ([[a]], []))


class HaltepunktWeg(OhneAgentenarbeit):
    """A3007 (M28 Nacharbeit): der Weg der Haltepunkte (verteilen.haltepunkt_weg) steht auf denselben Zeilen wie die Zone „offen“ der
    Ansicht – Handordnung und aufloesen eingerechnet, Laufendes als Zeile 0 (A2675), ohne Aufgaben ohne Agentenarbeit."""
    def setzen(self, nach, art):
        with db.schreiben(self.con):
            return haltepunkte.setzen(self.con, self.pid, verteilen.haltepunkt_weg(self.con, self.pid), nach, art, MENSCH)["id"]

    def test_stopp_hinter_der_zeile_wie_die_ansicht(self):
        """(1) Die Handordnung legt A2 und A3 in eine Zeile, die der Zeitplan trennt – ein Stopp für alle hinter der Zeile mit A2 hält
        A3 nicht (Marcel sieht A3 in derselben Zeile)."""
        a1 = self.paket("Erst CC2", agent="CC2", rang=1)
        a2 = self.paket("CC1", agent="CC1", rang=2)
        a3 = self.paket("Dann CC2", agent="CC2", rang=3)
        self.assertEqual(self.zeilen(), [[a1, a2], [a3]])                                   # der Zeitplan trennt A2 und A3
        ablauf_api.ordnung_speichern(self.con, self.pid, [[a1], [a2, a3]], MENSCH)
        self.assertEqual(self.zeilen(), [[a1], [a2, a3]])                                   # die Ansicht zeigt sie in einer Zeile
        self.setzen({"zeile": f"A{a2}"}, "stopp")
        self.assertIsNone(verteilen.haltepunkt_grund(self.con, self.pid, a3))
        self.assertIsNone(verteilen.haltepunkt_grund(self.con, self.pid, a2))

    def test_am_ende_ohne_erledigungen(self):
        """(2) Ein Backup am Ende ist erreicht, sobald alle Pakete fertig sind – eine offene Erledigung (ohne Agentenarbeit) hält es nicht."""
        a = self.paket("Arbeit", agent="CC1")
        e = self.erledigung("Merkposten")
        self.setzen({"ende": True}, "backup")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id = ?", (a,))
        weg = verteilen.haltepunkt_weg(self.con, self.pid)
        self.assertNotIn(e, [p for z in weg for p in z["pakete"]])
        zustand = haltepunkte.zustaende(weg, haltepunkte.lesen(self.con, self.pid), {a})[0]["zustand"]
        self.assertEqual(zustand, haltepunkte.ERREICHT)

    def test_laufendes_bleibt_zeile_0(self):
        a = self.paket("Baut", agent="CC1")
        b = self.paket("Wartet", agent="CC2")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "start")
        weg = verteilen.haltepunkt_weg(self.con, self.pid)
        self.assertEqual(weg[0], {"zeile": 0, "pakete": [a]})
        self.assertEqual([z["pakete"] for z in weg[1:]], self.zeilen())
        self.assertIn(b, weg[1]["pakete"])


if __name__ == "__main__":
    unittest.main()
