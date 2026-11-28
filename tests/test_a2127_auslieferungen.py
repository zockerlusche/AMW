"""A2127 (Kleinprobe D1898 v3, TL #33522): Auslieferungen aus den echten Daten des Bündel-Ablaufs (plan_ereignis buendel_auslieferung,
buendel_befund) – unter Betrieb: läuft gerade mit Stufen, wer draußen bleibt und wer es löst, angehalten nur bei main rot, letzte mit
Gesamtlauf; Tabelle mit „Gebaut von“ (Agent · Art) und Stand. Im Verlauf: je Auslieferung eine Zeile, „nimmt A… nicht mit“ bei
Konflikt und Test rot, „liefert … nicht aus“ bei main rot; Zwischenschritte auf Klick. Bilder PC/Handy hell/dunkel über
AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import time
import unittest
from unittest import mock

from amw import betrieb_seite, buendel_auslieferung as ba, db, kern, planung, projektweg_seite
from tests.rundgang import Rundgang
from tests.test_a2013_betrieb_seite import Grund, utc

KOPF = "a" * 40


def ereignis(test, ereignis_art, vor_min, aufgabe=None, **d):
    with db.schreiben(test.con):
        return db.einfuegen(test.con, "plan_ereignis", projekt_id=test.pid, zeit_utc=utc(time.time() - vor_min * 60), von="AMW", art=ereignis_art,
                            aufgabe_id=aufgabe, text=json.dumps(d, ensure_ascii=False))


def schritt(test, s, vor_min, **d):
    return ereignis(test, ba.ART, vor_min, schritt=s, **d)


def befund(test, aid, art, vor_min, an="CC1", nach=()):
    return ereignis(test, ba.BEFUND, vor_min, aufgabe=aid, art=art, an=an, kopf=KOPF, nach=list(nach), dateien=["amw/x.py"])


def gesamtlauf_laeuft(test, version, vor_min):
    with db.schreiben(test.con):
        return db.einfuegen(test.con, "lauf", projekt_id=test.pid, agent="TL", beschreibung=f"Gesamtlauf Bündel {version} @12345678", status="laeuft",
                            angemeldet_utc=utc(time.time() - vor_min * 60 - 30), start_utc=utc(time.time() - vor_min * 60))


def gesamtlauf_fertig(test, minuten, rc=0, beschreibung="Gesamtlauf Bündel 1.3.0 @1"):
    with db.schreiben(test.con):
        return db.einfuegen(test.con, "lauf", projekt_id=test.pid, agent="TL", beschreibung=beschreibung, status="fertig", rc=rc,
                            angemeldet_utc=utc(time.time() - 9000), start_utc=utc(time.time() - 9000), ende_utc=utc(time.time() - 9000 + minuten * 60))


def mit_konflikt(test, a, b, c):
    """Läuft gerade: C passt nicht zu A (Konflikt), A und B sind zusammen, der Gesamtlauf rechnet seit 23 min."""
    schritt(test, "angestossen", 30, von="AMW", grund="4 Pakete", ausliefern=True)
    befund(test, c, "konflikt", 29, nach=[a])
    schritt(test, "zusammengesetzt", 28, version="1.5.0", sha="b" * 40, aufgaben=[a, b], raus=[c])
    gesamtlauf_laeuft(test, "1.5.0", 23)


class Daten(Grund):
    def pakete(self):
        self.version("1.4.0", 2)
        return self.geprueft("Anmeldung mit Passkey"), self.geprueft("Suche findet Nummern zuerst"), self.geprueft("Bericht als PDF")

    def test_ruhig_ohne_ablauf(self):
        a, _, _ = self.pakete()
        d = betrieb_seite.auslieferungen(self.con, self.pid)
        self.assertIsNone(d["ablauf"])
        w = {x["id"]: x for x in d["wartend"]}
        self.assertEqual((w[a]["stand"], w[a]["gebaut_von"]), ("bereit", {"wer": "CC1", "art": "fenster"}))
        self.assertEqual((d["naechste"]["bereit"], d["naechste"]["kommt"]), (3, []))

    def test_laeuft_mit_konflikt(self):
        a, b, c = self.pakete()
        for m in (50, 60, 70):
            gesamtlauf_fertig(self, m)
        mit_konflikt(self, a, b, c)
        d = betrieb_seite.auslieferungen(self.con, self.pid)
        ab = d["ablauf"]
        self.assertEqual((ab["zustand"], ab["version"], ab["drin"], ab["alle"]), ("laeuft", "1.5.0", [a, b], 3))
        self.assertEqual([(x["aufgabe"], x["art"], x["an"], x["mit"], x["titel"]) for x in ab["befunde"]], [(c, "konflikt", "CC1", [a], "Bericht als PDF")])
        st = {s["name"]: s for s in ab["stufen"]}
        self.assertEqual([s["zustand"] for s in ab["stufen"]], ["fertig", "jetzt", "offen"])
        self.assertAlmostEqual(st["gesamtlauf"]["lauf"]["minuten"], 23, delta=1)
        self.assertEqual((st["gesamtlauf"]["etwa_min"], st["gesamtlauf"]["noch_einmal"]), (60, False))
        w = {x["id"]: x for x in d["wartend"]}
        self.assertEqual([w[x]["stand"] for x in (a, b, c)], ["im_buendel", "im_buendel", "konflikt"])
        self.assertEqual(w[c]["an"], "CC1")
        self.assertEqual(d["naechste"]["kommt"], [{"id": c, "art": "konflikt"}])
        self.assertEqual(d["naechste"]["bereit"], 0)

    def test_teilt_nach_test_rot(self):
        a, b, c = self.pakete()
        schritt(self, "angestossen", 90)
        schritt(self, "zusammengesetzt", 88, version="1.5.0", sha="b" * 40, aufgaben=[a, b, c])
        schritt(self, "gesamtlauf", 30, lauf=7, rc=1, sha="b" * 40)
        befund(self, c, "rot", 20)
        schritt(self, "geteilt", 20, status="geteilt", frei=[a, b], befunde=[c], wartet=[], laeufe=[8], lauf=7)
        ab = betrieb_seite.auslieferungen(self.con, self.pid)["ablauf"]
        self.assertEqual((ab["zustand"], ab["drin"], ab["befunde"][0]["art"]), ("laeuft", [a, b], "rot"))
        self.assertTrue(ab["stufen"][1]["noch_einmal"])

    def test_angehalten_nur_bei_main_rot_bis_zur_naechsten_version(self):
        a, b, c = self.pakete()
        schritt(self, "angestossen", 90)
        schritt(self, "zusammengesetzt", 88, version="1.5.0", sha="b" * 40, aufgaben=[a, b, c])
        schritt(self, "gesamtlauf", 30, lauf=7, rc=1, sha="b" * 40)
        schritt(self, "geteilt", 25, status="basis_rot", frei=[], befunde=[], wartet=[a, b, c], laeufe=[8], lauf=7)
        schritt(self, "abgebrochen", 25, grund="Bündel rot, Teilen ohne grünes Ergebnis (basis_rot: main rot)", zweig="buendel-1.5.0", erledigt=[])
        ab = betrieb_seite.auslieferungen(self.con, self.pid)["ablauf"]
        self.assertEqual((ab["zustand"], [s["zustand"] for s in ab["stufen"]]), ("angehalten", ["fertig", "rot", "offen"]))
        v = [e["zeile"] for e in projektweg_seite.verlauf_gesamt(self.con, self.pid)]
        self.assertIn("liefert 1.5.0 nicht aus: main ist auch ohne die neuen Pakete rot, der Lead klärt es", v)
        self.version("1.4.1", 0)                         # danach eine Version (von Hand): nichts hängt mehr
        self.assertIsNone(betrieb_seite.auslieferungen(self.con, self.pid)["ablauf"])

    def test_anderer_abbruch_haelt_nicht_an(self):
        self.pakete()
        schritt(self, "angestossen", 10)
        schritt(self, "abgebrochen", 9, grund="jetzt nicht: Pause", zweig=None, erledigt=[])
        self.assertIsNone(betrieb_seite.auslieferungen(self.con, self.pid)["ablauf"])

    def test_headless_mit_modell(self):
        with mock.patch("amw.arbeitspaket.lesen", return_value={"art": "p", "modell": "claude-opus-5-5"}):
            self.assertEqual(betrieb_seite._gebaut_von(self.con, {"id": 1, "art": "p"}), {"wer": "Headless", "art": "headless", "modell": "Opus"})
        with mock.patch("amw.arbeitspaket.lesen", return_value={"art": "p", "modell": None}):
            self.assertEqual(betrieb_seite._gebaut_von(self.con, {"id": 1, "art": "p"})["modell"], None)


class Verlauf(Grund):
    def setUp(self):
        super().setUp()
        self.m = planung.bogen_neu(self.con, self.pid, "TL", "Bauen", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", self.m, "aktiv")
        self.a, self.b, self.c = (planung.schritt_setzen(self.con, self.pid, "TL", titel=t, bogen_id=self.m, agent="CC1")
                                  for t in ("Anmeldung mit Passkey", "Suche findet Nummern zuerst", "Export nach Excel"))

    def zeilen(self):
        return {e["zeile"]: e for e in projektweg_seite.verlauf_gesamt(self.con, self.pid)}

    def test_auslieferung_mit_teilen_und_konflikt(self):
        a, b, c = self.a, self.b, self.c
        schritt(self, "angestossen", 120)
        befund(self, b, "konflikt", 119, an="CC2", nach=[a])
        schritt(self, "zusammengesetzt", 118, version="1.5.0", sha="b" * 40, aufgaben=[a, c])
        schritt(self, "gesamtlauf", 60, lauf=7, rc=1, sha="b" * 40)
        befund(self, c, "rot", 50)
        schritt(self, "geteilt", 50, status="geteilt", frei=[a], befunde=[c], wartet=[], laeufe=[8], lauf=7)
        schritt(self, "freigabe", 5, zweig="buendel-1.5.0", sha="c" * 40, lauf=8, aufgaben=[a])
        schritt(self, "ausgeliefert", 4, zweig="buendel-1.5.0", version="1.5.0", lauf=8)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.5.0", zeit_utc=utc(time.time() - 240),
                         titel="1.5.0", aufgaben=f"A{a}", eingetragen_von="AMW")
        z = self.zeilen()
        self.assertIn(f"nimmt A{b} nicht mit: Konflikt beim Zusammensetzen, CC2 löst ihn", z)
        self.assertIn(f"nimmt A{c} nicht mit: Test rot, der Arbeiter behebt ihn", z)
        aus = [e for k, e in z.items() if k.startswith("Version 1.5.0 ausgeliefert")]
        self.assertEqual(len(aus), 1)
        self.assertIn("Gesamtlauf grün", aus[0]["text"])
        self.assertIn(f"A{b} bleibt draußen (Konflikt) · A{c} bleibt draußen (Test rot)", aus[0]["text"])
        for s in ("Gesamtlauf L7 rot", "geteilt: 1 Paket geht weiter", f"A{c} draußen: Test rot, der Arbeiter behebt ihn"):
            self.assertIn(s, aus[0]["lang"] or "")
        self.assertEqual(z[f"nimmt A{b} nicht mit: Konflikt beim Zusammensetzen, CC2 löst ihn"]["schritt"], "umsetzung")
        letzte = betrieb_seite.auslieferungen(self.con, self.pid)["letzte"]
        self.assertEqual((letzte["amw"], letzte["gesamtlaeufe"], [x["aufgabe"] for x in letzte["draussen"]]), (True, 1, [b, c]))

    def test_version_von_hand_wie_bisher(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.5.0", zeit_utc=db.jetzt(), titel="1.5.0",
                         aufgaben=f"A{self.a}", eingetragen_von="TL")
        self.assertIn("Version 1.5.0 ausgeliefert: 1 Paket", self.zeilen())
        self.assertNotIn("amw", betrieb_seite.auslieferungen(self.con, self.pid)["letzte"])


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.4.0", zeit_utc=utc(time.time() - 7200),
                         titel="1.4.0", aufgaben="[1, 2]", eingetragen_von="TL")
        self.ids = []
        for titel in ("Anmeldung mit Passkey", "Suche findet Nummern zuerst", "Bericht als PDF"):
            aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1")
            with db.schreiben(self.con):
                db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="cc-x", sha=KOPF, bauer="CC1", pruefer="TL",
                             ergebnis="gruen", angefragt_utc=db.jetzt(), ergebnis_utc=db.jetzt())
            self.ids.append(aid)

    BEREIT = "document.querySelector('#inhalt .bt-karte[data-k=ablauf] .bt-stufen') && document.querySelector('#inhalt table')"

    def test_laeuft_mit_konflikt(self):
        a, b, c = self.ids
        mit_konflikt(self, a, b, c)
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("betrieb", "a2127-laeuft-konflikt", bereit=self.BEREIT, g=g, t=t), [])
                self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=ablauf] .wert').textContent"), "1.5.0")
                self.assertEqual(self.tab.js("[...document.querySelectorAll('.bt-stufe')].map(s => s.className.split(' ')[1])"), ["fertig", "jetzt", "offen"])
                h = self.tab.js("document.querySelector('.bt-hinweis').textContent")
                self.assertIn(f"A{c} „Bericht als PDF“ bleibt draußen:", h)
                self.assertIn(f"Es ändert dieselbe Stelle wie A{a}. CC1 löst es, du musst nichts tun.", h)
                tab = self.tab.js("document.querySelector('#inhalt table').textContent")
                for s in ("im Bündel", "Konflikt, CC1 löst ihn", "CC1 · Fenster", "Stand"):
                    self.assertIn(s, tab)
        self.tab.js("sprache_setzen('en')")
        self.warten("document.querySelector('.bt-hinweis')?.textContent.includes('is left out')")
        self.tab.js("sprache_setzen('de')")

    def test_angehalten(self):
        a, b, c = self.ids
        schritt(self, "angestossen", 90)
        schritt(self, "zusammengesetzt", 88, version="1.5.0", sha="b" * 40, aufgaben=[a, b, c])
        schritt(self, "geteilt", 25, status="basis_rot", frei=[], befunde=[], wartet=[a, b, c], laeufe=[8], lauf=7)
        schritt(self, "abgebrochen", 25, grund="main rot", zweig="buendel-1.5.0", erledigt=[])
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("betrieb", "a2127-angehalten", bereit=self.BEREIT, g=g, t=t), [])
                self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=ablauf] .leise').textContent"), "Angehalten")
                self.assertIn("Nicht ausgeliefert: Der Gesamtlauf ist auch ohne die neuen Pakete rot.", self.tab.js("document.querySelector('.bt-hinweis').textContent"))
                self.assertTrue(self.tab.js("document.querySelector('.bt-karte[data-k=ablauf]').classList.contains('bt-bernstein')"))

    def test_ruhig_wie_bisher(self):
        for g in ("pc", "handy"):
            self.assertEqual(self.besuchen("betrieb", "a2127-ruhig", bereit="document.querySelector('#inhalt .bt-karte[data-k=naechste]') && document.querySelector('#inhalt table')",
                                           g=g, t="hell"), [])
            self.assertFalse(self.tab.js("!!document.querySelector('.bt-hinweis, .bt-stufen')"))
            self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt table tbody tr').length"), 3)

    def test_handy_wartende_als_zeilenliste(self):
        """P953: am Handy lief die Tabelle in ihrer Hülle seitwärts (overflow-x: auto – der Rundgang lässt Tabellen-Scroller absichtlich
        durch), lange Titel waren rechts abgeschnitten. Jetzt Zeilenliste: Titel bricht um, darunter Gebaut von · Bereit seit · Stand."""
        lang = "Prognose: gebaute Pakete, die nur auf Prüfung oder Bündel warten, stehen nicht mehr als Arbeit in der Reihe ihres Bauers"
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", lang, "CC1")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="cc-x", sha=KOPF, bauer="CC1", pruefer="TL",
                         ergebnis="gruen", angefragt_utc=db.jetzt(), ergebnis_utc=db.jetzt())
        bereit = "document.querySelector('#inhalt .bt-warte table')"
        for t in ("hell", "dunkel"):
            self.assertEqual(self.besuchen("betrieb", "a2127-wartend-handy", bereit=bereit, g="handy", t=t), [])
            h = self.tab.js("(() => { const x = document.querySelector('.bt-warte .tab-huelle'); return [x.scrollWidth, x.clientWidth]; })()")
            self.assertLessEqual(h[0], h[1] + 1, f"Hülle scrollt seitwärts ({t})")
            self.assertFalse(self.tab.js("[...document.querySelectorAll('.bt-warte td')].some(td => td.getBoundingClientRect().right > innerWidth + 1)"))
            self.assertEqual(self.tab.js("getComputedStyle(document.querySelector('.bt-warte thead')).display"), "none")
            zeile = self.tab.js(f"[...document.querySelectorAll('.bt-warte tbody tr')].find(tr => tr.textContent.includes('A{aid} ')).innerText")
            self.assertTrue(zeile.startswith(f"A{aid} Prognose:"), zeile)
            self.assertIn("CC1 · Fenster", zeile)
        self.besuchen("betrieb", "a2127-wartend-pc", bereit=bereit, g="pc", t="hell")             # PC bleibt Tabelle mit Kopf
        self.assertEqual(self.tab.js("getComputedStyle(document.querySelector('.bt-warte thead')).display"), "table-header-group")


if __name__ == "__main__":
    unittest.main()
