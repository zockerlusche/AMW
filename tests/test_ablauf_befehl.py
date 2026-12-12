"""A2892 (TH180 OP5): Haltepunkte setzen/entfernen/weiter und „Verwerfen“ der Ablauf-Ordnung per Befehl (amw ablauf …) über
ablauf_api.haltepunkt / ordnung_verwerfen. Erlaubt: der Mensch (im eigenen Terminal), der Co-Entwickler (rechte.steuert, A2380) und der
Lead nur mit --grund; andere Agenten weist die AMW mit Grund ab. Ein Test je Rolle; die Seite (der Mensch am PC) bleibt, wie sie war."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from amw import ablauf_api, cli, db, haltepunkte, kern, reihenfolge
from tests.test_zeitplan import Grund

MENSCH = kern.ENTWICKLER
SITZUNG = ("AMW_AGENT", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_SOCKET")


class AblaufBefehl(Grund):
    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CO")
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            e["co_entwickler"] = "CO"
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))
        self.a = self.paket("erstes", "CC1")
        self.b = self.paket("danach", "CC1", nach=[self.a])

    # --- Hilfen ---------------------------------------------------------------------------------------------------------------

    def cli(self, von, *args, sitzung=False):
        """amw --projekt P --von <von> ablauf … – ohne Agenten-Sitzung (der Mensch im eigenen Terminal), sitzung=True: aus einer."""
        umgebung = {k: v for k, v in os.environ.items() if k not in SITZUNG}
        if sitzung:
            umgebung["CLAUDECODE"] = "1"
        with mock.patch.dict(os.environ, umgebung, clear=True), \
                contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as f:
            rc = cli.main(["--projekt", "P", "--von", von, "ablauf", *args])
        return rc, o.getvalue() + f.getvalue()

    def ereignisse(self, art):
        return [(r["von"], r["text"]) for r in self.con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?"
                                                                 " ORDER BY id", (self.pid, art))]

    def halte(self):
        return {h["id"]: h for h in haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid))}

    def neue_ordnung(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=MENSCH, art=reihenfolge.ORDNUNG,
                         text=json.dumps({"zeilen": [[self.a], [self.b]]}))
        self.assertTrue(reihenfolge.ordnung(self.con, self.pid))

    def setzen(self, von, *mehr):
        rc, aus = self.cli(von, "haltepunkt", "setzen", "stopp", "--nach", f"A{self.a}", *mehr)
        self.assertEqual(rc, 0, aus)
        hid = max(self.halte())
        return hid, aus

    # --- je Rolle -------------------------------------------------------------------------------------------------------------

    def test_mensch_setzen_weiter_entfernen_verwerfen(self):
        hid, aus = self.setzen(MENSCH)
        self.assertIn(f"Haltepunkt {hid} gesetzt", aus)
        self.assertIn(f"Stopp hinter A{self.a}", aus)
        h = self.halte()[hid]
        self.assertEqual((h["art"], h["stelle"], h["von"]), ("stopp", ("paket", self.a), MENSCH))
        rc, aus = self.cli(MENSCH, "haltepunkt", "weiter", str(hid))
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.halte()[hid]["weiter"], "weiter vom Menschen – gelaufen")
        rc, aus = self.cli(MENSCH, "haltepunkt", "setzen", "pruefpunkt", "--zeile", f"A{self.b}")
        self.assertEqual(rc, 0, aus)
        zweiter = max(self.halte())
        self.assertEqual(self.halte()[zweiter]["stelle"], ("zeile", f"A{self.b}"))
        rc, aus = self.cli(MENSCH, "haltepunkt", "entfernen", str(zweiter))
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.halte()[zweiter]["entfernt"])
        self.neue_ordnung()
        rc, aus = self.cli(MENSCH, "verwerfen")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Ordnung verworfen", aus)
        self.assertIsNone(reihenfolge.ordnung(self.con, self.pid))
        self.assertEqual(self.ereignisse(ablauf_api.BEFEHL_GRUND), [], "ohne Grund kein Vermerk")

    def test_mensch_nur_im_eigenen_terminal(self):
        rc, aus = self.cli(MENSCH, "haltepunkt", "setzen", "stopp", "--nach", f"A{self.a}", sitzung=True)
        self.assertEqual(rc, 1)
        self.assertIn("nicht aus einer Agenten-Sitzung", aus)
        self.neue_ordnung()
        rc, aus = self.cli(MENSCH, "verwerfen", sitzung=True)
        self.assertEqual(rc, 1)
        self.assertEqual(self.halte(), {})
        self.assertTrue(reihenfolge.ordnung(self.con, self.pid), "nichts verworfen")

    def test_co_entwickler_ohne_grund(self):
        hid, _ = self.setzen("CO")
        self.assertEqual(self.halte()[hid]["von"], "CO")
        rc, aus = self.cli("CO", "haltepunkt", "weiter", str(hid))
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.halte()[hid]["durch"], "CO", "der Co-Entwickler sagt weiter wie der Mensch")
        hid2, _ = self.setzen("CO")
        rc, aus = self.cli("CO", "haltepunkt", "entfernen", str(hid2))
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.halte()[hid2]["entfernt"])
        self.neue_ordnung()
        rc, aus = self.cli("CO", "verwerfen")
        self.assertEqual(rc, 0, aus)
        self.assertIsNone(reihenfolge.ordnung(self.con, self.pid))
        self.assertEqual(self.ereignisse(reihenfolge.ORDNUNG_ENDE), [("CO", "")])

    def test_lead_nur_mit_grund(self):
        rc, aus = self.cli("TL", "haltepunkt", "setzen", "stopp", "--nach", f"A{self.a}")
        self.assertEqual(rc, 1)
        self.assertIn("--grund", aus)
        self.assertEqual(self.halte(), {}, "ohne Grund nichts gesetzt")
        hid, _ = self.setzen("TL", "--grund", "Kunde will erst A abnehmen")
        self.assertEqual(self.halte()[hid]["von"], "TL")
        self.assertEqual([json.loads(t) for _, t in self.ereignisse(ablauf_api.BEFEHL_GRUND)],
                         [{"aktion": "setzen", "haltepunkt": hid, "grund": "Kunde will erst A abnehmen"}])
        for aktion in ("weiter", "entfernen"):
            rc, aus = self.cli("TL", "haltepunkt", aktion, str(hid))
            self.assertEqual(rc, 1, aktion)
            self.assertIn("--grund", aus)
        self.assertFalse(self.halte()[hid]["weiter"] or self.halte()[hid]["entfernt"])
        rc, aus = self.cli("TL", "haltepunkt", "weiter", str(hid), "--grund", "abgenommen")
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.halte()[hid]["weiter"])
        hid2, _ = self.setzen("TL", "--grund", "noch einmal")
        rc, aus = self.cli("TL", "haltepunkt", "entfernen", str(hid2), "--grund", "doch nicht")
        self.assertEqual(rc, 0, aus)
        self.assertTrue(self.halte()[hid2]["entfernt"])
        self.assertEqual([(v, json.loads(t)["aktion"]) for v, t in self.ereignisse(ablauf_api.BEFEHL_GRUND)],
                         [("TL", "setzen"), ("TL", "weiter"), ("TL", "setzen"), ("TL", "entfernen")])
        self.neue_ordnung()
        rc, aus = self.cli("TL", "verwerfen")
        self.assertEqual(rc, 1)
        self.assertIn("--grund", aus)
        self.assertTrue(reihenfolge.ordnung(self.con, self.pid), "ohne Grund nichts verworfen")
        rc, aus = self.cli("TL", "verwerfen", "--grund", "M2 geht vor")
        self.assertEqual(rc, 0, aus)
        self.assertIsNone(reihenfolge.ordnung(self.con, self.pid))
        self.assertEqual([(v, json.loads(t)) for v, t in self.ereignisse(reihenfolge.ORDNUNG_ENDE)], [("TL", {"grund": "M2 geht vor"})])

    def test_anderer_agent_mit_grund_abgewiesen(self):
        hid, _ = self.setzen(MENSCH)
        self.neue_ordnung()
        for args in (("haltepunkt", "setzen", "pruefpunkt", "--nach", f"A{self.b}"), ("haltepunkt", "weiter", str(hid)),
                     ("haltepunkt", "entfernen", str(hid)), ("verwerfen",)):
            for mehr in ((), ("--grund", "ich will")):
                rc, aus = self.cli("CC1", *args, *mehr)
                self.assertEqual(rc, 1, (args, mehr))
                self.assertIn("CC1 darf das nicht", aus)
                self.assertIn("Co-Entwickler", aus)
        self.assertEqual(list(self.halte()), [hid])
        self.assertFalse(self.halte()[hid]["weiter"] or self.halte()[hid]["entfernt"])
        self.assertTrue(reihenfolge.ordnung(self.con, self.pid))
        with self.assertRaises(kern.AmwFehler):
            ablauf_api.ordnung_verwerfen(self.con, self.pid, "CC2", "Grund", befehl=True)

    # --- Regeln und Seite bleiben -----------------------------------------------------------------------------------------------

    def test_regeln_der_haltepunkte_gelten_auch_per_befehl(self):
        self.setzen("CO")
        rc, aus = self.cli("CO", "haltepunkt", "setzen", "stopp", "--nach", f"A{self.a}")
        self.assertEqual(rc, 1)
        self.assertIn("steht schon", aus)
        rc, aus = self.cli("CO", "haltepunkt", "setzen", "pause", "--nach", f"A{self.b}")
        self.assertEqual(rc, 1)
        self.assertIn("Pause braucht ein Ende", aus)
        rc, aus = self.cli("CO", "haltepunkt", "weiter", "999999")
        self.assertEqual(rc, 1)
        self.assertIn("gibt es nicht", aus)
        rc, aus = self.cli("CO", "haltepunkt", "setzen", "stopp")
        self.assertEqual(rc, 1, "ohne --nach/--zeile")
        rc, aus = self.cli("CO", "verwerfen")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Keine gespeicherte Ordnung", aus)

    def test_seite_bleibt_der_mensch(self):
        r = ablauf_api.haltepunkt(self.con, self.pid, "setzen", {"nach": {"paket": self.a}, "art": "stopp"})
        self.assertEqual(self.halte()[r["id"]]["von"], MENSCH)
        ablauf_api.haltepunkt(self.con, self.pid, "weiter", {"id": r["id"]})
        self.assertEqual(self.halte()[r["id"]]["durch"], MENSCH)
        self.neue_ordnung()
        self.assertEqual(ablauf_api.ordnung_verwerfen(self.con, self.pid, MENSCH), {"verworfen": True})

    def test_befehl_steht_in_der_hilfe_und_in_doc_befehle(self):
        self.assertIn("ablauf", cli.parser().format_help())
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "doc", "befehle.md"), encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("## ablauf", doc)
        self.assertIn("[`ablauf`](#ablauf)", doc)


if __name__ == "__main__":
    unittest.main()
