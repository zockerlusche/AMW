"""A2451 (Marcel 21:23 „Ich dachte immer, die AMW regelt das.“, TL #40702): die AMW begrenzt die Läufe je Agent und bedient Projekte
abwechselnd. Anlass: ein Agent meldete sechs schwere Läufe auf einmal an; ein Gesamtlauf eines anderen Projekts stand auf Platz 9.

- je Agent höchstens 1 wartender schwerer Lauf; weitere werden gemerkt (ohne Schemaänderung: gerechnet, nicht gespeichert), halten
  niemanden auf und rücken von selbst nach, sobald der wartende startet – in der Reihenfolge der Anmeldung
- Projekte reihum: ein fremdes Projekt kommt spätestens als 2. dran
- gemerkt: eine Zeile (wartegrund, lauf zeige/liste), keine weckende Meldung"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import betrieb
from tests.test_rechner_schlange import Grund


class JeAgent(Grund):
    def setUp(self):
        super().setUp()
        self.block = self.start("Eins", "C", "belegt die CPU-Spur", schwer=True)          # cpu_laeufe = 1: alles Weitere wartet

    def nachrichten_an(self, agent):
        return self.con.execute("SELECT count(*) FROM empfang WHERE agent = ?", (agent,)).fetchone()[0]

    def test_sechs_anmeldungen_eine_wartet_fuenf_gemerkt(self):
        vorher = self.nachrichten_an("A")
        l = [self.start("Eins", "A", f"Lauf {i}", schwer=True) for i in range(6)]
        self.assertEqual([self.status(x) for x in l], ["angemeldet"] * 6)
        self.assertEqual(self.reihenfolge(), [l[0]])                                       # nur einer in der Schlange
        self.assertEqual(betrieb.gemerkte(self.con), {x: l[0] for x in l[1:]})
        self.assertEqual(self.nachrichten_an("A"), vorher)                                 # keine weckende Meldung
        grund = betrieb.wartegrund(self.con, self.p["Eins"], betrieb.lauf_zeile(self.con, self.p["Eins"], l[3]))
        self.assertIn(f"gemerkt hinter L{l[0]}", grund)
        betrieb.lauf_ende(self.con, self.p["Eins"], "C", self.block, 0, "fertig")          # Spur frei: der erste startet
        betrieb.warteschlange(self.con, speicher_frei=32.0)
        self.assertEqual(self.status(l[0]), "laeuft")
        self.assertEqual(self.reihenfolge(), [l[1]])                                       # der nächste rückt nach
        self.assertEqual(betrieb.gemerkte(self.con), {x: l[1] for x in l[2:]})

    def test_leichte_und_andere_agenten_zaehlen_nicht(self):
        a = self.start("Eins", "A", "schwer", schwer=True)
        b = self.start("Eins", "B", "schwer, anderer Agent", schwer=True)
        z = self.start("Zwei", "A", "gleiche Kennung, anderes Projekt", schwer=True)
        self.assertEqual(betrieb.gemerkte(self.con), {})
        self.assertEqual(set(self.reihenfolge()), {a, b, z})

    def test_zurueckziehen_des_wartenden_laesst_den_gemerkten_nachruecken(self):
        a, b = self.start("Eins", "A", "eins", schwer=True), self.start("Eins", "A", "zwei", schwer=True)
        betrieb.lauf_ende(self.con, self.p["Eins"], "A", a, None, None, abgebrochen=True)
        self.assertEqual((self.reihenfolge(), betrieb.gemerkte(self.con)), ([b], {}))

    def test_vom_menschen_vorgezogen_zaehlt_nicht(self):
        a, b = self.start("Eins", "A", "eins", schwer=True), self.start("Eins", "A", "zwei", schwer=True)
        with betrieb.db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET rang = ? WHERE id = ?", (betrieb.MENSCH_RANG, b))
        self.assertEqual(self.reihenfolge(), [b, a])
        self.assertEqual(betrieb.gemerkte(self.con), {})

    def test_fenster_lauf_haelt_den_cpu_lauf_nicht_auf(self):
        f = self.start("Eins", "A", "mit Fenster", schwer=True, schirm=True)
        c = self.start("Eins", "A", "ohne Fenster", schwer=True)
        c2 = self.start("Eins", "A", "noch einer ohne Fenster", schwer=True)
        self.assertEqual(betrieb.gemerkte(self.con), {c2: c})                          # je Spur einer: Fenster und CPU


class Reihum(Grund):
    def test_fremdes_projekt_spaetestens_als_zweites(self):
        self.start("Eins", "C", "belegt die CPU-Spur", schwer=True)
        eins = [self.start("Eins", k, f"Eins {k}", schwer=True) for k in ("A", "B", "Chef")]
        eins.append(self.start("Eins", "C", "Eins C", schwer=True))
        zwei = self.start("Zwei", "A", "Gesamtlauf Zwei", schwer=True)
        r = self.reihenfolge()
        self.assertEqual(len(r), 5)
        self.assertLessEqual(r.index(zwei), 1)
        self.assertEqual([x for x in r if x != zwei], eins)                               # im Projekt bleibt die Reihenfolge

    def test_zwei_projekte_abwechselnd(self):
        self.start("Eins", "C", "belegt die CPU-Spur", schwer=True)
        e = [self.start("Eins", k, f"Eins {k}", schwer=True) for k in ("A", "B", "Chef")]
        z = [self.start("Zwei", k, f"Zwei {k}", schwer=True) for k in ("A", "B", "Chef")]
        self.assertEqual(self.reihenfolge(), [e[0], z[0], e[1], z[1], e[2], z[2]])


if __name__ == "__main__":
    unittest.main()
