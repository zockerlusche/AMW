"""Tests für den Wecker im amw-dienst – die Pipe wird nachgebildet, es wird keine echte Sitzung geweckt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import db, dienst, kern, pipe


class Wecker(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.pid, "CC2")
        self.gesendet = []
        self.lebt = True
        patch_s = mock.patch.object(pipe, "senden", side_effect=lambda p, k, t: self.gesendet.append((p, t)))
        patch_l = mock.patch.object(pipe, "lebt", side_effect=lambda p: self.lebt)
        patch_s.start()
        patch_l.start()
        self.addCleanup(patch_s.stop)
        self.addCleanup(patch_l.stop)
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name})   # aufsicht() schickt sonst echte Pushes
        p.start()
        self.addCleanup(p.stop)
        self.d = dienst.Dienst(self.con)

    def tearDown(self):
        self.con.close()
        self.ordner.cleanup()

    def anmelden(self, kennung, sitzung="s1"):
        datei = os.path.join(self.ordner.name, f"{kennung}.json")
        with open(datei, "w", encoding="utf-8") as f:
            json.dump({"pipe": f"\\\\.\\pipe\\LOCAL\\cc-msg-{kennung}", "schluessel": "geheim", "sitzung": sitzung}, f)
        a = kern.agent_zeile(self.con, self.pid, kennung)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sitzung", agent_id=a["id"], claude_sitzung=sitzung, schluessel_datei=datei,
                         gestartet_utc=db.jetzt())

    def geweckt(self):
        return {(r[0], r[1]) for r in self.con.execute(
            "SELECT nachricht_id, agent FROM empfang WHERE geweckt_utc IS NOT NULL")}

    def test_weckt_nur_weckende_arten_und_nur_einmal(self):
        self.anmelden("CC1")
        if not self.con.execute("SELECT 1 FROM agent WHERE kennung = 'CC2'").fetchone():
            kern.agent_neu(self.con, self.pid, "CC2")
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "a")
        kern.posten(self.con, self.pid, "TL", "CC1,CC2", "info", "i an zwei")             # Sammel-Info weckt nicht
        kern.posten(self.con, self.pid, "AMW", "CC1", "info", "Kopie")                    # Kopie der AMW weckt nicht
        self.assertEqual(self.d.zustellen(), 1)
        self.assertEqual(self.geweckt(), {(n1, "CC1")})
        self.assertIn(f"#{n1} TL [auftrag] a", self.gesendet[0][1])
        self.assertNotIn("geheim", self.gesendet[0][1])
        self.assertEqual(self.d.zustellen(), 0)

    def arbeitet(self, kennung="CC1", vor_s=10, ereignis="arbeitet"):
        t = datetime.datetime.fromtimestamp(time.time() - vor_s, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET ereignis = ?, ereignis_utc = ?, status_utc = ? WHERE agent_id = ?",
                             (ereignis, t, t, kern.agent_zeile(self.con, self.pid, kennung)["id"]))

    def test_info_weckt_nie(self):
        """A1645: auch eine Info an einen einzelnen Empfänger weckt nicht mehr."""
        self.anmelden("CC1")
        kern.posten(self.con, self.pid, "TL", "CC1", "info", "Merge erledigt")
        self.assertEqual(self.d.zustellen(), 0)
        self.assertEqual(self.gesendet, [])

    def test_waehrend_der_arbeit_gesammelt_beim_halt(self):
        """A1645: Antwort, Freigabe, Auftrag an einen arbeitenden Agenten warten bis zu seinem Halt – dann EIN Weckruf."""
        self.anmelden("CC1")
        self.arbeitet()
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "antwort", "ja, so")
        n2, _ = kern.posten(self.con, self.pid, "TL", "CC1", "freigabe", "Release ok")
        n3, _ = kern.posten(self.con, self.pid, "CC2", "CC1", "auftrag", "bitte prüfen")
        self.assertEqual(self.d.zustellen(), 0)
        self.assertEqual(self.gesendet, [])
        self.arbeitet(ereignis="frei")                                                  # Halt (Stop-Hook)
        self.assertEqual(self.d.zustellen(), 1)
        self.assertEqual(len(self.gesendet), 1)
        for n in (n1, n2, n3):
            self.assertIn(f"#{n} ", self.gesendet[0][1])

    def test_sofort_trotz_arbeit_stopp_korrektur_und_mensch(self):
        self.anmelden("CC1")
        self.arbeitet()
        for von, art in (("TL", "korrektur"), ("Entwickler", "antwort"), ("TL", "stopp")):
            with self.subTest(art=art):
                self.gesendet.clear()
                n, _ = kern.posten(self.con, self.pid, von, "CC1", art, f"{art} jetzt")
                self.assertEqual(self.d.zustellen(), 1)
                self.assertIn(f"#{n} ", self.gesendet[0][1])

    def test_weckruf_bringt_den_inhalt_mit(self):
        """A1645 (Marcel 13.11.): Text der Nachricht, betroffene Aufgabe, was seit dem letzten Halt neu ist – ein Durchgang."""
        from amw import betrieb, wartegrund
        self.anmelden("CC1")
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Heimnetz bauen", agent="CC1")
        from tests.test_wartegrund import altfall_entwickler
        with db.schreiben(self.con):
            altfall_entwickler(self.con, self.pid, aid, "CC1")                 # A2725: ein alter Grund „Entwickler“
            self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (aid,))
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Gesamtlauf abc", status="fertig", rc=0,
                               angemeldet_utc="2026-01-01T00:00:00Z", start_utc="2026-01-01T00:00:00Z", ende_utc="2099-01-01T00:00:00Z")
        pid_ = betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "a1643", "d314b27aa")
        with db.schreiben(self.con):
            self.con.execute("UPDATE pruefung SET ergebnis = 'gruen', ergebnis_utc = '2099-01-01T00:00:00Z' WHERE id = ?", (pid_,))
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "antwort", "Ja, so bauen", text="Bitte mit Firewall-Hinweis.", aufgabe_id=aid)
        lang = "\n".join(f"Zeile {i}: " + "wort " * 20 for i in range(40))
        n2, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Langer Auftrag", text=lang, aufgabe_id=aid)
        self.assertEqual(self.d.zustellen(), 1)
        w = self.gesendet[0][1]
        self.assertIn(f"#{n1} TL [antwort] Ja, so bauen\n  Bitte mit Firewall-Hinweis.", w)
        self.assertIn(f"(ganz: amw lesen {n2})", w)                                    # zu lang: gekürzt, Rest per Verweis
        self.assertNotIn("Zeile 39", w)
        self.assertEqual(w.count(f"→ A{aid} Heimnetz bauen · wartet · wartet auf Entwickler"), 1)   # die Aufgabe einmal
        self.assertIn(f"Seit deinem letzten Halt neu:\n  L{lid} fertig rc 0 – Gesamtlauf abc", w)
        self.assertIn(f"P{pid_} GRÜN (TL) – a1643@d314b27", w)
        self.assertRegex(w, rf"Abhaken: amw erledigt {n1} .*{n2} · ganz lesen: amw lesen <Nr>")
        status = dict(self.con.execute("SELECT nachricht_id, status FROM empfang WHERE agent = 'CC1' AND nachricht_id IN (?, ?)", (n1, n2)).fetchall())
        self.assertEqual(status, {n1: "gelesen", n2: "offen"})                         # ganz im Weckruf = gelesen
        self.gesendet.clear()                                                           # nächster Weckruf: nur Neues
        kern.posten(self.con, self.pid, "TL", "CC1", "frage", "noch was?")
        with db.schreiben(self.con):
            self.con.execute("UPDATE empfang SET geweckt_utc = '2099-06-01T00:00:00Z' WHERE nachricht_id IN (?, ?)", (n1, n2))
        self.d.zustellen()
        self.assertNotIn("Seit deinem letzten Halt neu", self.gesendet[0][1])

    def test_altes_lebenszeichen_weckt_wie_bisher(self):
        """Hängt die Sitzung (kein Lebenszeichen seit über 2 min) oder gibt es keine Hook-Ereignisse: sofort wecken."""
        self.anmelden("CC1")
        self.arbeitet(vor_s=dienst.ARBEITET_S + 30)
        n, _ = kern.posten(self.con, self.pid, "TL", "CC1", "antwort", "ja")
        self.assertEqual(self.d.zustellen(), 1)
        self.assertIn(f"#{n} ", self.gesendet[0][1])

    def stueck(self, rang_lauf=5, rang_anderes=9):
        self.anmelden("CC1")
        lauf = kern.aufgabe_neu(self.con, self.pid, "TL", "Laufendes Stück", agent="CC1")
        anderes = kern.aufgabe_neu(self.con, self.pid, "TL", "Anderes", agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET rang = ? WHERE id = ?", (rang_lauf, lauf))
            self.con.execute("UPDATE aufgabe SET rang = ? WHERE id = ?", (rang_anderes, anderes))
        kern.aufgabe_status(self.con, self.pid, "CC1", lauf, "start")
        return lauf, anderes

    def test_auftrag_mitten_im_stueck_weckt_erst_beim_wechsel(self):
        lauf, anderes = self.stueck()
        self.arbeitet()                                                                                     # arbeitet wirklich
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "neuer Wunsch", aufgabe_id=anderes)  # gehört nicht dazu
        n2, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Korrektur dazu", aufgabe_id=lauf)  # gehört zum laufenden Stück
        n3, _ = kern.posten(self.con, self.pid, "TL", "CC1", "korrektur", "sofort")                          # weckt mitten in der Arbeit
        self.assertEqual(self.d.zustellen(), 1)
        self.assertEqual(self.geweckt(), {(n2, "CC1"), (n3, "CC1")})
        self.assertEqual(self.con.execute("SELECT status FROM empfang WHERE nachricht_id = ?", (n1,)).fetchone()[0], "offen")   # zugestellt, liegt bereit
        kern.aufgabe_status(self.con, self.pid, "CC1", lauf, "fertig", beleg="abc")
        self.d.zustellen()
        self.assertNotIn((n1, "CC1"), self.geweckt())                                                       # arbeitet noch: beim Halt (A1645)
        self.arbeitet(ereignis="frei")
        self.d.zustellen()
        self.assertIn((n1, "CC1"), self.geweckt())                                                          # nach dem Wechsel kommt er an

    def test_a1910_frei_weckt_der_auftrag_trotz_laufendem_stueck(self):
        """21.11.: #29605 (Merge-OK A1909) weckte CCamw zwei Stunden nicht – A1906 stand auf „läuft“, CCamw war frei."""
        lauf, anderes = self.stueck()
        self.arbeitet(vor_s=dienst.ARBEITET_S + 30)                                                         # Hook sagt „arbeitet“, aber alt
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Merge-OK – ausliefern", aufgabe_id=anderes)
        self.assertEqual(self.d.zustellen(), 1)
        self.assertEqual(self.geweckt(), {(n1, "CC1")})
        self.arbeitet(ereignis="frei")                                                                      # Halt: frisch „frei“
        n2, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "noch einer", aufgabe_id=anderes)
        self.d.zustellen()
        self.assertIn((n2, "CC1"), self.geweckt())

    def test_a1910_wartegrund_des_stuecks_laesst_den_auftrag_durch(self):
        lauf, anderes = self.stueck()
        self.arbeitet()
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=lauf, art="agent", bezug="TL",
                         angelegt_utc=db.jetzt(), angelegt_von="CC1")
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "anderes", aufgabe_id=anderes)
        n2, _ = kern.posten(self.con, self.pid, "TL", "CC1", "korrektur", "sofort")
        self.d.zustellen()
        self.assertEqual(self.geweckt(), {(n1, "CC1"), (n2, "CC1")})                                       # kommt mit
        self.assertEqual(dienst.zurueckhalten(self.con, self.pid, "CC1", dienst.aktive_sitzung(self.con, self.pid, "CC1"),
                                              [{"art": "auftrag", "aufgabe_id": anderes}]), [{"art": "auftrag", "aufgabe_id": anderes}])

    def test_a1910_auftrag_mit_vorrang_weckt_immer(self):
        lauf, anderes = self.stueck(rang_lauf=9, rang_anderes=5)                                          # anderes kommt früher
        self.arbeitet()
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Vorrang", aufgabe_id=anderes)
        n2, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "ohne Aufgabe")                      # kein Rang: bleibt draußen
        n3, _ = kern.posten(self.con, self.pid, "TL", "CC1", "korrektur", "sofort")
        self.d.zustellen()
        self.assertEqual(self.geweckt(), {(n1, "CC1"), (n3, "CC1")})
        self.assertNotIn((n2, "CC1"), self.geweckt())

    def test_ordnergroessen_im_hintergrund_einmal_am_tag(self):
        self.d.aufsicht()
        self.assertIsNone(self.d.messung)                                                    # die Aufsicht misst nicht selbst
        self.assertTrue(self.d.ordner_messen())                                              # fällig: eigener Faden
        self.d.messung.join(30)
        self.assertGreaterEqual(self.con.execute("SELECT count(*) FROM ordner_messung").fetchone()[0], 1)
        self.assertFalse(self.d.ordner_messen())                                             # gerade gemessen: nicht noch einmal

    def test_nicht_angemeldet_bleibt_offen_bis_anmeldung(self):
        n1, _ = kern.posten(self.con, self.pid, "TL", "CC2", "auftrag", "a")
        self.assertEqual(self.d.zustellen(), 0)
        self.anmelden("CC2")
        self.assertEqual(self.d.zustellen(), 1)
        self.assertEqual(self.geweckt(), {(n1, "CC2")})

    def test_halt_laesst_nur_stopp_und_freigabe_durch(self):
        self.anmelden("CC1")
        kern.halt(self.con, self.pid, "TL", "CC1", "Pause")
        n_auftrag, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "später")
        self.d.zustellen()
        self.assertEqual([a for _, a in self.geweckt()], ["CC1"])
        self.assertNotIn((n_auftrag, "CC1"), self.geweckt())
        self.assertIn("HALT GILT", self.gesendet[0][1])
        kern.weiter(self.con, self.pid, "TL", "CC1")
        self.d.zustellen()
        self.assertIn((n_auftrag, "CC1"), self.geweckt())

    def test_fehlschlag_bleibt_offen_und_beendet_tote_sitzung(self):
        self.anmelden("CC1")
        kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "a")
        self.lebt = False
        with mock.patch.object(pipe, "senden", side_effect=pipe.ZustellFehler("weg")):
            self.assertEqual(self.d.zustellen(), 0)
        self.assertEqual(self.geweckt(), set())
        z = self.con.execute("SELECT zustand FROM sitzung").fetchone()[0]
        self.assertEqual(z, "beendet")

    def test_takt_an_lead_nur_mit_sitzung_und_nicht_doppelt(self):
        self.d.takt()
        self.assertEqual(self.con.execute("SELECT count(*) FROM nachricht WHERE art = 'takt'").fetchone()[0], 0)
        self.anmelden("TL")
        fid = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "x?", [("A", "a")], "A", "weil", geprueft="keine Treffer")
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")
        self.d.takt()
        self.d.takt()
        takte = self.con.execute("SELECT kurz FROM nachricht WHERE art = 'takt'").fetchall()
        self.assertEqual(len(takte), 1)
        self.assertIn(f"beantwortet: F{fid}", takte[0][0])
        self.d.zustellen()
        self.assertTrue(any("[takt]" in t for _, t in self.gesendet))

    def test_takt_abschaltbar(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = '{\"takt_min\": 0}'")
        self.anmelden("TL")
        self.d.takt()
        self.assertEqual(self.con.execute("SELECT count(*) FROM nachricht WHERE art = 'takt'").fetchone()[0], 0)

    def test_aufsicht_setzt_puls_oder_beendet(self):
        self.anmelden("CC1")
        self.d.aufsicht()
        s = self.con.execute("SELECT zustand, letzter_puls_utc FROM sitzung").fetchone()
        self.assertEqual(s[0], "aktiv")
        self.assertTrue(s[1])
        self.lebt = False
        self.d.aufsicht()
        self.assertEqual(self.con.execute("SELECT zustand FROM sitzung").fetchone()[0], "beendet")

    def test_a1965_ruhende_sitzung_ohne_prozess_wird_beendet(self):
        self.anmelden("CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET zustand = 'ruht'")
        self.d.aufsicht()
        self.assertEqual(self.con.execute("SELECT zustand FROM sitzung").fetchone()[0], "ruht")     # Fenster offen: bleibt
        self.lebt = False
        self.d.aufsicht()
        self.assertEqual(self.con.execute("SELECT zustand FROM sitzung").fetchone()[0], "beendet")


class Anmelden(unittest.TestCase):
    """Doppelte Anmeldung: eine Hintergrund-Sitzung darf sich nie als Agent anmelden."""
    def setUp(self):
        from amw import hook
        self.hook = hook
        self.ordner = tempfile.TemporaryDirectory()
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "CC5")
        self.prozesse = {}                                         # Postfach → Eintrag aus ~/.claude/sessions
        for p in (mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name}),
                  mock.patch.object(hook, "claude_prozess", side_effect=lambda pipe: self.prozesse.get(pipe))):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.con.close()
        self.ordner.cleanup()

    def als(self, pipe, art, **k):
        self.prozesse[pipe] = {"pid": len(self.prozesse) + 100, "art": art, "name": pipe, "sitzung": pipe + "-sitzung"}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_MESSAGING_SOCKET": pipe, "CLAUDE_CODE_MESSAGING_TOKEN": "t"}):
            return self.hook.anmelden(self.con, self.pid, "CC5", {"session_id": pipe + "-sitzung"}, **k)

    def aktiv(self):
        return [r[0] for r in self.con.execute("SELECT claude_sitzung FROM sitzung WHERE zustand = 'aktiv'")]

    def test_hintergrund_sitzung_wird_nie_angemeldet(self):
        self.assertIn("Hintergrund", self.als("bg", "bg", streng=True))
        self.assertIn("Hintergrund", self.als("bg", "bg"))                        # auch nicht über den Hook
        self.assertEqual(self.aktiv(), [])

    def test_lebende_andere_sitzung_nur_mit_ersetzen(self):
        self.assertIsNone(self.als("fenster1", "interactive", streng=True))
        grund = self.als("fenster2", "interactive", streng=True)
        self.assertIn("--ersetzen", grund)
        self.assertEqual(self.aktiv(), ["fenster1-sitzung"])
        self.assertIsNone(self.als("fenster2", "interactive", streng=True, ersetzen=True))
        self.assertEqual(self.aktiv(), ["fenster2-sitzung"])
        del self.prozesse["fenster2"]                                              # Prozess beendet → frei
        self.assertIsNone(self.als("fenster3", "interactive", streng=True))
        self.assertIsNone(self.als("fenster4", "interactive"))                    # Hook (Neustart) löst immer ab

    def hook_lauf(self, eingabe, agent=None, postfach="pipe-x"):
        """Startet hook.main wie Claude Code: JSON auf stdin, Ausgabe auf stdout; Postfach dieser Sitzung = postfach."""
        import io
        self.prozesse[postfach] = {"pid": 7, "art": "interactive", "name": "x", "sitzung": eingabe["session_id"]}
        umg = {"AMW_DB": os.path.join(self.ordner.name, "t.db"), "CLAUDE_CODE_MESSAGING_SOCKET": postfach,
               "CLAUDE_CODE_MESSAGING_TOKEN": "t"}
        if agent:
            umg["AMW_AGENT"] = agent
        aus = io.StringIO()
        with mock.patch.dict(os.environ, umg), mock.patch("sys.stdin", io.StringIO(json.dumps(eingabe))), \
                mock.patch("sys.stdout", aus):
            if not agent:
                os.environ.pop("AMW_AGENT", None)
            self.hook.main()
        return json.loads(aus.getvalue()) if aus.getvalue().strip() else None

    def test_resume_ohne_amw_agent_erkennt_die_sitzung(self):
        """Resume von Hand (ohne Startskript, kein AMW_AGENT) – die Sitzungs-ID war schon als CC5 angemeldet."""
        self.assertIn("als CC5 angemeldet", self.hook_lauf({"session_id": "abc", "source": "startup", "cwd": "C:\\projekt"}, "CC5")["systemMessage"])
        self.con.execute("UPDATE sitzung SET zustand = 'beendet'")
        aus = self.hook_lauf({"session_id": "abc", "source": "resume", "cwd": "C:\\projekt"})
        self.assertIn("erkannt", aus["systemMessage"])
        self.assertEqual(self.aktiv(), ["abc"])

    def test_unbekannte_sitzung_im_agenten_ordner_meldet_laut_sonst_still(self):
        self.hook_lauf({"session_id": "abc", "source": "startup", "cwd": "C:\\projekt"}, "CC5")
        aus = self.hook_lauf({"session_id": "neu", "source": "startup", "cwd": "c:\\PROJEKT"})
        self.assertIn("NICHT angemeldet", aus["systemMessage"])
        self.assertIsNone(self.hook_lauf({"session_id": "fremd", "source": "startup", "cwd": "D:\\anderes"}))
        self.assertEqual(self.aktiv(), ["abc"])


