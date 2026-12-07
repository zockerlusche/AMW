"""A2565 (TH180 F4 Schnitt P2, Mockup D2813): Ablauf ordnen – Ziehen am Griff nur rauf/runter, zwischen zwei Zeilen loslassen = eigene
Zeile; Prüfung live (Chip grün/rot mit Grund); Entwurf lokal, „Speichern“ gesperrt bei Rot, „Verwerfen“; die gespeicherte Ordnung bleibt
(Ereignis ablauf_ordnung) und geht in reihenfolge.berechnen vor die bisherigen Regeln – nur Prio „sofort“ steht davor."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import shutil
import subprocess
import unittest

from amw import ablauf_api, aktionen, arbeitspaket as ap, db, kern, reihenfolge, workbench
from tests.test_ablauf_api import Daten

WB = os.path.join(os.path.dirname(workbench.__file__), "workbench")


def _lesen(*teile):
    with open(os.path.join(WB, *teile), encoding="utf-8") as f:
        return f.read()


def _chip(aid, agent=None, art="fenster", bereiche=(), nie=(), ressource=None, nach=()):
    return {"aid": aid, "agent": agent, "art": art, "bereiche": list(bereiche), "nie": list(nie), "ressource": ressource, "nach": list(nach)}


# Fälle für die Prüfung – dieselben laufen in Python (ablauf_api.pruefen) und in der Seite (alfPruefen, über node)
FAELLE = [
    ("frei", [[1, 2], [3]], {1: _chip(1, "CC1"), 2: _chip(2, "CC2"), 3: _chip(3, "CC1", nach=[1])}, 1),
    ("gleicher Agent", [[1, 2]], {1: _chip(1, "CC1"), 2: _chip(2, "CC1")}, 1),
    ("Headless über den Plätzen", [[1, 2, 3]], {i: _chip(i, art="headless") for i in (1, 2, 3)}, 2),
    ("Headless ohne Platz zählt wie einer", [[1, 2]], {i: _chip(i, art="headless") for i in (1, 2)}, 0),
    ("Bereich", [[1, 2]], {1: _chip(1, "CC1", bereiche=["amw/web/"]), 2: _chip(2, "CC2", bereiche=["AMW\\web\\ablauf.js"])}, 1),
    ("nie gleichzeitig", [[1, 2]], {1: _chip(1, "CC1"), 2: _chip(2, "CC2", nie=[1])}, 1),
    ("gleiche Ressource", [[1, 2]], {1: _chip(1, "CC1", ressource="GPU"), 2: _chip(2, "CC2", ressource="gpu ")}, 1),
    ("Vorgänger dahinter", [[2], [1]], {1: _chip(1, "CC1"), 2: _chip(2, "CC2", nach=[1])}, 1),
    ("Vorgänger in derselben Zeile", [[1, 2]], {1: _chip(1, "CC1"), 2: _chip(2, "CC2", nach=[1])}, 1),
    ("Vorgänger läuft schon", [[2]], {2: _chip(2, "CC2", nach=[9])}, 1),
]
ERWARTET = {
    "frei": {},
    "gleicher Agent": {1: [["agent", {"x": "CC1"}]], 2: [["agent", {"x": "CC1"}]]},
    "Headless über den Plätzen": {i: [["headless", {"n": 2}]] for i in (1, 2, 3)},
    "Headless ohne Platz zählt wie einer": {i: [["headless", {"n": 1}]] for i in (1, 2)},
    "Bereich": {1: [["bereich", {"x": "amw/web/", "a": 2}]], 2: [["bereich", {"x": "amw/web/", "a": 1}]]},
    "nie gleichzeitig": {1: [["nie", {"a": 2}]], 2: [["nie", {"a": 1}]]},
    "gleiche Ressource": {1: [["ressource", {"x": "GPU", "a": 2}]], 2: [["ressource", {"x": "GPU", "a": 1}]]},
    "Vorgänger dahinter": {2: [["vor", {"a": 1}]]},
    "Vorgänger in derselben Zeile": {2: [["vor", {"a": 1}]]},
    "Vorgänger läuft schon": {},
}


class Pruefen(unittest.TestCase):
    def test_regeln(self):
        for name, zeilen, chips, plaetze in FAELLE:
            with self.subTest(name):
                self.assertEqual(ablauf_api.pruefen(zeilen, chips, plaetze), ERWARTET[name])

    def test_texte_der_gruende(self):
        self.assertEqual(ablauf_api.grund_text(["vor", {"a": 12}]), "wartet auf A12 – steht nicht davor")
        self.assertEqual(ablauf_api.grund_text(["agent", {"x": "CC1"}]), "CC1 hat in dieser Zeile schon ein Paket")

    def test_seite_rechnet_dasselbe(self):
        """Die Seite prüft live mit alfPruefen – dieselben Fälle, dasselbe Ergebnis (über node, wenn vorhanden)."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node nicht installiert")
        s = _lesen("skript", "20-ablauf.js")
        m = re.search(r"/\* A2565-PRUEFUNG-ANFANG \*/(.*?)/\* A2565-PRUEFUNG-ENDE \*/", s, re.S)
        if m is None:
            self.fail("reine Prüf-Funktionen zwischen den Marken")
        faelle = [[n, z, {str(k): v for k, v in c.items()}, p] for n, z, c, p in FAELLE]
        skript = m.group(1) + "\nconst F = " + json.dumps(faelle) + ";\nconst aus = {};\n" \
            "for (const [n, z, c, p] of F) aus[n] = alfPruefen(z, c, p);\n" \
            "const v = [[1, 2], [3]];\naus.weg_in_zeile = alfVerschoben(v, 3, { row: 0 });\naus.weg_allein = alfVerschoben(v, 1, { gap: 2 });\n" \
            "aus.weg_vorne = alfVerschoben(v, 3, { gap: 0 });\nprocess.stdout.write(JSON.stringify(aus));\n"
        r = subprocess.run([node, "-e", skript], capture_output=True, text=True, encoding="utf-8",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(r.returncode, 0, r.stderr)
        aus = json.loads(r.stdout)
        for name, _, _, _ in FAELLE:
            with self.subTest(name):
                self.assertEqual({int(k): v for k, v in aus[name].items()}, ERWARTET[name])
        self.assertEqual(aus["weg_in_zeile"], [[1, 2, 3]], "auf eine Zeile loslassen = in diese Zeile")
        self.assertEqual(aus["weg_allein"], [[2], [3], [1]], "zwischen/nach Zeilen loslassen = eigene Zeile")
        self.assertEqual(aus["weg_vorne"], [[3], [1, 2]])


class Ordnen(Daten):
    def zeilen(self, d=None):
        return [[x["aid"] for x in z] for z in (d or self.ansicht())["offen"]]

    def reihe(self):
        return [z["aid"] for z in reihenfolge.berechnen(self.con, self.pid)]

    def test_speichern_bleibt_und_geht_vor_den_kritischen_pfad(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2")
        c = self.paket("drittes", "CC2", groesse="L")
        self.assertLess(self.reihe().index(c), self.reihe().index(b), "ohne Ordnung: längerer Rest-Pfad zuerst")
        ablauf_api.ordnung_speichern(self.con, self.pid, [[b, a], [c]], kern.ENTWICKLER)
        self.assertEqual(self.reihe()[:3], [b, a, c])
        d = self.ansicht()
        self.assertEqual(self.zeilen(d), [[b, a], [c]])
        self.assertEqual(d["ordnung"]["von"], kern.ENTWICKLER)
        self.assertTrue(d["ordnung"]["zeit_utc"])
        grund = {z["aid"]: z["grund"] for z in reihenfolge.berechnen(self.con, self.pid)}
        self.assertIn("Ablauf von Hand (Zeile 1)", grund[b])

    def test_allein_bleibt_eigene_zeile(self):
        a = self.paket("bei CC1", "CC1")
        b = self.paket("bei CC2", "CC2")
        self.assertEqual(len(self.zeilen()), 1, "gleiche Startminute – eine Zeile")
        ablauf_api.ordnung_speichern(self.con, self.pid, [[a], [b]], kern.ENTWICKLER)
        self.assertEqual(self.zeilen(), [[a], [b]])

    def test_neue_pakete_nach_prio(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2")
        ablauf_api.ordnung_speichern(self.con, self.pid, [[b], [a]], kern.ENTWICKLER)
        normal = self.paket("neu normal", "CC1", groesse="XL")
        sofort = self.paket("neu sofort", "CC2")
        spaeter = self.paket("neu irgendwann", "CC1")
        kern.merkmal_setzen(self.con, self.pid, kern.ENTWICKLER, sofort, prio="sofort")
        kern.merkmal_setzen(self.con, self.pid, kern.ENTWICKLER, spaeter, prio="irgendwann")
        self.assertEqual(self.reihe(), [sofort, b, a, normal, spaeter])
        flach = [x for z in self.zeilen() for x in z]
        self.assertEqual(flach, [sofort, b, a, normal, spaeter])
        self.assertEqual(self.zeilen()[1:3], [[b], [a]], "die Zeilen der Ordnung bleiben")

    def test_fertige_fallen_heraus_der_rest_bleibt(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2")
        c = self.paket("drittes", "CC1")
        ablauf_api.ordnung_speichern(self.con, self.pid, [[c], [a], [b]], kern.ENTWICKLER)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc' WHERE id = ?", (a,))
        self.assertEqual(self.zeilen(), [[c], [b]])

    def test_rot_wird_nicht_gespeichert(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("braucht das erste", "CC2", nach=[a])
        with self.assertRaises(kern.AmwFehler) as f:
            ablauf_api.ordnung_speichern(self.con, self.pid, [[b], [a]], kern.ENTWICKLER)
        self.assertIn(f"A{b}: wartet auf A{a} – steht nicht davor", str(f.exception))
        with self.assertRaises(kern.AmwFehler):
            ablauf_api.ordnung_speichern(self.con, self.pid, [[a, self.paket("auch CC1", "CC1")]], kern.ENTWICKLER)
        self.assertIsNone(self.ansicht()["ordnung"])
        self.assertIsNone(reihenfolge.ordnung(self.con, self.pid))

    def test_fremde_nummern_fallen_weg(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2")
        aus = ablauf_api.ordnung_speichern(self.con, self.pid, [[b, 99999, b], ["x"], [a]], kern.ENTWICKLER)
        self.assertEqual(aus["zeilen"], [[b], [a]])
        with self.assertRaises(kern.AmwFehler):
            ablauf_api.ordnung_speichern(self.con, self.pid, [[99999]], kern.ENTWICKLER)

    def test_verwerfen_setzt_auf_den_plan_der_amw_zurueck(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2", groesse="L")
        vorher = self.reihe()
        ablauf_api.ordnung_speichern(self.con, self.pid, [[a], [b]], kern.ENTWICKLER)
        self.assertNotEqual(self.reihe(), vorher)
        self.assertEqual(ablauf_api.ordnung_verwerfen(self.con, self.pid, kern.ENTWICKLER), {"verworfen": True})
        self.assertEqual(self.reihe(), vorher)
        self.assertIsNone(self.ansicht()["ordnung"])
        self.assertEqual(ablauf_api.ordnung_verwerfen(self.con, self.pid, kern.ENTWICKLER), {"verworfen": False})

    def test_chip_traegt_was_die_pruefung_braucht(self):
        a = self.paket("Headless", p=True)
        b = self.paket("Fenster", "CC2")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET dateibereich = 'amw/a.py, amw/web/' WHERE id = ?", (b,))
        ap.setzen(self.con, self.pid, "TL", b, nie_gleichzeitig=[a], gleiche_ressource="gpu")
        c = {x["aid"]: x for z in self.ansicht()["offen"] for x in z}
        self.assertEqual((c[b]["bereiche"], c[b]["nie"], c[b]["ressource"]), (["amw/a.py", "amw/web/"], [a], "gpu"))
        self.assertEqual((c[a]["art"], c[a]["bereiche"], c[a]["nie"], c[a]["ressource"]), ("headless", ["amw/x.py"], [], None))

    def test_ohne_ordnung_bleibt_die_reihenfolge_wie_bisher(self):
        a = self.paket("läuft", "CC1", laeuft_seit=10)
        b = self.paket("offen", "CC2")
        self.assertIsNone(reihenfolge.ordnung(self.con, self.pid))
        self.assertEqual(set(self.reihe()), {a, b})

    def test_aktionen_nur_am_pc(self):
        a = self.paket("erstes", "CC1")
        b = self.paket("zweites", "CC2")
        r = aktionen.ausfuehren(self.con, self.pid, "/api/ablauf/ordnung-speichern", {"zeilen": [[b], [a]]}, kanal="seite")
        self.assertEqual(r["zeilen"], [[b], [a]])
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.pid, "/api/ablauf/ordnung-verwerfen", {}, kanal="netz")
        self.assertEqual(aktionen.ausfuehren(self.con, self.pid, "/api/ablauf/ordnung-verwerfen", {}, kanal="seite"), {"verworfen": True})
        with self.assertRaises(aktionen.Ungueltig) as f:
            aktionen.ausfuehren(self.con, self.pid, "/api/ablauf/ordnung-speichern", {"zeilen": [[a, self.paket("auch CC1", "CC1")]]},
                                kanal="seite")
        self.assertIn("schon ein Paket", str(f.exception))


class Seite(unittest.TestCase):
    def test_griff_entwurf_speichern_verwerfen(self):
        s = _lesen("skript", "20-ablauf.js")
        self.assertIn('"alf-griff"', s, "Griff ≡ am Chip")
        self.assertIn("pointerdown", s)
        self.assertIn("/api/ablauf/ordnung-speichern", s)
        self.assertIn("/api/ablauf/ordnung-verwerfen", s)
        self.assertIn("zustand.alfEntwurf", s, "der Entwurf bleibt beim stillen Tausch (aus dem Zustand gezeichnet)")
        self.assertRegex(s, r"disabled: [^,]*rot", "Speichern gesperrt, solange ein Chip rot ist")
        nav = _lesen("skript", "04-kopf-navigation.js")
        self.assertIn("alfGeaendert()", nav, "ein ungespeicherter Entwurf hält das stille Neuladen der Seite an")
        css = _lesen("stil", "11-ablauf.css")
        for k in (".alf-griff", ".alf-chip.rot", ".alf-chip.gut", ".alf-geist", ".alf-gap"):
            self.assertIn(k, css)

    def test_neue_texte_deutsch_und_englisch(self):
        de, en = (json.loads(_lesen("texte", f"{x}.json")) for x in ("de", "en"))
        for k in ("alf_p_agent", "alf_p_headless", "alf_p_bereich", "alf_p_nie", "alf_p_ressource", "alf_p_vor"):
            self.assertIn(k, de, k)
            self.assertIn(k, en, k)
        self.assertEqual(de["alf_p_vor"], "wartet auf {a} – steht nicht davor")
        self.assertEqual((de["alf_speichern"], en["alf_speichern"]), ("Speichern", "Save"))


if __name__ == "__main__":
    unittest.main()
