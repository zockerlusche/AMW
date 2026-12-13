"""A2935 (TH200 Abschnitt D, Fassung 8; Kleinprobe D3911 Fassung 4, Marcel 13.12. F5655 A; Lead #48502/#48504): Projektweg › 1 Konzept.

Daten (amw/schritt_konzept.py): je Thema EIN Zustand aus dem, was die AMW führt – abgelöst/zurückgezogen (thema.status), muss
angepasst werden (Beschluss nach der Zusammenfassung), wartet auf dich, Entwurf/in Arbeit, nach den verknüpften Meilensteinen
Plan läuft/in Umsetzung/fertig, „nichts zu bauen“ nur mit Vermerk, sonst leer. Liste nach Nummer, Zurückgestellte und Abgelöste in
eigenen Gruppen; Kopf Themen · freigegeben · anzupassen; das Seitenfenster holt Baum M › A, Beschlüsse und Verlauf über /api/thema.
Seite: fünf Kacheln oben (nur die offene Zahl) statt der aufklappbaren Schritt-Zeilen, darunter nur der gewählte Schritt; Zeile mit
Knopf statt Zustand, wenn der Mensch dran ist; Seitenfenster mit festem Kopf, Knöpfen nur bei Bedarf und ⋯ Ablösen/Zurückziehen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import unittest

from amw import aktionen, db, kern, planung, projektweg_seite, themen, verknuepfung
from tests.rundgang import Rundgang
from tests.test_aktualisieren import Grund

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def thema(con, pid, name, text: "str | None" = "Text.", frei=True):
    tid = themen.neu(con, pid, "TL", name, pfleger="TL")
    if text:
        themen.pflegen(con, pid, "TL", tid, text)
        if themen.status(con, themen.finden(con, pid, tid)).get("ja_warten"):
            themen.ja_geben(con, pid, "TL", tid)
        if frei:
            themen.freigeben(con, pid, kern.ENTWICKLER, tid)
    return tid


def meilenstein(con, pid, tid, status="geplant"):
    bid = planung.bogen_neu(con, pid, kern.ENTWICKLER, f"M zu {tid} ({status})", direkt=True)
    verknuepfung.meilenstein_verknuepfen(con, bid, tid, kern.ENTWICKLER)
    if status != "geplant":
        with db.schreiben(con):
            con.execute("UPDATE bogen SET status = ? WHERE id = ?", (status, bid))
    return bid


def lage(con, pid):
    """Grundbestand: je Zustand ein Thema (Nummern aufsteigend in dieser Reihenfolge)."""
    t = {}
    t["entwurf"] = thema(con, pid, "Entwurf ohne Freigabe", text=None)              # noch keine Fassung: beim Pfleger
    t["leer"] = thema(con, pid, "Frei ohne Meilenstein")
    t["plan"] = thema(con, pid, "Frei mit geplantem M")
    meilenstein(con, pid, t["plan"])
    t["umsetzung"] = thema(con, pid, "Frei mit laufendem M")
    meilenstein(con, pid, t["umsetzung"], "aktiv")
    meilenstein(con, pid, t["umsetzung"], "fertig")
    t["fertig"] = thema(con, pid, "Frei, alles fertig")
    meilenstein(con, pid, t["fertig"], "fertig")
    t["nichts"] = thema(con, pid, "Frei, nichts zu bauen")
    with db.schreiben(con):
        themen._ereignis_frei(con, pid, "AMW", themen.NICHTS_ZU_BAUEN, {"thema": t["nichts"], "grund": "schon da"})   # A2950: der Vermerk ohne Planer je Thema
    t["zurueck"] = thema(con, pid, "Frei, M zurückgestellt")
    meilenstein(con, pid, t["zurueck"], "zurueckgestellt")
    t["abgeloest"] = thema(con, pid, "Abgelöst")
    from amw import thema_abloesen
    thema_abloesen.setzen(con, pid, kern.ENTWICKLER, t["abgeloest"], "abgeloest", "ersetzt", durch=t["leer"])
    t["dich"] = thema(con, pid, "Wartet auf dich", frei=False)
    return t


class Daten(Grund):
    def setUp(self):
        super().setUp()
        self.t = lage(self.con, self.pid)
        self.k = projektweg_seite.konzept(self.con, self.pid)
        self.je = {x["id"]: x for x in self.k["themen"]}

    def test_ein_zustand_je_thema(self):
        for k, tid in self.t.items():
            if k == "zurueck":
                continue                                                       # Zustand nach dem Meilenstein, eigene Gruppe
            with self.subTest(k):
                self.assertEqual(self.je[tid]["k"], k)

    def test_gruppen_unten(self):
        self.assertEqual(self.je[self.t["zurueck"]]["gruppe"], "zurueck")
        self.assertEqual(self.je[self.t["abgeloest"]]["gruppe"], "abgeloest")
        self.assertEqual({x["gruppe"] for k, x in self.je.items() if k not in (self.t["zurueck"], self.t["abgeloest"])}, {None})

    def test_nach_nummer(self):
        ids = [x["id"] for x in self.k["themen"]]
        self.assertEqual(ids, sorted(ids))

    def test_zaehler(self):
        self.assertEqual(self.k["zaehler"], {"themen": len(self.t) - 1, "frei": len(self.t) - 3, "anpassen": 0})

    def test_ohne_verknuepfung_nichts_geraten(self):
        """F8: ohne Meilenstein und ohne Vermerk kein „nichts zu bauen“ – die Stelle bleibt leer."""
        self.assertEqual(self.je[self.t["leer"]]["k"], "leer")
        self.assertEqual(self.je[self.t["nichts"]]["k"], "nichts")

    def test_veraltet_heisst_anpassen(self):
        tid = self.t["leer"]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "beschluss", projekt_id=self.pid, zeit_utc=db.jetzt(), angelegt_utc="2999-01-01T00:00:00Z", angelegt_von="TL",
                         stichwort="Neu", regel="Neue Regel", quelle="Test", thema="Frei ohne Meilenstein", status="gilt")
        k = projektweg_seite.konzept(self.con, self.pid)
        x = next(y for y in k["themen"] if y["id"] == tid)
        self.assertEqual(x["k"], "anpassen")
        self.assertEqual(k["zaehler"]["anpassen"], 1)

    def test_fenster_baum_beschluesse_verlauf(self):
        tid = self.t["umsetzung"]
        f = themen.seite(self.con, self.pid, tid)["konzept"]
        self.assertEqual([m["status"] for m in f["meilensteine"]], ["aktiv", "fertig"])
        self.assertEqual([x["nr"] for x in f["fassungen"]], [1])
        self.assertIn("thema_freigegeben", [e["art"] for e in f["ereignisse"]])
        self.assertEqual(f["beschluesse"], [])

    def test_ablosen_und_zurueckziehen_ueber_die_seite(self):
        tid = self.t["leer"]
        aktionen.ausfuehren(self.con, self.pid, "/api/thema/zurueckziehen", {"thema": tid, "grund": "nicht mehr nötig"})
        self.assertEqual(self.con.execute("SELECT status FROM thema WHERE id = ?", (tid,)).fetchone()[0], "zurueckgezogen")
        neu = self.t["plan"]
        aktionen.ausfuehren(self.con, self.pid, "/api/thema/abloesen", {"thema": self.t["nichts"], "grund": "zusammengelegt", "durch": neu})
        r = self.con.execute("SELECT status, abgeloest_durch FROM thema WHERE id = ?", (self.t["nichts"],)).fetchone()
        self.assertEqual(tuple(r), ("abgeloest", neu))
        with self.assertRaises(aktionen.Ungueltig):                                    # ohne Grund nicht
            aktionen.ausfuehren(self.con, self.pid, "/api/thema/zurueckziehen", {"thema": self.t["plan"], "grund": ""})

    def test_alte_liste_weg(self):
        """KR28: projektweg_seite._themen ist ersetzt; die aufklappbaren Schritt-Zeilen sind weg."""
        self.assertFalse(hasattr(projektweg_seite, "_themen"))
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "08-wissen.js"), encoding="utf-8") as f:
            js = f.read()
        weg = js.split("async function sichtProjektweg")[1].split("\n}", 1)[0]
        self.assertNotIn('"aria-expanded"', weg)
        self.assertNotIn("pjw-pfeil", weg)
        self.assertNotIn("function pwThemaLage", js)


class Seite(Rundgang):
    def daten(self):
        self.t = lage(self.con, self.pid)

    def konzept(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-kachel')")
        self.tab.js("zustand.pwSicht = 0; zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-th-liste .pjw-zeile')")

    def test_kacheln_statt_schritt_zeilen(self):
        self.konzept()
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-kachel').length"), 5)
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ast').length"), 1)
        self.assertEqual(self.tab.js("document.querySelector('.pjw-kachel.gewaehlt').dataset.schritt"), "konzept")
        self.assertEqual(self.tab.js("document.querySelector('.pjw-kachel[data-schritt=konzept] .pjw-dich')?.textContent"), "1")   # nur die Zahl
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=grob]').click()")
        self.warten("document.querySelector('.pjw-ast').dataset.schritt === 'grob'")
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ast').length"), 1)

    def test_liste_kopf_und_zeilen(self):
        self.konzept()
        kopf = self.tab.js("document.querySelector('.pjw-zaehler').innerText")
        self.assertIn("8 Themen", kopf.replace("\n", " "))
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-k-neu')"))
        haupt = self.tab.js("[...document.querySelectorAll('.pjw-ast > .pjw-ast-inhalt > .pjw-th-liste .pjw-zeile')].map(z => +z.dataset.th)")
        self.assertEqual(haupt, sorted(v for k, v in self.t.items() if k not in ("zurueck", "abgeloest")))
        zeile = lambda k: f"document.querySelector('.pjw-zeile[data-th=\"{self.t[k]}\"] .pjw-rechts')"
        self.assertEqual(self.tab.js(f"{zeile('dich')}.textContent"), "Freigeben ›")          # Knopf statt „wartet auf dich“
        self.assertEqual(self.tab.js(f"{zeile('leer')}.innerText"), "")                     # ohne Verknüpfung leer
        self.assertEqual(self.tab.js(f"{zeile('umsetzung')}.innerText"), "in Umsetzung")
        unten = self.tab.js("[...document.querySelectorAll('.pjw-th-unten')].map(d => d.dataset.gruppe + ':' + d.open)")
        self.assertEqual(unten, ["zurueck:false", "abgeloest:false"])

    def test_seitenfenster(self):
        self.konzept()
        self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{self.t['dich']}\"] .pjw-frei-knopf').click()")
        self.warten("document.querySelector('.pjw-sf .pjw-sf-inhalt h4')")
        knoepfe = self.tab.js("[...document.querySelectorAll('.pjw-sf-knoepfe > button, .pjw-sf-knoepfe > details > summary')].map(b => b.textContent)")
        self.assertEqual(knoepfe, ["Freigeben", "Bearbeiten", "⋯"])
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-sf-hinweis.dran')"))
        self.tab.js("document.querySelector('.pjw-sf-mehr > summary').click()")
        menue = self.tab.js("[...document.querySelectorAll('.pjw-sf-menue button')].map(b => b.textContent)")
        self.assertEqual(menue[-2:], ["Ablösen …", "Zurückziehen …"])
        self.tab.js("[...document.querySelectorAll('.pjw-sf-knoepfe > button')].find(b => b.textContent === 'Freigeben').click()")
        self.warten("!document.getElementById('pjw-fenster')")
        self.assertEqual(themen.status(self.con, themen.finden(self.con, self.pid, self.t["dich"]))["status"], "frei")

    def test_fenster_ohne_freigeben_mit_baum(self):
        self.konzept()
        self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{self.t['umsetzung']}\"]').click()")
        self.warten("document.querySelector('.pjw-k-baum summary')")
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.pjw-sf-knoepfe > button')].some(b => b.textContent === 'Freigeben')"))
        self.assertIn("Meilensteine (2)", self.tab.js("document.querySelector('.pjw-k-baum summary').textContent"))
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-sf-hinweis')"))

    def test_zurueckziehen_aus_dem_menue(self):
        self.konzept()
        self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{self.t['leer']}\"]').click()")
        self.warten("document.querySelector('.pjw-sf-mehr > summary')")
        self.tab.js("document.querySelector('.pjw-sf-mehr > summary').click()")
        self.tab.js("[...document.querySelectorAll('.pjw-sf-menue button')].find(b => b.textContent.startsWith('Zurückziehen')).click()")
        self.rueckfrage(True, "nicht mehr nötig")
        self.warten("!document.getElementById('pjw-fenster')")
        self.assertEqual(self.con.execute("SELECT status FROM thema WHERE id = ?", (self.t["leer"],)).fetchone()[0], "zurueckgezogen")

    def test_bilder(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.groesse(g)
                self.konzept()
                self.thema(th)
                self.assertEqual(self.pruefen("a2935-konzept-liste", g, th), [], f"liste {g} {th}")
                self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{self.t['dich']}\"]').click()")
                self.warten("document.querySelector('.pjw-sf .pjw-sf-inhalt h4')")
                self.assertEqual(self.pruefen("a2935-konzept-fenster", g, th), [], f"fenster {g} {th}")


if __name__ == "__main__":
    unittest.main()
