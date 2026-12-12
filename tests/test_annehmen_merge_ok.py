"""Paket 2896: nimmt der Lead ein p-Paket nach E4 an (amw paket annehmen), gilt das wie sein GRÜN bei „Lead liest“ (Paket 2858) als
Merge-OK für genau den angenommenen Stand. Vorher blieb es danach aus dem Bündel („Lead liest, Merge-OK fehlt – auffällig: frühere
Entscheidung E4“), zweimal am 12.12.; einmal lehnte freigabe merge direkt nach dem Annehmen sogar ab (noch nicht „Lead liest“), Minuten
später verlangte die Bündel-Runde es. Ein neuer Stand braucht ein neues OK; nimmt der Mensch an, bleibt es wie bisher."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from amw import arbeitspaket, betrieb, buendel_zusammensetzen as bz, db, kern, mergeliste, riskant
from tests import test_annehmen                 # als Modul: sonst sammelt unittest dessen Tests hier ein zweites Mal
from tests.test_mergeliste import Grund


class AnnehmenMergeOk(Grund):
    e4 = test_annehmen.Annehmen.e4                            # ohne die Tests von test_annehmen zu erben

    def setUp(self):
        super().setUp()
        self.plaetze(1)

    def merge_oks(self, aid):
        return [(r["von"], r["text"]) for r in self.con.execute(
            "SELECT von, text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'merge_ok' ORDER BY id", (aid,))]

    def im_buendel(self, aid):
        """(Kandidat?, Hindernis) – wie die Bündel-Runde das Paket sieht."""
        (p,) = [k for k in bz.kandidaten(self.con, self.pid) if k["id"] == aid] or [None]
        if not p:
            return False, None
        return True, bz._abnahme(self.con, self.pid, self.repo, p)[2]

    def test_lead_nimmt_an_merge_ok_fuer_den_stand_buendel_nimmt_es(self):
        aid, _, _ = self.e4()
        r = mergeliste.annehmen(self.con, self.pid, "TL", aid, "Test gelesen, passt")
        self.assertTrue(riskant.lead_liest(self.con, aid))                                  # durch die Annahme (E4 = auffällig)
        self.assertEqual(self.merge_oks(aid), [("TL", f"paket-A{aid}")])
        self.assertTrue(betrieb.merge_ok(self.con, self.pid, aid, f"paket-A{aid}"))
        self.assertTrue(r["merge_ok"])
        self.assertEqual(self.im_buendel(aid), (True, None))                                # kein „Merge-OK fehlt“
        self.assertTrue(mergeliste.eintrag(self.con, self.pid, aid)["freigegeben"])

    def test_lead_liest_schon_vorher(self):
        aid, _, _ = self.e4()
        bz.markieren(self.con, self.pid, aid, [("lead_liest", "vom Lead markiert")])
        mergeliste.annehmen(self.con, self.pid, "TL", aid, "gelesen")
        self.assertEqual(self.merge_oks(aid), [("TL", f"paket-A{aid}")])

    def test_neuer_stand_kein_merge_ok(self):
        aid, _, _ = self.e4()
        mergeliste.annehmen(self.con, self.pid, "TL", aid, "gelesen")
        with db.schreiben(self.con):                                                          # ein neuer Stand aus Prüfung C
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="paket_entscheidung",
                         aufgabe_id=aid, text=json.dumps({"zeile": "E7", "code": None, "kopf": "b" * 40}))
        self.assertIsNone(betrieb.merge_ok(self.con, self.pid, aid, f"paket-A{aid}"))       # genau der angenommene Stand – nicht der nächste

    def test_mensch_nimmt_an_kein_merge_ok(self):
        aid, _, _ = self.e4()
        r = mergeliste.annehmen(self.con, self.pid, kern.ENTWICKLER, aid, "gelesen")
        self.assertEqual(self.merge_oks(aid), [])
        self.assertFalse(r["merge_ok"])
        self.assertFalse(betrieb.merge_ok(self.con, self.pid, aid, f"paket-A{aid}"))
        drin, hindernis = self.im_buendel(aid)
        self.assertTrue(drin)
        self.assertIn("Merge-OK fehlt", hindernis or "")                                     # wie bisher

    def test_lead_liest_aufgehoben_kein_merge_ok(self):
        aid, _, _ = self.e4()
        with db.schreiben(self.con):                                                          # der Lead hat „Lead liest“ aufgehoben
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="TL", art=riskant.LEAD_LIEST,
                         aufgabe_id=aid, text=json.dumps({"an": False}))
        r = mergeliste.annehmen(self.con, self.pid, "TL", aid, "gelesen")
        self.assertEqual(self.merge_oks(aid), [])                                            # die AMW nimmt es selbst ab
        self.assertFalse(r["merge_ok"])

    def test_auf_agent_umgestellt_gruen_des_leads_auf_neuem_sha(self):     # P1902: dann zählt wieder die jüngste Prüfung
        aid, _, _ = self.e4()                                                                  # Entscheidung mit Kopf liegt vor
        bz.markieren(self.con, self.pid, aid, [("auffaellig", "frühere Entscheidung E4")])
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="agent")                     # der Lead leitet nach E4 an einen Fenster-Agenten um
        with db.schreiben(self.con):
            prid = db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=f"fenster-A{aid}", sha="c" * 40,
                                bauer="CC1", pruefer="TL", punkte="neuer Stand", ergebnis="offen", angefragt_utc=db.jetzt())
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.assertIn(("TL", f"fenster-A{aid}"), self.merge_oks(aid))                       # A2858 auf dem neuen Stand
        self.assertTrue(betrieb.merge_ok(self.con, self.pid, aid, f"fenster-A{aid}"))      # nicht am alten Kopf der Entscheidung gemessen

    def test_rueckmeldung_nennt_das_merge_ok(self):
        from amw import cli
        aid, kopf, _ = self.e4()
        aus = io.StringIO()
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "CLAUDECODE": "", "CLAUDE_CODE_MESSAGING_SOCKET": ""}), \
                contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["--projekt", "Spiel", "--von", "TL", "paket", "annehmen", str(aid), "--grund", "gelesen"])
        self.assertEqual(rc, 0, aus.getvalue())
        self.assertIn(f"Merge-OK für paket-A{aid}@{(kopf or '')[:8]}", aus.getvalue())
        self.assertNotIn("amw paket freigeben", aus.getvalue())                             # kein zweiter Schritt mehr nötig


if __name__ == "__main__":
    unittest.main()
