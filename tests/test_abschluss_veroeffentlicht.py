"""A2679 (Marcel 08.12. 06:46, TH158 F6 Ebene 3): Das Abschluss-Ja des Menschen im Projektweg ist die Freigabe zur Veröffentlichung.
Kein zweiter Knopf „Abnehmen“ mehr – weder im Projektweg noch auf der Startseite noch unter „Für dich“. Mit dem Ja steht die Abnahme
(bogen_abgenommen), die Runde des Dienstes veröffentlicht danach einmal nach den Projekteinstellungen (meilenstein; bei „sofort“ ist
schon veröffentlicht). Ohne Remote origin: nichts, nur Protokoll. Fehler bei Push/Release: Warnung im Leitstand. Meilensteine, die der
Mensch vor A2679 per Abschluss-Ja abgenommen hat (M16/M23 am 08.12.), veröffentlicht die AMW einmal nach dem Live."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from typing import Any

from amw import db, fuer_dich, kern, planansicht, projektweg, projektweg_seite, ueberwachung, veroeffentlichung, workbench
from tests import gleich_schalter
from tests import test_auslieferung as ta
from tests.test_veroeffentlichung import Ebenen


class AbschlussJa(unittest.TestCase):
    con: Any
    pid: Any
    repo: Any
    sha: Any
    extern_aufrufe: Any
    setUp_kette, g, stand, extern, kette, gruen, gesamtlauf = (ta.Kette.setUp, ta.Kette.g, ta.Kette.stand, ta.Kette.extern, ta.Kette.kette,
                                                               ta.Kette.gruen, ta.Kette.gesamtlauf)
    setUp, fern, bogen_fertig, lauf = Ebenen.setUp, Ebenen.fern, Ebenen.bogen_fertig, Ebenen.lauf

    def ausgeliefert(self):
        self.gruen()
        self.gesamtlauf()
        self.kette().ausliefern("neu")                                                        # v1.1.0 lokal live, nicht gepusht

    def bericht(self, bid):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="abschluss_bericht",
                         bogen_id=bid, text=json.dumps({"bogen": bid, "dokument": 1}))

    def ja(self, bid, von=None):
        self.bericht(bid)
        return planansicht.freigeben(self.con, self.pid, von or kern.ENTWICKLER, bid, "abschluss")

    def runde(self, lauf=None):
        return veroeffentlichung.runde(self.con, self.pid, lauf=lauf or self.lauf, repo=self.repo)

    def kein_abnehmen_eintrag(self):
        self.assertNotIn("zur_abnahme", workbench.daten_start(self.con, self.pid))
        eintraege = fuer_dich.sammeln(self.con, self.pid)["eintraege"]                    # auch nicht unter „Für dich“ (Ziel Startseite)
        self.assertFalse([e for e in eintraege if e["art"] == "abnahme" and (e.get("ziel") or {}).get("sicht") == "start"], eintraege)

    def test_ja_ist_die_abnahme_und_die_runde_veroeffentlicht(self):
        self.ausgeliefert()
        bid = self.bogen_fertig()
        self.ja(bid)
        a = veroeffentlichung.abgenommen(self.con, self.pid, bid)
        self.assertIsNotNone(a)
        self.assertEqual(json.loads(a["text"])["quelle"], "abschluss_ja")
        self.assertEqual(self.fern("refs/tags/v1.1.0"), None)                                 # das Ja selbst pusht nicht (Dienst)
        self.kein_abnehmen_eintrag()
        aus = self.runde()
        self.assertTrue(aus and aus[0].startswith("Veröffentlicht: 1.1.0"), aus)
        self.assertEqual(self.fern("refs/tags/v1.1.0^{commit}"), self.sha)
        self.assertEqual(len([b for b in self.extern_aufrufe if b[0] == "gh"]), 1)
        self.assertEqual(veroeffentlichung.stand(self.con, self.pid, bid), {"version": "1.1.0"})
        self.assertEqual(self.runde(), [])                                                    # einmal
        self.assertEqual(len([b for b in self.extern_aufrufe if b[0] == "gh"]), 1)
        x = next(x for x in projektweg_seite.abschluss(self.con, self.pid, projektweg.freigaben(self.con, self.pid)) if x["bogen"] == bid)
        self.assertEqual(x["veroeffentlicht"], {"version": "1.1.0"})                         # Projektweg: „veröffentlicht 1.1.0“

    def test_ohne_origin_nichts_nur_protokoll(self):
        self.ausgeliefert()
        self.g("remote", "remove", "origin")
        bid = self.bogen_fertig()
        self.ja(bid)
        aus = self.runde()
        self.assertIn("kein Remote origin", aus[0])
        self.assertFalse([b for b in self.extern_aufrufe if b[0] == "gh"])
        self.assertEqual(veroeffentlichung.stand(self.con, self.pid, bid), {"ohne_ziel": True})
        self.assertIsNone(veroeffentlichung.warnung(self.con, self.pid))                     # keine Warnung
        self.assertEqual(self.runde(), [])

    def test_fehler_warnung_im_leitstand(self):
        self.ausgeliefert()
        bid = self.bogen_fertig()
        self.ja(bid)

        def kaputt(befehl, ordner):
            if befehl[0] == "gh":
                return 1, "HTTP 401: Bad credentials"
            return self.lauf(befehl, ordner)
        aus = self.runde(kaputt)
        self.assertIn("ging nicht", aus[0])
        w = [x for x in ueberwachung.warnungen(self.con, self.pid) if x["art"] == "veroeffentlichung"]
        self.assertEqual(len(w), 1)
        self.assertIn("Bad credentials", w[0]["text"])
        self.assertIn("fehler", veroeffentlichung.stand(self.con, self.pid, bid) or {})
        self.assertEqual(self.runde(), [])                                                    # kein Dauerversuch je Runde

    def test_sofort_aendert_das_ja_nichts(self):
        gleich_schalter.setzen(self.con, self.pid, veroeffentlichen='sofort')
        bid = self.bogen_fertig()
        self.ja(bid)
        self.assertIsNone(veroeffentlichung.abgenommen(self.con, self.pid, bid))
        self.assertEqual(self.runde(), [])

    def test_vor_a2679_abgenommen_wird_einmal_veroeffentlicht(self):
        self.ausgeliefert()
        bid = self.bogen_fertig()
        with db.schreiben(self.con):                                                          # wie M16/M23 am 08.12.: nur das Abschluss-Ja
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art="meilenstein_frei",
                         bogen_id=bid, text=json.dumps({"bogen": bid, "art": "abschluss", "an": True}))
        self.assertIsNone(veroeffentlichung.abgenommen(self.con, self.pid, bid))
        aus = self.runde()
        self.assertTrue(aus and aus[0].startswith("Veröffentlicht: 1.1.0"), aus)
        self.assertIsNotNone(veroeffentlichung.abgenommen(self.con, self.pid, bid))
        self.assertEqual(self.runde(), [])

    def test_ohne_ja_des_menschen_nichts(self):
        self.ausgeliefert()
        self.bogen_fertig()                                                                   # fertig, aber kein Abschluss-Ja
        self.assertEqual(self.runde(), [])
        self.assertFalse([b for b in self.extern_aufrufe if b[0] == "gh"])


if __name__ == "__main__":
    unittest.main()
