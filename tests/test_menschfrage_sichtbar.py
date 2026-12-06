"""A2532 (Marcel 15:15, TL #41702): die Tagesgrenze der Planer sichtbar – im Leitstand unter Team › Im Hintergrund „Planer · 3,20 / 5 $
heute“, an der Grenze rot „Grenze erreicht · weiter morgen“ mit Weg zur Frage in „Für dich“. Daten: leitstand_amw.team(…)["planer"]."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, leitstand_amw, menschfrage, planer
from tests.test_menschfrage import Grund


class PlanerImTeam(Grund):
    def planer(self):
        return leitstand_amw.team(self.con, self.pid, lambda *a, **k: "")["planer"]

    def test_ohne_planer_heute_nichts(self):
        self.assertIsNone(self.planer())

    def test_kosten_heute_und_grenze(self):
        self.kosten(3.2)
        self.assertEqual(self.planer(), {"heute_usd": 3.2, "grenze": 5.0, "erreicht": False, "frage": None})

    def test_grenze_erreicht_mit_frage(self):
        self.kosten(5.01)
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 7, 1, "TL")
        fid = menschfrage.planer_grenze_fragen(self.con, self.pid)
        self.assertEqual(self.planer(), {"heute_usd": 5.01, "grenze": 5.0, "erreicht": True, "frage": fid})

    def test_beantwortet_keine_frage_mehr(self):
        self.kosten(5.01)
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 7, 1, "TL")
        fid = menschfrage.planer_grenze_fragen(self.con, self.pid)
        from amw import kern
        kern.frage_antworten(self.con, self.pid, fid, "option", "B", "workbench")
        self.assertIsNone(self.planer()["frage"])
        self.assertTrue(json.dumps(self.planer()))


from tests.test_limithalt import Grund as _LGrund  # noqa: E402


class Wochenlimit(_LGrund):
    """A2532: der Halt beim Wochenlimit kam beim Menschen als Text mit Befehlen („amw weiter …“) – jetzt als Frage mit Knöpfen:
    A Weiter arbeiten (Halt aufheben) / B Angehalten lassen bis zum Wochenwechsel. A hebt den Halt auf (wie amw weiter)."""

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? AND an = 'entwickler'", (self.pid,)).fetchall()

    def test_halt_stellt_eine_frage_statt_befehlen(self):
        self.runde(95.0)
        (f,) = self.fragen()
        self.assertEqual([o["kenn"] for o in json.loads(f["optionen"])], ["A", "B"])
        an_mensch = [r[0] for r in self.con.execute("SELECT n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                     " WHERE e.agent = 'Entwickler' AND n.kurz LIKE 'Wochenlimit-Halt%'")]
        self.assertFalse([t for t in an_mensch if "amw " in (t or "")])                 # kein Befehl zum Abtippen

    def test_a_hebt_den_halt_auf(self):
        from amw import kern, limithalt
        self.runde(95.0)
        self.assertEqual(self.gehalten(), ["CC1", "CC2"])
        (f,) = self.fragen()
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "workbench")
        self.assertEqual(limithalt.aktive(self.con, self.pid), [])


class Warnzeile(Grund):
    """A2532 (Marcel 15:15): die Warnzeile im Leitstand nennt jede offene Entscheidung der AMW an den Menschen und führt zur Frage."""

    def test_offene_frage_steht_in_den_warnungen_bis_zur_antwort(self):
        from amw import kern, ueberwachung
        self.kosten(5.01)
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 7, 1, "TL")
        fid = menschfrage.planer_grenze_fragen(self.con, self.pid)
        w = [x for x in ueberwachung.warnungen(self.con, self.pid) if x["art"] == "frage"]
        self.assertEqual([x["frage"] for x in w], [fid])
        self.assertIn("Tagesgrenze", w[0]["text"])
        kern.frage_antworten(self.con, self.pid, fid, "option", "B", "workbench")
        self.assertFalse([x for x in ueberwachung.warnungen(self.con, self.pid) if x["art"] == "frage"])


class Gegenleser(Grund):
    """A2532 (TL #41802): nur die Kosten der Gegenleser heute im Team – keine Grenze."""

    def test_kosten_heute(self):
        from amw import gegenlesen
        team = lambda: leitstand_amw.team(self.con, self.pid, lambda *a, **k: "")["gegenleser"]   # noqa: E731
        self.assertIsNone(team())
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.FERTIG,
                         text=json.dumps({"thema": 1, "fassung": 1, "rolle": "gegenlesen", "usd": 0.42}))
        self.assertEqual(team(), 0.42)
