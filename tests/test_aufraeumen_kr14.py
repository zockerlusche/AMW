"""A2460 (KR14/B3001/B3002/B3005, Marcel 06.12.): die AMW räumt Temporäres selbst weg – Arbeitskopien, alte Versuche, eigene Kopien,
Laufausgaben, Landkarten, Claude-Ablagen –, Sicherungen rotieren (7 Tage alle, älter je Woche eine ins Archiv, dort 2 Monate).

LEHRE aus A2461 (a2459 von CCamw mitten im Lauf entfernt): in Gebrauch ist eine Arbeitskopie, wenn ihr Zweig zu einem offenen Paket
gehört ODER in ihr in den letzten 24 h ein Lauf angemeldet war ODER ein Agent sie als Arbeitsordner gemeldet hat – nie nach Datei- oder
Index-Zeit raten. In Gebrauch: nie entfernen. Erster Durchgang je PC nur als Liste; gelöscht wird erst nach der Freigabe."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import time
import unittest
from unittest import mock

import contextlib
import io

from amw import cli, db, dokumente, einstellungen, platte, work_aufraeumen
from tests.test_work_aufraeumen import Grund, git, schreiben

STUNDE = 3600


class Basis(Grund):
    def lauf(self, ordner, vor_h, status="fertig"):
        t = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=vor_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Kurztest", status=status,
                                angemeldet_utc=t, ordner=ordner)

    def frei(self):
        work_aufraeumen.freigeben("Entwickler")

    def weg_neu(self, erg):
        return {os.path.basename(x["pfad"]) for x in erg["projekte"][str(self.pid)]["vorschlag"]}


class InGebrauch(Basis):
    def test_zweig_eines_offenen_pakets(self):
        p = self.baum(f"a{self.offen}-alt", zweig=f"ccamw-a{self.offen}-v2")
        self.assertIn(f"A{self.offen}", work_aufraeumen.in_gebrauch(self.con, p, f"ccamw-a{self.offen}-v2") or "")

    def test_lauf_in_den_letzten_24_stunden(self):
        p = self.baum(f"a{self.fertig}-rot", detached=True)
        self.lauf(p, vor_h=2)
        self.assertIn("Lauf", work_aufraeumen.in_gebrauch(self.con, p) or "")
        self.lauf(os.path.join(p, "tests"), vor_h=1)                                     # auch ein Unterordner zählt
        alt = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):                                   # Läufe löscht die AMW nie – älter machen
            self.con.execute("UPDATE lauf SET angemeldet_utc = ?", (alt,))
        self.assertIsNone(work_aufraeumen.in_gebrauch(self.con, p))

    def test_arbeitsordner_eines_agenten_oder_einer_sitzung(self):
        p = self.baum("x-heim", detached=True)
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET ordner = ? WHERE kennung = 'CC1'", (p,))
        self.assertIn("Agent", work_aufraeumen.in_gebrauch(self.con, p) or "")
        q = self.baum("y-sitzung", detached=True)
        aid = self.con.execute("SELECT id FROM agent WHERE kennung = 'TL'").fetchone()[0]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sitzung", agent_id=aid, gestartet_utc=db.jetzt(), arbeitsordner=os.path.join(q, "amw"), zustand="aktiv")
        self.assertIn("Sitzung", work_aufraeumen.in_gebrauch(self.con, q) or "")

    def test_nie_nach_dateizeit(self):
        """Ein seit Wochen unberührter Baum auf dem Zweig eines offenen Pakets bleibt – Alter zählt nicht."""
        p = self.baum(f"a{self.offen}", zweig=f"a{self.offen}")
        alt = time.time() - 40 * 86400
        for w, _, fs in os.walk(p):
            for f in fs:
                os.utime(os.path.join(w, f), (alt, alt))
        self.frei()
        erg = self.runde()
        self.assertNotIn(f"a{self.offen}", self.entfernt(erg))


class AlteVersuche(Basis):
    def test_a2461_fall_arbeitskopie_bleibt_losgeloeste_pruefkopie_geht(self):
        arbeit = self.baum(f"a{self.offen}", zweig=f"ccamw-a{self.offen}-v2")
        rot = self.baum(f"a{self.offen}-rot", detached=True)                              # jünger als die Arbeitskopie
        os.utime(rot)
        self.frei()
        erg = self.runde()
        self.assertEqual(self.entfernt(erg), {f"a{self.offen}-rot"})
        self.assertTrue(os.path.isdir(arbeit))
        self.assertIn("offen", self.gruende(erg)[f"a{self.offen}"])

    def test_vor_der_freigabe_nur_liste(self):
        self.baum(f"a{self.offen}-rot", detached=True)
        self.baum("stapel8", detached=True)
        f = self.baum(f"a{self.fertig}", zweig=f"a{self.fertig}")
        erg = self.runde()
        self.assertEqual(self.weg_neu(erg), {f"a{self.offen}-rot", "stapel8"})          # stehen auf der Liste ...
        self.assertTrue(os.path.isdir(os.path.join(self.work, "stapel8")))             # ... und bleiben
        self.assertFalse(os.path.exists(f))                                            # A2376 (fertige Pakete) gilt schon
        self.assertFalse(work_aufraeumen.freigegeben())

    def test_offenes_paket_ordner_ohne_git_bleibt(self):
        self.ordner_ohne_git(f"bilder-a{self.offen}-1")
        self.frei()
        erg = self.runde()
        self.assertIn(f"bilder-a{self.offen}-1", self.gruende(erg))

    def test_losgeloester_versuch_mit_frischem_lauf_bleibt(self):
        rot = self.baum(f"a{self.offen}-rot", detached=True)
        self.lauf(rot, vor_h=3)
        self.frei()
        erg = self.runde()
        self.assertIn("Lauf", self.gruende(erg)[f"a{self.offen}-rot"])

    def test_fertiges_paket_mit_frischem_lauf_bleibt(self):
        f = self.baum(f"a{self.fertig}", zweig=f"a{self.fertig}")
        self.lauf(f, vor_h=1, status="laeuft")
        erg = self.runde()
        self.assertTrue(os.path.isdir(f))
        self.assertIn("Lauf", self.gruende(erg)[f"a{self.fertig}"])


class Kopien(Basis):
    def test_alte_basis_geht_aktuelle_bleibt(self):
        alt = self.baum("basis-alt", detached=True)
        schreiben(os.path.join(self.repo, "b.txt"))
        git(self.repo, "add", "b.txt")
        git(self.repo, "commit", "-q", "-m", "zwei")
        neu = self.baum("basis-neu", detached=True)
        for n in ("stapel8", "pruef69", "dev3", "tl-probe"):
            self.baum(n, detached=True)
        self.frei()
        erg = self.runde()
        self.assertEqual(self.entfernt(erg), {"stapel8", "pruef69", "dev3", "tl-probe"})
        self.assertTrue(os.path.isdir(alt) and os.path.isdir(neu))                     # TL #41097: die 2 neuesten bleiben
        self.assertIn("neuesten", self.gruende(erg)["basis-neu"])

    def test_die_zwei_neuesten_basis_bleiben(self):
        """TL #41097: die 2 neuesten basis-* bleiben immer (Sprachprüfung gegen den Start-Commit offener Prüfbitten) – neu heißt: jüngster
        Commit, nicht Dateizeit."""
        namen = []
        for i in range(4):
            namen.append(f"basis-{i}")
            self.baum(namen[-1], detached=True)
            schreiben(os.path.join(self.repo, f"n{i}.txt"))
            git(self.repo, "add", f"n{i}.txt")
            git(self.repo, "commit", "-q", "-m", f"n{i}")
        self.frei()
        erg = self.runde()
        self.assertEqual(self.entfernt(erg), {"basis-0", "basis-1"})
        self.assertIn("neuesten", self.gruende(erg)["basis-2"])

    def test_kopie_im_gebrauch_bleibt(self):
        p = self.baum("stapel10", detached=True)
        self.lauf(p, vor_h=5)
        self.frei()
        self.assertIn("Lauf", self.gruende(self.runde())["stapel10"])

    def test_unbekannter_ordner_bleibt(self):
        self.baum("irgendwas", detached=True)
        self.frei()
        self.assertIn("irgendwas", self.gruende(self.runde()))


class PaketAufraeumen(Basis):
    """TL #41108 (B3010): paket_aufraeumen(con, pid, aid) – fester Schritt nach „live ok“ (A2462) und nach dem Zurückrollen (A2463):
    die Arbeitskopien des Pakets weg (außer in Gebrauch), die Claude-Ablage seiner Sitzung, sobald sie beendet ist; mit Protokoll."""

    def setUp(self):
        super().setUp()
        self.basis = os.path.join(self.ordner.name, "claude")
        u = mock.patch.dict(os.environ, {"AMW_CLAUDE_BASIS": self.basis})
        u.start()
        self.addCleanup(u.stop)

    def sitzung(self, sid, zustand, aid):
        a = self.con.execute("SELECT id FROM agent WHERE kennung = 'CC1'").fetchone()[0]
        p = os.path.join(self.basis, "f00", sid)
        schreiben(os.path.join(p, "x.txt"))
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sitzung", agent_id=a, claude_sitzung=sid, gestartet_utc=db.jetzt(), zustand=zustand, aufgabe_id=aid)
        return p

    def test_nach_live_ok(self):
        a = self.offen                                                     # „live ok“: die AMW setzt fertig evtl. erst danach
        haupt = self.baum(f"a{a}", zweig=f"ccamw-a{a}")
        rot = self.baum(f"a{a}-rot", detached=True)
        laufend = self.baum(f"a{a}-gegen", detached=True)
        self.lauf(haupt, vor_h=1)                                          # der eigene Kurztest vorhin – hält nicht auf
        self.lauf(laufend, vor_h=0, status="laeuft")                       # ein laufender Lauf hält auf
        dirty = self.baum(f"a{a}-v2", zweig=f"a{a}-v2")
        schreiben(os.path.join(dirty, "neu.txt"))
        fremd = self.baum(f"a{self.fertig}", zweig=f"a{self.fertig}")
        s_fertig, s_aktiv = self.sitzung("s-fertig", "beendet", a), self.sitzung("s-aktiv", "aktiv", a)
        self.frei()
        erg = work_aufraeumen.paket_aufraeumen(self.con, self.pid, a)
        self.assertEqual({os.path.basename(x["pfad"]) for x in erg["entfernt"]}, {f"a{a}", f"a{a}-rot", "s-fertig"})
        self.assertFalse(os.path.exists(haupt) or os.path.exists(rot) or os.path.exists(s_fertig))
        self.assertTrue(all(os.path.isdir(p) for p in (laufend, dirty, fremd, s_aktiv)))
        gruende = {os.path.basename(x["pfad"]): x["grund"] for x in erg["bleibt"]}
        self.assertIn("Lauf", gruende[f"a{a}-gegen"])
        self.assertIn("Änderungen", gruende[f"a{a}-v2"])
        zeilen = work_aufraeumen.protokoll()
        self.assertTrue(any(z["was"].endswith(f"a{a}-rot") and z["bytes"] is not None for z in zeilen))

    def test_arbeitsordner_des_agenten_bleibt(self):
        p = self.baum(f"a{self.offen}", zweig=f"a{self.offen}")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET ordner = ? WHERE kennung = 'CC1'", (p,))
        erg = work_aufraeumen.paket_aufraeumen(self.con, self.pid, self.offen)
        self.assertTrue(os.path.isdir(p))
        self.assertIn("Agent", erg["bleibt"][0]["grund"])


class Protokoll(Basis):
    def test_jede_runde_schreibt_was_und_wie_gross(self):
        self.baum("stapel8", detached=True)
        self.frei()
        self.runde()
        z = work_aufraeumen.protokoll()
        self.assertEqual([os.path.basename(x["was"]) for x in z], ["stapel8"])
        self.assertTrue({"zeit_utc", "was", "bytes", "art"} <= set(z[0]))

    def test_stand_fuer_betrieb(self):
        """Betrieb › Sicherungen zeigt die letzte Runde (wann, wie viel) – vor der Freigabe: wartet auf Freigabe."""
        from amw import betrieb_seite
        self.baum("stapel8", detached=True)
        self.runde()
        self.assertEqual(betrieb_seite.rechner(self.con, self.pid)["aufraeumen"]["frei"], False)
        self.frei()
        self.runde()
        st = betrieb_seite.rechner(self.con, self.pid)["aufraeumen"]
        self.assertEqual((st["frei"], st["anzahl"]), (True, 1))
        self.assertTrue(st["zeit_utc"] and st["bytes"] > 0)


class Daten(Basis):
    def setUp(self):
        super().setUp()
        self.daten = os.path.dirname(os.environ["AMW_DB"])
        self.jetzt = time.time()

    def datei(self, name, tage):
        p = os.path.join(self.daten, name)
        schreiben(p, "x", 10)
        t = self.jetzt - tage * 86400
        os.utime(p, (t, t))
        return p

    def test_laufausgaben_aelter_7_tage_und_landkarten_ausser_5(self):
        alt, jung = self.datei("laeufe/L1.txt", 8), self.datei("laeufe/L2.txt", 6)
        karten = [self.datei(f"landkarte-{i:04d}.txt", i) for i in range(8)]
        self.frei()
        erg = self.runde()
        self.assertFalse(os.path.exists(alt))
        self.assertTrue(os.path.exists(jung))
        self.assertEqual([os.path.exists(k) for k in karten], [True] * 5 + [False] * 3)
        self.assertEqual(len(erg["daten"]["entfernt"]), 4)

    def test_vor_der_freigabe_nichts(self):
        alt = self.datei("laeufe/L1.txt", 30)
        erg = self.runde()
        self.assertTrue(os.path.exists(alt))
        self.assertEqual([os.path.basename(x["pfad"]) for x in erg["daten"]["vorschlag"]], ["L1.txt"])


class Sicherungen(Basis):
    """B3002: letzte 7 Tage alle; ältere je Kalenderwoche die neueste ins Archiv, die übrigen löschen; im Archiv nach 2 Monaten weg."""

    def setUp(self):
        super().setUp()
        self.daten = os.path.dirname(os.environ["AMW_DB"])
        self.archiv = os.path.join(self.ordner.name, "archiv")
        os.makedirs(self.archiv)
        e = mock.patch.object(einstellungen, "wert", side_effect=lambda k: self.archiv if k == "archiv_ordner" else einstellungen.FELDER[k][0])
        e.start()
        self.addCleanup(e.stop)
        self.jetzt = datetime.datetime(2026, 12, 6, 12, 0)                 # Sonntag, KW 49

    def sicherung(self, ordner, zeit, doku=True):
        n = f"sicherung-{zeit:%Y-%m-%d-%H%M}.db"
        schreiben(os.path.join(ordner, n), "s", 100)
        if doku:
            schreiben(os.path.join(ordner, n[:-3] + "-dokumente", "d.txt"))
        return n

    def test_regel(self):
        t = lambda *a: datetime.datetime(2026, *a)
        jung = [self.sicherung(self.daten, t(12, 5, 3, 0)), self.sicherung(self.daten, t(11, 30, 1, 0))]      # < 7 Tage
        kw48 = [self.sicherung(self.daten, t(11, 24, 3, 25)), self.sicherung(self.daten, t(11, 28, 9, 0))]
        kw47 = [self.sicherung(self.daten, t(11, 17, 3, 0)), self.sicherung(self.daten, t(11, 20, 3, 0)),
                self.sicherung(self.daten, t(11, 22, 23, 0))]
        uralt = self.sicherung(self.archiv, t(9, 30, 3, 0))                                                  # > 2 Monate im Archiv
        archiv_jung = self.sicherung(self.archiv, t(10, 20, 3, 0))
        self.frei()
        erg = platte.sicherungen_rotieren(None, self.daten, jetzt=self.jetzt, warnen=lambda c, t: None)
        da = lambda o, n: os.path.exists(os.path.join(o, n))
        self.assertTrue(all(da(self.daten, n) for n in jung))
        self.assertEqual({n for n in kw48 + kw47 if da(self.archiv, n)}, {kw48[1], kw47[2]})   # neueste je Woche
        self.assertFalse(any(da(self.daten, n) for n in kw48 + kw47))
        self.assertTrue(da(self.archiv, kw48[1][:-3] + "-dokumente"))
        self.assertFalse(da(self.archiv, uralt) or da(self.archiv, uralt[:-3] + "-dokumente"))
        self.assertTrue(da(self.archiv, archiv_jung))
        self.assertIsNone(erg["warnung"])

    def test_ohne_archiv_nichts_loeschen_warnen(self):
        n = self.sicherung(self.daten, datetime.datetime(2026, 11, 1, 3, 0))
        os.rmdir(self.archiv)
        warnungen = []
        self.frei()
        erg = platte.sicherungen_rotieren(None, self.daten, jetzt=self.jetzt, warnen=lambda c, t: warnungen.append(t))
        self.assertTrue(os.path.exists(os.path.join(self.daten, n)))
        self.assertTrue(erg["warnung"] and warnungen)

    def test_zu_wenig_platz_nichts_loeschen(self):
        n = self.sicherung(self.daten, datetime.datetime(2026, 11, 1, 3, 0))
        m = self.sicherung(self.daten, datetime.datetime(2026, 11, 2, 3, 0))
        voll = mock.patch.object(platte.shutil, "disk_usage", return_value=mock.Mock(free=10, total=100))
        voll.start()
        self.addCleanup(voll.stop)
        self.frei()
        erg = platte.sicherungen_rotieren(None, self.daten, jetzt=self.jetzt, warnen=lambda c, t: None)
        self.assertTrue(os.path.exists(os.path.join(self.daten, n)) and os.path.exists(os.path.join(self.daten, m)))
        self.assertIn("frei", erg["warnung"])

    def test_vor_der_freigabe_nur_liste(self):
        n = self.sicherung(self.daten, datetime.datetime(2026, 11, 1, 3, 0))
        erg = platte.sicherungen_rotieren(None, self.daten, jetzt=self.jetzt, warnen=lambda c, t: None)
        self.assertTrue(os.path.exists(os.path.join(self.daten, n)))
        self.assertEqual([x["name"] for x in erg["archiv"]], [n])


class ClaudeAblagen(Basis):
    """(9): Sitzungsordner in %TEMP%\\claude nur weg, wenn die Sitzung der AMW bekannt und beendet ist – unbekannt oder aktiv: bleibt."""

    def setUp(self):
        super().setUp()
        self.basis = os.path.join(self.ordner.name, "claude")
        u = mock.patch.dict(os.environ, {"AMW_CLAUDE_BASIS": self.basis})
        u.start()
        self.addCleanup(u.stop)
        self.aid = self.con.execute("SELECT id FROM agent WHERE kennung = 'CC1'").fetchone()[0]

    def ablage(self, sid, zustand=None):
        p = os.path.join(self.basis, "f00", sid)
        schreiben(os.path.join(p, "scratchpad", "x.txt"))
        if zustand:
            with db.schreiben(self.con):
                db.einfuegen(self.con, "sitzung", agent_id=self.aid, claude_sitzung=sid, gestartet_utc=db.jetzt(), zustand=zustand)
        return p

    def test_nur_beendete_bekannte_sitzungen(self):
        beendet, tot = self.ablage("s-beendet", "beendet"), self.ablage("s-tot", "tot")
        aktiv, ruht, fremd = self.ablage("s-aktiv", "aktiv"), self.ablage("s-ruht", "ruht"), self.ablage("s-fremd")
        wieder = self.ablage("s-wieder", "beendet")
        with db.schreiben(self.con):                                       # dieselbe Sitzung wieder aufgenommen
            db.einfuegen(self.con, "sitzung", agent_id=self.aid, claude_sitzung="s-wieder", gestartet_utc=db.jetzt(), zustand="aktiv")
        self.frei()
        erg = platte.claude_aufraeumen(self.con)
        self.assertEqual({os.path.basename(x["pfad"]) for x in erg["entfernt"]}, {"s-beendet", "s-tot"})
        self.assertFalse(os.path.exists(beendet) or os.path.exists(tot))
        self.assertTrue(all(os.path.isdir(p) for p in (aktiv, ruht, fremd, wieder)))

    def test_vor_der_freigabe_nichts(self):
        p = self.ablage("s-beendet", "beendet")
        erg = platte.claude_aufraeumen(self.con)
        self.assertTrue(os.path.isdir(p))
        self.assertEqual(len(erg["vorschlag"]), 1)



class ErsteListeUndFreigabe(Basis):
    """Erster Durchgang je PC: die Liste (Ordner, Laufausgaben, Sicherungen, Claude-Ablagen) als Dokument und Meldung an den Lead –
    einmal; gelöscht wird erst nach `amw rechner aufraeumen --freigeben` (Lead oder Mensch)."""

    def an_tl(self):
        return [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                               " WHERE e.agent = 'TL' AND n.kurz LIKE '%Freigabe%'")]

    def test_liste_einmal_als_dokument_und_meldung(self):
        self.baum(f"a{self.offen}-rot", detached=True)
        self.runde()
        self.runde()
        docs = [d for d in dokumente.liste(self.con, self.pid) if "KR14" in (d["titel"] or "")]
        self.assertEqual(len(docs), 1)
        self.assertEqual(len(self.an_tl()), 1)
        self.assertTrue(os.path.isdir(os.path.join(self.work, f"a{self.offen}-rot")))

    def test_nach_der_freigabe_keine_liste(self):
        self.baum(f"a{self.offen}-rot", detached=True)
        self.frei()
        self.runde()
        self.assertEqual(self.an_tl(), [])

    def amw(self, *args):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(io.StringIO()):
            rc = cli.main(["--projekt", "Mein Spiel", *args])
        return rc, aus.getvalue()

    def test_cli_liste_und_freigabe_nur_lead_oder_mensch(self):
        self.baum(f"a{self.offen}-rot", detached=True)
        rc, aus = self.amw("--von", "CC1", "rechner", "aufraeumen")
        self.assertEqual(rc, 0)
        self.assertIn(f"a{self.offen}-rot", aus)
        self.assertTrue(os.path.isdir(os.path.join(self.work, f"a{self.offen}-rot")))      # die Liste räumt nichts
        rc, _ = self.amw("--von", "CC1", "rechner", "aufraeumen", "--freigeben")
        self.assertNotEqual(rc, 0)
        self.assertFalse(work_aufraeumen.freigegeben())
        rc, _ = self.amw("--von", "TL", "rechner", "aufraeumen", "--freigeben")
        self.assertEqual(rc, 0)
        self.assertTrue(work_aufraeumen.freigegeben())

    def test_tagessicherung_nach_der_freigabe_mit_der_neuen_regel(self):
        with mock.patch.object(platte, "sicherungen_rotieren", return_value={"archiviert": [], "geloescht": [], "warnung": None}) as r:
            platte.tagessichern(self.con, datetime.datetime(2026, 12, 6, 3, 5))
            r.assert_not_called()
            self.frei()
            platte.tagessichern(self.con, datetime.datetime(2026, 12, 7, 3, 5))
            self.assertEqual(r.call_args.args[1], platte.tages_ordner())


if __name__ == "__main__":
    unittest.main()
