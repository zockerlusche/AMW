"""A2533 (Marcels Idee, TL #41734/#41739): die Team-Zeile aus Fakten statt Handpflege.
1. Nennt die Tätigkeit eines Agenten ein Paket, das schon fertig ist, zählt die Notiz nicht – nie „programmiert A2526“ für ein fertiges
   A2526 (Abnahme). Ein offenes Paket aus der Notiz zeigt die Zeile weiter mit Bezug.
2. Die AMW fragt den Agenten einmal von selbst nach: „Deine Tätigkeit zeigt A…, das ist seit hh:mm fertig. Ist noch etwas offen? Wenn nein:
   amw taetigkeit … – wenn ja: kurz melden.“ Nicht noch einmal, solange die Notiz gleich bleibt.
3. Ein Lauf, der auf die Bildschirmfreigabe wartet, legt eine Frage unter „Für dich“ an (menschfrage, A2530) – einmal je Lauf; „A“ gibt
   den Bildschirm für eine Stunde frei, „B“ lässt ihn zu."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, leitstand_amw, menschfrage, schirm
from tests.rundgang import Rundgang


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):                    # A… fertig (seit 10:05 UTC), A… läuft; CC1 mit aktiver Sitzung
            self.a_fertig = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Login-Formular", status="fertig", angelegt_von="TL",
                                         angelegt_utc=db.jetzt(), fertig_utc="2026-12-06T10:05:00Z", agent="CC1")
            self.a_offen = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Passwort vergessen", status="laeuft", angelegt_von="TL",
                                        angelegt_utc=db.jetzt(), agent="CC1")
            gid = kern.agent_zeile(self.con, self.pid, "CC1")["id"]
            db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung="s-cc1", gestartet_utc=db.jetzt(), letzter_puls_utc=db.jetzt(),
                         schluessel_datei="x.json", zustand="aktiv")

    def post(self):
        return [dict(r) for r in self.con.execute(
            "SELECT n.kurz, n.text, n.art, n.von, e.agent FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
            " WHERE n.projekt_id = ? AND n.von = 'AMW' AND e.agent = 'CC1' ORDER BY n.id", (self.pid,))]


class Pakete(Grund):
    """Punkt 1, Daten: das Team kennt aus der Notiz nur offene Pakete."""

    def test_fertiges_paket_aus_der_notiz_fehlt(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_fertig} · Login-Formular")
        self.assertNotIn(f"A{self.a_fertig}", leitstand_amw.team(self.con, self.pid, lambda *a, **k: "")["pakete"])

    def test_offenes_paket_aus_der_notiz_bleibt(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_offen} · Passwort vergessen")
        self.assertIn(f"A{self.a_offen}", leitstand_amw.team(self.con, self.pid, lambda *a, **k: "")["pakete"])


class Rueckfrage(Grund):
    """Punkt 2: einmal je Fall, als Erkundigung mit Anleitung."""

    def test_einmal_nachfragen(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_fertig} · Login-Formular")
        e = leitstand_amw.taetigkeit_fertig_fragen(self.con)
        self.assertEqual(len(e), 1, e)
        p = self.post()
        self.assertEqual(len(p), 1)
        satz = p[0]["kurz"] + " " + (p[0]["text"] or "")
        self.assertIn(f"Deine Tätigkeit zeigt A{self.a_fertig}", satz)
        self.assertIn("fertig", satz)
        self.assertIn("Ist noch etwas offen?", satz)
        self.assertIn("amw taetigkeit", satz)
        self.assertIn("kurz melden", satz)
        self.assertEqual(leitstand_amw.taetigkeit_fertig_fragen(self.con), [])        # gleiche Notiz: nicht noch einmal
        self.assertEqual(len(self.post()), 1)

    def test_neue_notiz_neuer_fall(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_fertig} · Login-Formular")
        leitstand_amw.taetigkeit_fertig_fragen(self.con)
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_fertig} Nachtrag prüfen")      # andere Notiz zum fertigen Paket
        self.assertEqual(len(leitstand_amw.taetigkeit_fertig_fragen(self.con)), 1)
        self.assertEqual(len(self.post()), 2)

    def test_offenes_paket_keine_frage(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_offen} · Passwort vergessen")
        self.assertEqual(leitstand_amw.taetigkeit_fertig_fragen(self.con), [])
        kern.taetigkeit(self.con, self.pid, "CC1", "Hilfe lesen")                          # keine A-Nummer
        self.assertEqual(leitstand_amw.taetigkeit_fertig_fragen(self.con), [])
        self.assertEqual(self.post(), [])


class Bildschirm(Grund):
    """Punkt 3: ein Lauf wartet auf den Bildschirm → Frage unter „Für dich“, einmal je Lauf."""

    def lauf(self, schirm_=1, status="angemeldet"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Bilder mit Fenster", schwer=1,
                                schirm=schirm_, gpu=0, status=status, angemeldet_utc=db.jetzt())

    def fragen(self):
        return [dict(r) for r in self.con.execute("SELECT id, kurz, optionen, empfehlung, status FROM frage WHERE projekt_id = ?"
                                                  " AND an = 'entwickler' ORDER BY id", (self.pid,))]

    def test_frage_einmal_je_lauf(self):
        l = self.lauf()
        self.lauf(schirm_=0)                                                            # ohne Fenster: keine Frage
        f = menschfrage.bildschirm_fragen(self.con, self.pid)
        self.assertEqual(len(f), 1)
        fr = self.fragen()
        self.assertEqual(len(fr), 1)
        self.assertIn(f"L{l}", fr[0]["kurz"])
        self.assertEqual(fr[0]["empfehlung"], "A")
        self.assertEqual(menschfrage.bildschirm_fragen(self.con, self.pid), [])         # derselbe Lauf: nicht noch einmal
        self.assertEqual(len(self.fragen()), 1)

    def test_bildschirm_frei_keine_frage(self):
        schirm.setzen(self.con, self.pid, kern.ENTWICKLER, True, grund="Test: frei")
        self.lauf()
        self.assertEqual(menschfrage.bildschirm_fragen(self.con, self.pid), [])

    def test_antwort_a_gibt_frei_fuer_eine_stunde(self):
        self.lauf()
        fid = menschfrage.bildschirm_fragen(self.con, self.pid)[0]
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "workbench")
        z = schirm.zustand(self.con)
        self.assertTrue(z["frei"])
        self.assertTrue(z["bis_utc"])
        self.assertGreater(db.utc_lesen(z["bis_utc"]).timestamp() - db.utc_lesen(db.jetzt()).timestamp(), 50 * 60)

    def test_antwort_b_laesst_zu(self):
        self.lauf()
        fid = menschfrage.bildschirm_fragen(self.con, self.pid)[0]
        kern.frage_antworten(self.con, self.pid, fid, "option", "B", "workbench")
        self.assertFalse(schirm.zustand(self.con)["frei"])


class Ursache(Grund):
    """A2536 (Punkt 0 aus A2533, TL #41750): wird ein Paket fertig oder verworfen, leert die AMW die Tätigkeit der Sitzungen, die genau dieses Paket nennen –
    wie sie sie bei „läuft“ selbst setzt. Andere Notizen bleiben."""

    def zweiter(self, text):
        kern.agent_neu(self.con, self.pid, "CC2")
        with db.schreiben(self.con):
            gid = kern.agent_zeile(self.con, self.pid, "CC2")["id"]
            db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung="s-cc2", gestartet_utc=db.jetzt(), letzter_puls_utc=db.jetzt(),
                         schluessel_datei="y.json", zustand="aktiv")
        kern.taetigkeit(self.con, self.pid, "CC2", text)

    def notiz(self, k):
        return self.con.execute("SELECT s.taetigkeit FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ?"
                                " AND g.kennung = ? AND s.zustand = 'aktiv'", (self.pid, k)).fetchone()[0]

    def test_fertig_leert_die_notiz(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_offen} · Passwort vergessen")
        self.zweiter(f"A{self.a_offen}5 · ein anderes Paket")                         # andere Nummer mit gleichem Anfang
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a_offen, "fertig", beleg="abc1234")
        self.assertIsNone(self.notiz("CC1"))
        self.assertEqual(self.notiz("CC2"), f"A{self.a_offen}5 · ein anderes Paket")

    def test_verworfen_leert_die_notiz(self):
        kern.taetigkeit(self.con, self.pid, "CC1", f"A{self.a_offen}")
        kern.aufgabe_status(self.con, self.pid, "TL", self.a_offen, "verwerfen", beleg="A1 übernimmt")
        self.assertIsNone(self.notiz("CC1"))

    def test_pflichtkontext_nennt_taetigkeit(self):
        self.assertIn("amw taetigkeit", kern.kontext(self.con, self.pid, "CC1"))


class Anzeige(Rundgang):
    """Punkt 1, Anzeige (Abnahme A2526): nennt die Tätigkeit ein fertiges Paket, nie „programmiert A…“."""

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def status(self, agent, team):
        x = {"halt": False, "team": {"laeufe": [], "pakete": {}, "ruhe_min": 15, **team}}
        return self.tab.js(f"lsTeamStatus({json.dumps(agent)}, {json.dumps(x)})")

    def test_fertiges_paket_aus_der_notiz_zaehlt_nicht(self):
        self.groesse("pc")
        self.oeffnen("start")
        a = {"zustand": "aktiv", "kennung": "CC1", "ereignis": "arbeitet", "taetigkeit": "A2526 · Projektweg ruhig"}
        st = self.status(a, {})                                                        # A2526 fertig: das Team kennt es nicht
        self.assertNotEqual(st.get("paket"), "A2526", st)
        self.assertNotIn("A2526", json.dumps(st, ensure_ascii=False), st)
        self.assertEqual(st["s"], self.tab.js("t('lt_s_frei')"))
        st = self.status(a, {"pakete": {"A2526": {"status": "fertig"}}})               # auch wenn es doch in den Daten steht
        self.assertNotEqual(st.get("paket"), "A2526", st)
        st = self.status(a, {"pakete": {"A2526": {"status": "laeuft"}}})               # offen: wie bisher mit Bezug
        self.assertEqual((st["s"], st.get("paket")), (self.tab.js("t('lt_s_programmiert')"), "A2526"))


if __name__ == "__main__":
    unittest.main()
