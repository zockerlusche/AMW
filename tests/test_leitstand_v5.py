"""A2381 (Marcel 02.12. 21:31/21:34/21:42 über TL #38817, #38837): der live gegangene Leitstand an Mockup v5 angeglichen (D2646 Fassung 6,
B2954, B2953 keine Prosa). Je Punkt ein Test auf den Endzustand:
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
import unittest
from unittest import mock

from amw import db, einstellungen, kern, leitstand_amw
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
        ereignis(self.con, self.pid, "aufgabe_thema", aufgabe=a, thema=5, an=True)
        bz = leitstand_amw._Bezug(self.con, self.pid)
        self.assertEqual(bz(a), f"M{nr} › TH5 › A{a}")
        self.assertEqual(bz(b), f"M{nr} › – › A{b}")                                   # A2385 (W2563): immer dreistellig, ersetzt F5436
        self.assertEqual(bz(thema=5), f"M{nr} › TH5 › –")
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
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-kopf .ls-knoepfe button').length"), 3)     # oben nur die drei Knöpfe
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

    def test_5_kette_nur_das_aktuelle_buendel(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        glieder = self.tab.js("[...document.querySelectorAll('.ls-amw .ls-glied')].map(g => g.textContent)")
        self.assertEqual(len(glieder), 5, glieder)
        # A2389 (B2967 Punkt 10, Fall „alles grün“): das letzte Bündel ist ausgeliefert – alle Glieder ✓, zuletzt „Live hh:mm“, nichts blinkt
        self.assertTrue(all(g.startswith("✓") for g in glieder), glieder)
        self.assertTrue(glieder[-1].startswith("✓ Live "), glieder)
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.ls-amw .ls-glied')].some(g => g.matches('.jetzt, .rot'))"))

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


if __name__ == "__main__":
    unittest.main()
