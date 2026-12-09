"""Paketende (kern.paketende, A2172): die eine Aufräum-Stelle, wenn ein Paket fertig oder verworfen wird – auf jedem Weg:
aufgabe_status (Befehl), Feinplan-Fassung ersetzt (feinplanung._verwerfen_alt), p-Paket von Hand fertig (arbeitspaket.zustand_setzen)
und Auslieferung/Bündel (aufgabe_status mit automatik, wie buendel_auslieferung). Dazu: ein Sammel-Eintrag schließt erst mit dem
letzten Paket, und Lücken-Fragen ohne offene Lücke schließen mit."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import arbeitspaket, db, feinplanung, kern, themen, wartegrund


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.aid = self.paket("Speichern bauen")
        self.andere = self.paket("Anderes Paket")

    def paket(self, titel):
        return kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1")

    def status(self, aid):
        return self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (aid,)).fetchone()[0]

    def weckruf(self, kurz, aufgabe_id=None, bezug=None, text=None, an="CC1"):
        with db.schreiben(self.con):
            kern._posten(self.con, self.pid, "AMW", an, "meldung", kurz, text, aufgabe_id=aufgabe_id, bezug=bezug)
        return self.con.execute("SELECT max(id) FROM nachricht").fetchone()[0]

    def offen(self, nid):
        return self.con.execute("SELECT count(*) FROM empfang WHERE nachricht_id = ? AND status != 'erledigt'", (nid,)).fetchone()[0] > 0

    def grund_offen(self, aid):
        return [g["bezug"] for g in wartegrund.offene(self.con, aid)]

    def fertig(self, aid, automatik=True):
        kern.aufgabe_status(self.con, self.pid, "AMW" if automatik else "TL", aid, "fertig", beleg="abc1234", automatik=automatik)


class JederWeg(Grund):
    """Je Weg ein Test: Wartegrund des Pakets, Weckruf der AMW und der Wartende (Besitzer anderer Aufgabe) werden aufgeräumt."""

    def vorbereiten(self):
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "wartet", auf="Monitor: Probe")
        nid = self.weckruf("Rückfrage zum Speichern", aufgabe_id=self.aid)
        kern.aufgabe_status(self.con, self.pid, "CC1", self.andere, "wartet", auf=f"A{self.aid}")
        self.assertEqual(self.grund_offen(self.aid), ["Monitor: Probe"])
        self.assertTrue(self.offen(nid))
        return nid

    def pruefen(self, nid):
        self.assertEqual(self.grund_offen(self.aid), [])                       # eigener Wartegrund zu
        self.assertFalse(self.offen(nid))                                      # Weckruf der AMW zu
        self.assertEqual(self.grund_offen(self.andere), [])                    # wer auf das Paket wartete, ist frei
        bem = self.con.execute("SELECT e.bemerkung FROM empfang e WHERE e.nachricht_id = ?", (nid,)).fetchone()[0]
        self.assertIn(f"A{self.aid}", bem)                                     # mit Grund geschlossen

    def test_aufgabe_status_fertig(self):
        nid = self.vorbereiten()
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="abc1234", automatik=True)
        self.pruefen(nid)

    def test_aufgabe_status_verwerfen(self):
        nid = self.vorbereiten()
        kern.aufgabe_status(self.con, self.pid, "TL", self.aid, "verwerfen", beleg="A99")
        self.assertEqual(self.status(self.aid), "verworfen")
        self.pruefen(nid)

    def test_buendel_auslieferung(self):
        """Die Auslieferung/das Bündel schließt mit aufgabe_status(…, „AMW“, automatik=True) – dieselbe Aufräum-Stelle."""
        nid = self.vorbereiten()
        kern.aufgabe_status(self.con, self.pid, "AMW", self.aid, "fertig", beleg="abc1234", automatik=True,
                            zusammenfassung="Inhalt schon in main (von Hand geliefert)")
        self.assertEqual(self.status(self.aid), "fertig")
        self.pruefen(nid)

    def test_feinplan_fassung_ersetzt(self):
        nid = self.vorbereiten()
        with db.schreiben(self.con):
            bid = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=1, titel="M1", angelegt_von="TL", angelegt_utc=db.jetzt())
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=feinplanung.ENTWURF,
                         bogen_id=bid, text=json.dumps({"boegen": [bid], "fassung": 1, "angelegt": {"p1": f"A{self.aid}"}}))
        weg = feinplanung._verwerfen_alt(self.con, self.pid, [bid], 2)
        self.assertEqual(weg, [self.aid])
        self.assertEqual(self.status(self.aid), "verworfen")
        self.pruefen(nid)

    def test_p_paket_von_hand_fertig(self):
        nid = self.vorbereiten()
        with db.schreiben(self.con):
            db.einfuegen(self.con, "paket", aufgabe_id=self.aid, art="p", zustand="gemergt", geaendert_utc=db.jetzt())
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", self.aid, "fertig", beleg="abc1234")
        self.assertEqual(self.status(self.aid), "fertig")
        self.pruefen(nid)

    def test_nur_das_eigene_paket(self):
        """Ein Weckruf und Wartegrund zu einer anderen Aufgabe bleiben offen."""
        fremd = self.weckruf("Rückfrage zum anderen", aufgabe_id=self.andere)
        kern.aufgabe_status(self.con, self.pid, "CC1", self.andere, "wartet", auf="Monitor: Probe")
        self.fertig(self.aid)
        self.assertTrue(self.offen(fremd))
        self.assertEqual(self.grund_offen(self.andere), ["Monitor: Probe"])


class Sammel(Grund):
    def test_sammel_eintrag_schliesst_erst_mit_dem_letzten_paket(self):
        nid = self.weckruf(f"Fertig melden: A{self.aid} und A{self.andere}")
        self.fertig(self.aid)
        self.assertTrue(self.offen(nid))                                       # A andere läuft noch
        self.fertig(self.andere)
        self.assertFalse(self.offen(nid))                                      # mit dem letzten Paket zu

    def test_sammel_eintrag_mit_verworfenem_letzten(self):
        nid = self.weckruf(f"Offen: A{self.aid}, A{self.andere}")
        kern.aufgabe_status(self.con, self.pid, "TL", self.andere, "verwerfen", beleg="A99")
        self.assertTrue(self.offen(nid))
        self.fertig(self.aid)
        self.assertFalse(self.offen(nid))

    def test_bezug_schliesst(self):
        nid = self.weckruf("Bitte melden", bezug=f"A{self.aid}")
        self.fertig(self.aid)
        self.assertFalse(self.offen(nid))

    def test_zufaelliger_treffer_im_kurztext(self):
        """A12 steht nicht in A123: der Kurztext trifft nur zufällig, der Eintrag bleibt."""
        gross = self.paket("Dritte")
        nid = self.weckruf(f"Zu A{self.aid}0{gross}")
        self.assertEqual(kern.weckrufe_schliessen(self.con, self.pid, self.aid, "test"), [])
        self.assertTrue(self.offen(nid))

    def test_weckrufe_schliessen_gibt_die_nachrichten_zurueck(self):
        nid = self.weckruf("Rückfrage", aufgabe_id=self.aid)
        with db.schreiben(self.con):
            zu = kern.weckrufe_schliessen(self.con, self.pid, self.aid, "A1 fertig")
        self.assertEqual(zu, [nid])
        with db.schreiben(self.con):
            self.assertEqual(kern.weckrufe_schliessen(self.con, self.pid, self.aid, "A1 fertig"), [])   # nichts mehr offen


class Luecken(Grund):
    def luecken_frage(self, *zeilen):
        return self.weckruf(themen.LUECKE_KURZ + "1 Paket ohne Thema", text="\n".join(zeilen), an="TL")

    def test_frage_schliesst_ohne_offene_luecke(self):
        nid = self.luecken_frage(f"- A{self.aid} Speichern bauen")
        self.fertig(self.aid)
        self.assertFalse(self.offen(nid))

    def test_frage_bleibt_bei_offener_luecke(self):
        nid = self.luecken_frage(f"- A{self.aid} Speichern bauen", f"- A{self.andere} Anderes Paket")
        self.fertig(self.aid)
        # A andere ist weiter ein Paket ohne Thema, sofern sie als Lücke zählt – sonst schließt die Frage zu Recht
        offen_luecken = {f"A{x['id']}" for x in themen.luecken(self.con, self.pid)["paket_ohne_thema"]}
        self.assertEqual(self.offen(nid), f"A{self.andere}" in offen_luecken)

    def test_gekuerzte_frage_bleibt(self):
        nid = self.luecken_frage(f"- A{self.aid} Speichern bauen", "… und 3 weitere")
        self.fertig(self.aid)
        self.assertTrue(self.offen(nid))


if __name__ == "__main__":
    unittest.main()
