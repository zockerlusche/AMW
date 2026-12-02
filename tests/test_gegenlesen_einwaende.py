"""A2305 (TH164 F7, TL #35967): Einwände des Gegenlesers halten das Thema in Arbeit, bis der Pfleger antwortet.

Fehler vorher: themen.status setzte „wartet auf dich“, sobald gegenlesen.laeuft() nichts mehr meldete – ob das Ergebnis Einwände
hatte, prüfte es nicht; der Mensch bekam den Freigabe-Knopf, ohne die Einwände zu sehen. Jetzt: Ergebnis nicht genau „Keine
Einwände.“ → in Arbeit, kein Knopf, nicht unter „Für dich“, freigeben und Ja abgewiesen. Weiter mit einer neuen Fassung (wieder
gegengelesen) oder `amw thema einwaende-erledigt` (je Einwand eine Zeile); danach wartet es, Einwände und Antwort sichtbar.
Bilder (Themen-Seite PC/Handy hell/dunkel, lokal und online) über AMW_RUNDGANG_BILDER.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
from unittest import mock
import io
import sqlite3

from amw import db, gegenlesen, kern, themen
from tests.rundgang import OnlineRundgang, Rundgang
from tests.test_gegenlesen import Basis

ZWEI = "- Abschnitt 2 widerspricht B1.\n- Fehlt: was am Handy geschieht."


class Einwaende(Basis):
    def eingereicht(self, einwaende=ZWEI, text="Anmeldung mit Firmen-Konto."):
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, text)
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr, {"einwaende": einwaende, "usd": 0.02, "modell": "opus"}, lauf=9)
        return nr

    def befehl(self, *args, von="CC1"):
        from amw import cli
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = cli.main(["thema", *args, "--projekt", "Produkt", "--von", von])
        return rc, aus.getvalue()

    def test_einwaende_in_arbeit_kein_knopf_freigeben_abgewiesen(self):
        nr = self.eingereicht()
        s = self.st()
        self.assertEqual((s["status"], s["einwaende_offen"]["fassung"], s["einwaende_offen"]["anzahl"]), ("arbeit", nr, 2))
        self.assertNotIn("freigeben", themen.handlungen(s))                                   # kein Knopf
        self.assertEqual(themen.fuer_dich(self.con, self.pid), [])
        with self.assertRaises(kern.AmwFehler) as f:
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)
        self.assertIn("2 offene Einwände", str(f.exception))
        self.assertIn(f"amw thema einwaende-erledigt TH{self.tid}", str(f.exception))
        self.assertIsNone(themen.seite(self.con, self.pid, self.tid)["gegengelesen"]["antwort"])
        self.assertTrue(themen.seite(self.con, self.pid, self.tid)["gegengelesen"]["offen"])
        _, kurz, text = self.post("CC1", "auftrag")[-1]
        self.assertIn("Einwände", kurz)
        self.assertIn("bleibt in Arbeit", text)
        self.assertNotIn("wartet jetzt auf", text)

    def test_ja_von_co_und_lead_abgewiesen(self):
        kern.agent_neu(self.con, self.pid, "CO")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="CO", thema_freigabe="co+lead")
        self.eingereicht()
        for von in ("TL", "CO"):
            with self.subTest(von=von), self.assertRaises(kern.AmwFehler) as f:
                themen.ja_geben(self.con, self.pid, von, self.tid)
            self.assertIn("offene Einwände", str(f.exception))
        self.assertEqual(self.st()["status"], "arbeit")

    def test_keine_einwaende_wartet_auf_dich(self):
        for i, (antwort, erwartet) in enumerate((("Keine Einwände.", "dich"), ("keine einwände", "dich"),
                                                 ("Keine Einwände, aber Abschnitt 2 ist lang.", "arbeit"))):
            with self.subTest(antwort=antwort):
                if i:
                    themen.zurueck(self.con, self.pid, kern.ENTWICKLER, self.tid, "noch einmal")      # neue Runde
                self.eingereicht(antwort, text=f"Fassung {i}")
                s = self.st()
                self.assertEqual(s["status"], erwartet)
                self.assertEqual("freigeben" in themen.handlungen(s), erwartet == "dich")

    def test_erledigt_wartet_mit_antwort(self):
        nr = self.eingereicht()
        with self.assertRaises(kern.AmwFehler):                                                  # nur Pfleger oder Lead
            themen.einwaende_erledigt(self.con, self.pid, "CO", self.tid, "a\nb")
        with self.assertRaises(kern.AmwFehler) as f:                                             # je Einwand ein Satz
            themen.einwaende_erledigt(self.con, self.pid, "CC1", self.tid, "Passt schon.")
        self.assertIn("2 Einwände, aber 1 Zeile", str(f.exception))
        rc, aus = self.befehl("einwaende-erledigt", f"TH{self.tid}", "--text",
                              "B1 meint nur den PC, Abschnitt 2 auch.\nAm Handy gilt dasselbe, steht in Abschnitt 3.")
        self.assertEqual(rc, 0)
        self.assertIn("wartet auf dich", aus)
        s = self.st()
        self.assertEqual((s["status"], s["einwaende_offen"]), ("dich", None))
        self.assertIn("freigeben", themen.handlungen(s))
        self.assertEqual([t["id"] for t in themen.fuer_dich(self.con, self.pid)], [self.tid])
        g = themen.seite(self.con, self.pid, self.tid)["gegengelesen"]
        self.assertEqual((g["fassung"], g["offen"], g["antwort"]["von"]), (nr, False, "CC1"))
        self.assertIn("Abschnitt 3", g["antwort"]["text"])
        with self.assertRaises(kern.AmwFehler):                                                  # nichts mehr offen
            themen.einwaende_erledigt(self.con, self.pid, "CC1", self.tid, "x\ny")
        self.assertEqual(themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)["status"], "frei")

    def test_neue_fassung_neues_gegenlesen(self):
        self.eingereicht()
        nr2 = themen.pflegen(self.con, self.pid, "CC1", self.tid, "Anmeldung mit Firmen-Konto, Abschnitt 2 passt jetzt zu B1.")
        self.assertEqual(self.gestartet[-1], (self.pid, self.tid, nr2))                       # zurück zu 1: wieder gegengelesen
        s = self.st()
        self.assertEqual((s["status"], s["gegenlesen"]["fassung"], s["einwaende_offen"]), ("arbeit", nr2, None))
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr2, {"einwaende": "Keine Einwände.", "usd": 0.01, "modell": "opus"})
        self.assertEqual(self.st()["status"], "dich")

    def test_f4a_bisher_freigegebene_fassung_gilt(self):
        """TH163 F4 (a): solange Einwände offen sind, gilt die bisher freigegebene Fassung."""
        self.eingereicht("Keine Einwände.", text="F1")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)
        nr2 = themen.pflegen(self.con, self.pid, "CC1", self.tid, "F2")
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr2, {"einwaende": ZWEI, "usd": 0.02, "modell": "opus"})
        s = self.st()
        self.assertEqual((s["status"], s["fassung"], s["freigegeben"]), ("arbeit", 2, 1))
        self.assertNotIn("freigeben", themen.handlungen(s))

    def test_f4b_neue_fassung_schliesst_die_alten_einwaende(self):
        nr = self.eingereicht()
        self.assertTrue(gegenlesen.offen(self.con, self.pid, self.tid, nr))
        themen.pflegen(self.con, self.pid, "CC1", self.tid, "F2")
        self.assertIsNone(gegenlesen.offen(self.con, self.pid, self.tid, nr))
        self.assertEqual(len(self.gestartet), 2)                                              # die neue liest er wieder

    def test_f4c_nach_zwei_runden_entscheidet_der_mensch_und_f4e_freigabe_schliesst(self):
        kern.agent_neu(self.con, self.pid, "CO")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="CO", thema_freigabe="co+lead")
        self.eingereicht()
        self.assertEqual(self.st()["status"], "arbeit")                                       # erste Runde: der Pfleger ist dran
        nr2 = themen.pflegen(self.con, self.pid, "CC1", self.tid, "F2")
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr2, {"einwaende": "- Abschnitt 2 noch unklar.", "usd": 0.02, "modell": "opus"})
        s = self.st()
        self.assertEqual((s["status"], s["einwaende_offen"]["an_dich"], s["einwaende_offen"]["anzahl"]), ("dich", True, 1))
        self.assertIn("freigeben", themen.handlungen(s))
        self.assertEqual([t["id"] for t in themen.fuer_dich(self.con, self.pid)], [self.tid])
        self.assertIn("2. Runde mit Einwänden", self.post("CC1", "auftrag")[-1][2])
        for von in ("TL", "CO"):                                                                 # Co und Lead nicht – der Mensch
            with self.subTest(von=von), self.assertRaises(kern.AmwFehler) as f:
                themen.ja_geben(self.con, self.pid, von, self.tid)
            self.assertIn("entscheidet der Mensch", str(f.exception))
        self.assertEqual(themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)["status"], "frei")
        self.assertIsNone(gegenlesen.offen(self.con, self.pid, self.tid, nr2))                  # F4 (e): mit der Freigabe zu
        self.assertFalse(themen.seite(self.con, self.pid, self.tid)["gegengelesen"]["offen"])

    def test_f4d_lesen_mit_frist_dreissig_minuten(self):
        t = themen.finden(self.con, self.pid, self.tid)
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, "F1")
        r = {"rc": 1, "ergebnis": {"total_cost_usd": 0.3}, "abweichungen": ["Frist 30 min überschritten – beendet"]}
        with mock.patch("amw.arbeiter.laufen", return_value=r) as laufen, mock.patch("amw.versionsprobe.geprueft", return_value="2.1.0"):
            aus = gegenlesen.lesen(self.con, self.pid, t, nr, "opus")
        self.assertEqual(laufen.call_args.kwargs["frist_s"], 30 * 60)
        self.assertTrue(aus["frist"])

    def test_f4d_einmal_neu_dann_ein_fall(self):
        t = themen.finden(self.con, self.pid, self.tid)
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, "F1")
        frist = {"einwaende": None, "usd": 0.3, "fehler": "Frist 30 min überschritten – beendet", "frist": True}
        gesagt = []
        with mock.patch.object(gegenlesen, "lesen", side_effect=[{"einwaende": "Keine Einwände.", "usd": 0.2, "fehler": None}]):
            aus = gegenlesen._neu_lesen(self.con, self.pid, t, nr, "opus", frist, lambda **k: gesagt.append(k["was"]), "TH1")
        self.assertEqual((aus["einwaende"], aus["usd"], aus.get("haengt")), ("Keine Einwände.", 0.5, None))
        self.assertIn("neu gestartet", gesagt[-1])
        self.assertEqual(len(gegenlesen._ereignisse(self.con, self.pid, self.tid, gegenlesen.NEUSTART)), 1)
        with mock.patch.object(gegenlesen, "lesen", side_effect=[dict(frist)]):
            aus = gegenlesen._neu_lesen(self.con, self.pid, t, nr, "opus", frist, lambda **k: None, "TH1")
        self.assertTrue(aus["haengt"])
        self.assertIn("zweimal 30 min ohne Ergebnis", aus["fehler"])
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr, {**aus, "modell": "opus"})
        self.assertIn("Problem-Leiter (TH178)", self.post("CC1", "meldung")[-1][2])            # bis sie läuft: Meldung an den Pfleger

    def test_altfall_freigegeben_bleibt(self):
        """Wie TH164 F7: freigegeben, bevor es die Sperre gab – bleibt freigegeben; die nächste Fassung (F8) gilt."""
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, "F7")
        with db.schreiben(self.con):                                   # Ereignisse wie damals: Ergebnis mit Einwänden, dann Freigabe
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.FERTIG,
                         text='{"thema": %d, "fassung": %d, "einwaende": "- x"}' % (self.tid, nr))
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER,
                         art=themen.EREIGNIS["freigegeben"], text='{"thema": %d, "fassung": %d}' % (self.tid, nr))
        self.assertEqual(self.st()["status"], "frei")
        nr8 = themen.pflegen(self.con, self.pid, "CC1", self.tid, "F8")
        self.assertEqual((self.st()["status"], self.st()["gegenlesen"]["fassung"]), ("arbeit", nr8))


class Bestand:
    con: sqlite3.Connection        # aus Rundgang/OnlineRundgang
    pid: int

    def daten(self):
        """Vier Themen: Einwände offen, Einwände beantwortet (wartet), keine Einwände (wartet), zwei Runden mit Einwänden (wartet)."""
        kern.agent_neu(self.con, self.pid, "CC1")
        self.offen = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        self.beantwortet = themen.neu(self.con, self.pid, "TL", "Nachrichten", pfleger="CC1")
        self.ohne = themen.neu(self.con, self.pid, "TL", "Online-Seite", pfleger="CC1")
        for tid, text, einw in ((self.offen, "Wer die Online-Seite öffnet, meldet sich mit seinem Firmen-Konto an.", ZWEI),
                                (self.beantwortet, "An dich getrennt von Mitlesen.", "- Abschnitt 1: „Mitlesen“ ist nicht erklärt."),
                                (self.ohne, "Die Online-Seite zeigt nur, was der PC hochlädt.", "Keine Einwände.")):
            themen.pflegen(self.con, self.pid, "CC1", tid, text)
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.ANGESTOSSEN,
                             text='{"thema": %d, "fassung": 1, "rolle": "gegenlesen", "modell": "opus"}' % tid)
            gegenlesen.abschliessen(self.con, self.pid, tid, 1, {"einwaende": einw, "usd": 0.4213, "modell": "opus"}, lauf=7)
        themen.einwaende_erledigt(self.con, self.pid, "CC1", self.beantwortet, "„Mitlesen“ ist in Abschnitt 2 erklärt, der Gegenleser"
                                                                                " hat nur Abschnitt 1 gesehen.")
        self.zwei = themen.neu(self.con, self.pid, "TL", "Kopflose Arbeiter", pfleger="CC1")          # TH163 F4 (c)
        for nr, text, einw in ((1, "Kleine Pakete baut ein Arbeiter ohne Aufsicht.", ZWEI),
                               (2, "Kleine Pakete baut ein Arbeiter ohne Aufsicht; am Handy sieht man nur den Stand.",
                                "- Abschnitt 2 widerspricht B1 weiterhin.")):
            themen.pflegen(self.con, self.pid, "CC1", self.zwei, text)
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.ANGESTOSSEN,
                             text='{"thema": %d, "fassung": %d, "rolle": "gegenlesen", "modell": "opus"}' % (self.zwei, nr))
            gegenlesen.abschliessen(self.con, self.pid, self.zwei, nr, {"einwaende": einw, "usd": 0.4213, "modell": "opus"}, lauf=8)


ZEILE = "document.querySelector('.th-zeile[data-th=\"%d\"]')"
LISTE = "document.querySelector('.th-liste .th-zeile')"
# A2305 (F5410): die Zeile des Gegenlesers unter der Empfehlung eines Eintrags in „Für dich“ – (Text, steht direkt unter der Empfehlung)
GEGEN = """(id => { const z = document.querySelector(`#fuer-dich .fd-zeile[data-id="${id}"]`); let x = z && z.nextElementSibling;
  while (x && !x.classList.contains('fd-zeile')) { if (x.classList.contains('fd-gegen')) { const v = x.previousElementSibling;
    return [x.textContent, !!v && v.classList.contains('fd-empf') && !v.classList.contains('fd-gegen')]; } x = x.nextElementSibling; }
  return null; })('TH%d')"""
FD_BEREIT = "document.querySelector('#fuer-dich .fd-gegen') && !document.getElementById('ladeanzeige')"


def gegen_zeilen(test):
    """Die drei wartenden Themen: keine Einwände, beantwortet, nach zwei Runden offen."""
    test.assertEqual(test.tab.js(GEGEN % test.ohne), ["Gegenleser: keine Einwände", True])
    test.assertEqual(test.tab.js(GEGEN % test.beantwortet), ["Gegenleser: ein Einwand – beantwortet von CC1", True])
    test.assertEqual(test.tab.js(GEGEN % test.zwei), ["Nach zwei Runden noch Einwände offen (1) – du entscheidest", True])


class Seite(Bestand, Rundgang):

    def thema_oeffnen(self, tid, name):   # nicht thema(): das ist Rundgang.thema(t)
        self.oeffnen("themen", LISTE)
        self.tab.js(f"{ZEILE % tid}.click()")
        self.warten(f"document.querySelector('.th-thema h2')?.textContent === '{name}'")
        self.warten("document.querySelector('.th-gegengelesen summary')")

    def test_offen_kein_knopf_ergebnis_sichtbar(self):
        self.oeffnen("themen", LISTE)
        self.warten(f"{ZEILE % self.offen}?.querySelector('.th-einwaende')")
        self.assertEqual(self.tab.js(f"{ZEILE % self.offen}.querySelector('.th-einwaende').textContent"),
                         "2 Einwände des Gegenlesers offen – der Pfleger ist dran")
        self.assertTrue(self.tab.js(f"!!{ZEILE % self.offen}.querySelector('.th-status.arbeit')"))
        self.thema_oeffnen(self.offen, "Anmeldung")
        self.assertFalse(self.tab.js("!!document.querySelector('.th-knoepfe button[data-h=freigeben]')"))
        self.assertTrue(self.tab.js("document.querySelector('.th-gegengelesen').open"))                  # gleich aufgeklappt
        self.assertIn("Fehlt: was am Handy geschieht", self.tab.js("document.querySelector('.th-gegengelesen').textContent"))

    def test_beantwortet_knopf_mit_einwaenden_und_antwort(self):
        self.thema_oeffnen(self.beantwortet, "Nachrichten")
        self.assertTrue(self.tab.js("!!document.querySelector('.th-knoepfe button[data-h=freigeben]')"))
        self.assertFalse(self.tab.js("document.querySelector('.th-gegengelesen').open"))                  # A2351: beantwortet – zugeklappt
        self.assertIn("nicht erklärt", self.tab.js("document.querySelector('.th-gegengelesen').textContent"))
        self.assertEqual(self.tab.js("document.querySelector('.th-antwort .sehrleise').textContent"), "Antwort von CC1:")
        self.assertIn("in Abschnitt 2 erklärt", self.tab.js("document.querySelector('.th-antwort').textContent"))
        self.assertFalse(self.tab.js("!!document.querySelector('.th-thema .th-einwaende')"))

    def test_zwei_runden_du_entscheidest(self):
        self.thema_oeffnen(self.zwei, "Kopflose Arbeiter")
        self.assertEqual(self.tab.js("document.querySelector('.th-thema .th-einwaende').textContent"),
                         "Nach zwei Runden noch Einwände offen (1) – du entscheidest")
        self.assertTrue(self.tab.js("!!document.querySelector('.th-knoepfe button[data-h=freigeben]')"))
        self.assertTrue(self.tab.js("document.querySelector('.th-gegengelesen').open"))

    def test_fuer_dich_nur_die_wartenden(self):
        self.oeffnen("fuerdich", f"document.querySelector('#fuer-dich .fd-zeile[data-id=TH{self.beantwortet}]')")
        self.assertTrue(self.tab.js(f"!!document.querySelector('#fuer-dich .fd-zeile[data-id=TH{self.ohne}]')"))
        self.assertTrue(self.tab.js(f"!!document.querySelector('#fuer-dich .fd-zeile[data-id=TH{self.zwei}]')"))
        self.assertFalse(self.tab.js(f"!!document.querySelector('#fuer-dich .fd-zeile[data-id=TH{self.offen}]')"))
        gegen_zeilen(self)                                                      # F5410: unter der Empfehlung, was der Gegenleser sagt

    def test_fuer_dich_daten(self):
        from amw import fuer_dich
        g = {e["id"]: e.get("gegen") for e in fuer_dich.sammeln(self.con, self.pid)["eintraege"] if e["art"] == "thema"}
        self.assertEqual(g[f"TH{self.ohne}"], {"keine": True})
        self.assertEqual(g[f"TH{self.beantwortet}"], {"keine": False, "anzahl": 1, "von": "CC1", "an_dich": False})
        self.assertEqual(g[f"TH{self.zwei}"], {"keine": False, "anzahl": 1, "von": None, "an_dich": True})
        self.assertNotIn(f"TH{self.offen}", g)

    def test_bilder(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                for ort, tid, name in (("a2305-themen-einwaende-offen", self.offen, "Anmeldung"),
                                       ("a2305-themen-einwaende-beantwortet", self.beantwortet, "Nachrichten"),
                                       ("a2305-themen-zwei-runden", self.zwei, "Kopflose Arbeiter")):
                    tun = (f"{ZEILE % tid}.click()", f"document.querySelector('.th-thema h2')?.textContent === '{name}'"
                                                     " && !!document.querySelector('.th-gegengelesen summary')")
                    self.assertEqual(self.besuchen("themen", ort, bereit=LISTE, tun=tun[0], danach=tun[1], g=g, t=th), [], f"{ort} {g} {th}")
                self.assertEqual(self.besuchen("fuerdich", "a2305-fuer-dich", bereit=FD_BEREIT, g=g, t=th), [], f"für dich {g} {th}")


class Online(Bestand, OnlineRundgang):

    def test_online_fuer_dich(self):
        self.oeffnen("fuerdich", FD_BEREIT)
        gegen_zeilen(self)
        self.ueberall("fuerdich", "a2305-online-fuer-dich", bereit=FD_BEREIT)

    def test_online_einwaende_und_antwort(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                for ort, tid, name in (("a2305-online-einwaende-offen", self.offen, "Anmeldung"),
                                       ("a2305-online-einwaende-beantwortet", self.beantwortet, "Nachrichten")):
                    tun = (f"{ZEILE % tid}.click()", f"document.querySelector('.th-thema h2')?.textContent === '{name}'"
                                                     " && !!document.querySelector('.th-gegengelesen summary')")
                    self.assertEqual(self.besuchen("themen", ort, bereit=LISTE, tun=tun[0], danach=tun[1], g=g, t=th), [], f"{ort} {g} {th}")
                    self.assertFalse(self.tab.js("!!document.querySelector('.th-knoepfe button[data-h=freigeben]')"))   # online nie ein Knopf
                    if tid == self.beantwortet:
                        self.assertIn("in Abschnitt 2 erklärt", self.tab.js("document.querySelector('.th-antwort')?.textContent || ''"))
                    else:
                        self.assertIn("offen", self.tab.js("document.querySelector('.th-thema .th-einwaende')?.textContent || ''"))


if __name__ == "__main__":
    import unittest
    unittest.main()
