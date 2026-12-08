"""A2673 (Marcel 08.12. 05:40 über TL #43052, B3034, TH157 F12 GRUNDSATZ): „Darf ich nicht“ ist eine Warnung.
1. Ein Auftrag, der einen amw-Befehl nennt, den der Empfänger nicht darf, wird gar nicht erst angenommen; der Absender erfährt sofort, wer
   es darf (nur der Mensch: gleich die Frage mit Knopf). Nur erkennbare Befehle mit Nummer bzw. Kennung, kein Raten in freiem Text.
2. Passiert es trotzdem: Art „abgelehnt“ (Schema 38) weckt den Absender, steht im Leitstand als Warnung, bis ein Berechtigter es erledigt
   hat; eine Ablehnung als info/antwort zählt genauso. Die AMW fragt den Ablehnenden mit einem Satz nach und gibt den Fall selbst weiter.
3. F5527 = A: jede Antwort auf einen eigenen Auftrag weckt den Absender, egal welche Art – erkannt auch am Bezug."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, menschfrage, rechte, ueberwachung


class Basis(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "PR")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Etwas", "CC1")

    def auftrag(self, an, kurz, von="TL", text=None):
        return kern.posten(self.con, self.pid, von, an, "auftrag", kurz, text=text)

    def anzahl(self):
        return self.con.execute("SELECT count(*) FROM nachricht WHERE art = 'auftrag'").fetchone()[0]


class Vorab(Basis):
    def test_paket_zustand_an_einen_coder_abgewiesen(self):
        with self.assertRaisesRegex(kern.AmwFehler, r"CC1 darf „paket zustand“ nicht – darf: Lead, Mensch"):
            self.auftrag("CC1", f"bitte amw paket zustand {self.aid} startklar")
        self.assertEqual(self.anzahl(), 0)                                   # nicht angenommen: keine Nachricht, kein Empfang

    def test_auch_im_text_und_vom_menschen(self):
        with self.assertRaisesRegex(kern.AmwFehler, "darf: Lead, Mensch"):
            self.auftrag("CC1", "nochmal frisch", text="Bitte: paket zustand <nr> startklar für die vier", von=kern.ENTWICKLER)

    def test_an_den_lead_geht_es(self):
        self.auftrag("TL", f"paket zustand {self.aid} startklar", von="CC1")
        self.auftrag("TL", f"paket starten {self.aid}", von="CC1")
        self.assertEqual(self.anzahl(), 2)

    def test_merge_ok_der_pruefer_erst_mit_gruener_pruefung(self):
        with self.assertRaisesRegex(kern.AmwFehler, r"PR darf „freigabe merge“ nicht – darf: Lead, Mensch, Prüfer der grünen Prüfung"):
            self.auftrag("PR", f"amw freigabe merge A{self.aid}")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=self.aid, zweig="a1", sha="a" * 40, bauer="CC1",
                         pruefer="PR", ergebnis="gruen", angefragt_utc=db.jetzt())
        self.auftrag("PR", f"amw freigabe merge A{self.aid}")
        with self.assertRaisesRegex(kern.AmwFehler, "CC1 darf „freigabe merge“ nicht"):
            self.auftrag("CC1", f"amw freigabe merge {self.aid}")

    def test_nur_der_mensch_bietet_die_frage_mit_knopf_an(self):
        with self.assertRaises(kern.AmwFehler) as f:
            self.auftrag("TL", "Neustart: amw agent starten CC1 --neu", von="CC1")
        self.assertIn("darf: Mensch", str(f.exception))
        self.assertIn("amw frage neu --an entwickler", str(f.exception))
        with self.assertRaisesRegex(kern.AmwFehler, "TL darf „agent beenden“ nicht – darf: Mensch"):
            self.auftrag("TL", "amw agent beenden CC1", von="PR")
        self.auftrag("CC1", "amw agent beenden CC1")                         # die eigene Sitzung beendet jeder selbst
        self.assertEqual(self.anzahl(), 1)

    def test_kein_raten_in_freiem_text(self):
        self.auftrag("CC1", "baue die Prüfung für paket zustand und freigabe merge")       # ohne Nummer: kein Befehl
        kern.posten(self.con, self.pid, "TL", "CC1", "frage", f"paket zustand {self.aid} startklar – geht das bei dir?")
        self.assertEqual(self.anzahl(), 1)

    def test_rechte_kennt_die_befehle(self):
        self.assertEqual(rechte.auftrag_verboten(self.con, self.pid, "CC1", f"paket annehmen {self.aid} --grund x"),
                         [("paket annehmen", "Lead, Mensch", False)])
        self.assertEqual(rechte.auftrag_verboten(self.con, self.pid, "TL", f"paket annehmen {self.aid}"), [])
        self.assertEqual(rechte.auftrag_verboten(self.con, self.pid, kern.ENTWICKLER, "amw agent starten CC1"), [])



class Ablehnung(Basis):
    def art(self, nid):
        return self.con.execute("SELECT art FROM nachricht WHERE id = ?", (nid,)).fetchone()[0]

    def warnungen(self):
        return [w for w in ueberwachung.warnungen(self.con, self.pid) if w["art"] == "abgelehnt"]

    def von_amw(self, an, art):
        return self.con.execute("SELECT n.id, n.kurz, n.antwort_auf FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                " WHERE n.von = 'AMW' AND e.agent = ? AND n.art = ? ORDER BY n.id", (an, art)).fetchall()

    def test_art_abgelehnt_weckt(self):
        self.assertEqual(tuple(self.con.execute("SELECT weckt FROM nachricht_art WHERE art = 'abgelehnt'").fetchone()), (1,))

    def test_info_mit_darf_ich_nicht_ist_eine_ablehnung(self):
        auf, _ = self.auftrag("CC1", "Bitte die vier Pakete nochmal frisch aufsetzen")
        nid, _ = kern.posten(self.con, self.pid, "CC1", "TL", "info", "Geht von mir nicht – darf ich nicht", antwort_auf=auf)
        self.assertEqual(self.art(nid), "abgelehnt")
        w = self.warnungen()
        self.assertEqual([(x["an"], x["schluessel"]) for x in w], [("TL", f"abgelehnt:{nid}")])
        self.assertIn("CC1", w[0]["text"])
        frage = self.von_amw("CC1", "frage")                                   # Nachfrage mit einem Satz
        self.assertEqual(len(frage), 1)
        self.assertIn("was ist schiefgelaufen", frage[0]["kurz"])
        self.assertEqual(self.von_amw("TL", "auftrag"), [])                   # der Absender ist der Lead: er entscheidet selbst
        kern.erledigt(self.con, self.pid, "TL", [nid])
        self.assertEqual(self.warnungen(), [])

    def test_nur_lead_mensch_und_antwort_zaehlen_auch(self):
        auf, _ = self.auftrag("CC1", "Doku nachziehen", von="PR")
        nid, _ = kern.posten(self.con, self.pid, "CC1", "PR", "antwort", "Das darf nur Lead/Mensch", antwort_auf=auf)
        self.assertEqual(self.art(nid), "abgelehnt")
        nid2, _ = kern.posten(self.con, self.pid, "CC1", "PR", "info", "Doku läuft, danke")
        self.assertEqual(self.art(nid2), "info")

    def test_die_amw_gibt_den_fall_an_den_berechtigten(self):
        auf, _ = self.auftrag("CC1", "Doku nachziehen", von="PR")
        nid, _ = kern.posten(self.con, self.pid, "CC1", "PR", "abgelehnt", "kann ich nicht, fehlt mir der Zugang", antwort_auf=auf)
        weiter = self.von_amw("TL", "auftrag")
        self.assertEqual([(w["antwort_auf"], "Doku nachziehen" in w["kurz"]) for w in weiter], [(nid, True)])
        kern.erledigt(self.con, self.pid, "PR", [nid])
        self.assertEqual(len(self.warnungen()), 1)                             # offen, bis der Berechtigte es erledigt hat
        kern.erledigt(self.con, self.pid, "TL", [weiter[0]["id"]])
        self.assertEqual(self.warnungen(), [])

    def test_was_nur_der_mensch_darf_geht_als_frage_mit_knopf(self):
        nid, _ = kern.posten(self.con, self.pid, "TL", "PR", "abgelehnt", "amw agent starten CC1 --neu darf ich nicht")
        offen = [q for q in menschfrage.offene(self.con, self.pid) if q["art"] == "ablehnung"]
        self.assertEqual(len(offen), 1)
        self.assertIn("agent starten", offen[0]["kurz"])
        kern.erledigt(self.con, self.pid, "PR", [nid])
        self.assertEqual(len(self.warnungen()), 1)
        kern.frage_antworten(self.con, self.pid, offen[0]["frage"], "option", "A", "workbench")
        self.assertEqual(self.warnungen(), [])

    def test_antwort_auf_die_nachfrage_steht_im_protokoll(self):
        auf, _ = self.auftrag("CC1", "Bitte aufsetzen")
        kern.posten(self.con, self.pid, "CC1", "TL", "info", "darf ich nicht", antwort_auf=auf)
        frage = self.von_amw("CC1", "frage")[0]
        kern.posten(self.con, self.pid, "CC1", "TL", "antwort", "Ich habe die Rechte nicht vorher geprüft", antwort_auf=frage["id"])
        r = self.con.execute("SELECT von, text FROM plan_ereignis WHERE art = 'ablehnung_grund'").fetchall()
        self.assertEqual([(x["von"], "Rechte nicht vorher geprüft" in x["text"]) for x in r], [("CC1", True)])

    def test_migration_38_bringt_die_art(self):
        pfad = os.path.join(self.ordner.name, "alt.db")
        con = db.anlegen(pfad)
        con.execute("DELETE FROM nachricht_art WHERE art = 'abgelehnt'")
        con.execute("PRAGMA user_version = 37")
        con.commit()
        con.close()
        con = db.verbinde(pfad)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(tuple(con.execute("SELECT weckt FROM nachricht_art WHERE art = 'abgelehnt'").fetchone()), (1,))


class AntwortWeckt(Basis):
    def weckt(self, nid, agent):
        return bool(self.con.execute("SELECT 1 FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id JOIN nachricht_art k ON k.art = n.art"
                                     " WHERE n.id = ? AND e.agent = ? AND " + kern.WECKT_SQL, (nid, agent)).fetchone())

    def test_info_als_antwort_auf_den_eigenen_auftrag_weckt(self):
        auf, _ = self.auftrag("CC1", "Bitte A1 ansehen")
        nid, _ = kern.posten(self.con, self.pid, "CC1", "TL", "info", "angesehen, sieht gut aus", antwort_auf=auf)
        self.assertTrue(self.weckt(nid, "TL"))

    def test_erkannt_am_bezug_nur_die_erste_antwort(self):
        auf, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Bitte ansehen", aufgabe_id=self.aid)
        nid, _ = kern.posten(self.con, self.pid, "CC1", "TL", "info", "angesehen", aufgabe_id=self.aid)
        self.assertEqual(self.con.execute("SELECT antwort_auf FROM nachricht WHERE id = ?", (nid,)).fetchone()[0], auf)
        self.assertTrue(self.weckt(nid, "TL"))
        nid2, _ = kern.posten(self.con, self.pid, "CC1", "TL", "info", "noch ein Nachsatz", aufgabe_id=self.aid)
        self.assertFalse(self.weckt(nid2, "TL"))

    def test_info_ohne_auftrag_weckt_nicht(self):
        nid, _ = kern.posten(self.con, self.pid, "CC1", "PR", "info", "zur Kenntnis")
        self.assertFalse(self.weckt(nid, "PR"))
        auf, _ = self.auftrag("CC1", "Bitte ansehen")
        nid, _ = kern.posten(self.con, self.pid, "CC1", "TL,PR", "info", "angesehen", antwort_auf=auf)
        self.assertTrue(self.weckt(nid, "TL"))
        self.assertFalse(self.weckt(nid, "PR"))                                # weckt nur den, der den Auftrag gab


if __name__ == "__main__":
    unittest.main()
