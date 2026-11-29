"""A2172 (TH163 F2 Endzustand und Aufräumen): Endet ein Paket, schließt die AMW an einer Stelle (kern.paketende) seine offenen
Wartegründe, Prüfbitten (A2169) und ihre eigenen Weckrufe dazu – auf jedem Weg. Sammel-Einträge bleiben offen, bis das letzte
genannte Paket endet; Lücken-Fragen (A1947) schließen, wenn keine ihrer Lücken mehr offen ist. Je Weg ein Test."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import arbeitspaket, db, feinplanung, kern, themen, wartegrund
from tests.test_a2169_pruefung_veraltet import Grund as PGrund


class Grund(PGrund):
    def weckruf(self, kurz, aid=None, an="CC1", bezug=None):
        with db.schreiben(self.con):
            return kern._posten(self.con, self.pid, "AMW", an, "meldung", kurz, aufgabe_id=aid, bezug=bezug)[0]

    def offen(self, nid):
        return bool(self.con.execute("SELECT 1 FROM empfang WHERE nachricht_id = ? AND status != 'erledigt'", (nid,)).fetchone())

    def alles_offen(self):
        """Wartegrund, Prüfbitte und zwei Weckrufe (über aufgabe_id und über bezug) zum Paket, dazu ein Sammel-Eintrag."""
        prid = self.bitte()
        w1 = self.weckruf(f"A{self.aid}: L7 zu Ende (rc 0) – alle Gründe erledigt", aid=self.aid)
        w2 = self.weckruf("Lauf zu Ende", bezug=f"A{self.aid}")
        sammel = self.weckruf(f"Bündel: A{self.aid}, A{self.andere} bereit", aid=self.aid, an="TL")
        return prid, w1, w2, sammel

    def pruefe_zu(self, prid, w1, w2, sammel):
        self.assertEqual(wartegrund.offene(self.con, self.aid), [])
        self.assertEqual(self.p(prid)["ergebnis"], "rot")                                     # A2169: veraltet
        self.assertFalse(self.offen(w1))
        self.assertFalse(self.offen(w2))
        self.assertTrue(self.offen(sammel))                                                  # A{andere} ist noch offen


class Wege(Grund):
    def test_aufgabe_fertig(self):
        """Befehl, Workbench, Auslieferung/Bündel, Prüfpunkt, Fertig-Quelle: alle über aufgabe_status."""
        teile = self.alles_offen()
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="abc1234", zusammenfassung="fertig")
        self.pruefe_zu(*teile)
        r = self.con.execute("SELECT bemerkung FROM empfang WHERE nachricht_id = ?", (teile[1],)).fetchone()
        self.assertEqual(r[0], f"von der AMW geschlossen: A{self.aid} fertig")

    def test_aufgabe_verworfen(self):
        teile = self.alles_offen()
        kern.aufgabe_status(self.con, self.pid, "TL", self.aid, "verworfen", beleg="abc1234", bemerkung="doppelt")
        self.pruefe_zu(*teile)

    def test_feinplan_fassung_ersetzt(self):
        """Weg ohne aufgabe_status: feinplanung._verwerfen_alt verwarf bisher still."""
        teile = self.alles_offen()
        with mock.patch.object(feinplanung, "_ereignisse", lambda *_a, **_k: [{"angelegt": {"x": f"A{self.aid}"}}]):
            self.assertEqual(feinplanung._verwerfen_alt(self.con, self.pid, [1], 2), [self.aid])
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0], "verworfen")
        self.pruefe_zu(*teile)

    def test_p_paket_von_hand_fertig(self):
        """Weg ohne aufgabe_status: amw paket zustand <nr> fertig (arbeitspaket.zustand_setzen)."""
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, art="p")
        for z in ("startklar", "laeuft", "abgegeben", "abnahme", "merge_reihe", "gemergt"):
            arbeitspaket.zustand_setzen(self.con, self.pid, "AMW", self.aid, z)
        teile = self.alles_offen()
        arbeitspaket.zustand_setzen(self.con, self.pid, kern.ENTWICKLER, self.aid, "fertig", beleg="abc1234")
        self.pruefe_zu(*teile)

    def test_wartende_geweckt_auch_auf_dem_nebenweg(self):
        with db.schreiben(self.con):
            wartegrund.anlegen(self.con, self.pid, "CC1", self.andere, f"A{self.aid}")
            self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (self.andere,))
        with mock.patch.object(feinplanung, "_ereignisse", lambda *_a, **_k: [{"angelegt": {"x": f"A{self.aid}"}}]):
            feinplanung._verwerfen_alt(self.con, self.pid, [1], 2)
        self.assertEqual(wartegrund.offene(self.con, self.andere), [])


class Sammel(Grund):
    def test_sammel_eintrag_erst_mit_dem_letzten(self):
        sammel = self.weckruf(f"Bündel: A{self.aid}, A{self.andere} bereit", aid=self.aid, an="TL")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="abc1234", zusammenfassung="fertig")
        self.assertTrue(self.offen(sammel))
        kern.aufgabe_status(self.con, self.pid, "TL", self.andere, "verworfen", beleg="abc1234", bemerkung="doppelt")
        self.assertFalse(self.offen(sammel))                                                 # mit dem letzten genannten Paket zu

    def test_nur_genau_die_nummer(self):
        fremd = self.weckruf(f"A{self.aid}0 bereit")                                            # A<aid>0 ist eine andere Aufgabe
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="abc1234", zusammenfassung="fertig")
        self.assertTrue(self.offen(fremd))

    def test_fremde_und_eigene_nachrichten_bleiben(self):
        fremd = self.weckruf(f"A{self.andere} läuft", aid=self.andere)
        with db.schreiben(self.con):
            lead = kern._posten(self.con, self.pid, "TL", "CC1", "auftrag", f"A{self.aid}: bitte noch X", aufgabe_id=self.aid)[0]
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="abc1234", zusammenfassung="fertig")
        self.assertTrue(self.offen(fremd))
        self.assertTrue(self.offen(lead))                                                    # nur Weckrufe der AMW


class Luecken(Grund):
    def setUp(self):
        super().setUp()
        self.tid = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.tid, "Anmeldung: so soll es sein.")

    def frage(self):
        return self.con.execute("SELECT n.id FROM nachricht n WHERE n.kurz LIKE ? ORDER BY id DESC",
                                (themen.LUECKE_KURZ + "%",)).fetchone()[0]

    def test_paket_ohne_thema_endet(self):
        themen.luecken_melden(self.con, self.pid)                                            # beide Pakete ohne Thema
        nid = self.frage()
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="abc1234", zusammenfassung="fertig")
        self.assertTrue(self.offen(nid))                                                     # A{andere} noch ohne Thema
        kern.aufgabe_status(self.con, self.pid, "TL", self.andere, "verworfen", beleg="abc1234", bemerkung="doppelt")
        self.assertFalse(self.offen(nid))

    def test_thema_seite_in_der_dienstrunde(self):
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)
        for a in (self.aid, self.andere):
            kern.aufgabe_status(self.con, self.pid, "TL", a, "verworfen", beleg="abc1234", bemerkung="weg")
        themen.luecken_melden(self.con, self.pid)                                            # nur: Thema ohne Paket
        nid = self.frage()
        self.assertTrue(self.offen(nid))
        themen.nichts_zu_bauen(self.con, self.pid, "TL", self.tid, "schon da")
        themen.luecken_melden(self.con, self.pid)                                            # Dienst-Runde
        self.assertFalse(self.offen(nid))


if __name__ == "__main__":
    import unittest
    unittest.main()
