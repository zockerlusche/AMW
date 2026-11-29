"""A2219 (TL #35213, Weg B #36606): Ersetzte Prüfbitten heißen „ersetzt“ (grau), nicht ROT. Marcel sah „P864–P870 ROT“ und
erschrak – es waren ersetzte Stapel-Prüfbitten. amw pruefung ersetzt P<n> --durch <Zweig@SHA|P<m>> schließt eine offene Prüfbitte;
A2169 schließt überholte ebenso als „ersetzt“. Ohne Schemaänderung: technisch rot mit Bemerkung „ersetzt – …“ (auch die alten
„veraltet – …“). Ersetzt ist nie ein Fehler: Meldung ohne ROT, lesen/Halt und Seite zeigen „ersetzt“, keine Rot-Zählung, keine
Versionsnummer, die Aufgabe wartet nicht mehr darauf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import os
import unittest

from amw import betrieb, cli, db, dienst, kern, leitstand_protokoll, verlauf, wartegrund, workbench
from tests.test_a2169_pruefung_veraltet import Grund


class Ersetzt(Grund):
    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CC2")

    def nachrichten(self, an):
        return [(r["art"], r["kurz"], r["text"]) for r in self.con.execute(
            "SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? ORDER BY n.id", (an,))]

    def test_befehl_setzt_ersetzt_ohne_rot(self):
        alt = self.bitte(pruefer="CC2")
        aus = betrieb.pruefung_ersetzt(self.con, self.pid, "CC1", alt, "a1-b@" + "2" * 40)
        p = self.con.execute("SELECT * FROM pruefung WHERE id = ?", (alt,)).fetchone()
        self.assertTrue(betrieb.ist_ersetzt(p))
        self.assertEqual(betrieb.ergebnis_text(p), "ersetzt")
        self.assertEqual(p["bemerkung"], f"ersetzt – durch a1-b@{'2' * 40} (von CC1)")
        self.assertIn(f"P{alt} ersetzt (durch a1-b@", aus)
        m = self.nachrichten("CC2")                                                       # der Prüfer: nicht mehr prüfen
        self.assertEqual([(art, kurz.startswith(f"P{alt} ersetzt (durch ")) for art, kurz, _ in m], [("info", True)])
        self.assertFalse([k for _, k, t in m if "ROT" in k or "ROT" in (t or "")])
        self.assertFalse(self.nachrichten("CC1"))                                         # der Bauer hat es selbst gesetzt
        self.assertFalse([g for g in wartegrund.offene(self.con, self.aid) if g["bezug"] == f"pruefung:P{alt}"])
        self.assertEqual(self.protokoll()[-1]["grund"], f"ersetzt durch a1-b@{'2' * 40}")

    def test_meldung_an_den_bauer_heisst_ersetzt(self):
        alt = self.bitte()
        neu = self.bitte(zweig="a1-b", sha="2" * 40)
        betrieb.pruefung_ersetzt(self.con, self.pid, "TL", alt, f"P{neu}")
        kurz = [k for _, k, _ in self.nachrichten("CC1") if k.startswith(f"P{alt} ")]
        self.assertEqual(kurz, [f"P{alt} ersetzt (durch P{neu}): a1@{'1' * 8}"])

    def test_regeln(self):
        alt = self.bitte()
        for durch, teil in (("", "nur mit --durch"), ("irgendwas", "Zweig@SHA oder P<nr>"), (f"P{alt}", "diese Prüfbitte selbst"),
                            ("P999", "gibt es nicht")):
            with self.subTest(durch=durch), self.assertRaises(kern.AmwFehler) as f:
                betrieb.pruefung_ersetzt(self.con, self.pid, "CC1", alt, durch)
            self.assertIn(teil, str(f.exception))
        with self.assertRaises(kern.AmwFehler) as f:                                       # ein fremder Agent nicht
            betrieb.pruefung_ersetzt(self.con, self.pid, "CC2", alt, "a1@x")
        self.assertIn("Bauer", str(f.exception))
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", alt, "gruen")
        with self.assertRaises(kern.AmwFehler) as f:                                       # nur offene
            betrieb.pruefung_ersetzt(self.con, self.pid, "CC1", alt, "a1@x")
        self.assertIn("schon GRÜN", str(f.exception))

    def test_a2169_schliesst_als_ersetzt_und_halt_zeigt_ersetzt(self):
        alt = self.bitte()
        neu = self.bitte(zweig="a1-b", sha="2" * 40)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", neu, "gruen")
        self.assertTrue(betrieb.ist_ersetzt(self.con.execute("SELECT * FROM pruefung WHERE id = ?", (alt,)).fetchone()))
        zeilen = dienst.seit_halt(self.con, self.pid, "CC1", "2000-01-01T00:00:00Z")
        self.assertIn(f"P{alt} ersetzt (TL) – a1@1111111", zeilen)
        self.assertIn(f"P{neu} GRÜN (TL) – a1-b@2222222", zeilen)
        self.assertFalse([z for z in zeilen if "ROT" in z])

    def test_alte_veraltet_gelten_als_ersetzt(self):
        prid = self.bitte()
        with db.schreiben(self.con):
            self.con.execute("UPDATE pruefung SET ergebnis = 'rot', bemerkung = 'veraltet – Paket fertig', ergebnis_utc = ? WHERE id = ?",
                             (db.jetzt(), prid))
        self.assertEqual(betrieb.ergebnis_text(self.con.execute("SELECT * FROM pruefung WHERE id = ?", (prid,)).fetchone()), "ersetzt")

    def test_kein_fehler_in_zaehlern_und_seite(self):
        alt, echt = self.bitte(), self.bitte(aid=self.andere, zweig="b1")
        betrieb.pruefung_ersetzt(self.con, self.pid, "CC1", alt, "a1-b@" + "2" * 40)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", echt, "rot", "Test fehlt")
        rot = self.con.execute("SELECT count(*) FROM pruefung WHERE " + betrieb.rot_echt_sql()).fetchone()[0]
        self.assertEqual(rot, 1)                                                          # nur das echte Rot
        self.assertEqual(verlauf.zusammenfassung(self.con, self.pid, "2000-01-01T00:00:00Z")["rot"], 1)
        d = verlauf.seit_daten(self.con, self.pid)                                        # Online-Seite rechnet daraus (web/api.php)
        self.assertEqual(verlauf.seit_zaehlen(d, d["ab"])["rot"], 1)
        a = workbench.daten_aufgabe(self.con, self.pid, self.aid)                         # Seite: Aufgabendetails zeigen „ersetzt“
        self.assertEqual([p["ergebnis"] for p in a["pruefungen"]], ["ersetzt"])
        b = workbench.daten_aufgabe(self.con, self.pid, self.andere)
        self.assertEqual([p["ergebnis"] for p in b["pruefungen"]], ["rot"])                # echtes Rot bleibt rot

    def test_leitstand_protokoll_zeigt_ersetzt(self):
        """P1022: das Live-Protokoll des Leitstands erkannte nur „veraltet – …“ – neue ersetzte Bitten standen dort als rot."""
        per_befehl, per_a2169, echt = self.bitte(), self.bitte(), self.bitte(aid=self.andere, zweig="b1")
        betrieb.pruefung_ersetzt(self.con, self.pid, "CC1", per_befehl, "a1-b@" + "2" * 40)
        neu = self.bitte(zweig="a1-c", sha="3" * 40)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", neu, "gruen")                 # A2169 schließt per_a2169 als „ersetzt – …“
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", echt, "rot", "Test fehlt")
        ende = {e["gegenstand"]: e["was"] for e in leitstand_protokoll.strom(self.con, self.pid) if e["art"] == "pruefung"
                and e["was"] != "gestellt"}
        self.assertEqual(ende, {f"P{per_befehl}": "ersetzt", f"P{per_a2169}": "ersetzt", f"P{neu}": "gruen", f"P{echt}": "rot"})

    def test_versionsnummer_frei(self):
        alt = self.bitte()
        betrieb.pruefung_ersetzt(self.con, self.pid, "CC1", alt, "a1-b@" + "2" * 40)
        belegend = self.con.execute("SELECT id FROM pruefung WHERE projekt_id = ? AND ergebnis IN ('offen', 'gruen')", (self.pid,)).fetchall()
        self.assertEqual(belegend, [])                                                    # dieselbe Auswahl wie versionsnummer.pruefen

    def test_befehlszeile(self):
        alt = self.bitte()
        pfad = os.path.join(self.ordner.name, "t.db")
        os.environ["AMW_DB"] = pfad
        aus = io.StringIO()
        try:
            with contextlib.redirect_stdout(aus):
                rc = cli.main(["--von", "CC1", "pruefung", "ersetzt", str(alt), "--durch", "a1-b@abc"])
                rc2 = cli.main(["--von", "CC1", "pruefung", "liste", "--alle"])
        finally:
            os.environ.pop("AMW_DB", None)
        self.assertEqual((rc, rc2), (0, 0), aus.getvalue())
        self.assertIn(f"P{alt} ersetzt (durch a1-b@abc)", aus.getvalue())
        self.assertIn(f"P{alt:<5} [ersetzt]", aus.getvalue())


if __name__ == "__main__":
    unittest.main()
