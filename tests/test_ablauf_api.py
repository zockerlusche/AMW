"""A2564 (TH180 F4 Schnitt P1, Mockup D2813): Menü „Ablauf“ – nur lesen. Drei Zonen: gelaufen (eine Zeile je Version, zurückgenommene
Pakete mit Grund), läuft (Zustand wie in der Umsetzung, A3030: zustand.zustand), offen (eine Zeile je geplanter Startminute);
Kopf mit Kapazität. Dazu die Seite: Menüpunkt, Sicht, stiller Tausch im Takt, Texte DE/EN. Feste Uhr wie test_zeitplan."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

from amw import ablauf_api, db, workbench, zustand
from tests.test_zeitplan import JETZT, Grund, um

WB = os.path.join(os.path.dirname(workbench.__file__), "workbench")


def _lesen(*teile):
    with open(os.path.join(WB, *teile), encoding="utf-8") as f:
        return f.read()


class Daten(Grund):
    def setUp(self):
        super().setUp()
        k = mock.patch("amw.betrieb._kerne_rechnung", return_value=({"frei_kerne": 6}, 16, 0.1))
        k.start()
        self.addCleanup(k.stop)

    def ansicht(self):
        return ablauf_api.ansicht(self.con, self.pid, jetzt=JETZT)

    def pruefung(self, aid, ergebnis):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="z", sha="abc", bauer="CC1", pruefer="TL",
                         ergebnis=ergebnis, angefragt_utc=um(-5))

    def lauf(self, aid, beschreibung, status="laeuft", pid=None):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=pid or self.pid, agent="CC1", beschreibung=beschreibung, status=status,
                         angemeldet_utc=um(-3), aufgabe_id=aid)

    def test_offen_eine_zeile_je_startminute_in_der_reihenfolge_des_starts(self):
        a = self.paket("bei CC1", "CC1")
        b = self.paket("bei CC2", "CC2")
        c = self.paket("nach dem ersten", "CC2", nach=[a])
        d = self.ansicht()
        zeilen = [[x["aid"] for x in z] for z in d["offen"]]
        self.assertEqual(zeilen[0], sorted(zeilen[0]))
        self.assertEqual(set(zeilen[0]), {a, b}, "gleiche Startminute = eine Zeile")
        self.assertEqual(zeilen[-1], [c], "der Nachfolger steht in einer späteren Zeile")
        x = d["offen"][-1][0]
        self.assertEqual((x["agent"], x["nach"], x["art"]), ("CC2", [a], "fenster"))
        self.assertTrue(x["start_utc"] and x["ende_utc"])
        self.assertEqual(d["laeuft"], [])

    def test_laeuft_mit_zustand_wie_umsetzung(self):
        """A3030 (TH200 G4/L, KR28): Zustand und Grund aus zustand.zustand (wie fein_umsetzung_daten.zustaende), keine Stufe mehr."""
        prog = self.paket("programmiert", "CC1", laeuft_seit=10)
        kurz = self.paket("im Kurztest", "CC2", laeuft_seit=20)
        self.lauf(kurz, "Kurztest ccamw-x@abc gegen main", status="angemeldet")
        durch = self.paket("Prüfbitte offen", "CC1")              # wartet auf die Durchsicht, ist aber auf dem Weg
        self.pruefung(durch, "offen")
        live = self.paket("grün, noch nicht live", "CC2")
        self.pruefung(live, "rot")
        self.pruefung(live, "gruen")
        rot = self.paket("rot, bessert nach", "CC1", laeuft_seit=5)
        self.pruefung(rot, "rot")
        frei = self.paket("noch offen", "CC1")
        self.pruefung(frei, "rot")                                   # rot zurück: wieder offen, nicht auf dem Weg
        d = self.ansicht()
        zustand = {x["aid"]: (x["zustand"], x["grund"]) for x in d["laeuft"]}
        self.assertEqual(zustand, {prog: ("programmiert", None), kurz: ("testet", None), durch: ("durchsicht", None),
                                   live: ("live", None), rot: ("nachbessern", "rot")})
        self.assertTrue(all("stufe" not in x for x in d["laeuft"]))
        self.assertEqual([x["aid"] for z in d["offen"] for x in z], [frei])

    def test_gesperrt_mit_grund(self):
        a = self.paket("wartet auf eine Frage", "CC1", laeuft_seit=10)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=a, art="frage", bezug="F12", angelegt_utc=um(-2),
                         angelegt_von="TL")
        x, = self.ansicht()["laeuft"]
        self.assertEqual((x["zustand"], x["grund"]), ("gesperrt", "wartet auf F12"))

    def test_lauf_zaehlt_nur_solange_er_laeuft(self):
        a = self.paket("Kurztest fertig", "CC1", laeuft_seit=10)
        self.lauf(a, "Kurztest ccamw-x@abc gegen main", status="fertig")
        self.lauf(a, "Gesamtlauf main", status="laeuft")              # der Gesamtlauf ist kein Test dieses Pakets
        self.assertEqual(self.ansicht()["laeuft"][0]["zustand"], "programmiert")

    def test_gelaufen_eine_zeile_je_version_aelteste_zuerst_zurueckgenommen_mit_grund(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2")
        c = self.paket("drittes", "CC1")
        with db.schreiben(self.con):
            for i, (v, auf) in enumerate([("1.0.0", json.dumps([f"A{a}"])), ("1.0.1", json.dumps([b, c])), ("1.0.2", "")]):
                db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version=v, zeit_utc=um(-60 + i), titel=v,
                             eingetragen_von="AMW", aufgaben=auf)
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc' WHERE id IN (?, ?, ?)", (a, b, c))
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=um(-1), von="AMW", art="fehlerweg",
                         text=json.dumps({"version": "1.0.1", "grund": "Gesundheits-Check rot", "zurueck": [c], "erledigt": True}))
        g = ablauf_api.gelaufen(self.con, self.pid)
        self.assertEqual([z["version"] for z in g], ["1.0.0", "1.0.1"], "1.0.2 ohne Paket: keine leere Zeile")
        self.assertEqual([[x["aid"] for x in z["pakete"]] for z in g], [[a], [b, c]])
        self.assertEqual(g[1]["pakete"][1]["zurueck"], "Gesundheits-Check rot")
        self.assertNotIn("zurueck", g[1]["pakete"][0])
        self.assertEqual(g[0]["pakete"][0]["titel"], "erstes")
        self.assertEqual([z["version"] for z in ablauf_api.gelaufen(self.con, self.pid, n=2)], ["1.0.1"], "nur die letzten n")
        self.assertEqual(self.ansicht()["offen"], [], "fertige Pakete stehen nicht mehr in offen")

    def test_nummern_aus_jeder_form(self):
        self.assertEqual(ablauf_api._nummern('["A12", 13, "A12"]'), [12, 13])
        self.assertEqual(ablauf_api._nummern("A5, A6;7"), [5, 6, 7])
        self.assertEqual(ablauf_api._nummern(None), [])

    def test_kopf_agenten_plaetze_kerne_andere_projekte(self):
        with db.schreiben(self.con):
            ag = self.con.execute("SELECT id FROM agent WHERE projekt_id = ? AND kennung = 'CC1'", (self.pid,)).fetchone()[0]
            db.einfuegen(self.con, "sitzung", agent_id=ag, gestartet_utc=um(-30), zustand="aktiv")
            anderes = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        self.lauf(None, "Lauf eines anderen Projekts", pid=anderes)
        self.lauf(None, "eigener Lauf")
        k = self.ansicht()["kopf"]
        self.assertEqual(k, {"agenten": 1, "plaetze": 1, "kerne": 16, "kerne_frei": 6, "andere_laeufe": 1})

    def test_kopf_ohne_messung_steht_trotzdem(self):
        with mock.patch("amw.betrieb._kerne_rechnung", side_effect=OSError("keine Messung")):
            k = self.ansicht()["kopf"]
        self.assertEqual((k["kerne"], k["kerne_frei"]), (None, None))


class Seite(unittest.TestCase):
    def test_weg_und_stempel(self):
        with open(os.path.join(os.path.dirname(workbench.__file__), "workbench.py"), encoding="utf-8") as f:
            quelle = f.read()
        self.assertIn('"/api/ablauf": lambda c, p: __import__("amw.ablauf_api"', quelle)
        self.assertIn("ablauf", workbench.STAND_SICHTEN)
        self.assertTrue({"aufgabe", "pruefung", "lauf", "release", "plan_ereignis"} <= set(workbench.STAND_SICHTEN["ablauf"]))

    def test_menue_zwischen_projektweg_und_wissen(self):
        h = _lesen("seite.html")
        reihe = re.findall(r'data-sicht="(\w+)"', h)
        self.assertEqual(reihe[reihe.index("projektweg") + 1], "ablauf")
        self.assertEqual(reihe[reihe.index("ablauf") + 1], "wissen")

    def test_sicht_und_stiller_tausch(self):
        nav = _lesen("skript", "04-kopf-navigation.js")
        self.assertIn("ablauf: sichtAblauf", nav)
        self.assertRegex(nav, r'const STILL_TAUSCHEN = new Set\(\[[^\]]*"ablauf"')
        s = _lesen("skript", "20-ablauf.js")
        self.assertIn("async function sichtAblauf()", s)
        self.assertIn('holen("/api/ablauf")', s)
        self.assertNotIn("lädt", s.lower(), "keine Ladeanzeige (Regel 12)")

    def test_texte_deutsch_und_englisch(self):
        s = _lesen("skript", "20-ablauf.js") + _lesen("seite.html")
        schluessel = set(re.findall(r't\("((?:alf|n)_[a-z_]*[a-z])"', s)) | set(re.findall(r'data-t="(n_ablauf)"', s))
        schluessel |= {"fu_z_" + x for x in zustand.ZUSTAENDE}        # A3030: Zone „läuft“ mit den Texten der Umsetzung
        de, en = (json.loads(_lesen("texte", f"{x}.json")) for x in ("de", "en"))
        self.assertIn("n_ablauf", schluessel)
        for k in schluessel:
            self.assertIn(k, de, k)
            self.assertIn(k, en, k)
        self.assertEqual((de["n_ablauf"], en["n_ablauf"]), ("Ablauf", "Flow"))

    def test_keine_eigenen_stufen_texte(self):
        """A3030 (KR28): die alten Stufen-Texte alf_s_* und die Stufe am Chip sind weg; das Seitenfenster heißt „Zustand“ statt „Stufe“."""
        de, en = (json.loads(_lesen("texte", f"{x}.json")) for x in ("de", "en"))
        self.assertEqual([k for k in [*de, *en] if k.startswith("alf_s_") or k == "alf_f_stufe"], [])
        self.assertEqual((de["alf_f_zustand"], en["alf_f_zustand"]), ("Zustand", "State"))
        s = _lesen("skript", "20-ablauf.js")
        self.assertNotIn("alf_s_", s)
        self.assertNotIn("alf_f_stufe", s)
        self.assertNotIn("c.stufe", s)
        self.assertIn('t("fu_z_" + c.zustand)', s)



class Pruefung(unittest.TestCase):
    """A2565/A2566: ablauf_api.pruefen und alfPruefen (20-ablauf.js) rechnen dasselbe – rote Gründe und grüne Hinweise („vor M<n>“)."""
    CHIPS = {1: {"agent": "CC1", "meilenstein": 3}, 2: {"agent": "CC2", "meilenstein": 5, "nach": [3]}, 3: {"agent": "CC1", "meilenstein": 3},
             4: {"agent": "CC2", "meilenstein": 4, "bereiche": ["amw/a.py"]}, 5: {"agent": "CC3", "meilenstein": 2, "bereiche": ["amw/"]},
             6: {"art": "headless", "meilenstein": None}, 7: {"agent": "CC4", "meilenstein": 1, "meilenstein_zu": True}}
    FAELLE = [[[1], [2, 4], [3, 5, 6]], [[3], [2], [1]], [[5, 4], [1], [2, 3]], [[6], [4], [5], [1, 2], [3]],
              [[4], [7]], [[4], [7], [1]], [[7], [4], [5]]]                                    # A2957: A7 in einem verworfenen M1

    def python(self, zeilen):
        hin = {}
        bef = ablauf_api.pruefen(zeilen, self.CHIPS, 1, hin)
        return {"bef": {str(k): v for k, v in bef.items()}, "hin": {str(k): v for k, v in hin.items()}}

    def test_vor_m_gruen_solange_keine_abhaengigkeit_verletzt(self):
        hin = {}
        ablauf_api.pruefen([[2], [3], [4], [1]], self.CHIPS, 1, hin)               # A2 (M5) vor A3 – wartet aber auf A3: rot, kein Hinweis
        self.assertNotIn(2, hin)
        self.assertEqual(hin[4], [["vor_m", {"n": 3}]])                                 # A4 (M4) vor A1 (M3)
        self.assertNotIn(1, hin)
        hin = {}
        ablauf_api.pruefen([[4], [5], [1]], self.CHIPS, 1, hin)
        self.assertEqual(hin, {4: [["vor_m", {"n": 2}]]})                              # die kleinste Nummer
        self.assertEqual(ablauf_api.grund_text(["vor_m", {"n": 2}]), "vor M2")
        self.assertEqual(ablauf_api.pruefen([[4], [1]], self.CHIPS, 1), {})          # ohne hinweise wie bisher: nur Rote

    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_python_und_seite_gleich(self):
        js = _lesen("skript", "20-ablauf.js")
        teil = js[js.index("/* A2565-PRUEFUNG-ANFANG */"):js.index("/* A2565-PRUEFUNG-ENDE */")]
        skript = teil + f"""
const chips = {json.dumps({str(k): v for k, v in self.CHIPS.items()})};
for (const k in chips) chips[k] = {{ nach: [], bereiche: [], ...chips[k] }};
const aus = {json.dumps(self.FAELLE)}.map(z => {{ const hin = {{}}; const bef = alfPruefen(z, chips, 1, hin); return {{ bef, hin }}; }});
process.stdout.write(JSON.stringify(aus));"""
        r = subprocess.run(["node", "-e", skript], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [self.python(z) for z in self.FAELLE])


if __name__ == "__main__":
    unittest.main()
