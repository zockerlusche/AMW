"""A2013 (TH156 F10, Kleinprobe A2009 D1902 v2): Betrieb in Reitern – Auslieferungen · Verbrauch · Rechner · Gesundheit, dazu Termine.
Farbe nur bei Platte knapp, Woche reicht nicht, Dienst steht (und, wie bisher A2004, die Headless-Quote unter dem Ziel). Läufe,
Sitzungen und Sperren zeigt die Steuerung – hier nicht mehr. Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import abgleich, betrieb_seite, db, herzschlag, kern, tokenprognose
from tests.rundgang import Rundgang


def utc(sek):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(sek))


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

    def version(self, v, vor_h, aufgaben="[1, 2, 3]"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version=v, zeit_utc=utc(time.time() - vor_h * 3600),
                         titel=v, aufgaben=aufgaben, eingetragen_von="TL")

    def geprueft(self, titel):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="cc-x", sha="a" * 40, bauer="CC1", pruefer="TL",
                         ergebnis="gruen", angefragt_utc=db.jetzt(), ergebnis_utc=db.jetzt())
        return aid


class Daten(Grund):
    def test_auslieferungen_letzte_naechste_wartend(self):
        self.version("1.4.0", 2)
        a = self.geprueft("Anmeldung mit Passkey")
        d = betrieb_seite.auslieferungen(self.con, self.pid)
        self.assertEqual((d["letzte"]["version"], d["letzte"]["pakete"]), ("1.4.0", 3))
        self.assertEqual((d["naechste"]["version"], d["naechste"]["bereit"]), ("1.5.0", 1))
        self.assertTrue(d["naechste"]["automatisch"])                                     # buendel_ausliefern: an für alle (A3021)
        self.assertEqual([(w["id"], w["agent"]) for w in d["wartend"]], [(a, "CC1")])
        self.assertTrue(d["naechste"]["spaetestens_utc"] > d["letzte"]["zeit_utc"])

    def test_ohne_version_keine_letzte(self):
        d = betrieb_seite.auslieferungen(self.con, self.pid)
        self.assertIsNone(d["letzte"])
        self.assertIsNone(d["naechste"]["version"])

    def test_woche_knapp_nur_wenn_leer_vor_dem_reset(self):
        d = lambda tag, h: datetime.datetime(2026, 11, tag, h, tzinfo=datetime.timezone.utc)
        for leer, reset, knapp in ((d(27, 10), d(28, 8), True), (None, d(28, 8), False), (d(29, 10), d(28, 8), False)):
            with self.subTest(leer=leer), mock.patch.object(tokenprognose, "lage_gemerkt", return_value={"wert": 70.0, "leer_utc": leer, "reset_utc": reset,
                                                                                                                       "gemessen_utc": None, "letzter_reset_utc": None}):
                w = betrieb_seite.woche(self.con)
                self.assertIsNotNone(w)
                self.assertEqual((w or {}).get("knapp"), knapp)
        with mock.patch.object(tokenprognose, "lage_gemerkt", return_value=None):
            self.assertIsNone(betrieb_seite.woche(self.con))

    def test_datenbank_einmal_je_stunde(self):
        betrieb_seite._db_pruefung.clear()
        with mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "t.db")}):
            a = betrieb_seite.datenbank()
            self.assertTrue(a["ok"])
            self.assertIs(betrieb_seite.datenbank(), a)                                    # gemerkt
            with mock.patch.object(betrieb_seite, "DB_PRUEFUNG_S", 0):
                self.assertIsNot(betrieb_seite.datenbank(), a)

    def test_sicherungen_nur_die_neuesten_werden_gemessen(self):
        from amw import platte
        for n in ("sicherung-2026-11-20-1000.db", "sicherung-2026-11-26-1230.db", "sicherung-2026-11-24-0800.db"):
            open(os.path.join(self.ordner.name, n), "wb").close()
        gemessen = []
        echt = os.stat
        with mock.patch.object(platte.os, "stat", lambda p, *a, **k: (gemessen.append(os.path.basename(p)), echt(p, *a, **k))[1]):
            liste = platte.sicherungen(self.ordner.name, hoechstens=2)
        self.assertEqual([x["name"] for x in liste], ["sicherung-2026-11-26-1230.db", "sicherung-2026-11-24-0800.db"])
        self.assertNotIn("sicherung-2026-11-20-1000.db", gemessen)
        self.assertEqual([x["name"] for x in platte.sicherungen(self.ordner.name)][-1], "sicherung-2026-11-20-1000.db")   # ohne Grenze: alle

    def test_ausser_haus_ohne_ziel_nicht_eingerichtet(self):
        self.assertEqual(betrieb_seite.ausser_haus(self.con), {"eingerichtet": False})

    def test_ein_teil_geht_schief_die_seite_bleibt(self):
        with mock.patch.object(betrieb_seite, "rechner", side_effect=OSError("weg")):
            d = betrieb_seite.daten(self.con, self.pid)
        self.assertIsNone(d["rechner"])
        self.assertIsNotNone(d["auslieferungen"])

    def test_online_ohne_dateinamen_der_sicherungen(self):
        b = {"seite": {"rechner": {"sicherungen": [{"name": "sicherung-2026-11-26-1230.db", "zeit": "2026-11-26T12:30:00", "bytes": 1}]}}}
        self.assertEqual(abgleich._betrieb_ohne_namen(b)["seite"]["rechner"]["sicherungen"][0]["name"], None)


WEIT = datetime.datetime(2099, 1, 1, 8, tzinfo=datetime.timezone.utc)
REIHE = "[...document.querySelectorAll('.bereich-reihe button')].map(b => b.dataset.s)"
AN = "document.querySelector('.bereich-reihe .an')?.dataset.s"
FARBIG = "[...document.querySelectorAll('#inhalt .bt-karte.bt-bernstein, #inhalt .bt-karte.bt-rot')].map(k => k.dataset.k)"


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.4.0", zeit_utc=utc(time.time() - 7200),
                         titel="1.4.0", aufgaben="[1, 2]", eingetragen_von="TL")
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Anmeldung mit Passkey", "CC1")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="cc-x", sha="a" * 40, bauer="CC1", pruefer="TL",
                         ergebnis="gruen", angefragt_utc=db.jetzt(), ergebnis_utc=db.jetzt())

    def reiter(self, r, bereit):
        self.tab.js(f"document.querySelector('.bereich-reihe [data-s=\"{r}\"]').click()")
        self.warten(f"zustand.sicht === 'betrieb' && document.querySelector('.bereich-reihe .an')?.dataset.s === '{r}' && {bereit}")

    def test_reihe_reiter_und_alte_inhalte(self):
        self.groesse("pc")
        self.oeffnen("betrieb", "document.querySelector('#inhalt .bt-karte[data-k=letzte]')")
        self.assertEqual(self.tab.js(REIHE), ["betrieb:auslieferungen", "betrieb:verbrauch", "betrieb:rechner", "betrieb:gesundheit", "termine"])
        self.assertEqual(self.tab.js(AN), "betrieb:auslieferungen")
        self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=letzte] .wert').textContent"), "1.4.0")
        self.assertIn("Anmeldung mit Passkey", self.tab.js("document.querySelector('#inhalt table').textContent"))
        self.reiter("betrieb:verbrauch", "document.querySelector('.bt-karte[data-k=woche]') && document.querySelector('.bt-tage')")
        self.reiter("betrieb:rechner", "document.querySelector('.bt-karte[data-k=laufwerk]')")
        self.assertTrue(self.tab.js("[...document.querySelectorAll('#inhalt h2')].some(h => h.textContent.startsWith(t('ki')))"))   # Lokale KI hier
        self.reiter("betrieb:gesundheit", "document.querySelector('.bt-karte[data-k=dienst]')")
        self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=ausser-haus] .wert').textContent"), "nicht eingerichtet")
        self.assertFalse(self.tab.js("document.querySelector('details.bt-protokoll').open"))          # Protokoll zugeklappt
        texte = self.tab.js("[...document.querySelectorAll('#inhalt h2')].map(h => h.textContent).join('|')")
        for weg in ("sitzungen", "laeufe", "sperren"):                                              # zeigt die Steuerung
            self.assertNotIn(self.tab.js(f"t('{weg}')"), texte)
        self.tab.js("document.querySelector('.bereich-reihe [data-s=termine]').click()")
        self.warten("zustand.sicht === 'termine' && document.querySelector('.bereich-reihe .an')?.dataset.s === 'termine'")

    def test_farbe_nur_wenn_es_drauf_ankommt(self):
        self.groesse("pc")
        with mock.patch.object(tokenprognose, "lage_gemerkt", return_value={"wert": 40.0, "leer_utc": None, "reset_utc": WEIT, "gemessen_utc": None, "letzter_reset_utc": None}):
            self.oeffnen("betrieb", "document.querySelector('#inhalt .bt-karte[data-k=letzte]')")
            self.reiter("betrieb:verbrauch", "document.querySelector('.bt-karte[data-k=woche]')")
            self.assertEqual(self.tab.js(FARBIG), [])
        morgen = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)
        with mock.patch.object(tokenprognose, "lage_gemerkt", return_value={"wert": 91.0, "leer_utc": morgen, "reset_utc": WEIT, "gemessen_utc": None, "letzter_reset_utc": None}):
            self.oeffnen("betrieb", "document.querySelector('#inhalt .bt-karte[data-k=letzte]')")
            self.reiter("betrieb:verbrauch", "document.querySelector('.bt-karte[data-k=woche]')")
            self.assertEqual(self.tab.js(FARBIG), ["woche"])
            woche = self.tab.js("document.querySelector('.bt-karte[data-k=woche]').textContent")
            self.assertIn("– neu am ", woche)                                                   # A2213: statt „neu danach“
            self.assertNotIn("neu danach", woche)

    def test_rechner_zahlen_mit_komma(self):
        """A2213: auf der deutschen Seite Zahlen mit Komma (GB und MB gleich), auf der englischen mit Punkt."""
        self.groesse("pc")
        with mock.patch("amw.platte.laufwerke", return_value=[{"laufwerk": "C:", "frei_gb": 68.5, "gesamt_gb": 931.5, "frei_prozent": 7.4,
                                                              "stufe": None}]):
            self.oeffnen("betrieb", "document.querySelector('#inhalt .bt-karte[data-k=letzte]')")
            self.reiter("betrieb:rechner", "document.querySelector('.bt-karte[data-k=laufwerk]')")
            text = self.tab.js("document.querySelector('.bt-karte[data-k=laufwerk]').textContent")
            self.assertIn("68,5 GB frei", text)
            self.assertNotIn("68.5", text)
            self.tab.js("sprache_setzen('en')")
            self.warten("document.querySelector('.bt-karte[data-k=laufwerk]')?.textContent.includes('68.5 GB free')")
            self.tab.js("sprache_setzen('de')")

    def test_dienst_steht_rot_mit_knopf(self):
        self.groesse("pc")
        with mock.patch.object(herzschlag, "gesundheit", return_value={"quelle": "neu", "teile": [
                {"teil": "hauptschleife", "name": "x", "zustand": "rot", "grenze_s": 60, "alter_s": 999, "dauer_s": None, "fehler": None,
                 "neustarts": 0, "hing": None, "runden": 3}]}):
            self.oeffnen("betrieb", "document.querySelector('#inhalt .bt-karte[data-k=letzte]')")
            self.reiter("betrieb:gesundheit", "document.querySelector('.bt-karte[data-k=dienst]')")
        self.assertEqual(self.tab.js(FARBIG), ["dienst"])
        self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=dienst] .wert').textContent"), "steht")
        karte = self.tab.js("document.querySelector('.bt-karte[data-k=dienst]').textContent")
        self.assertNotIn("amw dienst", karte)                                                  # A2213: kein Befehl für Marcel
        self.assertNotIn("am PC", karte)                                                       # der Knopf geht auch am Handy (P939)
        self.assertIn("Neu starten", self.tab.js("document.querySelector('#bt-dienst-feld').textContent"))   # A2381: der Knopf steht hier, nicht im Leitstand
        self.assertFalse(self.tab.js("!!document.querySelector('.bt-karte[data-k=dienst] .bt-neustart')"))

    def test_bilder_je_reiter(self):
        fehler = []
        for r, bereit in (("betrieb:auslieferungen", "document.querySelector('.bt-karte[data-k=letzte]')"),
                          ("betrieb:verbrauch", "document.querySelector('.bt-karte[data-k=woche]')"),
                          ("betrieb:rechner", "document.querySelector('.bt-karte[data-k=laufwerk]')"),
                          ("betrieb:gesundheit", "document.querySelector('.bt-karte[data-k=dienst]')")):
            for g in ("pc", "handy"):
                for th in ("hell", "dunkel"):
                    with self.subTest(r=r, g=g, t=th):
                        fehler += self.besuchen("betrieb", "a2013-" + r.split(":")[1], bereit="document.querySelector('#inhalt .bt-karte')",
                                                tun=f"zumBetrieb('{r.split(':')[1]}')", danach=bereit, g=g, t=th)
                        self.assertFalse(self.tab.js("document.documentElement.scrollWidth > innerWidth + 1"))
        self.assertEqual(fehler, [])


if __name__ == "__main__":
    unittest.main()