class GleicheKennungZweiProjekte(Anmelden):
    """TL gibt es in P und Q: eine Sitzung landet nie im falschen Projekt – dort würden Nachrichten des anderen sie wecken."""
    def setUp(self):
        super().setUp()
        with db.schreiben(self.con):
            self.q = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        for pid, ordner in ((self.pid, "C:/p"), (self.q, "C:/q")):
            kern.agent_neu(self.con, pid, "TL", rolle="lead")
            with db.schreiben(self.con):
                self.con.execute("UPDATE agent SET ordner = ? WHERE projekt_id = ? AND kennung = 'TL'", (ordner, pid))

    def test_zwei_gleiche_kennungen_stoeren_sich_nicht(self):
        """#18134: der zweite TL überschrieb die Weck-Datei des ersten; „Beenden“ traf dann den Prozess des anderen."""
        from amw import steuerung
        with mock.patch.dict(os.environ, {"AMW_PROJEKT": "P"}):
            self.hook_lauf({"session_id": "in-p", "source": "startup", "cwd": "C:/p"}, "TL", "pipe-p")
        with mock.patch.dict(os.environ, {"AMW_PROJEKT": "Q"}):
            self.hook_lauf({"session_id": "in-q", "source": "startup", "cwd": "C:/q"}, "TL", "pipe-q")
        p, q = dienst.aktive_sitzung(self.con, self.pid, "TL"), dienst.aktive_sitzung(self.con, self.q, "TL")
        self.assertNotEqual(p["schluessel_datei"], q["schluessel_datei"])
        self.assertEqual(dienst.lies_schluessel(p)[0], "pipe-p")               # jeder behält seine Weck-Adresse
        self.assertEqual(dienst.lies_schluessel(q)[0], "pipe-q")
        fremd = {"pid": 4711, "art": "interactive", "name": "", "sitzung": "in-q", "ordner": "C:/q", "pipe": "pipe-q"}
        tot = []
        with mock.patch.object(self.hook, "claude_prozesse", return_value=[fremd]), \
                mock.patch.object(self.hook, "claude_prozess", side_effect=lambda x: fremd if x == "pipe-q" else None):
            self.assertIsNone(self.hook.prozess_der_sitzung("in-p", q["schluessel_datei"]))   # fremde Datei zählt nicht
            self.con.execute("UPDATE sitzung SET claude_pid = NULL")
            with self.assertRaises(kern.AmwFehler):                                 # P läuft nicht: nichts wird beendet
                steuerung.beenden(self.con, self.pid, "TL", beenden_mit=tot.append)
            self.assertEqual(tot, [])
            with mock.patch.object(steuerung, "lebt", return_value=True):
                steuerung.beenden(self.con, self.q, "TL", beenden_mit=tot.append)
            self.assertEqual(tot, [4711])                                           # Q: genau seine Sitzung

    def test_warnung_nicht_angemeldet_nur_im_eigenen_projekt(self):
        with mock.patch.dict(os.environ, {"AMW_PROJEKT": "P"}):
            self.hook_lauf({"session_id": "in-p", "source": "startup", "cwd": "C:/p"}, "TL", "pipe-p")
        lose = {"pid": 9, "art": "interactive", "name": "", "sitzung": "lose", "ordner": "c:/P", "pipe": "pipe-lose"}
        with mock.patch.object(self.hook, "claude_prozesse", return_value=[lose]):
            self.assertEqual([x["pid"] for x in self.hook.unangemeldet(self.con, self.pid)], [9])
            self.assertEqual(self.hook.unangemeldet(self.con, self.q), [])         # gehört nach P, nicht nach Q
            self.assertFalse(self.hook.unangemeldet(self.con, self.pid)[0]["doppelt"])

    def test_zwei_fenster_nach_neustart_kein_anmelden_rat(self):
        """Neustart per Startskript (A1614/A1418): das alte Fenster lebt noch, der Agent ist im neuen angemeldet → „doppelt“."""
        from amw import einrichtung
        with mock.patch.dict(os.environ, {"AMW_PROJEKT": "P"}):
            self.hook_lauf({"session_id": "alt", "source": "startup", "cwd": "C:/p"}, "TL", "pipe-alt")
            self.hook_lauf({"session_id": "neu", "source": "startup", "cwd": "C:/p"}, "TL", "pipe-neu")
        alt = {"pid": 7, "art": "interactive", "name": "", "sitzung": "alt", "ordner": "C:/p", "pipe": "pipe-alt"}
        with mock.patch.object(self.hook, "claude_prozesse", return_value=[alt]):
            u = self.hook.unangemeldet(self.con, self.pid)
            self.assertEqual([(x["kennung"], x["pid"], x["doppelt"]) for x in u], [("TL", 7, True)])
            class Con:                                                         # die Test-Datenbank, bleibt offen
                execute, close = self.con.execute, (lambda _: None)
            with mock.patch.object(einrichtung, "powershell", return_value=(0, "Aufgabe: –")),                     mock.patch.object(einrichtung, "fremde_aufgabe", return_value=None),                     mock.patch.object(einrichtung.db, "verbinde", return_value=Con()):
                text = einrichtung.status(1)                                  # „amw dienst status“
        self.assertIn("ZWEI FENSTER: TL", text)
        self.assertNotIn("anmelden --von TL", text)

    def test_jeder_nimmt_nur_eigene_arbeit(self):
        from amw import planung
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.q, "CC1")
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Arbeit in P", agent="CC1", auftrag="x")
        leer = planung.naechster(self.con, self.q, "CC1", nehmen=True)              # nichts in Q: nimmt nicht die aus P
        self.assertNotEqual((leer or {}).get("id") if isinstance(leer, dict) else leer, a)
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (a,)).fetchone()[0], "wartet")
        kern.aufgabe_neu(self.con, self.q, "TL", "Arbeit in Q", agent="CC1", auftrag="y")
        planung.naechster(self.con, self.q, "CC1", nehmen=True)
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (a,)).fetchone()[0], "wartet")
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE projekt_id = ? AND titel = 'Arbeit in Q'",
                                          (self.q,)).fetchone()[0], "laeuft")

    def projekt_der(self, sitzung):
        r = self.con.execute("SELECT a.projekt_id FROM sitzung s JOIN agent a ON a.id = s.agent_id"
                             " WHERE s.claude_sitzung = ? AND s.zustand = 'aktiv'", (sitzung,)).fetchone()
        return r[0] if r else None

    def test_projekt_aus_ordner_umgebung_oder_gar_nicht(self):
        self.hook_lauf({"session_id": "in-q", "source": "startup", "cwd": "c:/Q"}, "TL")       # von Hand im Ordner von Q
        self.assertEqual(self.projekt_der("in-q"), self.q)
        aus = self.hook_lauf({"session_id": "irgendwo", "source": "startup", "cwd": "D:/x"}, "TL")
        self.assertIn("NICHT angemeldet", aus["systemMessage"])
        self.assertIn("mehreren Projekten", aus["systemMessage"])
        self.assertIsNone(self.projekt_der("irgendwo"))                    # früher: still im ersten Projekt
        with mock.patch.dict(os.environ, {"AMW_PROJEKT": "P"}):              # Startbefehl bzw. Projektordner
            self.hook_lauf({"session_id": "in-p", "source": "startup", "cwd": "D:/x"}, "TL")
        self.assertEqual(self.projekt_der("in-p"), self.pid)
        self.con.execute("UPDATE sitzung SET zustand = 'beendet' WHERE claude_sitzung = 'in-q'")
        self.hook_lauf({"session_id": "in-q", "source": "resume", "cwd": "D:/x"})              # Resume: frühere Anmeldung
        self.assertEqual(self.projekt_der("in-q"), self.q)

    def test_nachricht_weckt_nur_die_sitzung_ihres_projekts(self):
        for sitzung, pid in (("s-p", self.pid), ("s-q", self.q)):
            datei = os.path.join(self.ordner.name, f"{sitzung}.json")
            with open(datei, "w", encoding="utf-8") as f:
                json.dump({"pipe": f"pipe-{sitzung}", "schluessel": "k", "sitzung": sitzung}, f)
            a = kern.agent_zeile(self.con, pid, "TL")
            with db.schreiben(self.con):
                db.einfuegen(self.con, "sitzung", agent_id=a["id"], claude_sitzung=sitzung, schluessel_datei=datei,
                             gestartet_utc=db.jetzt())
        gesendet = []
        with mock.patch.object(pipe, "senden", side_effect=lambda p, k, t: gesendet.append(p)),                 mock.patch.object(pipe, "lebt", return_value=True):
            kern.posten(self.con, self.q, "Entwickler", "TL", "auftrag", "nur für Q")
            dienst.Dienst(self.con).zustellen()
        self.assertEqual(gesendet, ["pipe-s-q"])


if __name__ == "__main__":
    unittest.main()
