"""A2316 (Kernmotor, Marcel 29.11. 09:05): Die AMW zeigt und handelt nach echter Aktivität.

1. Aktivität aus echten Signalen (Commit, Lauf, Nachricht, Hook-Ereignis); Puls, Statusleiste, Selbstmeldung und die Leerlauf-Notiz von
   Claude Code (idle_prompt) zählen nicht; ein angemeldeter oder laufender Lauf zählt (Fehlalarme vom 29.11.).
2. Eskalation je ruhe_min (Vorgabe 15): Frage an den Agenten „weiter oder Übergabe-Notiz?“ → Meldung an den Lead → Push an den
   Menschen „Agent X steht – neu starten?“; je Stufe einmal, nie in Halt/Pause.
3. Nach GRÜN wartet die Aufgabe sichtbar auf den Stapel – auch bei buendel_ausliefern = aus; der Agent ist frei.
4. Der Lead im Terminal bekommt Nachschub wie jeder Coder, der Co-Entwickler nicht.
5. Leerlauf (Co-Entwickler): alte ungelesene Post hält den Weckruf nicht mehr auf, LEERLAUF_MIN 10.
6. Anzeige: Leitstand/Agenten-Dialog zeigen „arbeitet“ bzw. „still seit N min“ aus derselben Quelle.
Feste Uhr: jede Runde bekommt ihre Zeit (`jetzt`)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import betrieb, buendel_auslieferung as ba, db, kern, pause, push, verteilen, wartegrund, workbench
from tests import gleich_schalter

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name})   # push.laden: nie die echte push.json
        p.start()
        self.addCleanup(p.stop)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CO")
        kern.agent_neu(self.con, self.pid, "CC1", fachgebiet="Code")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET arbeitsweise = 'terminal'")
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"co_entwickler": "CO"}), self.pid))
        self.t0 = time.time()
        gleich_schalter.alt(self.con, self.pid, "verteilen")   # A3021: Test des alten Wegs

    def uhr(self, minuten):
        return self.t0 + minuten * 60

    def sitzung(self, k, ereignis="frei", vor_min=0, text=None):
        aid = self.con.execute("SELECT id FROM agent WHERE kennung = ?", (k,)).fetchone()[0]
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "sitzung", agent_id=aid, claude_sitzung=f"s-{k}", gestartet_utc=iso(self.t0 - 7200),
                                schluessel_datei=os.path.join(self.ordner.name, f"{k}.json"), ereignis=ereignis,
                                ereignis_text=text, ereignis_utc=iso(self.t0 - vor_min * 60))

    def paket(self, k="CC1", titel="Speichern bauen", start=True):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, k)
        if start:
            kern.aufgabe_status(self.con, self.pid, k, aid, "start")
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET begonnen_utc = ? WHERE id = ?", (iso(self.t0), aid))
        return aid

    def post(self, an, kurz=""):
        return [(r[0], r[1]) for r in self.con.execute(
            "SELECT n.art, n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? AND n.von = 'AMW'"
            " AND n.kurz LIKE ? ORDER BY n.id", (an, kurz + "%"))]

    def ruhig(self, minuten):
        with mock.patch.object(verteilen, "_commit_zeit", return_value=None):
            return verteilen.ruhig(self.con, self.pid, self.uhr(minuten))


class Aktivitaet(Grund):
    """Punkt 1: nur echte Signale."""

    def test_vorgabe_ist_15_minuten(self):
        self.assertEqual(verteilen.RUHE_MIN, 15)
        self.assertEqual(verteilen._ruhe_min(self.con, self.pid), 15)
        kern.projekt_einstellen(self.con, self.pid, "TL", ruhe_min=40)               # die Projekt-Einstellung bleibt
        self.assertEqual(verteilen._ruhe_min(self.con, self.pid), 40)

    def test_puls_statusleiste_selbstmeldung_und_leerlauf_notiz_zaehlen_nicht(self):
        self.sitzung("CC1", "frei", vor_min=0)
        aid = self.paket()
        with db.schreiben(self.con):                                                  # Stop bei 0, alles andere danach frisch
            self.con.execute("UPDATE sitzung SET letzter_puls_utc = ?, status_utc = ?, taetigkeit = 'baue', taetigkeit_utc = ?",
                             (iso(self.uhr(19)), iso(self.uhr(19)), iso(self.uhr(19))))
        r = self.ruhig(16)
        self.assertEqual(len(r), 1, r)
        self.assertIn(f"A{aid}", r[0])
        neu = self.paket("CC1", "Zweites", start=False)                                # Leerlauf-Notiz (idle_prompt) bei Minute 17
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET ereignis = 'frei', ereignis_text = 'Claude is waiting for your input', ereignis_utc = ?",
                             (iso(self.uhr(17)),))
        s = self.con.execute("SELECT * FROM sitzung WHERE claude_sitzung = 's-CC1'").fetchone()
        self.assertIsNone(verteilen.sitzung_aktiv_utc(s))
        self.assertFalse(verteilen.reagiert(s, iso(self.uhr(1))))                       # die Notiz ist auch keine Reaktion auf einen Weckruf
        self.assertNotEqual(neu, aid)

    def test_angemeldeter_lauf_ist_aktivitaet(self):
        self.sitzung("CC1", "frei")
        self.paket()
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Tests", status="angemeldet",
                               angemeldet_utc=iso(self.t0 - 3600))
        self.assertEqual(self.ruhig(60), [])                                           # wartet in der Schlange: kein Fehlalarm
        s = self.con.execute("SELECT * FROM sitzung WHERE claude_sitzung = 's-CC1'").fetchone()
        self.assertTrue(verteilen.aktivitaet_agent(self.con, self.pid, "CC1", s, self.uhr(60))[2])
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig', start_utc = ?, ende_utc = ? WHERE id = ?",
                             (iso(self.uhr(55)), iso(self.uhr(58)), lid))
        self.assertEqual(self.ruhig(60), [])                                           # gerade fertig: Lauf-Ende ist Aktivität
        self.assertIn("(Lauf)", self.ruhig(74)[0])

    def test_start_und_ende_der_schlange_sind_kein_fehlendes_hook_ereignis(self):
        # A2676 (Befund P1603, aus A2658): start_utc/ende_utc setzt die Lauf-Schlange, nicht der Agent – wer am Prompt auf seinen
        # eingereihten Lauf wartet, hat keine fehlenden Hook-Ereignisse; nur die Anmeldung (angemeldet_utc) ist seine Tat
        self.sitzung("CC1", "frei")                                                    # letzter Hook (Stop) bei Minute 0
        self.paket()
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Tests", status="laeuft",
                               angemeldet_utc=iso(self.uhr(-1)), start_utc=iso(self.uhr(12)))   # die Schlange startet 12 min später
            self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE claude_sitzung = 's-CC1'", (iso(self.uhr(13)),))
        s = lambda: self.con.execute("SELECT * FROM sitzung WHERE claude_sitzung = 's-CC1'").fetchone()   # noqa: E731
        self.assertFalse(verteilen.hook_fehlt(self.con, self.pid, "CC1", s(), self.uhr(13)))
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig', ende_utc = ? WHERE id = ?", (iso(self.uhr(14)), lid))
            self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE claude_sitzung = 's-CC1'", (iso(self.uhr(15)),))
        self.assertFalse(verteilen.hook_fehlt(self.con, self.pid, "CC1", s(), self.uhr(15)))
        with db.schreiben(self.con):                                                   # Gegenprobe: meldet er selbst einen Lauf an,
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Noch einer", status="angemeldet",
                         angemeldet_utc=iso(self.uhr(14)))                             # ohne Hook-Ereignis – das fehlt wirklich
        self.assertTrue(verteilen.hook_fehlt(self.con, self.pid, "CC1", s(), self.uhr(15)))


class Eskalation(Grund):
    """Punkt 2: Frage → Lead → Push, je Stufe einmal, jede ruhe_min nach der vorigen."""

    def test_drei_stufen_je_einmal(self):
        self.sitzung("CC1", "frei")
        aid = self.paket()
        self.assertEqual(self.ruhig(10), [])
        self.assertEqual(len(self.ruhig(16)), 1)
        self.assertEqual(self.post("CC1", f"Weiter mit A{aid} oder Übergabe-Notiz?"), [("frage", f"Weiter mit A{aid} oder Übergabe-Notiz? Kurz antworten")])
        self.assertEqual(self.post("TL"), [])                                          # Stufe 1: nur der Agent
        self.assertEqual(self.ruhig(25), [])                                           # Stufe 2 erst 15 min nach Stufe 1
        r = self.ruhig(32)
        self.assertEqual(r, [f"Steht CC1: A{aid} – Meldung an den Lead"])
        self.assertEqual([a for a, _ in self.post("TL", "Steht: CC1")], ["meldung"])
        self.assertEqual(self.ruhig(40), [])
        self.assertEqual(self.ruhig(48), [f"Steht CC1: A{aid} – Push an den Menschen"])
        self.assertEqual(self.ruhig(200), [])                                          # je Stufe einmal
        self.assertEqual(len(self.post("CC1", "Weiter mit")), 1)
        self.assertEqual(len(self.post("TL", "Steht:")), 1)
        cfg = {**push.laden(), "seit_utc": iso(self.t0 - 60)}
        steht = [e for e in push.ereignisse(self.con, self.pid, cfg) if e["ereignis"] == "steht"]
        self.assertEqual([e["titel"] for e in steht], ["CC1 steht – neu starten?"])
        self.assertIn("steht", push.EREIGNISSE)

    def test_push_geht_ueber_den_waechter_raus(self):
        self.sitzung("CC1", "frei")
        self.paket()
        for m in (16, 32, 48):
            self.ruhig(m)
        push.speichern({"an": True, "ntfy": {"an": True, "topic": "probe", "server": "https://ntfy.example"}})
        cfg = {**push.laden(), "seit_utc": iso(self.t0 - 60)}
        gesendet = []
        with mock.patch.object(push, "senden", side_effect=lambda c, titel, text, prio, link, nur=None: gesendet.append(titel) or {"ntfy": None}):
            push.runde(self.con, self.pid, cfg)
        self.assertTrue(any("CC1 steht – neu starten?" in t for t in gesendet), gesendet)

    def test_neue_aktivitaet_setzt_zurueck_und_wartendes_paket_zaehlt(self):
        self.sitzung("CC1", "frei")
        aid = self.paket(start=False)                                                  # wartet ohne Grund beim Agenten
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET begonnen_utc = ? WHERE id = ?", (iso(self.t0), aid))
        self.assertEqual(len(self.ruhig(16)), 1)
        with db.schreiben(self.con):                                                   # er antwortet bei Minute 20
            db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=iso(self.uhr(20)), von="CC1", art="info", kurz="weiter")
        self.assertEqual(self.ruhig(32), [])                                           # neue Ruhephase, keine Lead-Meldung
        self.assertIn("(Nachricht)", self.ruhig(36)[0])
        self.assertEqual(self.post("TL"), [])

    def test_nie_in_halt_oder_pause_und_nie_beim_lead(self):
        self.sitzung("CC1", "frei")
        self.sitzung("TL", "frei")
        self.paket()
        self.paket("TL", "Lead-Paket")
        pause.an(self.con, self.pid, "TL", grund="Probe")
        self.assertEqual(self.ruhig(16), [])
        pause.aus(self.con, self.pid, "TL")
        kern.halt(self.con, self.pid, "TL", "CC1", "Probe")
        self.assertEqual(self.ruhig(16), [])
        kern.weiter(self.con, self.pid, "TL", "CC1")
        r = self.ruhig(16)
        self.assertEqual([x.split(":")[0] for x in r], ["Ruhig CC1"])                  # der Lead nicht


class GruenWartetAufStapel(Grund):
    """Punkt 3: GRÜN → Grund stapel:buendel, auch bei buendel_ausliefern = aus; der Agent ist frei."""

    def warten_auf_pruefung(self, status="wartet"):
        aid = self.paket()
        with db.schreiben(self.con):
            prid = db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=f"a{aid}", sha="1" * 40, bauer="CC1",
                                pruefer="TL", ergebnis="offen", angefragt_utc=db.jetzt())
            self.con.execute("UPDATE aufgabe SET status = ? WHERE id = ?", (status, aid))
            if status == "wartet":
                wartegrund.anlegen(self.con, self.pid, "CC1", aid, f"P{prid}")
        return aid, prid

    def test_gruen_bei_aus_wartet_sichtbar_und_gibt_frei(self):
        self.sitzung("CC1", "frei", vor_min=20)
        gleich_schalter.alt(self.con, self.pid, "buendel_ausliefern")             # A3021: alter Weg (Lead liefert aus)
        self.assertNotEqual(kern.projekt_wahl(self.con, self.pid, ba.SCHALTER), "an")
        aid, prid = self.warten_auf_pruefung()
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.assertEqual([g["bezug"] for g in wartegrund.offene(self.con, aid)], [ba.BUENDEL_GRUND])
        self.assertEqual(wartegrund.freie_arbeit(self.con, self.pid, "CC1"), [])
        self.assertIn("CC1", [k for k, _ in verteilen.freie_agenten(self.con, self.pid)])
        weck = [k for a, k in self.post("CC1") if "P" in k]
        self.assertTrue(any("noch offen: " + ba.BUENDEL_GRUND in k for k in weck), weck)            # sichtbar: worauf er wartet
        self.assertEqual(self.ruhig(60), [])                                                         # wartet nur auf den Stapel: keine Eskalation

    def test_gruen_auf_laufende_aufgabe(self):
        self.sitzung("CC1", "frei", vor_min=20)
        aid, prid = self.warten_auf_pruefung("laeuft")
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (aid,)).fetchone()[0], "wartet")
        self.assertEqual([g["bezug"] for g in wartegrund.offene(self.con, aid)], [ba.BUENDEL_GRUND])
        self.assertIn("CC1", [k for k, _ in verteilen.freie_agenten(self.con, self.pid)])


class LeadBekommtNachschub(Grund):
    """Punkt 4: der Lead im Terminal ist frei wie ein Coder; der Co-Entwickler nicht."""

    def setUp(self):
        super().setUp()
        with db.schreiben(self.con):
            self.bogen = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=1, titel="Stufe 1", status="aktiv", angelegt_von="TL",
                                      angelegt_utc=db.jetzt())
        gleich_schalter.alt(self.con, self.pid, "verteilen")   # A3021: Test des alten Wegs

    def kandidat(self, titel, rang=5):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET bogen_id = ?, rang = ?, art = 'mechanisch' WHERE id = ?", (self.bogen, rang, aid))
        return aid

    def test_lead_frei_und_bekommt_paket(self):
        self.sitzung("TL", "frei", vor_min=30)
        self.sitzung("CO", "frei", vor_min=40)
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET fachgebiet = 'Code' WHERE kennung = 'TL'")
        self.assertEqual(kern.co_entwickler(self.con, self.pid), "CO")
        frei = [k for k, _ in verteilen.freie_agenten(self.con, self.pid)]
        self.assertIn("TL", frei)
        self.assertNotIn("CO", frei)
        gleich_schalter.setzen(self.con, self.pid, verteilen='an')
        a = self.kandidat("Nachschub")
        verteilen.verteilen(self.con, self.pid)
        self.assertEqual(self.con.execute("SELECT agent FROM aufgabe WHERE id = ?", (a,)).fetchone()[0], "TL")
        self.assertEqual([x for x, _ in self.post("TL", f"A{a} ist dir zugeteilt")], ["auftrag"])

    def test_lead_im_chat_nicht(self):
        self.sitzung("TL", "frei", vor_min=30)
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET arbeitsweise = 'chat' WHERE kennung = 'TL'")
        self.assertNotIn("TL", [k for k, _ in verteilen.freie_agenten(self.con, self.pid)])

    def test_vorschlag_an_den_lead_fuer_sich_selbst(self):
        self.sitzung("TL", "frei", vor_min=30)
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET fachgebiet = 'Code' WHERE kennung = 'TL'")
        a = self.kandidat("Nachschub")
        verteilen.verteilen(self.con, self.pid)
        self.assertEqual([x for x, _ in self.post("TL", f"Vorschlag: A{a} an TL?")], ["frage"])


class Leerlauf(Grund):
    """Punkt 5 (Co-Entwickler): alte Post hält den Leerlauf-Weckruf nicht auf; 10 statt 30 min."""

    def test_alte_post_haelt_nicht_auf(self):
        self.assertEqual(wartegrund.LEERLAUF_MIN, 10)
        self.sitzung("CC1", "frei", vor_min=12)
        with db.schreiben(self.con):                                                    # 300 alte ungelesene Infos von vor dem Halt
            for i in range(300):
                n = db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=iso(self.t0 - 3600 - i), von="TL", art="info", kurz=f"alt {i}")
                db.einfuegen(self.con, "empfang", nachricht_id=n, agent="CC1", status="offen")
        aid = self.paket()
        wartegrund.leerlauf(self.con, self.t0)
        self.assertEqual(len(self.post("CC1", "Leerlauf:")), 1)
        text = self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'Leerlauf:%'").fetchone()[0]
        self.assertIn("Übergabe-Notiz", text)
        self.assertIn(f"--aufgabe {aid}", text)

    def test_neue_post_seit_dem_halt_haelt_weiter_auf(self):
        self.sitzung("CC1", "frei", vor_min=12)
        with db.schreiben(self.con):
            n = db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=iso(self.t0 - 60), von="TL", art="auftrag", kurz="neu")
            db.einfuegen(self.con, "empfang", nachricht_id=n, agent="CC1", status="offen")
        self.paket()
        wartegrund.leerlauf(self.con, self.t0)
        self.assertEqual(self.post("CC1", "Leerlauf:"), [])


class Anzeige(Grund):
    """Punkt 6: „arbeitet“ / „still seit“ aus derselben Quelle, im Leitstand (daten_start) und im Agenten-Dialog (daten_agent)."""

    def test_felder_aus_echten_signalen(self):
        self.sitzung("CC1", "frei", vor_min=25)
        self.sitzung("TL", "arbeitet", vor_min=0)
        with db.schreiben(self.con):                                                    # frischer Puls macht ihn nicht aktiv
            self.con.execute("UPDATE sitzung SET letzter_puls_utc = ?, status_utc = ? WHERE claude_sitzung = 's-CC1'",
                             (iso(self.t0), iso(self.t0)))
        d = {a["kennung"]: a for a in workbench.daten_start(self.con, self.pid)["agenten"]}
        self.assertTrue(d["TL"]["aktiv_arbeitet"])
        self.assertFalse(d["CC1"]["aktiv_arbeitet"])
        self.assertEqual(d["CC1"]["aktiv_seit"], iso(self.t0 - 25 * 60))
        self.assertFalse(d["CC1"]["still_lang"])                                        # A2385 (W2563): still ohne Arbeit ist kein Handlungsbedarf
        self.paket("CC1")
        d = {a["kennung"]: a for a in workbench.daten_start(self.con, self.pid)["agenten"]}
        self.assertTrue(d["CC1"]["in_arbeit"])
        self.assertTrue(d["CC1"]["still_lang"])                                         # mit Paket in Arbeit über ruhe_min: Handlungsbedarf (Farbe)
        self.assertIsNone(d["CO"]["aktiv_seit"])                                        # ohne Sitzung nichts
        x = workbench.daten_agent(self.con, self.pid, "CC1")
        self.assertEqual((x["aktiv_arbeitet"], x["aktiv_seit"]), (False, iso(self.t0 - 25 * 60)))

    def test_oberflaeche_und_texte(self):
        def lies(*p):
            with open(os.path.join(WURZEL, "amw", "workbench", *p), encoding="utf-8") as f:
                return f.read()
        js5, js17 = lies("skript", "05-start.js"), lies("skript", "17-leitstand.js")
        self.assertIn("function aktivText(x)", js5)
        self.assertIn('d.zustand === "aktiv" ? aktivText(d)', js5)                     # Dialog: nicht mehr nur „läuft“
        # A2374 (Leitstand neu): die Agenten-Kacheln sind entfallen – das Team zeigt „still seit …“ bernsteinfarben ab ruhe_min (lt_s_still,
        # f: "b"), die Warnungen nennen still_lang-Agenten mit aktivText; vorher: aktivText(x) und x.still_lang ? "bernstein" in den Kacheln
        # A2385 (W2563): nur mit einem Paket in Arbeit
        self.assertIn("a.still_lang && a.in_arbeit) w.push({ text: `${a.kennung} ${aktivText(a)}`", js17)
        self.assertTrue(any("lt_s_still" in z and 'f: "b"' in z for z in js17.splitlines()))
        for sprache, arbeitet, still in (("de", "arbeitet", "still seit {x}"), ("en", "working", "quiet for {x}")):
            t = json.loads(lies("texte", f"{sprache}.json"))
            self.assertEqual((t["lst_arbeitet"], t["lst_still"]), (arbeitet, still))
            self.assertIn("pe_steht", t)


if __name__ == "__main__":
    unittest.main()
