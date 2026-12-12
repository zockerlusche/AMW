"""A2863 (Folge aus A2862/F5610, TL #46750; F5614=A): die Freigaben der alten Seite #planung und „Neuer Meilenstein“ im Projektweg.
(a) Eine vorgelegte Spezifikation steht als Knopf an der Zeile ihres Meilensteins in der Feinplanung (auch zugeklappt), ein vorgelegter
    Plan einer Aufgabe öffnet über „Entscheiden“ seine Freigabe – beides nur, wenn der Mensch dran ist, und beides zählt in die Zahl am
    Menüpunkt (dieselbe Quelle). „Für dich“, die Freigaben unter Fragen und der Push springen in den Projektweg.
(b) „Neuer Meilenstein“ steht im Schritt Grobplanung.
Auf #planung fallen das Freigabe-Band und der Knopf „Neuer Meilenstein“ weg; die Seite bleibt für die Zeitleiste (F5614=A).
Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import db, fuer_dich, kern, planung, projektweg_seite, push, workbench
from tests import test_projektweg_seite as pw
from tests.rundgang import Rundgang
from tests.test_planung import alter_bestand

FEIN = "document.querySelector('.pjw-fein-ms[data-bogen=\"{b}\"]')"


class Grund(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        pw.demo(self.con, self.pid, "fein")                                 # Grobplan angenommen, Pakete in M1
        self.m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        self.m2 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Ein Bewohner lebt'").fetchone()[0]
        self.a = self.con.execute("SELECT id FROM aufgabe WHERE titel = 'Aquarium-Szene mit Kamera'").fetchone()[0]

    def spec(self, bid=None):
        bid = bid or self.m2
        alter_bestand(self.con, bid)
        with db.schreiben(self.con):
            self.con.execute("UPDATE spezifikation SET status = 'vorgelegt', text = 'Ein Bewohner schwimmt und frisst.', version = 2"
                             " WHERE bogen_id = ? AND teil = 'anforderungen'", (bid,))
        return bid

    def plan(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET verantwortlich = ?, plan = 'Szene zuerst, dann Kamera.', plan_status = 'vorgelegt'"
                             " WHERE id = ?", (kern.ENTWICKLER, self.a))

    def schritt(self, s):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js(f"zustand.pwSicht = PW_SCHRITTE.indexOf('{s}'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-ast[data-schritt={s}].auf .pjw-ast-inhalt')")

    def menue(self):
        return int(self.tab.js("document.querySelector('nav a[data-sicht=projektweg] .zahl')?.textContent || '0'"))

    def dinge(self):
        return workbench._projektweg_dinge(self.con, self.pid, planung.freigaben_offen(self.con, self.pid), [], fuer_dich.sammeln(self.con, self.pid))

    def spec_status(self, bid):
        return self.con.execute("SELECT status FROM spezifikation WHERE bogen_id = ? AND teil = 'anforderungen'", (bid,)).fetchone()[0]


class Server(Grund):
    def test_freigaben_je_meilenstein(self):
        self.spec()
        self.plan()
        f = projektweg_seite.daten(self.con, self.pid)["freigaben"]
        self.assertEqual([(s["bogen"], s["teil"], s["version"]) for s in f["spezifikationen"]], [(self.m2, "anforderungen", 2)])
        self.assertEqual([(p["id"], p["bogen"], p["plan"]) for p in f["plaene"]], [(self.a, self.m1, "Szene zuerst, dann Kamera.")])

    def test_gibt_der_lead_frei_ist_der_mensch_nicht_dran(self):
        self.spec()
        if not kern.lead(self.con, self.pid):
            kern.agent_neu(self.con, self.pid, "LEAD", rolle="lead")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, spec_frei="lead")
        self.assertEqual(projektweg_seite.daten(self.con, self.pid)["freigaben"]["spezifikationen"], [])

    def test_zaehlt_in_die_menuezahl(self):
        vorher = len(self.dinge())
        self.spec()
        self.plan()
        dinge = self.dinge()
        self.assertEqual(len(dinge), vorher + 2)
        self.assertEqual(dinge[("S", self.m2, "anforderungen")], "fein")

    def test_fuer_dich_springt_in_den_projektweg(self):
        self.spec()
        self.plan()
        ziele = {e["id"]: e["ziel"] for e in fuer_dich.sammeln(self.con, self.pid)["eintraege"] if e["art"] == "plan"}
        self.assertEqual(ziele["M2-anforderungen"], {"sicht": "projektweg", "schritt": "fein", "nr": self.m2})
        self.assertEqual(ziele[f"A{self.a}"], {"sicht": "projektweg", "schritt": "fein", "nr": self.m1})   # M1 noch geplant

    def test_push_oeffnet_den_projektweg(self):
        self.spec()
        self.plan()
        ziele = {e["schluessel"].split(":")[0]: e["sicht"] for e in push.ereignisse(self.con, self.pid, {"seit_utc": "2000-01-01T00:00:00Z", "ereignisse": {}})
                 if e["ereignis"] == "freigabe"}
        self.assertEqual(ziele, {"spec": "projektweg", "plan": "projektweg"})


class Spezifikation(Grund):
    def test_knopf_an_der_zugeklappten_zeile_und_freigeben(self):
        self.spec()
        self.schritt("fein")
        self.tab.js("zustand.pwFeinZu = true; pwStand = null; zeige('projektweg', true)")
        z = FEIN.format(b=self.m2)
        self.warten(f"!!{z} && !{z}.classList.contains('auf')", 10)
        knopf = f"{z}.querySelector('button[data-h=spec-frei]')"
        self.assertTrue(self.tab.js(f"{knopf}.classList.contains('knopf') && {knopf}.classList.contains('haupt')"))   # Bernstein (B3037)
        self.assertIn("Anforderungen", self.tab.js(f"{z}.textContent"))
        self.assertGreaterEqual(self.menue(), 1)
        self.tab.js(f"{knopf}.click()")
        self.warten("[...document.querySelectorAll('.dialog-hg button.haupt')].some(b => b.textContent === 'Freigeben')", 10)
        self.assertIn("Ein Bewohner schwimmt", self.tab.js("document.querySelector('.dialog-hg .spec-text').textContent"))
        self.tab.js("[...document.querySelectorAll('.dialog-hg button.haupt')].find(b => b.textContent === 'Freigeben').click()")
        self.warten(f"!document.querySelector('.dialog-hg') && !{z}?.querySelector('button[data-h=spec-frei]')", 15)
        self.assertEqual(self.spec_status(self.m2), "frei")
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")                                        # bleibt im Projektweg

    def test_ohne_vorlage_kein_knopf(self):
        self.schritt("fein")
        self.assertEqual(self.tab.js("document.querySelectorAll('button[data-h=spec-frei]').length"), 0)

    def test_fuer_dich_oeffnet_die_zeile(self):
        self.spec()
        self.oeffnen("start", "typeof fdOeffnen === 'function'")
        self.tab.js(f"fdOeffnen({{ art: 'plan', id: 'M2-anforderungen', ziel: {{ sicht: 'projektweg', schritt: 'fein', nr: {self.m2} }} }})")
        self.warten(f"{FEIN.format(b=self.m2)}?.querySelector('button[data-h=spec-frei]')", 15)

    def test_bilder(self):
        self.spec()
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2863-spezifikation", bereit="document.querySelector('.pjw-schritt')",
                                           tun="zustand.pwSicht = PW_SCHRITTE.indexOf('fein'); zustand.pwOffen = true; zustand.pwFeinZu = true; pwStand = null; zeige('projektweg', true)",
                                           danach="(e => !!e && (e.scrollIntoView({ block: 'center' }), true))(document.querySelector('button[data-h=spec-frei]'))",
                                           g=g, t=t), [], f"{g} {t}")


class Plan(Grund):
    def test_entscheiden_oeffnet_die_planfreigabe(self):
        self.plan()
        self.schritt("fein")
        e = f"document.querySelector('.pjw-entscheidung[data-ding=\"A{self.a}\"] button.pjw-entscheiden')"
        self.warten(e, 10)
        self.tab.js(f"{e}.click()")
        self.warten("document.querySelector('.dialog-hg .spec-text')?.textContent === 'Szene zuerst, dann Kamera.'", 10)
        self.tab.js("[...document.querySelectorAll('.dialog-hg button.haupt')].find(b => b.textContent === 'Freigeben').click()")
        self.warten("!document.querySelector('.dialog-hg')", 15)
        self.assertEqual(self.con.execute("SELECT plan_status FROM aufgabe WHERE id = ?", (self.a,)).fetchone()[0], "frei")
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")


class NeuerMeilenstein(Grund):
    def test_im_schritt_grobplanung(self):
        self.schritt("grob")
        knopf = "document.querySelector('.pjw-ast[data-schritt=grob] button[data-h=ms-neu]')"
        self.assertEqual(self.tab.js(f"{knopf}.textContent"), "Neuer Meilenstein")
        self.tab.js(f"{knopf}.click()")
        self.warten("document.querySelector('.dialog-hg input')", 10)
        self.tab.js("const i = document.querySelector('.dialog-hg input'); i.value = 'Futter fällt'; i.dispatchEvent(new Event('input'))")
        self.tab.js("document.querySelector('.dialog-hg button.haupt').click()")
        self.warten("!document.querySelector('.dialog-hg')", 15)
        self.assertEqual(self.con.execute("SELECT count(*) FROM bogen WHERE projekt_id = ? AND titel = 'Futter fällt'", (self.pid,)).fetchone()[0], 1)
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")

    def test_bilder(self):
        for g, t in (("pc", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2863-neuer-meilenstein", bereit="document.querySelector('.pjw-schritt')",
                                           tun="zustand.pwSicht = PW_SCHRITTE.indexOf('grob'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)",
                                           danach="(e => !!e && (e.scrollIntoView({ block: 'center' }), true))(document.querySelector('button[data-h=ms-neu]'))",
                                           g=g, t=t), [], f"{g} {t}")


class AlteSeite(Grund):
    def test_planung_ohne_freigaben_und_ohne_neuer_meilenstein(self):
        self.spec()
        self.plan()
        self.oeffnen("planung", "document.querySelector('#inhalt .pl-wege')")
        self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt .band-warn').length"), 0)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#inhalt button')].filter(b => b.textContent === 'Neuer Meilenstein').length"), 0)

    def test_freigaben_unter_fragen_fuehren_in_den_projektweg(self):
        self.spec()
        self.oeffnen("start", "typeof sichtFragen === 'function'")     # #fragen führt heute zu „Für dich“ – die Ansicht direkt
        self.tab.js("zustand.sicht = 'fragen'; zustand.fragenSicht = 'freigaben'; sichtFragen()")
        self.warten("document.querySelector('.zeile-reveal .karte.klickbar')", 10)
        self.tab.js("document.querySelector('.zeile-reveal .karte.klickbar').click()")
        self.warten(f"{FEIN.format(b=self.m2)}?.querySelector('button[data-h=spec-frei]')", 15)
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")


if __name__ == "__main__":
    import unittest
    unittest.main()
