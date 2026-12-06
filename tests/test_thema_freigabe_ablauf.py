"""A2351 (W2527, TH163 Fassung 7 FREIGABE-ABLAUF; ersetzt A2331): bei thema_freigabe = co+lead braucht jede Fassung vor dem Menschen
das Ja des Prüfers, der NICHT Autor ist – Text vom Co-Entwickler → Ja des Leads, vom Lead → Ja des Co, vom Menschen → keins (Text
eines anderen Agenten → Lead). Bis dahin Status „wartet auf Ja von <Name> (<Rolle>)“, kein Hauptknopf – der Mensch gibt nur eigens trotzdem frei (A2555), nicht unter
„Für dich“. Das fehlende Ja ist eine Aufgabe des Prüfers: der Lead bekommt sie als Lead-Aufgabe, den Co weckt ein Auftrag. Wer nicht
zustimmt, gibt mit Grund zurück (Auftrag an den Pfleger). Offene Einwände sperren weiter (A2305)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import cli, db, gegenlesen, kern, leadaufgaben, themen


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Produkt", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CO", None), ("CC1", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="CO", thema_freigabe="co+lead")

    def thema(self, autor, name="Anmeldung", text="Fassung eins."):
        tid = themen.neu(self.con, self.pid, "TL", name, pfleger=autor)
        themen.pflegen(self.con, self.pid, autor, tid, text)
        return tid

    def st(self, tid):
        return themen.status(self.con, themen.finden(self.con, self.pid, tid))

    def post(self, an, art="auftrag"):
        return [tuple(r) for r in self.con.execute("SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                   " WHERE e.agent = ? AND n.art = ? ORDER BY n.id", (an, art))]


class Regel(Grund):
    def test_wer_ja_geben_muss_je_autor(self):
        self.assertEqual(themen.ja_noetig(self.con, self.pid, "CO"), ["lead"])            # Text vom Co → Lead
        self.assertEqual(themen.ja_noetig(self.con, self.pid, "TL"), ["co"])              # Text vom Lead → Co
        self.assertEqual(themen.ja_noetig(self.con, self.pid, kern.ENTWICKLER), [])       # Text vom Menschen → keins
        self.assertEqual(themen.ja_noetig(self.con, self.pid, "CC1"), ["lead"])           # anderer Agent → Lead
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="")
        self.assertEqual(themen.ja_noetig(self.con, self.pid, "TL"), [])                  # ohne Co: kein Ja nötig

    def test_autor_co_wartet_auf_lead(self):
        tid = self.thema("CO")
        s = self.st(tid)
        self.assertEqual((s["status"], s["text"], s["ja_warten"]), ("ja", "wartet auf Ja von TL (Lead)", ["lead"]))
        self.assertNotIn("freigeben", themen.handlungen(s))
        self.assertTrue(s["freigeben_ohne_ja"])                                           # A2555: trotzdem (eigener Test)
        self.assertEqual(themen.fuer_dich(self.con, self.pid), [])                          # nicht beim Menschen
        z = themen.ja_geben(self.con, self.pid, "TL", tid)
        self.assertEqual((z["status"], z["ja_fehlt"]), ("dich", ["Co-Entwickler"]))       # das Ja des Autors wird nie verlangt
        self.assertIn("freigeben", themen.handlungen(z))
        self.assertEqual([x["id"] for x in themen.fuer_dich(self.con, self.pid)], [tid])
        self.assertEqual(themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)["status"], "frei")

    def test_autor_lead_wartet_auf_co(self):
        tid = self.thema("TL")
        self.assertEqual((self.st(tid)["status"], self.st(tid)["ja_warten"]), ("ja", ["co"]))
        self.assertEqual(themen.ja_geben(self.con, self.pid, "CO", tid)["status"], "dich")

    def test_neue_fassung_wartet_wieder(self):
        tid = self.thema("CO")
        themen.ja_geben(self.con, self.pid, "TL", tid)
        themen.pflegen(self.con, self.pid, "CO", tid, "Fassung zwei.")
        self.assertEqual(self.st(tid)["status"], "ja")

    def test_nur_der_mensch_und_projekt_mensch_ohne_ja(self):
        tid = self.thema("CO")
        themen.nur_mensch_setzen(self.con, self.pid, "CO", tid)
        self.assertEqual(self.st(tid)["status"], "dich")                                  # „nur der Mensch“: kein Ja davor
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, thema_freigabe="mensch")
        t2 = self.thema("CO", name="Abmelden")
        self.assertEqual(self.st(t2)["status"], "dich")
        self.assertNotIn("ja_warten", self.st(t2))

    def test_offene_einwaende_sperren_weiter(self):
        tid = self.thema("CO")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.ANGESTOSSEN,
                         text=json.dumps({"thema": tid, "fassung": 1, "rolle": "gegenlesen", "modell": "opus"}))
        gegenlesen.abschliessen(self.con, self.pid, tid, 1, {"einwaende": "- Z. 1 unklar.", "usd": 0.1, "modell": "opus"}, lauf=3)
        self.assertEqual(self.st(tid)["status"], "arbeit")                                # A2305: der Pfleger ist dran
        with self.assertRaisesRegex(kern.AmwFehler, "offene Einwände"):
            themen.ja_geben(self.con, self.pid, "TL", tid)
        themen.einwaende_erledigt(self.con, self.pid, "CO", tid, "Steht in Abschnitt 1.")
        self.assertEqual(self.st(tid)["status"], "ja")                                    # beantwortet → jetzt das Ja des Leads


class Wecken(Grund):
    def test_lead_bekommt_eine_lead_aufgabe(self):
        tid = self.thema("CO")
        x = [y for y in leadaufgaben.liste(self.con, self.pid) if y["art"] == "thema_ja"]
        self.assertEqual([y["schluessel"] for y in x], [f"TH{tid}-F1"])
        self.assertIn(f"amw thema freigeben TH{tid}", x[0]["befehl"])
        self.assertIn(f"amw thema zurueck TH{tid} --notiz", x[0]["befehl"])
        self.assertEqual(leadaufgaben._ref(x[0]), f"TH{tid}")
        leadaufgaben.zuteilen(self.con, self.pid)
        self.assertIn(f"TH{tid}", self.post("TL")[-1][0])                                  # geweckt mit genau dieser Aufgabe
        themen.ja_geben(self.con, self.pid, "TL", tid)
        self.assertEqual([y for y in leadaufgaben.liste(self.con, self.pid) if y["art"] == "thema_ja"], [])

    def test_co_bekommt_einen_auftrag_einmal_je_fassung(self):
        tid = self.thema("TL")
        self.assertEqual(themen.ja_runde(self.con), [f"Ja-Auftrag an CO: TH{tid} Fassung 1"])
        kurz, text = self.post("CO")[-1]
        self.assertIn(f"TH{tid}", kurz)
        self.assertIn(f"amw thema freigeben TH{tid}", text)
        self.assertEqual(themen.ja_runde(self.con), [])                                   # nicht doppelt
        self.assertEqual([y for y in leadaufgaben.liste(self.con, self.pid) if y["art"] == "thema_ja"], [])   # nicht beim Lead
        themen.pflegen(self.con, self.pid, "TL", tid, "Fassung zwei.")
        self.assertEqual(themen.ja_runde(self.con), ["Ja-Aufträge von selbst beendet: 1", f"Ja-Auftrag an CO: TH{tid} Fassung 2"])

    def offen(self, an):
        return [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ?"
                                               " AND n.art = 'auftrag' AND e.status != 'erledigt' AND n.kurz LIKE '%dein Ja als Prüfer%'", (an,))]

    def test_alte_ja_auftraege_enden_von_selbst(self):
        """Lead #37701 (Einwand 5): neue Fassung oder Zurück beendet den offenen Ja-Auftrag bzw. Weckruf der alten Fassung selbst."""
        tid = self.thema("TL")                                                              # Co ist Prüfer
        themen.ja_runde(self.con)
        self.assertEqual(len(self.offen("CO")), 1)
        themen.pflegen(self.con, self.pid, "TL", tid, "Fassung zwei.")
        self.assertIn("Ja-Aufträge von selbst beendet: 1", themen.ja_runde(self.con))
        self.assertEqual(self.offen("CO"), [f"TH{tid} „Anmeldung“ Fassung 2: dein Ja als Prüfer"])   # nur die neue
        themen.zurueck(self.con, self.pid, kern.ENTWICKLER, tid, "anders")
        themen.ja_runde(self.con)
        self.assertEqual(self.offen("CO"), [])
        t2 = self.thema("CO", name="Abmelden")                                              # Lead ist Prüfer: Lead-Aufgabe
        leadaufgaben.zuteilen(self.con, self.pid)
        self.assertEqual(len(self.offen("TL")), 1)
        themen.pflegen(self.con, self.pid, "CO", t2, "Fassung zwei.")
        themen.ja_runde(self.con)
        self.assertEqual(self.offen("TL"), [])                                              # der alte Weckruf ist beendet
        self.assertEqual([y["schluessel"] for y in leadaufgaben.liste(self.con, self.pid) if y["art"] == "thema_ja"], [f"TH{t2}-F2"])
        leadaufgaben.zuteilen(self.con, self.pid)                                           # … und die neue Fassung kommt neu
        self.assertEqual(self.offen("TL"), [f"Lead-Aufgabe: TH{t2} „Abmelden“ Fassung 2: dein Ja als Prüfer"])
        themen.ja_geben(self.con, self.pid, "TL", t2)                                       # Ja gegeben: auch erledigt
        themen.ja_runde(self.con)
        self.assertEqual(self.offen("TL"), [])

    def test_pruefer_gibt_mit_grund_zurueck(self):
        tid = self.thema("CO")
        for von in ("CC1", "CO"):                                                          # weder ein anderer noch der Autor
            with self.subTest(von=von), self.assertRaisesRegex(kern.AmwFehler, "nur der Mensch"):
                themen.zurueck(self.con, self.pid, von, tid, "so nicht")
        z = themen.zurueck(self.con, self.pid, "TL", tid, "Abschnitt 2 widerspricht B1")
        self.assertEqual(z["status"], "arbeit")
        kurz, text = self.post("CO")[-1]
        self.assertIn("zurück", kurz)
        self.assertIn("Notiz von TL", text)
        self.assertIn("Abschnitt 2 widerspricht B1", text)


