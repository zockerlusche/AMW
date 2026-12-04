"""A2122: rotes Bündel teilen – halbieren, bis das schuldige Paket feststeht. Der Prüfer (Gesamtlauf) ist hier simuliert."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import json
import unittest
from unittest import mock

from amw import buendel, buendel_auslieferung as ba, buendel_teilen as bt, db
from amw.buendel_zusammensetzen import RELEASE_MAIN
from tests.test_a2123_buendel_ohne_agent import BOESE, T1, T2, Grund as AGrund


def paket(nr, **mehr):
    return {"id": nr, "titel": f"Paket {nr}", "art": "p", "zweig": f"paket-A{nr}", "kopf": f"{nr:040x}", "agent": "CC1", "gruende": [], **mehr}


def pakete(n):
    return [paket(nr) for nr in range(1, n + 1)]


class Pruefer:
    """Simulierter Gesamtlauf: rot, wenn eine der schuldigen Mengen ganz dabei ist."""
    def __init__(self, *schuldig, basis_rot=False):
        self.schuldig = [{s} if isinstance(s, int) else set(s) for s in schuldig]
        self.basis_rot = basis_rot
        self.laeufe = []

    def __call__(self, teil):
        ids = [p["id"] for p in teil]
        self.laeufe.append(ids)
        rot = [sorted(s) for s in self.schuldig if s <= set(ids)]
        if self.basis_rot or rot:
            return {"ok": False, "meldung": f"FAILED {rot} in {ids}"}
        return {"ok": True, "meldung": "OK"}


class Grund(unittest.TestCase):
    def ids(self, liste):
        return [p["id"] for p in liste]

    def schuldig(self, r):
        return [b["aufgabe"] for b in r["befunde"]]

    def jedes_genau_einmal(self, reihe, r):
        self.assertEqual(sorted(self.ids(r["frei"]) + self.schuldig(r) + self.ids(r["wartet"])), sorted(self.ids(reihe)), r)


class Schuldiges(Grund):
    def test_jede_stelle_in_jeder_groesse(self):
        for n in range(1, 10):
            for s in range(1, n + 1):
                with self.subTest(n=n, schuldig=s):
                    reihe, pruefer = pakete(n), Pruefer(s)
                    r = bt.teilen(reihe, pruefer)
                    self.assertEqual((r["status"], self.schuldig(r), r["wartet"]), (bt.GETEILT, [s], []))
                    self.assertEqual(self.ids(r["frei"]), [x for x in range(1, n + 1) if x != s])
                    self.assertEqual([x["pakete"] for x in r["laeufe"]], pruefer.laeufe)

    def test_halbiert_statt_einzeln(self):
        for s in range(1, 33):
            pruefer = Pruefer(s)
            bt.teilen(pakete(32), pruefer)
            self.assertLessEqual(len(pruefer.laeufe), 5 + 2, s)              # log2(32) + Probe (main oder Wiederholung) + Rest

    def test_erster_lauf_ist_die_haelfte(self):
        pruefer = Pruefer(6)
        bt.teilen(pakete(8), pruefer)
        self.assertEqual(pruefer.laeufe[0], [1, 2, 3, 4])                    # das Ganze ist schon rot gelaufen

    def test_befund_nennt_paket_und_meldung_seines_laufs(self):
        r = bt.teilen(pakete(4), Pruefer(3))
        self.assertEqual(r["befunde"], [{"aufgabe": 3, "titel": "Paket 3", "art": "p", "zweig": "paket-A3", "kopf": f"{3:040x}",
                                         "agent": "CC1", "meldung": "FAILED [[3]] in [1, 2, 3]", "nach": [1, 2], "lead_liest": False}])

    def test_befund_auch_mit_kargem_paket(self):
        f = bt.teilen([{"id": 1, "gruende": []}], Pruefer(1))["befunde"][0]
        self.assertEqual((f["aufgabe"], f["titel"], f["agent"]), (1, None, None))

    def test_meldung_fehlt(self):
        r = bt.teilen(pakete(1), lambda teil: {"ok": not teil})
        self.assertIn("ohne Meldung", r["befunde"][0]["meldung"])


class Mehrere(Grund):
    def test_alle_paare(self):
        for a in range(1, 7):
            for b in range(a + 1, 7):
                with self.subTest(a=a, b=b):
                    reihe = pakete(6)
                    r = bt.teilen(reihe, Pruefer(a, b))
                    self.assertEqual((r["status"], self.schuldig(r)), (bt.GETEILT, [a, b]))
                    self.jedes_genau_einmal(reihe, r)

    def test_alle_schuldig(self):
        r = bt.teilen(pakete(4), Pruefer(1, 2, 3, 4))
        self.assertEqual((r["status"], self.schuldig(r), r["frei"], r["freigabe"]), (bt.GETEILT, [1, 2, 3, 4], [], None))

    def test_nur_zusammen_rot_trifft_das_spaetere(self):
        r = bt.teilen(pakete(6), Pruefer((2, 5)))                            # jede Hälfte für sich wäre grün
        self.assertEqual((self.schuldig(r), self.ids(r["frei"])), ([5], [1, 2, 3, 4, 6]))
        self.assertIn(2, r["befunde"][0]["nach"])

    def test_die_freigegebene_menge_ist_genau_so_gelaufen(self):
        for schuldig in ((1,), (4,), (8,), (1, 8), (3, 4), ((1, 2), 5), ((2, 7), (3, 6)), (2, 4, 6, 8)):
            with self.subTest(schuldig=schuldig):
                r = bt.teilen(pakete(8), Pruefer(*schuldig))
                self.assertEqual(r["status"], bt.GETEILT)
                self.assertIn({"pakete": self.ids(r["frei"]), "ok": True}, [{k: x[k] for k in ("pakete", "ok")} for x in r["laeufe"]])


class Abhaengigkeit(Grund):
    def test_nachfolger_des_schuldigen_warten_auch_mittelbar(self):
        reihe, pruefer = pakete(6), Pruefer(2)
        r = bt.teilen(reihe, pruefer, vor={4: [2], 6: [4], 5: [1]})
        self.assertEqual((self.schuldig(r), self.ids(r["frei"]), self.ids(r["wartet"])), ([2], [1, 3, 5], [4, 6]))
        self.assertIn("A2", r["wartet"][0]["grund"])
        self.assertIn("A4", r["wartet"][1]["grund"])

    def test_nie_ein_lauf_ohne_den_vorgaenger(self):
        vor = {3: [1], 4: [2], 5: [4], 7: [3], 8: [5]}
        for s in range(1, 9):
            pruefer = Pruefer(s)
            bt.teilen(pakete(8), pruefer, vor=vor)
            for lauf in pruefer.laeufe:
                self.assertEqual(lauf, sorted(lauf))                         # Reihenfolge des Bündels
                for p in lauf:
                    self.assertLessEqual(set(vor.get(p, ())), set(lauf), (s, lauf))

    def test_vorgaenger_ausserhalb_zaehlt_nicht(self):
        r = bt.teilen(pakete(3), Pruefer(1), vor={2: [99]})
        self.assertEqual(self.ids(r["frei"]), [2, 3])


class LeadLiest(Grund):
    KETTE = [(RELEASE_MAIN, "Release-Kette: amw/auslieferung.py")]

    def test_gruenes_paket_der_kette_ist_markiert_und_der_lead_gibt_frei(self):
        reihe = pakete(4)
        reihe[0]["gruende"] = self.KETTE
        r = bt.teilen(reihe, Pruefer(3))
        self.assertEqual([(p["id"], p["lead_liest"]) for p in r["frei"]], [(1, True), (2, False), (4, False)])
        self.assertEqual(r["freigabe"], "Lead")
        self.assertEqual(r["lead_liest"], [{"aufgabe": 1, "gruende": self.KETTE}])

    def test_ohne_kette_gibt_die_amw_frei(self):
        r = bt.teilen(pakete(4), Pruefer(3))
        self.assertEqual((r["freigabe"], r["lead_liest"]), ("AMW", []))

    def test_schuldiges_paket_der_kette_ist_markiert_haelt_den_rest_aber_nicht_auf(self):
        reihe = pakete(4)
        reihe[2]["gruende"] = self.KETTE
        r = bt.teilen(reihe, Pruefer(3))
        self.assertTrue(r["befunde"][0]["lead_liest"])
        self.assertEqual((r["freigabe"], [x["aufgabe"] for x in r["lead_liest"]]), ("AMW", [3]))

    def test_wartendes_paket_der_kette_ist_markiert(self):
        reihe = pakete(3)
        reihe[2]["gruende"] = self.KETTE
        r = bt.teilen(reihe, Pruefer(1), vor={3: [1]})
        self.assertEqual([(p["id"], p["lead_liest"]) for p in r["wartet"]], [(3, True)])

    def test_andere_regel_markiert_nicht(self):
        reihe = pakete(2)
        reihe[0]["gruende"] = [("g12", "löscht")]
        self.assertEqual(bt.teilen(reihe, Pruefer(2))["lead_liest"], [])

    def test_ohne_einordnung_liest_der_lead(self):
        for nicht in ({"gruende": None}, {"gruende": [("einordnung", "nicht möglich: kaputt")]}):
            r = bt.teilen([paket(1, **nicht), paket(2)], Pruefer(2))
            self.assertEqual(([x["aufgabe"] for x in r["lead_liest"]], r["freigabe"]), ([1], "Lead"))
        ohne = paket(1)
        del ohne["gruende"]
        self.assertEqual(bt.teilen([ohne, paket(2)], Pruefer(2))["freigabe"], "Lead")


class NieFalschBeschuldigt(Grund):
    def nichts_frei(self, reihe, r, status):
        self.assertEqual((r["status"], r["frei"], r["freigabe"]), (status, [], None))
        self.jedes_genau_einmal(reihe, r)
        self.assertTrue(r["meldung"])
        for p in r["wartet"]:
            self.assertTrue(p["grund"])

    def test_main_selbst_rot(self):
        reihe = pakete(5)
        r = bt.teilen(reihe, Pruefer(basis_rot=True))
        self.nichts_frei(reihe, r, bt.BASIS_ROT)
        self.assertEqual(r["befunde"], [])
        self.assertIn([], [x["pakete"] for x in r["laeufe"]])

    def test_main_wird_hoechstens_einmal_geprueft(self):
        pruefer = Pruefer(1, 2, 3)
        bt.teilen(pakete(3), pruefer)
        self.assertEqual(pruefer.laeufe.count([]), 1)

    def test_rot_laesst_sich_nicht_wiederholen(self):
        for n in (1, 2, 5, 8):                                               # sonst träfe es immer das letzte Paket
            reihe = pakete(n)
            r = bt.teilen(reihe, Pruefer())
            self.nichts_frei(reihe, r, bt.WACKELIG)
            self.assertEqual(r["befunde"], [])

    def test_lauf_ohne_ergebnis_haelt_an(self):
        for antwort in ({"ok": None, "meldung": "abgebrochen"}, None, True, {}, {"ok": 1}, {"ok": "gruen"}, "rot"):
            with self.subTest(antwort=antwort):
                reihe, laeufe = pakete(4), []

                def pruefer(teil):
                    laeufe.append(teil)
                    return antwort
                r = bt.teilen(reihe, pruefer)
                self.nichts_frei(reihe, r, bt.UNKLAR)
                self.assertEqual((r["befunde"], len(laeufe)), ([], 1))

    def test_fehler_im_pruefer_haelt_an(self):
        def pruefer(teil):
            raise OSError("Platte voll")
        reihe = pakete(4)
        r = bt.teilen(reihe, pruefer)
        self.nichts_frei(reihe, r, bt.UNKLAR)
        self.assertIn("Platte voll", r["meldung"])

    def test_fester_befund_bleibt_bei_spaeterem_abbruch(self):
        echt = Pruefer(2)

        def pruefer(teil):
            if [p["id"] for p in teil] == [1, 3, 4]:                         # der letzte Lauf: alles ohne das schuldige
                return {"ok": None, "meldung": "weg"}
            return echt(teil)
        reihe = pakete(4)
        r = bt.teilen(reihe, pruefer)
        self.nichts_frei(reihe, r, bt.UNKLAR)
        self.assertEqual(self.schuldig(r), [2])

    def test_abbruch_des_menschen_geht_durch(self):
        def pruefer(teil):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            bt.teilen(pakete(2), pruefer)


class Eingaben(Grund):
    def test_unsinn_wird_abgewiesen_ohne_lauf(self):
        for reihe, vor in (([], {}), ([paket(1), paket(1)], {}), (pakete(2), {1: [2]}), (pakete(2), {1: [1]})):
            pruefer = Pruefer(1)
            with self.subTest(reihe=reihe, vor=vor), self.assertRaises(ValueError):
                bt.teilen(reihe, pruefer, vor=vor)
            self.assertEqual(pruefer.laeufe, [])

    def test_rein_die_eingaben_bleiben(self):
        reihe, vor = pakete(5), {4: [2]}
        vorher = copy.deepcopy((reihe, vor))

        def pruefer(teil):
            ok = all(p["id"] != 2 for p in teil)
            for p in teil:
                p["id"] = 0                                                  # ein Prüfer, der seine Liste verändert
            teil.clear()
            return {"ok": ok, "meldung": "x"}
        r = bt.teilen(reihe, pruefer, vor=vor)
        self.assertEqual((reihe, vor), vorher)
        self.assertEqual((self.schuldig(r), self.ids(r["frei"])), ([2], [1, 3, 5]))

    def test_generator(self):
        self.assertEqual(self.schuldig(bt.teilen((p for p in pakete(3)), Pruefer(3))), [3])


class Rot:
    """A2377: Gesamtlauf, der seine roten Module nennt – rot, wenn ein schuldiges Paket dabei ist; je schuldigem sein Modul."""
    def __init__(self, module, basis_rot=False):
        self.module, self.basis_rot, self.laeufe = dict(module), basis_rot, []

    def __call__(self, teil):
        ids = [p["id"] for p in teil]
        self.laeufe.append(ids)
        rot = sorted(m for i, m in self.module.items() if i in ids) + (["test_basis"] if self.basis_rot else [])
        return {"ok": not rot, "meldung": f"rot {rot}" if rot else "OK", "rot": rot}


BERUEHRT = {1: ["test_a"], 2: ["test_b"], 3: ["test_c"], 4: ["test_d"]}


class GruppeAufloesen(Grund):
    """A2377 (Bündel 1.213.0, 02.12.): gemeinsame Dateien machten alles zu einer Gruppe – das Teilen rechnete die rote Menge noch einmal."""
    def teilen(self, n, pruefer, zusammen, rot, beruehrt=BERUEHRT, **mehr):
        return bt.teilen(pakete(n), pruefer, zusammen=zusammen, rot={"meldung": "L1 rot", "module": rot}, beruehrt=beruehrt, **mehr)

    def nie_doppelt(self, n, pruefer):
        self.assertNotIn(list(range(1, n + 1)), pruefer.laeufe)                     # die rote Menge läuft nicht noch einmal
        self.assertEqual(len(pruefer.laeufe), len({tuple(x) for x in pruefer.laeufe}), pruefer.laeufe)

    def test_rotes_modul_gehoert_zu_c(self):
        """Test zuerst (Auftrag): A,B,C mit Paaren (A,B),(C,B), rotes Modul gehört zu C → kein Lauf über A+B+C, Befund an C, A+B neu."""
        p = Rot({3: "test_c"})
        r = self.teilen(3, p, [(1, 2), (3, 2)], ["test_c"])
        self.assertEqual(p.laeufe, [[1, 2]])
        self.assertEqual((r["status"], self.schuldig(r), self.ids(r["frei"])), (bt.GETEILT, [3], [1, 2]))
        self.assertEqual(r["befunde"][0]["zuordnung"], ["test_c"])
        self.assertIn("A3", r["befunde"][0]["meldung"])

    def test_ohne_zuordnung_je_einmal_ohne_einen_kandidaten(self):
        """Eine Gruppe ohne zuordenbares rotes Modul → Läufe ohne je einen Kandidaten (spätere zuerst), keiner über die volle Menge."""
        for schuld in (1, 2, 3):
            with self.subTest(schuld=schuld):
                p = Rot({schuld: "test_x"})
                r = self.teilen(3, p, [(1, 2), (3, 2)], ["test_x"])
                self.nie_doppelt(3, p)
                self.assertEqual(p.laeufe, [[1, 2], [1, 3], [2, 3]][:4 - schuld])
                self.assertEqual((r["status"], self.schuldig(r)), (bt.GETEILT, [schuld]))
                self.assertEqual(self.ids(r["frei"]), [i for i in (1, 2, 3) if i != schuld])
                self.assertNotIn("zuordnung", r["befunde"][0])

    def test_zwei_pakete_mit_allen_roten_modulen_sind_kandidaten(self):
        p = Rot({2: "test_a"})
        r = self.teilen(3, p, [(1, 2), (3, 2)], ["test_a"], beruehrt={1: ["test_a"], 2: ["test_a", "test_b"], 3: ["test_c"]})
        self.assertEqual(p.laeufe, [[1, 3]])                                         # 3 hat keines, 2 vor 1 (später)
        self.assertEqual(self.schuldig(r), [2])

    def test_paket_ohne_angabe_beruehrt_alles(self):
        p = Rot({3: "test_c"})
        r = self.teilen(3, p, [(1, 2), (3, 2)], ["test_c"], beruehrt={1: ["test_a"], 3: ["test_c"]})
        self.assertEqual(p.laeufe, [[1, 2]])                                         # 2 und 3 Kandidaten, 3 zuerst – ohne 3 grün
        self.assertEqual((self.schuldig(r), "zuordnung" in r["befunde"][0]), ([3], False))

    def test_ohne_angabe_allein_nie_ohne_lauf_schuldig(self):
        """L5131: Paket 5 ohne Angabe „berührt alles“ – hat sonst keines das rote Modul, ist es nur Kandidat, nicht schuldig."""
        p = Rot({1: "test_x"})
        r = self.teilen(5, p, [(i, i + 1) for i in range(1, 5)], ["test_x"])
        self.assertEqual(p.laeufe[0], [1, 2, 3, 4])                                   # ohne 5 gelaufen – rot, also nicht 5
        self.assertNotIn(5, self.schuldig(r))

    def test_jede_stelle_nie_doppelt(self):
        for n in range(2, 7):
            for schuld in range(1, n + 1):
                for rot in (["test_x"], [BERUEHRT.get(schuld, ["test_x"])[0]]):
                    with self.subTest(n=n, schuld=schuld, rot=rot):
                        p = Rot({schuld: rot[0]})
                        r = self.teilen(n, p, [(i, i + 1) for i in range(1, n)], rot)
                        self.nie_doppelt(n, p)
                        self.assertLessEqual(len(p.laeufe), bt.KANDIDATEN_MAX + 1)
                        if r["status"] == bt.GETEILT:
                            self.assertEqual(self.schuldig(r), [schuld])
                        else:
                            self.assertEqual((r["status"], r["frei"]), (bt.UNKLAR, []))
                        self.jedes_genau_einmal(pakete(n), r)

    def test_zwei_schuldige_ohne_zuordnung_unklar(self):
        p = Rot({1: "test_x", 4: "test_y"})
        r = self.teilen(4, p, [(1, 2), (2, 3), (3, 4)], ["test_x", "test_y"])
        self.assertEqual(p.laeufe, [[1, 2, 3], [1, 2, 4], [1, 3, 4]])                  # höchstens KANDIDATEN_MAX
        self.assertEqual((r["status"], r["frei"], r["befunde"]), (bt.UNKLAR, [], []))
        self.assertIn("kein einzelnes Paket", r["meldung"])
        self.jedes_genau_einmal(pakete(4), r)

    def test_nachfolger_des_schuldigen_wartet(self):
        p = Rot({2: "test_b"})
        r = bt.teilen(pakete(3), p, vor={3: [2]}, zusammen=[(1, 2), (3, 2)], rot={"meldung": "L1 rot", "module": ["test_b"]},
                      beruehrt=BERUEHRT)
        self.assertEqual(p.laeufe, [[1]])
        self.assertEqual((self.schuldig(r), self.ids(r["frei"]), self.ids(r["wartet"])), ([2], [1], [3]))

    def test_rest_wieder_rot_erst_main_allein(self):
        """Beschuldigt ohne eigenen Lauf, der Rest ist wieder rot: vor der nächsten Zuordnung läuft main allein."""
        p = Rot({3: "test_c", 1: "test_a"})
        r = self.teilen(3, p, [(1, 2), (3, 2)], ["test_c"])
        self.assertEqual(p.laeufe, [[1, 2], [], [2]])
        self.assertEqual((self.schuldig(r), self.ids(r["frei"])), ([3, 1], [2]))
        p = Rot({3: "test_c"}, basis_rot=True)
        r = self.teilen(3, p, [(1, 2), (3, 2)], ["test_c"])
        self.assertEqual((p.laeufe, r["status"], r["frei"]), ([[1, 2], []], bt.BASIS_ROT, []))

    def test_mehrere_gruppen_rote_menge_nicht_noch_einmal(self):
        """Auch beim Halbieren: sind alle Hälften grün, gilt der rote Bündel-Lauf – keine Wiederholung der ganzen Menge."""
        p = Rot({4: "test_d"})
        r = bt.teilen(pakete(4), p, rot={"meldung": "L1 rot", "module": ["test_d"]})
        self.nie_doppelt(4, p)
        self.assertEqual((self.schuldig(r), self.ids(r["frei"])), ([4], [1, 2, 3]))


class NurMain(AGrund):
    """A2404 (#39423, #39210): der Basis-Lauf „nur main“ über den echten Weg (Auslieferung.teilen, Gesamtlauf über die Schlange mit dem
    Attrappen-Befehl BOESE) – vorher BuendelFehler „Kein Paket im Bündel – keine Version“, Teilen hielt mit UNKLAR an."""

    def boese_zuerst(self):
        self.an()
        b = self.p_paket("Böse", T1, {"lib/boese.py": "B = 1\n"})                 # das erste Paket auf main: main läuft allein
        a = self.p_paket("Gut", T2, {"lib/a.py": "A = 1\n"})
        return a, b

    def laeufe(self):
        n = []
        orig = buendel.gesamtlauf_rechnen
        return n, (lambda *x, **k: n.append(x[4]) or orig(*x, **k))

    def test_main_allein_ohne_version_befund_nennt_das_paket(self):
        a, b = self.boese_zuerst()
        self.assertEqual(self.los(), "ausgeliefert")
        befund, = self.ereignisse(ba.BEFUND)
        self.assertEqual((befund["aufgabe"], befund["art"]), (b, "rot"))
        g = next(e for e in self.ereignisse() if e["schritt"] == "geteilt")
        self.assertEqual((g["status"], g["frei"], g["befunde"]), ("geteilt", [a], [b]))
        basis, = [x for x in g["laeufe"] if x["pakete"] == []]
        self.assertTrue(basis["ok"], basis)
        teil, = [e for e in self.ereignisse() if e["schritt"] == "teil" and e["sha"] == self.main]
        self.assertEqual((teil["aufgaben"], teil["version"]), ([], None))       # der Lauf gehört keinem Paket (freigabereif)
        self.assertEqual(self.git("show", f"{self.main}:amw/__init__.py"), '__version__ = "1.2.3"')

    def test_gruener_lauf_auf_main_kein_weiterer_lauf(self):
        a, b = self.boese_zuerst()
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung=f"Gesamtlauf Bündel 1.2.3 @{self.main[:8]}",
                               status="fertig", rc=0, befehl=json.dumps([BOESE]), angemeldet_utc=db.jetzt(),
                               ergebnis=f"rc 0 · Stand {self.main} sauber · Ausgabe: x")
        n, zaehlen = self.laeufe()
        with mock.patch.object(buendel, "gesamtlauf_rechnen", zaehlen):
            self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(len(n), 3)                                              # Bündel, [Böse], [Gut] – main nicht noch einmal
        g = next(e for e in self.ereignisse() if e["schritt"] == "geteilt")
        basis, = [x for x in g["laeufe"] if x["pakete"] == []]
        self.assertTrue(basis["ok"])
        self.assertIn(f"L{lid}", basis["meldung"])
        self.assertEqual(g["befunde"], [b])

    def test_roter_oder_fremder_lauf_auf_main_zaehlt_nicht(self):
        self.boese_zuerst()
        with db.schreiben(self.con):
            for rc, befehl in ((1, BOESE), (0, "python -c pass")):
                db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung="x", status="fertig", rc=rc,
                             befehl=json.dumps([befehl]), angemeldet_utc=db.jetzt(), ergebnis=f"rc {rc} · Stand {self.main} sauber")
        n, zaehlen = self.laeufe()
        with mock.patch.object(buendel, "gesamtlauf_rechnen", zaehlen):
            self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(len(n), 4)                                              # main lief selbst


if __name__ == "__main__":
    unittest.main()
