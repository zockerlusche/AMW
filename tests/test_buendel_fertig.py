"""A2292 (Bündeln ohne Agent): (1) Fenster-Pakete, die nach dem Grün auf „fertig“ gesetzt wurden, aber nie auf main kamen, sind
Bündel-Kandidaten (A2213, A2288 am 28.11.); Altfälle (auf main, in einer Version, Beleg auf main) nicht. (2) Bei buendel_ausliefern = an
weist `aufgabe fertig` einen Agenten ab, solange der grüne Stand nicht auf main ist; bei aus geht es. (3) Ein ausgelassenes riskantes
Paket („Lead liest, Merge-OK fehlt“) ist danach als „Lead liest“ markiert – sonst lehnte freigabe_merge das Merge-OK des Leads ab."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import betrieb, buendel_zusammensetzen as bz, db, kern, riskant
from tests import gleich_schalter
from tests import test_buendel_zusammensetzen as tbz

T1 = tbz.T1


class Grund(tbz.Grund):
    def fertig_setzen(self, aid, beleg):
        """Wie ein Coder vor A2292: nach dem Grün selbst fertig (direkt – der Weg über aufgabe fertig ist Teil von Punkt 2)."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = ?, fertig_utc = ? WHERE id = ?", (beleg, db.jetzt(), aid))

    def kopf(self, aid):
        return self.con.execute("SELECT sha FROM pruefung WHERE aufgabe_id = ? ORDER BY id DESC LIMIT 1", (aid,)).fetchone()[0]

    def ids(self):
        return [p["id"] for p in bz.kandidaten(self.con, self.pid)]

    def schalter(self, wert):
        gleich_schalter.setzen(self.con, self.pid, buendel_ausliefern=wert)


class FertigImBuendel(Grund):
    def test_fertig_und_nicht_auf_main_ist_kandidat(self):
        a = self.fenster("Limit-Ereignisse", T1, {"lib/a.py": "A = 1\n"})
        self.fertig_setzen(a, self.kopf(a)[:8])                                    # wie A2288: Beleg = Commit auf dem Zweig
        p = next(x for x in bz.kandidaten(self.con, self.pid) if x["id"] == a)
        self.assertEqual((p["art"], p["kopf"]), ("fenster", self.kopf(a)))
        r = bz.zusammensetzen(self.con, self.pid)
        self.assertEqual([x["id"] for x in r["drin"]], [a])                         # kommt wirklich mit

    def test_auf_main_kein_kandidat(self):
        a = self.fenster("schon drin", T1, {"lib/b.py": "B = 1\n"})
        self.git("merge", "-q", "--ff-only", f"fenster-A{a}")                       # der grüne Stand liegt auf main
        self.fertig_setzen(a, self.kopf(a)[:8])
        self.assertNotIn(a, self.ids())

    def test_altfaelle_kein_kandidat(self):
        """Früherer Weg: der Stapel wurde neu gebaut (andere SHA auf main), das Paket steht in einer Version bzw. sein Beleg auf main."""
        a = self.fenster("in Version", T1, {"lib/c.py": "C = 1\n"})
        self.fertig_setzen(a, "abc1234")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.0.0", zeit_utc=db.jetzt(), titel="1.0.0",
                         aufgaben=f"A{a - 1}, A{a}", eingetragen_von="TL")
        b = self.fenster("Beleg auf main", T1, {"lib/d.py": "D = 1\n"})
        self.git("cherry-pick", f"fenster-A{b}")                              # Inhalt auf main, neue SHA
        self.fertig_setzen(b, self.git("rev-parse", "HEAD")[:8])
        self.assertEqual([x for x in self.ids() if x in (a, b)], [])

    def test_gegenprobe_offen_wie_bisher_und_rot_nie(self):
        a = self.fenster("offen", T1, {"lib/e.py": "E = 1\n"})                      # nicht fertig: wie bisher Kandidat
        b = self.fenster("rot", T1, {"lib/f.py": "F = 1\n"})
        self.pruefung(b, f"fenster-A{b}", self.kopf(b), T1, ergebnis="rot")
        self.fertig_setzen(b, "x")
        self.assertEqual([x for x in self.ids() if x in (a, b)], [a])

    def test_aufgabe_fertig_bei_an_abgewiesen_bei_aus_angenommen(self):
        a = self.fenster("Paket", T1, {"lib/g.py": "G = 1\n"})
        self.schalter("an")
        with self.assertRaises(kern.AmwFehler) as f:
            kern.aufgabe_status(self.con, self.pid, "CC1", a, "fertig", beleg=self.kopf(a)[:8], zusammenfassung="fertig")
        self.assertIn("mit dem nächsten Bündel", str(f.exception))
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (a,)).fetchone()[0], "wartet")
        self.schalter("aus")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "fertig", beleg=self.kopf(a)[:8], zusammenfassung="fertig")
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (a,)).fetchone()[0], "fertig")

    def test_aufgabe_fertig_nach_auslieferung_und_vom_menschen(self):
        a = self.fenster("ausgeliefert", T1, {"lib/h.py": "H = 1\n"})
        self.schalter("an")
        kern.aufgabe_status(self.con, self.pid, kern.ENTWICKLER, a, "fertig", beleg="Mensch", zusammenfassung="selbst")   # der Mensch darf
        b = self.fenster("auf main", T1, {"lib/i.py": "I = 1\n"})
        self.git("merge", "-q", "--ff-only", f"fenster-A{b}")
        kern.aufgabe_status(self.con, self.pid, "CC1", b, "fertig", beleg=self.kopf(b)[:8], zusammenfassung="fertig")
        self.assertEqual([r[0] for r in self.con.execute("SELECT status FROM aufgabe WHERE id IN (?, ?) ORDER BY id", (a, b))],
                         ["fertig", "fertig"])


class LeadLiestMarkierung(Grund):
    def test_ausgelassenes_riskantes_paket_ist_lead_liest_und_merge_ok_geht(self):
        a = self.fenster("Server", T1, {"web/x.php": "<?php echo 1;\n"})          # riskant (Server-Code), nicht Release-Kette
        self.schalter("an")
        self.assertFalse(riskant.lead_liest(self.con, a))
        r = bz.zusammensetzen(self.con, self.pid)
        self.assertIn("Lead liest, Merge-OK fehlt", {p["id"]: p["grund"] for p in r["raus"]}[a])
        self.assertTrue(riskant.lead_liest(self.con, a))                           # vor A2292: nur bei release_main
        betrieb.freigabe_merge(self.con, self.pid, "TL", a)                         # vorher: „der Lead gibt es nur bei Lead liest“
        self.assertEqual([p["id"] for p in bz.zusammensetzen(self.con, self.pid)["drin"]], [a])

    def test_entscheidung_des_leads_bleibt(self):
        """Hat der Lead „Lead liest“ schon selbst gesetzt oder aufgehoben, setzt die AMW es nicht neu."""
        a = self.fenster("Server 2", T1, {"web/y.php": "<?php echo 2;\n"})
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="TL", art=riskant.LEAD_LIEST, aufgabe_id=a,
                         text='{"an": false}')
        bz.zusammensetzen(self.con, self.pid)
        self.assertEqual(self.markierungen(a), 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
