"""Paket 2877 (TH195 Punkt 15, Mockup D3861 abgenommen in F5617): Einstellungen › Richtlinien – alle Richtlinien aus der Tabelle von
Paket 2867 lesbar (drei Reiter: dieses Projekt, Vorlage für neue Projekte, Auftrag ohne Fenster), mit Fassung und Verlauf; der Mensch
ändert am PC – das legt eine neue Fassung an (die alte bleibt) und dazu einen Beschluss (KR9, Lead #47295). Online nur lesen („Nur am
PC änderbar“): der Weg zum Ändern liegt nur in der Workbench am PC, nicht im Abgleich. Seit A2873 (ohne Fenster) und A2874 (mit Fenster)
bekommen alle Agenten die Richtlinien aus dieser Liste – der frühere Hinweis „Teils wirksam“ auf der Karte ist weg (A2900)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import aktionen, db, kern, regelwerk, richtlinien_db as rl, workbench
from tests.rundgang import OnlineRundgang, Rundgang
from tests.test_aktualisieren import Grund as LeereDb

G14 = next(r for r in regelwerk.vorlage("de")["regeln"] if r["nr"] == "G14")
KR14_EIGEN = "Fremde Prozesse beendet nur der Mensch; Temporäres räumt die AMW selbst weg."


def regeln_anlegen(con, pid):
    """Drei Arbeitsregeln wie im Bestand: KR1 gleich der Vorlage, KR14 eigener Wortlaut, KR26 ohne Vorlage – dann der Import."""
    g1 = next(r for r in regelwerk.vorlage("de")["regeln"] if r["nr"] == "G1")
    with db.schreiben(con):
        for nr, text, vorlage in ((1, regelwerk.regeltext(g1), "G1/7"), (14, KR14_EIGEN, "G14/7"),
                                  (26, "Aufgegangen in KR27: dort steht der volle Wortlaut.", None)):
            db.einfuegen(con, "regel", ebene="arbeit", projekt_id=pid, nr=nr, text=text, vorlage=vorlage, stand_utc=db.jetzt())
    rl.importieren(con, pid)


class Daten(LeereDb):
    def setUp(self):
        super().setUp()
        regeln_anlegen(self.con, self.pid)

    def beschluesse(self):
        return [dict(r) for r in self.con.execute("SELECT stichwort, regel, quelle, thema, angelegt_von FROM beschluss WHERE projekt_id = ?"
                                                  " ORDER BY id", (self.pid,))]

    def test_drei_reiter_mit_allen_richtlinien(self):
        d = workbench.daten_richtlinien(self.con, self.pid)
        self.assertEqual([r["kennung"] for r in d["kr"]], ["KR1", "KR14", "KR26"])
        self.assertEqual(len(d["g"]), len(regelwerk.vorlage("de")["regeln"]))
        self.assertEqual([r["kennung"] for r in d["ap"]], ["AP1", "AP2"])
        g14 = next(r for r in d["g"] if r["kennung"] == "G14")
        self.assertEqual((g14["titel"], g14["text"], g14["gruppe"]), (G14["titel"], G14["text"], regelwerk.vorlage("de")["gruppen"][G14["gruppe"]]))

    def test_herkunft_und_abweichung_der_kr(self):
        kr = {r["kennung"]: r for r in workbench.daten_richtlinien(self.con, self.pid)["kr"]}
        self.assertEqual((kr["KR1"]["vorlage"], kr["KR1"]["abweichend"]), ("G1", False))
        self.assertEqual((kr["KR14"]["vorlage"], kr["KR14"]["abweichend"]), ("G14", True))
        self.assertEqual((kr["KR26"]["vorlage"], kr["KR26"]["abweichend"]), (None, False))
        self.assertEqual(kr["KR14"]["text"], KR14_EIGEN)

    def test_fassung_und_verlauf_je_richtlinie(self):
        kr14 = next(r for r in workbench.daten_richtlinien(self.con, self.pid)["kr"] if r["kennung"] == "KR14")
        self.assertEqual(kr14["fassung"], 1)
        self.assertEqual([(f["fassung"], f["von"], f["text"]) for f in kr14["fassungen"]], [(1, rl.IMPORT_VON, KR14_EIGEN)])

    def test_steht_in_den_einstellungen(self):
        d = workbench.daten_einstellungen(self.con, self.pid)
        self.assertEqual(d["richtlinien"], workbench.daten_richtlinien(self.con, self.pid))

    def test_aendern_neue_fassung_und_beschluss(self):
        aus = workbench.richtlinie_aendern(self.con, self.pid, {"kennung": "KR14", "text": "Neuer Wortlaut für KR14.", "grund": "zu lang"})
        self.assertEqual(aus["fassung"], 2)
        r = rl.lesen(self.con, "KR14", self.pid)
        assert r is not None
        self.assertEqual((r["text"], r["fassung"]), ("Neuer Wortlaut für KR14.", 2))
        v = rl.verlauf(self.con, "KR14", self.pid)
        self.assertEqual([(f["fassung"], f["von"], f["grund"]) for f in v][1], (2, kern.ENTWICKLER, "zu lang"))
        self.assertEqual(v[0]["text"], KR14_EIGEN)                       # die alte Fassung bleibt lesbar
        b = self.beschluesse()
        self.assertEqual(len(b), 1)
        self.assertEqual(aus["beschluss"], self.con.execute("SELECT max(id) FROM beschluss").fetchone()[0])
        for teil in ("KR14", "Fassung 2", "zu lang"):
            self.assertIn(teil, b[0]["regel"])
        self.assertEqual(b[0]["angelegt_von"], kern.ENTWICKLER)

    def test_aendern_einer_grundregel_und_eines_auftragssatzes(self):
        self.assertEqual(workbench.richtlinie_aendern(self.con, self.pid, {"kennung": "G14", "text": "Kürzer.", "grund": ""})["fassung"], 2)
        self.assertEqual(workbench.richtlinie_aendern(self.con, self.pid, {"kennung": "AP2", "text": "Nachträge gehen vor."})["fassung"], 2)
        self.assertEqual(rl.lesen(self.con, "G14")["text"], "Kürzer.")   # type: ignore[index] – für alle Projekte (projekt_id leer)
        self.assertEqual(len(self.beschluesse()), 2)

    def test_mit_themen_gehoert_der_beschluss_zum_regelwerk(self):
        from amw import themen
        themen.neu(self.con, self.pid, "TL", "Irgendein Thema")
        workbench.richtlinie_aendern(self.con, self.pid, {"kennung": "KR1", "text": "Versionen. Kürzer.", "grund": "kürzer"})
        self.assertEqual(self.beschluesse()[0]["thema"], regelwerk.vorlage("de")["name"])

    def test_leer_unveraendert_unbekannt_schreibt_nichts(self):
        for d in ({"kennung": "KR14", "text": "  "}, {"kennung": "KR14", "text": KR14_EIGEN}, {"kennung": "KR99", "text": "x"}):
            with self.subTest(d=d), self.assertRaises(kern.AmwFehler):
                workbench.richtlinie_aendern(self.con, self.pid, d)
        self.assertEqual(rl.lesen(self.con, "KR14", self.pid)["fassung"], 1)   # type: ignore[index]
        self.assertEqual(self.beschluesse(), [])

    def test_kein_text_fuer_den_alten_hinweis(self):
        """A2900: der Hinweis „Teils wirksam“ ist mit A2874 überholt – sein Text steht in keiner Sprache mehr."""
        import os
        for sprache in ("de", "en"):
            with open(os.path.join(os.path.dirname(workbench.__file__), "workbench", "texte", f"{sprache}.json"), encoding="utf-8") as f:
                self.assertNotIn("rl_noch_nicht", json.load(f), sprache)

    def test_online_kein_weg(self):
        """Der Weg liegt nur in der Workbench am PC – über den Abgleich (Online-Seite) kommt er nicht an."""
        with self.assertRaises((aktionen.Ungueltig, LookupError, kern.AmwFehler)):
            aktionen.ausfuehren(self.con, self.pid, "/api/richtlinie/aendern", {"kennung": "KR14", "text": "online"}, kanal="netz")
        self.assertEqual(rl.lesen(self.con, "KR14", self.pid)["fassung"], 1)   # type: ignore[index]
        self.assertEqual(self.beschluesse(), [])


BEREIT = "document.querySelectorAll('.eg-inhalt[data-g=richtlinien] .rl-zeile').length > 0 && !document.getElementById('ladeanzeige')"
KARTE = ".eg-inhalt[data-g=richtlinien]"


class _Seite(Rundgang):
    def daten(self):
        super().daten()
        regeln_anlegen(self.con, self.pid)

    def zeile(self, k):
        return f"document.querySelector('{KARTE} .rl-zeile[data-k={k}]')"

    def aufklappen(self, k):
        self.tab.js(f"{self.zeile(k)}.querySelector('summary').click()")
        self.warten(f"{self.zeile(k)}.open")

    def knopf(self, k, text):
        self.tab.js(f"[...{self.zeile(k)}.querySelectorAll('.rl-knoepfe button')].find(b => b.textContent.startsWith({text!r})).click()")


class Lesen(_Seite):
    def test_reiter_mit_zahlen_ohne_hinweis(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{KARTE} .reiter button')].map(b => b.textContent)"),
                         ["Dieses Projekt 3", f"Vorlage für neue Projekte {len(regelwerk.vorlage('de')['regeln'])}", "Auftrag ohne Fenster 2"])
        karte = self.tab.js(f"document.querySelector('{KARTE} .karte').textContent")
        for alt in ("Teils wirksam", "Noch nicht wirksam", "bisherigen Stand"):   # A2900: seit A2874 wirkt die Liste für alle Agenten
            self.assertNotIn(alt, karte)
        self.assertNotIn("null", karte)                                   # Bild L8413: am PC stand „null“ statt des Online-Hinweises
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{KARTE} .rl-kennung')].map(x => x.textContent)"), ["KR1", "KR14", "KR26"])

    def test_aufgeklappt_wortlaut_herkunft_abweichung(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.aufklappen("KR14")
        innen = self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-innen').textContent")
        for teil in (KR14_EIGEN, "Fassung 1", "G14", "weicht von der Vorlage ab"):
            self.assertIn(teil, innen)
        self.aufklappen("KR1")
        self.assertNotIn("weicht", self.tab.js(f"{self.zeile('KR1')}.querySelector('.rl-meta').textContent"))

    def test_suche_und_vorlage_mit_gruppen(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.tab.js(f"(() => {{ const f = document.querySelector('{KARTE} .rl-werkzeug input'); f.value = 'Temporäres'; f.dispatchEvent(new Event('input')); }})()")
        self.warten(f"document.querySelectorAll('{KARTE} .rl-zeile').length === 1")
        self.assertEqual(self.tab.js(f"document.querySelector('{KARTE} .rl-kennung').textContent"), "KR14")
        self.tab.js(f"(() => {{ const f = document.querySelector('{KARTE} .rl-werkzeug input'); f.value = ''; f.dispatchEvent(new Event('input')); }})()")
        self.tab.js(f"[...document.querySelectorAll('{KARTE} .reiter button')][1].click()")
        self.warten(f"document.querySelector('{KARTE} .rl-zeile[data-k=G14]')")
        gruppen = list(regelwerk.vorlage("de")["gruppen"].values())
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{KARTE} .rl-gruppe')].map(x => x.textContent)"), gruppen)

    def test_verlauf(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.aufklappen("KR14")
        self.knopf("KR14", "Verlauf")
        self.warten(f"{self.zeile('KR14')}.querySelector('.rl-verlauf .vf')")
        self.assertIn("Fassung 1", self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-verlauf').textContent"))


class Aendern(_Seite):
    def test_neue_fassung_mit_grund(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.aufklappen("KR14")
        self.knopf("KR14", "Ändern")
        self.warten(f"{self.zeile('KR14')}.querySelector('.rl-aendern textarea')")
        self.assertEqual(self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-aendern textarea').value"), KR14_EIGEN)
        self.assertEqual(self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-aendern .knopf.haupt').textContent"), "Als Fassung 2 speichern")
        self.tab.js(f"(() => {{ const z = {self.zeile('KR14')}; z.querySelector('textarea').value = 'Neu und kurz.';"
                    " z.querySelector('.rl-aendern input').value = 'zu lang'; z.querySelector('.rl-aendern .knopf.haupt').click(); })()")
        self.warten(f"{self.zeile('KR14')} && {self.zeile('KR14')}.querySelector('.rl-fassung').textContent === 'Fassung 2'")
        r = rl.lesen(self.con, "KR14", self.pid)
        assert r is not None
        self.assertEqual((r["text"], r["fassung"]), ("Neu und kurz.", 2))
        self.assertEqual(rl.verlauf(self.con, "KR14", self.pid)[1]["grund"], "zu lang")
        self.assertEqual(self.con.execute("SELECT count(*) FROM beschluss WHERE projekt_id = ?", (self.pid,)).fetchone()[0], 1)
        self.assertIn("KR14 – Fassung 2 gespeichert", self.tab.js("document.body.textContent"))
        self.assertIn("Fassung 1", self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-verlauf').textContent"))   # alte bleibt sichtbar

    def test_aufklappen_und_sofort_aendern_bleibt_offen(self):
        """Bild L8413: Aufklappen und gleich „Ändern“ – das toggle-Ereignis kommt erst nach dem Neuzeichnen; die Zeile blieb zu."""
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.tab.js(f"(() => {{ const z = {self.zeile('KR14')}; z.querySelector('summary').click();"
                    " [...z.querySelectorAll('.rl-knoepfe button')].find(b => b.textContent.startsWith('Ändern')).click(); })()")
        self.warten(f"{self.zeile('KR14')}.querySelector('.rl-aendern textarea')")
        self.assertTrue(self.tab.js(f"{self.zeile('KR14')}.open"))
        self.assertTrue(self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-aendern textarea').getBoundingClientRect().height > 0"))

    def test_langer_wortlaut_ganz_sichtbar_ab_anfang(self):
        """Bild L8441 (echter Bestand, KR14 mit ~600 Zeichen): das Textfeld war 130 px hoch und zeigte nur das Ende – es wächst mit dem
        Inhalt (bis zu einer Höchsthöhe) und steht am Anfang."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE richtlinie SET text = ? WHERE kennung = 'KR26'", (" ".join(["Ein langer Satz der Regel."] * 30),))
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.aufklappen("KR26")
        self.knopf("KR26", "Ändern")
        ta = f"{self.zeile('KR26')}.querySelector('.rl-aendern textarea')"
        self.warten(f"{ta} && document.activeElement === {ta}")
        self.assertEqual(self.tab.js(f"{ta}.scrollTop"), 0)
        self.assertTrue(self.tab.js(f"{ta}.clientHeight + 2 >= Math.min({ta}.scrollHeight, 500)"), self.tab.js(f"[{ta}.clientHeight, {ta}.scrollHeight]"))

    def test_unveraendert_speichert_nicht(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.aufklappen("KR14")
        self.knopf("KR14", "Ändern")
        self.warten(f"{self.zeile('KR14')}.querySelector('.rl-aendern textarea')")
        self.tab.js(f"{self.zeile('KR14')}.querySelector('.rl-aendern .knopf.haupt').click()")
        self.warten(f"{self.zeile('KR14')}.querySelector('.rl-aendern .feld-meldung').textContent.includes('unverändert')")
        self.assertEqual(rl.lesen(self.con, "KR14", self.pid)["fassung"], 1)   # type: ignore[index]

    def test_abbrechen(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        self.aufklappen("KR14")
        self.knopf("KR14", "Ändern")
        self.warten(f"{self.zeile('KR14')}.querySelector('.rl-aendern')")
        self.tab.js(f"[...{self.zeile('KR14')}.querySelectorAll('.rl-aendern button')].find(b => b.textContent === 'Abbrechen').click()")
        self.warten(f"!{self.zeile('KR14')}.querySelector('.rl-aendern') && {self.zeile('KR14')}.querySelector('.rl-knoepfe')")

    def test_rundgang(self):
        auf = (f"(() => {{ const z = {self.zeile('KR14')}; z.querySelector('summary').click();"
               " [...z.querySelectorAll('.rl-knoepfe button')].find(b => b.textContent.startsWith('Ändern')).click(); })()")
        self.ueberall("einstellungen-richtlinien", "a2877-richtlinien", bereit=BEREIT, tun=auf,
                      danach=f"{self.zeile('KR14')}.querySelector('.rl-aendern textarea')")


class Online(OnlineRundgang):
    def daten(self):
        super().daten()
        regeln_anlegen(self.con, self.pid)

    def test_online_lesen_ohne_aendern(self):
        self.oeffnen("einstellungen-richtlinien", BEREIT)
        z = f"document.querySelector('{KARTE} .rl-zeile[data-k=KR14]')"
        self.tab.js(f"{z}.querySelector('summary').click()")
        self.warten(f"{z}.open")
        self.assertIn(KR14_EIGEN, self.tab.js(f"{z}.textContent"))
        self.assertEqual(self.tab.js(f"[...{z}.querySelectorAll('.rl-knoepfe button')].map(b => b.textContent.split(' ')[0])"), ["Verlauf"])
        self.assertIn("Nur am PC änderbar", self.tab.js(f"document.querySelector('{KARTE} .karte').textContent"))
        self.assertEqual(json.loads(json.dumps(rl.lesen(self.con, "KR14", self.pid)))["fassung"], 1)


if __name__ == "__main__":
    unittest.main()
