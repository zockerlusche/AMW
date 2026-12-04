"""A2291 (TH156 Regel 6, Marcels Bild 28.11. 11:54): „Für dich“ zeigt oben nur, was der Mensch wirklich tun soll.
1. Bewusst Geparktes (Meilenstein mit `bogen parken --grund`, Paket mit `aufgabe parken --grund`) steht zugeklappt unter „Geparkt“ mit Grund.
2. Ein Plan in Überarbeitung (Feinplaner läuft oder hat eine offene Frage) steht grau da, nicht als Freigabe.
3. Jeder Eintrag zeigt in einer Zeile die Empfehlung von Lead und Co mit ihrer Folge (Pakete, Tage aus Plan und Prognose)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
from unittest import mock

from amw import cli, db, empfehlungen, fuer_dich, kern, parken, planung
from tests.rundgang import OnlineRundgang, Rundgang


def lage(test):
    """Drei Meilensteine mit offenem Grobplan: einer geparkt, einer mit offener Frage des Feinplaners, einer mit Empfehlung des Leads;
    dazu ein eigenes Paket des Menschen, geparkt mit Grund."""
    kern.agent_neu(test.con, test.pid, "CC1")
    kern.agent_neu(test.con, test.pid, "Co")
    kern.projekt_einstellen(test.con, test.pid, "TL", co_entwickler="Co")
    ms = {}
    for name, titel, n in (("park", "Rechnerzeiten", 1), ("ueber", "Problem-Leiter", 1), ("frei", "Anmelden", 2)):
        b = planung.bogen_neu(test.con, test.pid, "TL", titel, ziel="Z", abnahme="Vorführung")
        for i in range(n):
            planung.schritt_setzen(test.con, test.pid, "TL", titel=f"{titel} {i + 1}", bogen_id=b, agent="CC1")
        ms[name] = (b, "M" + str(test.con.execute("SELECT nr FROM bogen WHERE id = ?", (b,)).fetchone()[0]))
    parken.bogen_parken(test.con, test.pid, "TL", ms["park"][0], "bis nach M17")
    kern.frage_neu(test.con, test.pid, "AMW", "tl", f"Feinplan {ms['ueber'][1]}: Wer gibt das Schema frei?", [("A", "Mensch"), ("B", "Lead")],
                   empfehlung="A", grund="g", pruefen=False)
    empfehlungen.setzen(test.con, test.pid, "TL", ms["frei"][1], "freigeben")
    eigen = planung.schritt_setzen(test.con, test.pid, "TL", titel="Pause im Voraus festlegen", agent=kern.ENTWICKLER)
    with contextlib.redirect_stdout(io.StringIO()):
        cli.main(["aufgabe", "parken", str(eigen), "--grund", "Vorbehalt aus M16", "--von", "TL"])
    return ms, eigen


def ids(liste):
    return [e["id"] for e in liste]


ZEILE = "document.querySelector('#fuer-dich .fd-zeile[data-id=\"{id}\"]')"
FRAGE = "document.querySelector('#fuer-dich .fd-zeile[data-id=\"F{id}\"]')"     # A2389: „Fragen“ zeigt nur Fragen (hier die Grund-Frage)


class Daten(Rundgang):
    def daten(self):
        self.ms, self.eigen = lage(self)

    def fd(self):
        return fuer_dich.sammeln(self.con, self.pid)

    def test_geparkter_meilenstein_nicht_unter_den_offenen(self):
        fd, (_, m) = self.fd(), self.ms["park"]
        self.assertNotIn(m, ids(fd["eintraege"]))
        g = {e["id"]: e for e in fd["geparkt"]}
        self.assertEqual((g[m]["geparkt"]["grund"], g[m]["empfehlung"]), ("bis nach M17", {"liegen": "bis nach M17"}))
        self.assertEqual(g[f"A{self.eigen}"]["empfehlung"], {"liegen": "Vorbehalt aus M16"})          # Paket: Grund aus aufgabe parken --grund
        self.assertEqual(fd["zahl"], len(fd["eintraege"]))                                          # Geparktes zählt nicht
        parken.bogen_parken(self.con, self.pid, "TL", self.ms["park"][0], an=False)                  # wieder aufgenommen: wieder oben
        self.assertIn(m, ids(self.fd()["eintraege"]))

    def test_plan_in_ueberarbeitung_steht_nicht_als_freigabe(self):
        fd, (_, m) = self.fd(), self.ms["ueber"]
        self.assertNotIn(m, ids(fd["eintraege"]))
        u = {e["id"]: e for e in fd["ueberarbeitet"]}
        self.assertEqual((u[m]["was"], u[m]["ueberarbeitet"]), ("warten", True))
        f = kern.offene_fragen(self.con, self.pid, an="tl")[0]
        with db.schreiben(self.con):                                                               # beantwortet: wieder Freigabe (direkt –
            self.con.execute("UPDATE frage SET status = 'beantwortet' WHERE id = ?", (f["id"],))  # der Antwortweg dafür kommt mit A2195)
        self.assertIn(m, ids(self.fd()["eintraege"]))

    def test_feinplaner_laeuft_ist_in_ueberarbeitung(self):
        from amw import feinplanung
        b, m = self.ms["frei"]
        with mock.patch.object(feinplanung, "laeuft", side_effect=lambda con, pid, boegen: b in boegen):
            fd = self.fd()
        self.assertNotIn(m, ids(fd["eintraege"]))
        self.assertIn(m, ids(fd["ueberarbeitet"]))

    def test_empfehlung_mit_folge(self):
        e = {x["id"]: x for x in self.fd()["eintraege"]}
        emp = e[self.ms["frei"][1]]["empfehlung"]
        self.assertEqual((emp["text"], emp["von"], emp["pakete"]), ("freigeben", "TL", 2))
        self.assertIn("tage", emp)
        empfehlungen.setzen(self.con, self.pid, "Co", self.ms["frei"][1], "liegen lassen", folge="bis M17 fertig ist")
        emp = {x["id"]: x for x in self.fd()["eintraege"]}[self.ms["frei"][1]]["empfehlung"]
        self.assertEqual((emp["text"], emp["von"], emp["folge"]), ("liegen lassen", "Co", "bis M17 fertig ist"))
        self.assertNotIn("pakete", emp)                                                              # eigene Folge statt gerechneter
        empfehlungen.setzen(self.con, self.pid, "TL", self.ms["frei"][1], "")                        # zurückgenommen
        self.assertIsNone({x["id"]: x for x in self.fd()["eintraege"]}[self.ms["frei"][1]]["empfehlung"])

    def test_frage_zeigt_ihre_empfohlene_option(self):
        fid = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Online freigeben?", [("A", "jetzt"), ("B", "später")],
                             empfehlung="B", grund="g", geprueft="keine Treffer")
        e = {x["id"]: x for x in self.fd()["eintraege"]}
        self.assertEqual(e[f"F{fid}"]["empfehlung"], {"option": "B) später"})

    def test_rechte_und_pflichten(self):
        b = self.ms["frei"][0]
        for f in (lambda: empfehlungen.setzen(self.con, self.pid, "CC1", "M1", "freigeben"),
                  lambda: empfehlungen.setzen(self.con, self.pid, kern.ENTWICKLER, "M1", "freigeben"),
                  lambda: empfehlungen.setzen(self.con, self.pid, "TL", "irgendwas", "freigeben"),
                  lambda: parken.bogen_parken(self.con, self.pid, "CC1", b, "weil"),
                  lambda: parken.bogen_parken(self.con, self.pid, "TL", b, "  "),
                  lambda: parken.bogen_parken(self.con, self.pid, "TL", b, an=False)):
            with self.assertRaises(kern.AmwFehler):
                f()

    def test_befehle(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["bogen", "parken", self.ms["frei"][1], "--grund", "erst nach dem Umbau", "--von", "TL"])
            cli.main(["empfehlen", self.ms["frei"][1], "--text", "liegen lassen", "--von", "Co"])
        self.assertIn("geparkt – erst nach dem Umbau", out.getvalue())
        self.assertIn(self.ms["frei"][1], ids(self.fd()["geparkt"]))

    def test_seite(self):
        """A2389: die Seite „Fragen“ zeigt nur Fragen – Meilensteine, Pakete (auch geparkte) und Pläne in Überarbeitung stehen an ihrer
        Stelle (Projektweg), nicht hier. Unter der Frage ihre empfohlene Option; ohne geparkte/beantwortete Fragen kein „Geparkt“-Teil."""
        self.oeffnen("fuerdich", FRAGE.format(id=self.fid) + " && document.querySelector('#fuer-dich .fd-mehr[data-geladen]')")
        r = self.tab.js("""(() => {
          const oben = [...document.querySelectorAll('#fuer-dich .fd-zeile')].map(z => z.dataset.art + ' ' + z.dataset.id);
          const z = document.querySelector('#fuer-dich .fd-zeile[data-id="F%d"]');
          return {oben, grau: !!document.querySelector('#fuer-dich .fd-grau'), park: !!document.querySelector('#fuer-dich .fd-geparkt'),
                  empf: z.nextElementSibling?.classList.contains('fd-empf') ? z.nextElementSibling.textContent : null,
                  mehr: document.querySelector('#fuer-dich .fd-mehr').hidden,
                  nul: /\\bnull\\b/.test(document.getElementById('fuer-dich').textContent)};
        })()""" % self.fid)
        self.assertEqual(r["oben"], [f"frage F{self.fid}"])                                       # A2389: nur die offene Frage an dich
        for m in (self.ms["frei"][1], self.ms["ueber"][1], self.ms["park"][1], f"A{self.eigen}"):
            self.assertFalse(self.tab.js(f"!!document.querySelector('#fuer-dich [data-id=\"{m}\"]')"), m)
        self.assertFalse(r["grau"])                                                                # A2389: kein „wird überarbeitet“
        self.assertFalse(r["park"])                                                                # A2389: geparkte Nicht-Fragen nicht hier
        self.assertEqual(r["empf"], "Empfehlung: A) ja")
        self.assertTrue(r["mehr"])                                                                 # nichts geparkt/beantwortet: zugeklappter Teil fehlt
        self.assertFalse(r["nul"])                                       # kein „null“ ohne Beantwortete (Bild L4430)

    def test_bilder(self):
        self.ueberall("fuerdich", "a2291-fuer-dich", bereit=FRAGE.format(id=self.fid)                # A2389: nur Fragen
                      + " && document.querySelector('#fuer-dich .fd-mehr[data-geladen]') && !document.getElementById('ladeanzeige')")


class Online(OnlineRundgang):
    def daten(self):
        self.ms, self.eigen = lage(self)

    def test_online_gleich(self):
        self.oeffnen("fuerdich", FRAGE.format(id=self.fid))                                           # A2389: nur Fragen, online wie am PC
        r = self.tab.js("""(() => ({grau: !!document.querySelector('#fuer-dich .fd-grau'),
          arten: [...document.querySelectorAll('#fuer-dich .fd-zeile')].map(z => z.dataset.art),
          empf: [...document.querySelectorAll('#fuer-dich .fd-empf')].map(x => x.textContent)}))()""")
        self.assertFalse(r["grau"])
        self.assertEqual(set(r["arten"]), {"frage"})
        self.assertIn("Empfehlung: A) ja", r["empf"])

    def test_bilder_online(self):
        self.ueberall("fuerdich", "a2291-online", bereit=FRAGE.format(id=self.fid)                   # A2389: nur Fragen
                      + " && document.querySelector('#fuer-dich .fd-mehr[data-geladen]') && !document.getElementById('ladeanzeige')")


if __name__ == "__main__":
    import unittest
    unittest.main()
