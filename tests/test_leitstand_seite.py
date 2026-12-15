"""Leitstand (Startseite) im heutigen Stand – der Fach-Test der Seite (A2459: zusammengeführt aus den Tests der Fassungen v4 und v5).

Aufbau (aus A2235 im Endzustand nach TH179, Mockup D2646 F6, A2374/F5430 A): Kopf oben (am Handy vor allem anderen), dann Warnungen ·
Für dich · Zahlen · AMW | Team · Pakete; beide Abrufe gleichzeitig; fehlt /api/leitstand_system, steht der Rest trotzdem da und eine
Zeile nennt die Lücke; nichts springt beim Nachladen; Störungen, die früher eine Kachel waren, stehen als Wert in den Warnungen. Die
Blöcke Systemzustand, Live-Protokoll, „Worauf die AMW wartet“, Headless-Plätze und Zeitplan sind entfallen – je Test steht dabei, was
ihn ersetzt. Rundgang PC/Handy × hell/dunkel.

Punkte (aus A2381, Mockup v5, D2646 Fassung 6, B2954, B2953 keine Prosa) – je Punkt ein Test auf den Endzustand:
1. Kein Block „Steuerung“ mehr im Leitstand – Rechner/Warteschlange, Sitzungen → Betrieb › Rechner, Dienst → Betrieb › Gesundheit,
   Wochenlimit → Betrieb › Verbrauch, Bildschirm-Dauer → Einstellungen (Heimnetz steht dort schon); #steuerung führt nach Betrieb › Rechner.
2. „Heimnetz offen“ als Wert in den Warnungen, solange ein Heimnetz eingetragen ist.
3. Team: Name | Fakten-Status | darunter Bezug | Gedächtnis – keine Rollentexte, kein „arbeitet“ ohne Woran, kein geparktes Paket bei „frei“.
4. Bezug: eine fehlende Stelle fällt weg („M18 › A2370“), kein „–“ (F5436).
5. Kette nur das aktuelle Bündel – nach der Auslieferung keine Häkchen mehr, „Start k/n“ solange es wartet.
6. „Heute fertig“ als Liste, je Zeile Satz und A-Nummer.
7. Herzschlag-Kopf: Herz-Punkt, Ring „nächster Takt in n s“ – ohne Strom „Stand hh:mm“; mit A2156 schlägt es auf „amw-strom“.
8. Maschinenraum: vier Bahnen mit Lämpchen, „zuletzt hh:mm“ und einem Stichwort, keine Erklärsätze.
9. Keine Prosa im Leitstand (B2953).
10. „Schritte“ = Entscheidungen und alles dazwischen in einer Zeitfolge, Zeit mit Sekunden; Weckruf kurz „Weckruf X · n Nachrichten“
    (A2389: Fakten statt Ich-Sätze)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import re
import time
import unittest
from unittest import mock

from amw import db, einstellungen, kern, leitstand_amw, themen, verknuepfung
from tests import test_a2214_jetzt_seite as jetzt_seite   # A2442: Modul, nicht die Klasse – sonst läuft Jetzt hier noch einmal
from tests.rundgang import Rundgang
from tests.test_leitstand_amw_karte import buendel, ereignis
from tests.test_leitstand_daten import Grund

FERTIG = ("document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-amw:not(.platz) .ls-herz-liste')"
          " && document.querySelector('.ls-team:not(.platz) #team') && document.querySelector('.ls-pakete:not(.platz)')")
SATZ = r"[a-zäöüß]{3,}[.!?](\s|$)"                    # ein Satzende im Fließtext


def wecken(con, pid, agent, n, zeit):
    """n Nachrichten an agent, alle mit einem Weckruf zur selben Zeit."""
    for i in range(n):
        nid, _ = kern.posten(con, pid, "TL", agent, "info", "Nachricht %d mit langem Text, der nicht im Weckruf stehen soll" % i)
        with db.schreiben(con):
            con.execute("UPDATE empfang SET geweckt_utc = ? WHERE nachricht_id = ?", (zeit, nid))


class Daten(Grund):
    def test_4_bezug_ohne_fehlende_stelle(self):
        m = self.meilenstein("Laden")
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (m,)).fetchone()[0]
        a, b = self.paket("Mit Thema", bogen=m), self.paket("Ohne Thema", bogen=m)
        th = themen.neu(self.con, self.pid, "TL", "Anmelden")
        verknuepfung.arbeitsgang_verknuepfen(self.con, a, th, "TL")   # A3013: das Thema des Arbeitsgangs steht in aufgabe_thema
        bz = leitstand_amw._Bezug(self.con, self.pid)
        self.assertEqual(bz(a), f"M{nr} › TH{th} › A{a}")
        self.assertEqual(bz(b), f"M{nr} › – › A{b}")                                   # A2385 (W2563): immer dreistellig, ersetzt F5436
        self.assertEqual(bz(thema=th), f"M{nr} › TH{th} › –")
        self.assertEqual(bz(thema=9), "– › TH9 › –")
        self.assertEqual(bz(), "")

    def test_5_kette_zu_wenn_der_dienst_die_version_faehrt(self):
        buendel(self.con, self.pid, [{"schritt": "gesamtlauf", "lauf": 7, "rc": 0}, {"schritt": "freigabe"}])   # ohne „ausgeliefert“
        with mock.patch("amw.__version__", "1.299.9"):
            self.assertTrue(leitstand_amw.karte(self.con, self.pid)["offen"])          # 1.300.0 läuft noch nicht: das aktuelle Bündel
        with mock.patch("amw.__version__", "1.300.0"):
            k = leitstand_amw.karte(self.con, self.pid)
        self.assertFalse(k["offen"])                                                    # P1198: schon live – keine Häkchen, Ziel nächste Version
        self.assertNotIn("version", k["ziel"])

    def test_10_schritte_alles_in_einer_zeitfolge(self):
        a = self.paket("Anmeldung")
        ereignis(self.con, self.pid, "verteilt", aufgabe=a, agent="CC1", grund="frei", zeit="2026-12-02T08:00:01Z")
        ereignis(self.con, self.pid, "tor_stand", zeit="2026-12-02T08:00:02Z", tor="fein")
        ereignis(self.con, self.pid, "sicherung_push", zeit="2026-12-02T08:00:03Z")
        wecken(self.con, self.pid, "CC1", 2, "2026-12-02T08:00:04Z")
        s = leitstand_amw.karte(self.con, self.pid)["schritte"]
        arten = [z["art"] for z in s]
        for art in ("verteilt", "runde_zehn", "faden", "weckruf"):
            self.assertIn(art, arten)
        self.assertEqual(s, sorted(s, key=lambda z: z["zeit"], reverse=True))
        w = [z for z in s if z["art"] == "weckruf"]
        self.assertEqual(len(w), 1)                                                     # ein Weckruf, zwei Nachrichten
        self.assertEqual(w[0]["w"], {"agent": "CC1", "n": 2})                           # kein Zitat der Nachricht (B2953)
        self.assertEqual([z["w"] for z in s if z["art"] == "runde_zehn"], [{"was": "tor_stand"}])
        self.assertEqual([z["w"] for z in s if z["art"] == "faden"], [{"was": "sicherung_push"}])


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", "erledigt_heute()", agent="CC1")
        self.b = kern.aufgabe_neu(self.con, self.pid, "TL", "zweites_paket()", agent="CC1")
        with db.schreiben(self.con):
            for aid, satz in ((self.a, "Der Leitstand springt nicht mehr."), (self.b, "Die Kette zeigt das aktuelle Bündel.")):
                self.con.execute("UPDATE aufgabe SET hinweis = ?, status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (satz, db.jetzt(), aid))
        ereignis(self.con, self.pid, "buendel_auslieferung", zeit=db.jetzt(), schritt="ausgeliefert", version="1.299.0")
        buendel(self.con, self.pid, [{"schritt": "gesamtlauf", "lauf": 7, "rc": 0}, {"schritt": "freigabe"},
                                     {"schritt": "ausgeliefert", "version": "1.300.0"}], zeit=db.jetzt())
        for i in range(4):
            ereignis(self.con, self.pid, "nachgeweckt", zeit=db.jetzt())
        wecken(self.con, self.pid, "CC1", 2, db.jetzt())

    def test_1_steuerung_raus_nach_betrieb_und_einstellungen(self):
        from tests.test_tokenprognose import plan_mit_verbrauch
        plan_mit_verbrauch(self.con, self.pid)                          # die Wochenlimit-Kachel steht nur mit Verbrauch (leer bleibt leer)
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertEqual(self.tab.js("document.querySelectorAll('#steuerung, #steuerung-titel, .steuerung').length"), 0)
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-kopf .ls-knoepfe button').length"), 1)     # A2433: im Leitstand-Kopf nur die Notbremse
        self.tab.js("zeige('steuerung')")
        self.warten("zustand.sicht === 'betrieb' && document.querySelector('#bt-steuerung')")
        rechner = self.tab.js("document.querySelector('#bt-steuerung').textContent")
        for teil in ("Rechner", "Sitzungen"):
            self.assertIn(teil, rechner)
        self.tab.js("zumBetrieb('gesundheit')")
        self.warten("document.querySelector('#bt-dienst-feld button')")
        self.tab.js("zumBetrieb('verbrauch')")
        self.warten("document.querySelector('#ls-token')")
        self.tab.js("zustand.einstGruppe = 'pc'; zustand.einstOffen = true; zeige('einstellungen')")
        self.warten("document.querySelector('#e-schirm-dauer') && document.querySelector('#inhalt').textContent.includes('Aus dem Heimnetz erreichbar')")

    def test_2_heimnetz_offen_als_wert(self):
        echt = einstellungen.wert
        with mock.patch.object(einstellungen, "wert", side_effect=lambda k, *a, **kw: "192.168.178.0/24" if k == "heimnetz" else echt(k, *a, **kw)):
            self.groesse("pc")
            self.oeffnen("start", FERTIG)
            w = " ".join(self.tab.js("document.querySelector('#inhalt .ls-warn-platz').innerText").split())   # A2385: oft gar keine Warnung
        self.assertNotIn("Heimnetz", w)                                                 # A2385 (W2563): eine Einstellung, keine Warnung

    def test_3_team_fakten_ohne_rollen(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "pakete": {}, "ruhe_min": 15}}
        arbeitet = self.tab.js(f"lsTeamStatus({json.dumps({'kennung': 'CC1', 'zustand': 'aktiv', 'ereignis': 'arbeitet'})}, {json.dumps(x)})")
        self.assertNotEqual(arbeitet["s"], "arbeitet")                                  # kein „arbeitet“ ohne Woran
        frei = self.tab.js(f"lsTeamStatus({json.dumps({'kennung': 'CC1', 'zustand': 'aktiv', 'ereignis': 'frei', 'gerade_aufgabe': 2224})}, {json.dumps(x)})")
        self.assertEqual(frei["s"], "frei")
        self.assertFalse(frei.get("paket"))                                             # geparkt/nicht laufend: kein Bezug bei „frei“
        self.assertEqual(self.tab.js("document.querySelectorAll('#team .ls-auf').length"), 0)   # keine Rollenbeschreibung
        co = self.tab.js("lsTeamZeilen(lsTeamDaten({ agenten: [{ kennung: 'TL', co: true, zustand: 'aktiv', soll: 'an' }] }, null, null))[0][1][0].textContent")
        self.assertNotIn(self.tab.js("t('co_entwickler')"), co)                        # P1198: auch der Co-Entwickler nur mit Name
        zeile = self.tab.js("[...document.querySelectorAll('#team .ls-agent')].map(z => [...z.children].map(c => c.className))")
        self.assertTrue(zeile)
        self.assertTrue(all("bz" in " ".join(z) for z in zeile), zeile)                  # darunter der Bezug

    def test_5_keine_buendel_kette(self):
        """A2516 (TH188 Abschnitt 8): die Bündel-Kette „Sammelt › Bündeln › Test › Freigabe › Live“ ist weg."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-amw .ls-kette, .ls-amw .ls-glied')"))

    def test_6_heute_fertig_als_liste(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        z = self.tab.js("[...document.querySelectorAll('.ls-pakete .ls-heute li')].map(l => [l.innerText, !!l.querySelector('.ref')])")
        texte = [t for t, _ in z]
        self.assertTrue(any("Der Leitstand springt nicht mehr." in t for t in texte), texte)
        self.assertTrue(any("Die Kette zeigt das aktuelle Bündel." in t for t in texte), texte)
        self.assertTrue(all(ref for t, ref in z if "Version" not in t), z)

    def test_7_herzschlag_kopf(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertTrue(self.tab.js("!!document.querySelector('.ls-amw-kopf .ls-herz') && !!document.querySelector('.ls-amw-kopf .ls-ring')"))
        self.assertRegex(self.tab.js("document.querySelector('.ls-amw-kopf .ls-takt').textContent"), r"^Stand \d\d:\d\d$")   # ohne Strom
        pid = 1                                                                         # die Verbindung gehört zum offenen Projekt
        self.tab.js("window.dispatchEvent(new CustomEvent('amw-strom', { detail: { art: 'aufsicht_start', pid: " + json.dumps(pid)
                    + ", daten: { zeit: new Date().toISOString(), nr: 5, takt_s: 30 } } })); true")
        self.warten("document.querySelector('.ls-amw-kopf .ls-herz.schlag')", 5)
        self.assertRegex(self.tab.js("document.querySelector('.ls-amw-kopf .ls-takt').textContent"), r"nächster Takt in \d+ s")
        self.tab.js("window.dispatchEvent(new CustomEvent('amw-strom', { detail: { art: 'herzschlag', pid: " + json.dumps(pid)
                    + ", daten: { zeile: { zeit: new Date().toISOString(), gruppe: 'waechter', art: 'limit_halt', w: {}, bezug: '', schritt: false } } } })); true")
        self.assertEqual(self.tab.js("document.querySelector('.ls-herz-liste li .satz').textContent"), self.tab.js("t('amw_s_limit_halt')"))

    def test_8_maschinenraum_bahnen_ohne_saetze(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.js("zustand.lsTakt = null; document.querySelector('.ls-maschinenraum').click()")     # ohne Strom: die Aufsicht hat keinen Zeitpunkt
        self.warten("document.querySelector('#ls-fenster .ls-bahn')")
        self.assertEqual(self.tab.js("document.querySelector('#ls-fenster .ls-bahn[data-bahn=aufsicht] small:last-child').textContent"), "")   # leer bleibt leer
        bahnen = self.tab.js("[...document.querySelectorAll('#ls-fenster .ls-bahn')].map(b => [!!b.querySelector('.p'), b.innerText])")
        self.assertEqual(len(bahnen), 4)
        for lampe, text in bahnen:
            self.assertTrue(lampe, text)
            self.assertNotRegex(text, SATZ, text)                                       # Stichwort, kein Erklärsatz

    def test_9_keine_prosa(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            text = self.tab.js("(() => { const s = document.querySelector('.ls-seite').cloneNode(true);"
                               " s.querySelectorAll('.ls-herz-liste, .ls-pakete, .ls-w-zeile').forEach(x => x.remove()); return s.innerText; })()")
            fund = re.search(SATZ, text)
            self.assertIsNone(fund, (g, text[max(0, fund.start() - 60):][:120] if fund else ""))

    def test_9_verschobene_bloecke_ohne_erklaersatz(self):
        from tests.test_tokenprognose import plan_mit_verbrauch
        plan_mit_verbrauch(self.con, self.pid)
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        for reiter, feld in (("rechner", "#bt-steuerung"), ("gesundheit", "#bt-dienst-feld"), ("verbrauch", "#ls-token")):
            self.tab.js(f"zumBetrieb('{reiter}')")
            self.warten(f"document.querySelector('{feld} .erkl')")
            erkl = self.tab.js(f"[...document.querySelectorAll('{feld} .erkl')].map(e => e.textContent).join(' | ')")
            self.assertIsNone(re.search(SATZ, erkl), (reiter, erkl))                   # P1198: Wert + Knopf, kein Satz (B2953)
        self.tab.js("zumSchirm()")
        self.warten("document.querySelector('#e-schirm-dauer')")
        schirm = self.tab.js("[...document.querySelectorAll('#inhalt .erkl')].map(e => e.textContent).join(' | ')")
        for weg in ("Nur wenn der Bildschirm frei ist", "Vor einem Update", "Schwere Läufe aller Projekte", "Gilt für das ganze Konto"):
            self.assertNotIn(weg, schirm)

    def test_10_schritte_mit_sekunden_und_kurzem_weckruf(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.js("[...document.querySelectorAll('.ls-schalter button')][1].click()")
        self.warten("document.querySelector('.ls-schalter button.an') === [...document.querySelectorAll('.ls-schalter button')][1]")
        zeilen = self.tab.js("[...document.querySelectorAll('.ls-herz-liste li')].filter(l => l.querySelector('.satz')).map(l => [l.querySelector('.zeit').textContent, l.querySelector('.satz').textContent])")
        self.assertTrue(zeilen)
        self.assertTrue(all(re.fullmatch(r"\d\d:\d\d:\d\d", z) for z, _ in zeilen), zeilen)
        self.assertIn("Weckruf CC1 · 2 Nachrichten", [s for _, s in zeilen])                 # A2389: Fakt, kein „ich“
        self.assertFalse(any("„" in s or "Nachricht 0" in s for _, s in zeilen), zeilen)


FERTIG_AUFBAU = "document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-pakete:not(.platz)')"
ALT = ".ls-system, .ls-protokoll, .ls-warten, .ls-plaetze, .ls-zeitplan, .ls-ablauf, .ls-ressourcen, .ls-lead, .ls-ent"


class Aufbau(jetzt_seite.Jetzt):
    def setUp(self):
        super().setUp()
        p = mock.patch("amw.platte.laufwerke", return_value=[])                  # nicht das echte Laufwerk dieses PCs
        p.start()
        self.addCleanup(p.stop)

    def test_alle_drei_still_und_hintergrund(self):
        self.skipTest("geerbt – läuft in test_a2214_jetzt_seite")

    def test_bausteine_von_oben_nach_unten(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG_AUFBAU)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"), g)          # A2371: läuft – kein Zustandswort
            folge = "['.ls-kopf', '.ls-zahlen', '.ls-amw', '.ls-team', '.ls-pakete']"                    # A2389: „Für dich“ im Menü (Fragen)
            oben = self.tab.js(f"{folge}.map(s => document.querySelector(s)).map(e => e && Math.round(e.getBoundingClientRect().top + scrollY))")
            self.assertNotIn(None, oben, g)
            if g == "handy":
                self.assertEqual(oben, sorted(oben), g)                                            # Kopf zuerst, eine Spalte
            else:
                self.assertEqual(oben[2], oben[3], g)                                              # AMW und Team nebeneinander
                self.assertEqual(oben[:3] + oben[4:], sorted(oben[:3] + oben[4:]), g)
            self.assertEqual(self.tab.js(f"document.querySelectorAll('{ALT}').length"), 0, g)     # A2374: alte Blöcke weg
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-luecke')"), g)                # nichts fehlt

    def test_fehlt_der_zweite_teil_steht_der_rest_da(self):
        with mock.patch("amw.leitstand.system", side_effect=RuntimeError("kaputt")):
            self.groesse("pc")
            self.oeffnen("start", "document.querySelector('.ls-luecke') && document.querySelector('.ls-team:not(.platz)')")
            self.assertIn("Ein Teil des Leitstands fehlt gerade", self.tab.js("document.querySelector('.ls-luecke').innerText"))
            self.assertGreaterEqual(self.tab.js("document.querySelectorAll('#team .ls-agent').length"), 3)   # der Rest ist da
            self.assertTrue(self.tab.js("!!document.querySelector('.ls-amw:not(.platz) .ls-herz-liste')"))
            self.assertTrue(self.tab.js("!!document.querySelector('.ls-pakete:not(.platz)')"))

    def test_zahlen_zeile_springt_nicht(self):
        from amw import leitstand
        echt = leitstand.system

        def langsam(con, pid):
            time.sleep(2.5)
            return echt(con, pid)

        lage = ("[document.querySelector('.ls-zahlen-platz').getBoundingClientRect().height,"
                " document.querySelector('.ls-amw-reihe').getBoundingClientRect().top]")
        with mock.patch("amw.leitstand.system", side_effect=langsam):
            for g in ("pc", "handy"):                                   # am Handy steht der Zusatz in Zeile 2 (L4663: 13 px Sprung)
                with self.subTest(g=g):
                    self.groesse(g)
                    self.oeffnen("start", "document.querySelector('.ls-zahlen.platz')")
                    vorher = self.tab.js(lage)
                    self.warten(FERTIG_AUFBAU, 20)
                    self.assertEqual(vorher, self.tab.js(lage), g)     # A2371: der Platz der Zahlen-Zeile hält seine Höhe

    def test_kosten_heute_ohne_posten_ist_null(self):
        """Früher die Kachel „Gegenwert“, jetzt der fünfte Wert der Zahlen-Zeile (A2371)."""
        def s(n, usd):
            return {"n": n, "usd": usd}
        k = {"tag": "2026-11-29", "woche": "2026-W48", "projekt_id": self.pid, "projekt": {"heute": s(0, None), "woche": s(3, 12.5)},
             "gesamt": {"heute": s(2, None), "woche": s(3, 12.5)}}
        with mock.patch("amw.leitstand_kosten.kosten", return_value=k):
            self.groesse("pc")
            self.oeffnen("start", FERTIG_AUFBAU)
            werte = self.tab.js("[...document.querySelectorAll('.ls-zahlen > div')].map(e => e.innerText.replace(/\\s+/g, ' '))")
        self.assertIn("0,00 $ heute", werte[4])                          # kein Posten heute: 0 $, kein „–“
        self.assertIn("12,50 $ diese Woche", werte[4])

    def test_stoerungen_als_werte_in_den_warnungen(self):
        """Ersetzt die Systemkacheln und „Worauf die AMW wartet“ (F5430 A): Online-Abgleich rot, CC-Version gesperrt, Konzeptänderung offen –
        je ein Wert in den Warnungen, solange gestört; ohne Störung keine Warnung."""
        from amw import leitstand
        echt = leitstand.system

        def gestoert(con, pid):
            x = echt(con, pid)
            x["sync"] = {"zustand": "fehler", "fehler_seit_utc": "2026-12-02T08:00:00Z", "alter_s": 900}
            x["version"] = {"version": "2.9.0", "gesperrt": True, "probe": None}
            return x
        self.groesse("pc")
        self.oeffnen("start", FERTIG_AUFBAU)
        vorher = self.tab.js("document.querySelector('.ls-warnungen')?.innerText || ''")
        for teil in ("Online-Abgleich", "gesperrt"):
            self.assertNotIn(teil, vorher)                                                         # ohne Störung kein Wert
        with mock.patch("amw.leitstand.system", side_effect=gestoert):
            self.oeffnen("start", FERTIG_AUFBAU + " && document.querySelector('.ls-warnungen')")
            w = " ".join(self.tab.js("document.querySelector('.ls-warnungen').innerText").split())
        for teil in ("Online-Abgleich Fehler seit", "Claude Code 2.9.0 gesperrt"):
            self.assertIn(teil, w)

    def test_fenster_und_achtung_als_werte_nicht_als_karten(self):
        """Lead #38562, P1173 (B2954 Auflage 1, D2646 F6): „Zwei Fenster“, „Nicht verbunden“ und die Achtung-Warnungen standen je als Karte
        über dem Leitstand und drängten Zahlen, AMW, Team und Pakete aus dem ersten Bildschirm. Jetzt EINE Zeile mit Werten: gleiche Art
        zusammengefasst, ohne PID und Lauf-Titel (die stehen im Tooltip), jeder Name ein Link zum Agenten. Mit fünf Fenster-Fällen und einem
        überfälligen Lauf steht am PC die Zahlen-Zeile, am Handy die AMW-Karte im ersten Bildschirm."""
        u = [{"kennung": f"CC{i}", "pid": 7000 + i, "sitzung": f"alt{i}", "ordner": "C:/p", "doppelt": True} for i in (1, 2, 3)]
        u += [{"kennung": None, "pid": 9001, "sitzung": "lose", "ordner": "C:/p", "doppelt": False},
              {"kennung": "CC9", "pid": 9002, "sitzung": "lose2", "ordner": "C:/p", "doppelt": False}]
        lauf = [{"art": "lauf", "schluessel": "lauf:5104", "an": "CC1", "lauf": 5104, "min": 438, "erwartet": 10, "aufgabe": 2671,
                 "zweck": "Ein langer Titel des Laufs, der nicht in die Zeile gehört",
                 "text": "Lauf L5104 von CC1 läuft seit 438 min (erwartet 10): Ein langer Titel des Laufs, der nicht in die Zeile gehört"}]
        with mock.patch("amw.hook.unangemeldet", return_value=u), mock.patch("amw.ueberwachung.warnungen", return_value=lauf):
            for g in ("pc", "handy"):
                self.groesse(g)
                self.oeffnen("start", FERTIG_AUFBAU + " && document.querySelector('.ls-warnungen')")
                self.assertEqual(self.tab.js("document.querySelectorAll('.zwei-fenster, .band-warn, .band-halt').length"), 0, g)   # kein Kartenstapel
                self.assertEqual(self.tab.js("document.querySelectorAll('.ls-warnungen .ls-w-zeile').length"), 1, g)               # eine Zeile
                w = " ".join(self.tab.js("document.querySelector('.ls-warnungen .ls-w-zeile').innerText").split())
                for x in ("Zwei Fenster 3 (CC1, CC2, CC3)", "Nicht verbunden 2 (?, CC9)", "CC1: Testlauf A2671 · 438 min (erwartet 10)"):
                    self.assertIn(x, w, g)
                for x in ("PID", "7001", "langer Titel"):
                    self.assertNotIn(x, w, g)                                                              # steht hinter dem Link
                self.assertNotRegex(w, r"(?<!\w)L\d+", g)                                    # A2698: keine L-Nummer im sichtbaren Text
                self.assertGreaterEqual(self.tab.js("document.querySelectorAll('.ls-warnungen a.verweis').length"), 4, g)   # CC1–CC3, Lauf
                unten = ".ls-zahlen" if g == "pc" else ".ls-amw"
                self.assertLess(self.tab.js(f"document.querySelector('{unten}').getBoundingClientRect().top"), self.tab.js("innerHeight"), g)
            self.tab.js("document.querySelector('.ls-warnungen a.verweis').click()")
            self.warten("document.querySelector('.agent-dialog')", 10)

    def test_lauf_warnung_ohne_l_nummer(self):
        """A2698 (TH156 Regel 1, Fund in den Bildern zu A2516): „L6805 320 min“ nannte eine interne Lauf-Nummer. Die Warnung nennt den
        Lauf mit Agent und kurzem Zweck – mit Paket „CCamw: Testlauf A2671 · 320 min“, ohne Paket der Zweck aus der Beschreibung;
        die L-Nummer steht nur im Tooltip."""
        lauf = [{"art": "lauf", "schluessel": "lauf:6805", "an": "CCamw", "lauf": 6805, "min": 320, "erwartet": None, "aufgabe": 2671,
                 "zweck": "rot: Kopf-Tests", "text": "Lauf L6805 von CCamw läuft seit 320 min: A2671 rot: Kopf-Tests"},
                {"art": "lauf", "schluessel": "lauf:6806", "an": "CC2", "lauf": 6806, "min": 95, "erwartet": 40, "aufgabe": None,
                 "zweck": "Sammellauf Leitstand", "text": "Lauf L6806 von CC2 läuft seit 95 min (erwartet 40): Sammellauf Leitstand"}]
        with mock.patch("amw.hook.unangemeldet", return_value=[]), mock.patch("amw.ueberwachung.warnungen", return_value=lauf):
            self.groesse("pc")
            self.oeffnen("start", FERTIG_AUFBAU + " && document.querySelector('.ls-warnungen')")
            w = " ".join(self.tab.js("document.querySelector('.ls-warnungen .ls-w-zeile').innerText").split())
            self.assertIn("CCamw: Testlauf A2671 · 320 min", w)
            self.assertIn("CC2: Sammellauf Leitstand · 95 min (erwartet 40)", w)
            self.assertNotRegex(w, r"(?<!\w)L\d+")
            titel = self.tab.js("[...document.querySelectorAll('.ls-warnungen [title]')].map(e => e.title).join(' ')")
            self.assertIn("L6805", titel)                                                                 # die Nummer bleibt im Tooltip
            for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
                self.assertEqual(self.besuchen("start", "a2698-lauf-warnung", bereit=FERTIG_AUFBAU + " && document.querySelector('.ls-warnungen')",
                                               g=g, t=t), [], f"{g} {t}")

    def test_zeitplan_steht_im_projektweg(self):
        """Ersetzt test_zeitplan_bereit_und_offen_statt_ohne_prognose: der Zeitplan der Meilensteine steht nicht mehr im Leitstand
        (F5430 A: Zeitplan → Projektweg); „bereit zur Abnahme“ und „n Pakete offen“ prüfen die Projektweg-Tests."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG_AUFBAU)
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-zeitplan, .ls-zp-zeile')"))

    def test_maschinenraum_am_handy_uhrzeit_in_der_zeile(self):
        """Ersetzt test_protokoll_am_handy…: das Protokoll steht im Maschinenraum; am Handy steht die Uhrzeit in derselben Zeile wie der Satz."""
        self.groesse("handy")
        self.oeffnen("start", FERTIG_AUFBAU)
        self.tab.js("document.querySelector('.ls-maschinenraum').click()")
        self.warten("document.querySelector('#ls-fenster .ls-mr-log > div')")
        oben = self.tab.js("[...document.querySelectorAll('#ls-fenster .ls-mr-log > div')].slice(0, 5).map(z => [...z.children].map(e => Math.round(e.getBoundingClientRect().top)))")
        self.assertTrue(oben)
        for zeit, satz in oben:
            self.assertLessEqual(abs(zeit - satz), 3, oben)

    def test_herzschlag_am_handy_eine_zeile_je_satz(self):
        """Ersetzt test_titel_am_handy_hoechstens_zwei_zeilen: im Herzschlag ist jede Zeile genau eine Zeile hoch (feste Höhe, nichts rückt)."""
        self.groesse("handy")
        self.oeffnen("start", FERTIG_AUFBAU)
        hoehen = self.tab.js("[...document.querySelectorAll('.ls-herz-liste li')].map(e => Math.round(e.getBoundingClientRect().height))")
        self.assertTrue(hoehen)
        self.assertEqual(set(hoehen), {30}, hoehen)

    def test_rundgang(self):
        self.ueberall("start", "a2235-leitstand-v4", bereit=FERTIG_AUFBAU)


if __name__ == "__main__":
    unittest.main()