class Abfragen(Grund):
    """Lead #37756 (L4886): /api/leitstand fragt gleich oft wie vorher – die Lead-Aufgabe „Ja als Prüfer“ kostet ohne co+lead keine
    Abfrage, mit co+lead keine Einzelabfrage je Thema."""
    def zaehlen(self):
        n = []
        self.con.set_trace_callback(n.append)
        try:
            x = leadaufgaben.liste(self.con, self.pid)
        finally:
            self.con.set_trace_callback(None)
        return n, x

    def test_projekt_mensch_ohne_abfrage_auf_themen(self):
        self.thema("CO")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, thema_freigabe="mensch")
        n, x = self.zaehlen()
        self.assertEqual([s for s in n if "thema" in s], [])
        self.assertEqual([y for y in x if y["art"] == "thema_ja"], [])

    def test_co_lead_ohne_einzelabfrage_der_fassung(self):
        tid = self.thema("CO")
        f = self.con.execute("SELECT zeit_utc FROM thema_fassung WHERE thema_id = ? AND nr = 1", (tid,)).fetchone()[0]
        n, x = self.zaehlen()
        self.assertEqual([y["seit_utc"] for y in x if y["art"] == "thema_ja"], [f])
        self.assertEqual([s for s in n if "FROM thema_fassung WHERE thema_id" in s and "nr =" in s], [])


class Befehlszeile(Grund):
    def cli(self, *argv):
        aus = io.StringIO()
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "CLAUDECODE": "1", "CLAUDE_CODE_MESSAGING_SOCKET": ""}), \
                contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["--projekt", "Produkt", *argv])
        return rc, aus.getvalue()

    def test_status_und_zurueck(self):
        tid = self.thema("CO")
        rc, aus = self.cli("--von", "TL", "thema", "status")
        self.assertEqual(rc, 0, aus)
        zeile = next(z for z in aus.splitlines() if z.startswith(f"TH{tid}"))
        self.assertIn("wartet auf Ja von TL (Lead)", zeile)
        self.assertNotIn("Ja fehlt", zeile)
        rc, aus = self.cli("--von", "TL", "thema", "zurueck", f"TH{tid}", "--notiz", "noch nicht")
        self.assertEqual(rc, 0, aus)
        self.assertIn("in Arbeit", aus)


if __name__ == "__main__":
    unittest.main()
