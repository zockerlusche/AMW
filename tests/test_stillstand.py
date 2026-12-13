"""A2671/A2672 (Befund #43008, „AMW steht“; Marcel 05:27 und 05:34): Kein Stillstand ohne Grund.
- Punkt 10: an den Lead gehen nur echte Entscheidungen. E1 C/technik beim ersten Mal und E6 „Regel 7“ bleiben bei der AMW: keine
  Nachricht, die AMW setzt selbst startklar (C/technik gleich, Regel 7 sobald sie nicht mehr gilt); das zweite C/technik → Lead.
- Leerlauf (ueberwachung, Art „leerlauf“): alle frei + Arbeit da + keine Sperre seit 15 min → Stufe 1 löst ohne Grund Liegendes; nach
  weiteren 15 min auftrag an den Lead; nach weiteren 30 min Frage unter „Für dich“. Wochenlimit-Halt → nichts.
- Punkt 11: ein geparktes Paket hält keinen Agenten fest.
- Wartegrund sichtbar (aufgabe zeige, Leitstand); Regel 7 heißt „Grüne Pakete warten auf das Live“, vorbei → kein alter Sperrgrund."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
from unittest import mock

from amw import (arbeitspaket as ap, cli, db, entscheidung, kern, leitstand_amw, leitstand_warten, reihenfolge, stillstand,
                 ueberwachung, waechter, wartegrund, wissen)
from tests import test_leitstand_daten as daten_test

WEG_E6 = ["startklar", "laeuft", "abgegeben", "abnahme", "wartet_interaktiv"]


class Basis(daten_test.Grund):
    def setUp(self):
        super().setUp()
        self.m = self.meilenstein("Bauen")
        self.a = self.paket("Stufe je Paket", p=True, bogen=self.m)

    def beim_lead(self, aid, grund="E6 Regel 7", weg=None):
        weg = weg or WEG_E6
        for z in weg:
            ap.zustand_setzen(self.con, self.pid, "AMW", aid, z, grund=grund if z == weg[-1] else None)

    def entscheiden(self, aid, zeile, code):
        """Wie der Starter: Weg zu „laeuft“, dann die Zeile der Tabelle anwenden (ohne Platz)."""
        if ap.lesen(self.con, aid)["zustand"] in ("entwurf", "abgebrochen"):
            ap.zustand_setzen(self.con, self.pid, "AMW", aid, "startklar")
        ap.zustand_setzen(self.con, self.pid, "AMW", aid, "laeuft")
        return entscheidung.anwenden(self.con, self.pid, aid, zeile, code, None, None, {"grund": "Test"})

    def an_tl(self, art=None):
        return self.con.execute("SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                " WHERE e.agent = 'TL' AND n.von = 'AMW'" + (" AND n.art = ?" if art else "") + " ORDER BY n.id",
                                (art,) if art else ()).fetchall()

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE an = 'entwickler' AND von = 'AMW' ORDER BY id").fetchall()

    def zustand_jetzt(self, aid=None):
        return ap.lesen(self.con, aid or self.a)["zustand"]


class Punkt10(Basis):
    def test_c_technik_erstes_mal_bei_der_amw_dann_neu(self):
        r = self.entscheiden(self.a, "E1", "C/technik")
        self.assertIsNone(r["an"])
        self.assertEqual(self.an_tl(), [])                                                   # keine Nachricht an den Lead
        self.assertEqual(self.zustand_jetzt(), "abgebrochen")
        aus = stillstand.runde(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "startklar", aus)
        self.assertIn("C/technik", ap.verlauf(self.con, self.a)[-1][3])

    def test_zweites_c_technik_geht_an_den_lead(self):
        self.entscheiden(self.a, "E1", "C/technik")
        stillstand.runde(self.con, self.pid)
        r = self.entscheiden(self.a, "E1", "C/technik")
        self.assertEqual(r["an"], "TL")
        stillstand.runde(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "abgebrochen")                                 # bleibt beim Lead
        self.assertTrue(stillstand.echte_entscheidung(self.con, stillstand.beim_lead(self.con, self.pid)[0]))

    def test_e6_regel_7_ohne_nachricht_und_startklar_wenn_vorbei(self):
        waechter.live_wartet_an([99])
        ap.zustand_setzen(self.con, self.pid, "AMW", self.a, "startklar")
        ap.zustand_setzen(self.con, self.pid, "AMW", self.a, "laeuft")
        r = entscheidung.anwenden(self.con, self.pid, self.a, "E6", "Regel 7", None, None, {"grund": "Nachbesserung nicht gestartet"})
        self.assertIsNone(r["an"])
        self.assertEqual(self.an_tl(), [])
        stillstand.runde(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "wartet_interaktiv")                           # die Sperre gilt noch
        waechter.live_wartet_aus()
        stillstand.runde(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "startklar")
        self.assertIn("Regel 7 gilt nicht mehr", ap.verlauf(self.con, self.a)[-1][3])

    def test_wartung_haelt_regel_7(self):
        self.beim_lead(self.a)
        waechter.wartung_an("Auslieferung der AMW")
        stillstand.runde(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "wartet_interaktiv")

    def test_echte_entscheidungen_gehen_weiter_an_den_lead(self):
        r = self.entscheiden(self.a, "E6", "C/rot")
        self.assertEqual(r["an"], "TL")
        stillstand.runde(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "wartet_interaktiv")


class Leerlauf(Basis):
    def setUp(self):
        super().setUp()
        self.beim_lead(self.a, "E1 Prozess", ["startklar", "laeuft", "abgebrochen"])      # ohne offenen Grund
        self.echt = self.paket("Konflikt", p=True, bogen=self.m)
        self.beim_lead(self.echt, "E6 C/rot")                                                # echte Entscheidung

    def runde(self, minuten):
        start = db.utc_sek(json.loads(self.con.execute("SELECT text FROM plan_ereignis WHERE art = 'leerlauf' ORDER BY id LIMIT 1")
                                      .fetchone()[0])["seit"])
        return ueberwachung.leerlauf(self.con, self.pid, jetzt=start + minuten * 60)

    def test_stufen(self):
        self.assertEqual(ueberwachung.leerlauf(self.con, self.pid), [])                       # erkannt, Uhr läuft
        self.assertEqual(self.runde(14), [])
        self.runde(16)                                                                        # Stufe 1: ohne Grund → startklar
        self.assertEqual(self.zustand_jetzt(), "startklar")
        self.assertEqual(self.zustand_jetzt(self.echt), "wartet_interaktiv")
        self.assertEqual(self.an_tl("auftrag"), [])
        self.runde(29)
        self.assertEqual(self.an_tl("auftrag"), [])
        self.runde(31)                                                                        # Stufe 2: auftrag an den Lead mit Fakten
        (n,) = self.an_tl("auftrag")
        self.assertIn(f"A{self.echt}", n["text"])
        self.assertIn("Entscheidung beim Lead", n["text"])
        self.assertEqual(self.fragen(), [])
        self.runde(61)                                                                        # Stufe 3: Für dich
        (f,) = self.fragen()
        self.runde(120)
        self.assertEqual((len(self.an_tl("auftrag")), len(self.fragen())), (1, 1))         # je Stufe einmal
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "workbench")       # der Mensch: alles neu starten
        self.assertEqual(self.zustand_jetzt(self.echt), "startklar")

    def test_wochenlimit_halt_nichts(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sperre", projekt_id=self.pid, art="halt", gilt_fuer="alle", von="AMW", seit_utc=db.jetzt(),
                         text=__import__("amw.limithalt", fromlist=["TEXT"]).TEXT + " 95 %")
        self.assertEqual(ueberwachung.leerlauf_sperre(self.con, self.pid), "Wochenlimit-Halt")
        ueberwachung.leerlauf(self.con, self.pid)
        self.assertIsNone(self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'leerlauf'").fetchone())
        self.assertEqual(self.zustand_jetzt(), "abgebrochen")

    def test_laeuft_etwas_endet_der_leerlauf(self):
        ueberwachung.leerlauf(self.con, self.pid)
        b = self.paket("Läuft", agent="CC1", bogen=self.m)
        self.setzen(b, status="laeuft")
        ueberwachung.leerlauf(self.con, self.pid)
        letzt = json.loads(self.con.execute("SELECT text FROM plan_ereignis WHERE art = 'leerlauf' ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual(letzt["stufe"], "ende")


class Nacht0712(Basis):
    """Die Nacht vom 07.12. (#43008): A2514/A2515 nach E1 C/technik und A2558/A2572 nach E6 Regel 7 lagen beim Lead (damals mit
    Nachricht), die Nachfolger warteten, alle Agenten waren frei, die Regel 7 war längst vorbei. Jetzt: nach 15 min sind alle vier
    startklar – ohne Weckruf an den Lead."""
    def alt_beim_lead(self, aid, zeile, code, weg):
        self.beim_lead(aid, f"{zeile} {code}", weg)
        with db.schreiben(self.con):                                                          # wie damals: die Entscheidung ging an TL
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="paket_entscheidung",
                         aufgabe_id=aid, text=json.dumps({"zeile": zeile, "code": code, "an": "TL"}))

    def test_vier_pakete_stufe_1_ohne_weckruf(self):
        technik = [self.a, self.paket("Abschlussbericht", p=True, bogen=self.m)]
        regel7 = [self.paket("zeitplan", p=True, bogen=self.m), self.paket("Wächter-Test", p=True, bogen=self.m)]
        for aid in technik:
            self.alt_beim_lead(aid, "E1", "C/technik", ["startklar", "laeuft", "abgebrochen"])
        for aid in regel7:
            self.alt_beim_lead(aid, "E6", "Regel 7", WEG_E6)
        nach = [self.paket(f"Nachfolger {i}", agent="CC1", bogen=self.m, nach=[v]) for i, v in enumerate(technik + regel7)]
        vorher = len(self.an_tl())
        stillstand.runde(self.con, self.pid)                                                  # Regel 7 ist vorbei → gleich startklar
        self.assertEqual([self.zustand_jetzt(a) for a in regel7], ["startklar", "startklar"])
        ueberwachung.leerlauf(self.con, self.pid)                                             # alle frei, Arbeit da, keine Sperre
        start = db.utc_sek(json.loads(self.con.execute("SELECT text FROM plan_ereignis WHERE art = 'leerlauf'").fetchone()[0])["seit"])
        ueberwachung.leerlauf(self.con, self.pid, jetzt=start + 16 * 60)                      # Stufe 1
        self.assertEqual([self.zustand_jetzt(a) for a in technik + regel7], ["startklar"] * 4)
        self.assertEqual(len(self.an_tl()), vorher)                                           # kein Weckruf an den Lead
        rc_aus = io.StringIO()
        with contextlib.redirect_stdout(rc_aus):
            cli.main(["aufgabe", "zeige", str(nach[0]), "--kurz", "--von", "TL", "--projekt", "Laden"])
        self.assertIn(f"Vorgänger A{technik[0]}", rc_aus.getvalue())                          # der Nachfolger sagt, worauf er wartet


class A2951(Basis):
    """A2951 (Marcel 13.12. 09:24 „Die AMW verteilt, nicht der Lead“): startbare Pakete lagen stundenlang, obwohl Plätze und Agenten
    frei waren. 1. Stufe 1 auch bei teilweisem Betrieb (etwas läuft, aber ein Platz oder Agent ist frei); 2. Entwurf im aktiven
    Meilenstein ohne offenen Vorgänger → startklar über reihenfolge.neue_startklar; 3. wartet_interaktiv, dessen Wartetext die AMW
    geleert hat (Bedingung erfüllt), ohne neuen Grund → startklar; 4. jede Änderung mit Grund im Planungs-Protokoll."""
    def setUp(self):
        super().setUp()
        self.frei = [("CC2", "s2")]
        p = mock.patch("amw.verteilen.freie_agenten", side_effect=lambda con, pid: list(self.frei))
        p.start()
        self.addCleanup(p.stop)

    def geloest(self, aid):
        return [json.loads(t) for (t,) in self.con.execute("SELECT text FROM plan_ereignis WHERE art = ? AND aufgabe_id = ? ORDER BY id",
                                                           (stillstand.EREIGNIS, aid))]

    # 1 – teilweiser Betrieb
    def teilweise(self):
        self.beim_lead(self.a, "E1 Prozess", ["startklar", "laeuft", "abgebrochen"])         # ohne offenen Grund
        b = self.paket("Läuft schon", agent="CC1", bogen=self.m)
        self.setzen(b, status="laeuft")
        self.start = db.utc_sek(db.jetzt())

    def runde(self, minuten):
        return ueberwachung.leerlauf(self.con, self.pid, jetzt=self.start + minuten * 60)

    def test_1_stufe_1_auch_wenn_etwas_laeuft(self):
        self.teilweise()
        self.assertEqual(self.runde(0), [])                                                    # erkannt, die Uhr läuft
        self.runde(ueberwachung.LEERLAUF_MIN - 1)
        self.assertEqual(self.zustand_jetzt(), "abgebrochen")
        with mock.patch.object(stillstand, "loesen", wraps=stillstand.loesen) as loesen:
            aus = self.runde(ueberwachung.LEERLAUF_MIN + 1)
            self.assertEqual(self.zustand_jetzt(), "startklar", aus)
            for m in (ueberwachung.LEERLAUF_MIN + 2, 3 * ueberwachung.LEERLAUF_MIN, 10 * ueberwachung.LEERLAUF_MIN):
                self.runde(m)
            self.assertEqual(loesen.call_count, 1)                                             # je Lage einmal
        self.assertEqual(self.an_tl("auftrag"), [])                                            # Stufe 2/3 nicht bei teilweisem Betrieb
        self.assertEqual(self.fragen(), [])
        self.assertIn("Leerlauf", self.geloest(self.a)[-1]["grund"])

    def test_1_ohne_freien_platz_und_agent_nichts(self):
        self.frei = []
        self.teilweise()
        with mock.patch("amw.disponent.belegte_plaetze", return_value={1: 999}):              # der eine Platz des Projekts ist belegt
            self.runde(0)
            self.runde(ueberwachung.LEERLAUF_MIN + 1)
            self.runde(5 * ueberwachung.LEERLAUF_MIN)
        self.assertEqual(self.zustand_jetzt(), "abgebrochen")

    def test_1_freier_platz_reicht(self):
        self.frei = []                                                                         # kein Agent frei, Platz 1 ist frei
        self.teilweise()
        self.runde(0)
        self.runde(ueberwachung.LEERLAUF_MIN + 1)
        self.assertEqual(self.zustand_jetzt(), "startklar")

    def test_1_sperre_haelt(self):
        self.teilweise()
        waechter.wartung_an("Auslieferung der AMW")
        self.runde(0)
        self.runde(ueberwachung.LEERLAUF_MIN + 1)
        self.assertEqual(self.zustand_jetzt(), "abgebrochen")

    # 2 – Entwurf im aktiven Meilenstein
    def test_2_entwurf_im_aktiven_meilenstein_startklar(self):
        vor = self.paket("Vorgänger offen", agent="CC1", bogen=self.m)
        haengt = self.paket("Hinter offenem Vorgänger", p=True, bogen=self.m, nach=[vor])
        luecke = self.paket("Ohne Bereiche", p=True, bogen=self.m)
        self.assertIn(self.zustand_jetzt(), (None, "entwurf"))
        with mock.patch.object(reihenfolge, "fehlende_felder", side_effect=lambda c, p, a: ["Bereiche"] if a["id"] == luecke else []):
            aus = stillstand.loesen(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "startklar", aus)
        self.assertIn(self.zustand_jetzt(haengt), (None, "entwurf"))                           # Vorgänger offen
        self.assertIn(self.zustand_jetzt(luecke), (None, "entwurf"))                           # Pflichtfeld fehlt
        (e,) = self.geloest(self.a)
        self.assertEqual((e["von"], e["nach"]), ("entwurf", "startklar"))
        self.assertIn("Entwurf", e["grund"])
        self.assertEqual(self.geloest(haengt) + self.geloest(luecke), [])

    def test_2_geplanter_meilenstein_bleibt_entwurf(self):
        g = self.meilenstein("Später", status="geplant")
        x = self.paket("Im geplanten", p=True, bogen=g)
        with mock.patch.object(reihenfolge, "fehlende_felder", return_value=[]):
            stillstand.loesen(self.con, self.pid)
        self.assertIn(self.zustand_jetzt(x), (None, "entwurf"))

    # 3 – vom Lead geschriebener Wartetext, von der AMW geleert
    def lead_wartet(self, text="erneut abgeben nach A2944"):
        self.beim_lead(self.a, "E6 C/rot")                                                    # echte Entscheidung, ging an den Lead
        self.setzen(self.a, wartet_auf=text)

    def leeren(self):
        with db.schreiben(self.con):
            self.assertIsNotNone(wartegrund.freitext_leeren(self.con, self.pid, self.a, "A2944 fertig"))

    def test_3_wartetext_geleert_startklar(self):
        self.lead_wartet()
        stillstand.loesen(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "wartet_interaktiv")                            # Bedingung noch offen
        self.leeren()
        aus = stillstand.loesen(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "startklar", aus)
        e = self.geloest(self.a)[-1]
        self.assertEqual((e["von"], e["nach"]), ("wartet_interaktiv", "startklar"))
        self.assertIn("erneut abgeben nach A2944", e["grund"])

    def test_3_neuer_grund_haelt(self):
        self.lead_wartet()
        self.leeren()
        self.setzen(self.a, wartet_auf="erst nach Rücksprache")                               # der Lead schreibt einen neuen Grund
        stillstand.loesen(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "wartet_interaktiv")

    def test_3_geleert_vor_der_entscheidung_zaehlt_nicht(self):
        self.setzen(self.a, wartet_auf="alt")
        self.leeren()                                                                          # das Leeren war vor dem Weg zum Lead
        self.beim_lead(self.a, "E6 C/rot")
        stillstand.loesen(self.con, self.pid)
        self.assertEqual(self.zustand_jetzt(), "wartet_interaktiv")


class Parken(daten_test.Grund):
    def test_geparkt_loest_den_bearbeiter(self):
        m = self.meilenstein("Bauen")
        a = self.paket("Wartet auf CCamwTL", agent="CC1", bogen=m, status="laeuft")
        wissen.einstufen(self.con, self.pid, "TL", a, "geparkt")
        r = self.con.execute("SELECT agent, status, einstufung FROM aufgabe WHERE id = ?", (a,)).fetchone()
        self.assertEqual(tuple(r), (None, "wartet", "geparkt"))


class Sichtbar(Basis):
    def setUp(self):
        super().setUp()
        self.b = self.paket("Leitstand: Stufen-Chip", agent="CC1", bogen=self.m, nach=[self.a])
        self.beim_lead(self.a, "E4 C/diff", ["startklar", "laeuft", "abgegeben", "abnahme", "wartet_interaktiv"])

    def zeige(self, aid, *mehr):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["aufgabe", "zeige", str(aid), *mehr, "--von", "TL", "--projekt", "Laden"])
        return rc, aus.getvalue()

    def test_aufgabe_zeige_nennt_den_grund(self):
        rc, aus = self.zeige(self.a)
        self.assertEqual(rc, 0, aus)
        self.assertIn("warum: Entscheidung beim Lead seit", aus)
        self.assertIn("E4 C/diff", aus)
        rc, aus = self.zeige(self.b)
        self.assertIn(f"warum: Vorgänger A{self.a} (Entscheidung beim Lead seit", aus)
        rc, aus = self.zeige(self.b, "--kurz")
        self.assertIn(f"Vorgänger A{self.a}", aus)

    def test_leitstand_warten_und_als_naechstes(self):
        g = [x for x in leitstand_warten.daten(self.con, self.pid)["gruende"] if x["art"] == "lead_entscheid"]
        self.assertEqual([(x["aid"], x["bezug"]) for x in g], [(self.a, "E4 C/diff")])
        self.assertTrue(g[0]["seit"])
        pakete = {p["nummer"]: p for gr in self.d()["als_naechstes"] for p in gr["pakete"]}
        self.assertEqual(pakete[f"A{self.b}"]["beim_lead"]["a"], f"A{self.a}")
        if f"A{self.a}" in pakete:                                                           # es selbst: „liegt beim Lead seit …“
            self.assertTrue(pakete[f"A{self.a}"]["beim_lead"]["selbst"])


class Regel7(daten_test.Grund):
    def setUp(self):
        super().setUp()
        self.m = self.meilenstein("Bauen")
        self.h = self.paket("Headless", p=True, bogen=self.m)

    def gesperrt(self):
        return {p["nummer"]: p for g in self.d()["als_naechstes"] for p in g["pakete"]}[f"A{self.h}"]["gesperrt"]

    def test_name(self):
        self.assertEqual(waechter.REGELN[7], "Grüne Pakete warten auf das Live")
        self.assertNotIn("Wartungsmodus", waechter._nein(7)["grund"])

    def test_alter_eintrag_ohne_wartung_kein_sperrgrund(self):
        self.ereignis("waechter", daten_test.um(-5), f"A{self.h} nicht gestartet, Regel 7: Wartungsmodus aktiv – Grüne Pakete warten",
                      aufgabe=self.h)
        self.assertIsNone(self.gesperrt())                                                    # Wartung und Live-Warten sind aus
        waechter.live_wartet_an([1])
        self.assertEqual(self.gesperrt(), {"regel": 7, "bis": None})                         # gilt die Regel, steht sie da
        waechter.live_wartet_aus()
        waechter.wartung_an("Auslieferung")
        self.assertEqual(self.gesperrt(), {"regel": 7, "bis": None})

    def test_alte_pause_kein_sperrgrund(self):
        self.ereignis("waechter", daten_test.um(-5), f"A{self.h} nicht gestartet, Regel 9: Pause", aufgabe=self.h)
        self.assertIsNone(self.gesperrt())

    def test_amw_karte_alter_eintrag_neuer_name(self):
        z = leitstand_amw.satz("waechter", f"A{self.h} nicht gestartet, Regel 7: Wartungsmodus aktiv – x", self.h)
        self.assertEqual(z[2]["grund"], "Grüne Pakete warten auf das Live")


if __name__ == "__main__":
    import unittest
    unittest.main()
