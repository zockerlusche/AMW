"""A2705 (Nachtrag A2513; Marcel 18:51 über TL #43649: gilt für alle Projekte): was auf den Menschen wartet, steht an seinem Meilenstein.
Je Test zwei Projekte mit Attrappen-Daten – eins wie AMW (Nummern = ids), eins wie SweepIt3D (eigene Agenten, Nummern im Projekt);
keine festen Nummern, Meilenstein, Thema und Aufgabe kommen aus den Daten.
1-3: Jedes Ding der Menüzahl Projektweg trägt seinen Meilenstein (pw_dich_ms aus derselben Liste wie pw_dich – keine zweite Zählung);
     die Meilenstein-Zeile zeigt „wartet auf dich (n)“, der Projektweg öffnet sie; Summe der Zeilen = Schrittzeile = Menü.
     Eine Aufgabe in einem noch nicht laufenden Meilenstein wartet in der Feinplanung, nicht in der Umsetzung.
4/7: Die wartende Aufgabe steht dort als Entscheidung – „wartet auf dich“ und ein gefüllter Bernstein-Knopf (.option.haupt), der dieselbe
     Entscheidung wie unter „Für dich“ öffnet.
5: `aufgabe wartet --auf Entwickler` (oder ein Freitext „Urteil …“/„Entwickler“) ohne F-Nummer lehnt die AMW ab und nennt
   `amw frage neu --an entwickler …`; bestehende Fälle sieht der Lead als Hinweis „als Frage stellen“.
6: Jede Paket-Karte und der Kopf des Seitenfensters zeigen den Pfad M › TH › A wie der Leitstand."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import unittest
from unittest import mock

from amw import cli, db, feinplanung, fertigquelle, grobplan, kern, nummern, planer, planung, projektweg_seite, themen, urteil, workbench
from tests import test_projektweg_seite as pws
from tests.rundgang import Rundgang

SPIEL = "Spiel"                                       # das zweite Projekt (wie SweepIt3D): eigene Agenten, Nummern im Projekt


def zweites_projekt(con):
    with db.schreiben(con):
        pid = db.einfuegen(con, "projekt", name=SPIEL, angelegt_utc=db.jetzt(), einstellungen=json.dumps({"nummern": nummern.JE_PROJEKT}))
    kern.agent_neu(con, pid, "TL", rolle="lead")
    kern.agent_neu(con, pid, "CC1")
    return pid


def wartet_auf_urteil(con, pid):
    """Demo bis Feinplan, der erste Meilenstein läuft; ein Paket (CC1) mit Thema wartet auf das Urteil des Menschen – wie A2704 in M6.
    Rückgabe: {"bogen", "nr", "thema", "aid"} aus den Daten."""
    t = pws.demo(con, pid, "fein")
    b = con.execute("SELECT id, nr FROM bogen WHERE projekt_id = ? AND titel = 'Welt sichtbar'", (pid,)).fetchone()
    feinplanung.plan_starten(con, pid, kern.ENTWICKLER, b["id"])
    aid = con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND titel = 'Aquarium-Szene mit Kamera'", (pid,)).fetchone()[0]
    themen.verweise_setzen(con, pid, "TL", aid, [str(t[0])])                   # die id – „TH<n>“ wäre im Spiel die Nummer im Projekt
    urteil_offen(con, pid, aid)
    return {"bogen": b["id"], "nr": b["nr"], "thema": t[0], "aid": aid}


def urteil_offen(con, pid, aid, von="CC1"):
    fertigquelle.setzen(con, pid, "TL", aid, "ja")
    urteil.bereit_melden(con, pid, von, aid)


def pfad(con, pid, x):
    """Der Pfad, wie die Seite ihn zeigt: Nummern im Projekt, wo das Projekt sie hat (nrText), sonst die ids."""
    k = nummern.karte(con, pid) if nummern.je_projekt(con, pid) else {"TH": {}, "A": {}}
    return f"M{x['nr']} › TH{k['TH'].get(str(x['thema']), x['thema'])} › A{k['A'].get(str(x['aid']), x['aid'])}"


class Grund(pws.Grund):
    def setUp(self):
        super().setUp()
        self.spiel = zweites_projekt(self.con)
        self.x = {pid: wartet_auf_urteil(self.con, pid) for pid in (self.pid, self.spiel)}

    def start(self, pid):
        return workbench.daten_start(self.con, pid)


class Meilenstein(Grund):
    def test_je_projekt_traegt_die_wartende_aufgabe_ihren_meilenstein(self):
        for pid, anderes in ((self.pid, self.spiel), (self.spiel, self.pid)):
            x, d = self.x[pid], self.start(pid)
            self.assertEqual(d["pw_dich"].get("umsetzung"), 1, pid)
            self.assertEqual(d["pw_dich_ms"]["umsetzung"], {str(x["bogen"]): [f"A{x['aid']}"]}, pid)
            self.assertEqual(sum(len(v) for s in d["pw_dich_ms"].values() for v in s.values()), d["zaehler"]["projektweg"], pid)
            ids = [e["id"] for e in d["fuer_dich"]["eintraege"]]
            self.assertIn(f"A{x['aid']}", ids, pid)                                   # dieselbe Entscheidung unter „Für dich“
            self.assertNotIn(f"A{self.x[anderes]['aid']}", ids, pid)                   # Projekte getrennt

    def test_aufgabe_im_noch_nicht_laufenden_meilenstein_wartet_in_der_feinplanung(self):
        for pid in (self.pid, self.spiel):
            m2 = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Ein Bewohner lebt'", (pid,)).fetchone()[0]
            neu = planung.schritt_setzen(self.con, pid, "TL", titel="Bewohner-Probe", bogen_id=m2, groesse="S", art="oberflaeche", agent="CC1")
            urteil_offen(self.con, pid, neu)
            d = self.start(pid)
            self.assertIn(f"A{neu}", d["pw_dich_ms"]["fein"][str(m2)], pid)          # dazu ggf. der Plan des Meilensteins (wartet auf das Ja)
            self.assertNotIn(f"A{neu}", [x for v in d["pw_dich_ms"].get("umsetzung", {}).values() for x in v], pid)
            self.assertEqual(d["pw_dich"].get("umsetzung"), 1, pid)
            self.assertEqual(sum(d["pw_dich"].values()), d["zaehler"]["projektweg"], pid)

    def test_paket_traegt_den_pfad(self):
        for pid in (self.pid, self.spiel):
            x, d = self.x[pid], projektweg_seite.daten(self.con, pid)
            pakete = [p for m in d["umsetzung"]["meilensteine"] for p in m["pakete"]]
            self.assertEqual(next(p for p in pakete if p["id"] == x["aid"])["bezug"], f"M{x['nr']} › TH{x['thema']} › A{x['aid']}", pid)
            andere = next(p for p in pakete if p["id"] != x["aid"])
            self.assertEqual(andere["bezug"], f"M{x['nr']} › – › A{andere['id']}", pid)


class WartetAufDenMenschen(pws.Grund):
    """Punkt 5 – an der Befehlszeile `amw aufgabe wartet` (Agenten); Abläufe der AMW selbst (planansicht, Prüfung) bleiben, wie sie sind."""

    def setUp(self):
        super().setUp()
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Vorschlag D3609 umsetzen", "CC1", "Bauen.")
        self.anderes = kern.aufgabe_neu(self.con, self.pid, "TL", "Vorarbeit", "CC1", "Bauen.")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "start")

    def wartet(self, *args):
        aus, fehler = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
            rc = cli.main(["aufgabe", "wartet", str(self.aid), *args, "--von", "CC1"])
        return rc, aus.getvalue() + fehler.getvalue()

    def status(self):
        return self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0]

    def abgelehnt(self, *args):
        rc, text = self.wartet(*args)
        self.assertEqual(rc, 1, text)
        self.assertIn("amw frage neu --an entwickler", text)
        self.assertIn(f"--aufgabe {self.aid}", text)
        self.assertIn(f"amw aufgabe wartet {self.aid} --auf F<nr>", text)
        self.assertEqual(self.status(), "laeuft")

    def test_entwickler_ohne_frage_abgelehnt(self):
        self.abgelehnt("--auf", "Entwickler")
        self.abgelehnt("--auf", kern.entwickler_name(self.con, self.pid))
        self.abgelehnt("--auf", f"A{self.anderes},Entwickler")

    def test_freitext_urteil_oder_entwickler_ohne_frage_abgelehnt(self):
        self.abgelehnt("--auf", f"A{self.anderes}", "--wartet-auf", "Urteil zu D3609 beim plan-ja")
        self.abgelehnt("--auf", f"A{self.anderes}", "--wartet-auf", "wartet auf den Entwickler")

    def test_mit_frage_geht_es(self):
        fid = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Vorschlag D3609 so umsetzen?", [("A", "ja"), ("B", "nein")], "A",
                             "passt zum Thema", geprueft="keine Treffer", aufgabe_id=self.aid)
        rc, text = self.wartet("--auf", f"F{fid},Entwickler", "--wartet-auf", "Urteil zu D3609")
        self.assertEqual((rc, self.status()), (0, "wartet"), text)

    def test_andere_gruende_und_co_entwickler_bleiben(self):
        rc, text = self.wartet("--auf", f"A{self.anderes}", "--wartet-auf", "Vorarbeit vom Co-Entwickler")
        self.assertEqual((rc, self.status()), (0, "wartet"), text)

    def test_ablaeufe_der_amw_bleiben(self):
        self.assertEqual(kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "wartet", auf="Entwickler"), "wartet")

    def test_bestehender_fall_als_hinweis_beim_lead(self):
        self.assertEqual(kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "wartet", auf="Entwickler",
                                             wartet_auf="Urteil zu D3609"), "wartet")     # wie A2704: vor A2705 angelegt
        lead = kern.kontext(self.con, self.pid, "TL")
        self.assertIn("als Frage stellen", lead)
        self.assertIn(f"A{self.aid}", lead.split("als Frage stellen", 1)[1])
        self.assertIn("amw frage neu --an entwickler", lead)
        self.assertNotIn("als Frage stellen", kern.kontext(self.con, self.pid, "CC1"))
        self.assertNotIn("als Frage stellen", kern.kontext(self.con, zweites_projekt(self.con), "TL"))   # nur der Lead dieses Projekts
        self.assertEqual(self.status(), "wartet")                                   # keine Daten umschreiben
        fid = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Vorschlag D3609 so umsetzen?", [("A", "ja"), ("B", "nein")], "A",
                             "passt", geprueft="keine Treffer", aufgabe_id=self.aid)
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "wartet", auf=f"F{fid}")
        self.assertNotIn("als Frage stellen", kern.kontext(self.con, self.pid, "TL"))   # als Frage gestellt: kein Hinweis mehr

    def test_geparkte_bleiben_ohne_hinweis(self):
        """P1712 (2): was der Mensch bewusst geparkt hat, holt der Lead nicht als Frage zurück – auch wenn es auf ihn wartet."""
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "blockiert", auf="Entwickler", wartet_auf="Urteil zu D3609")
        vorher = kern.kontext(self.con, self.pid, "TL")
        self.assertIn("als Frage stellen", vorher)
        self.assertIn(f"A{self.aid}", vorher.split("als Frage stellen", 1)[1])
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (self.aid,))
        self.assertNotIn("als Frage stellen", kern.kontext(self.con, self.pid, "TL"))
        self.assertEqual(self.status(), "blockiert")                                # keine Daten umschreiben




FENSTER = "document.querySelector('#pjw-fenster')"


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.spiel = zweites_projekt(self.con)
        self.x = {pid: wartet_auf_urteil(self.con, pid) for pid in (self.pid, self.spiel)}

    def projekte(self):
        """(Name, pid) beider Projekte; die Seite wählt das Projekt wie im Projektwechsel (localStorage amw-projekt)."""
        name = self.con.execute("SELECT name FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        return ((name, self.pid), (SPIEL, self.spiel))

    def projekt(self, name, bereit):
        self.oeffnen("start", "true")
        self.tab.js(f"localStorage.setItem('amw-projekt', {json.dumps(name)}); true")
        self.oeffnen("projektweg", bereit)

    def test_meilenstein_zeile_markiert_offen_mit_entscheidung(self):
        for name, pid in self.projekte():
            x = self.x[pid]
            zeile = f"document.querySelector('.pjw-ums[data-bogen=\"{x['bogen']}\"]')"
            for g in ("pc", "handy"):
                self.groesse(g)
                self.projekt(name, zeile)
                self.assertIn("auf", self.tab.js(f"{zeile}.className"), (name, g))                           # offen, ohne Klick
                self.assertIn("wartet auf dich (1)", self.tab.js(f"{zeile}.querySelector('.pjw-ums-kopf').innerText"), (name, g))
                self.assertIn("wartet auf dich (1)", self.tab.js("document.querySelector('.pjw-schritt[data-schritt=umsetzung]').innerText"), (name, g))
                karte = f"{zeile}.querySelector('.pjw-entscheidung')"
                self.assertIn("wartet auf dich", self.tab.js(f"{karte}.innerText"), (name, g))
                self.assertIn(pfad(self.con, pid, x), self.tab.js(f"{karte}.innerText"), (name, g))
                self.assertTrue(self.tab.js(f"!!{karte}.querySelector('button.option.haupt')"), (name, g))   # gefüllter Bernstein-Knopf
                self.tab.js(f"{karte}.querySelector('button.option.haupt').click()")
                self.warten(f"document.querySelector('.ua-zeile[data-aufgabe=\"{x['aid']}\"]')")           # dieselbe Entscheidung wie „Für dich“
                self.esc()
                self.warten(f"!document.querySelector('.ua-zeile[data-aufgabe=\"{x['aid']}\"]')")

    def test_pfad_an_karte_und_im_seitenfenster(self):
        self.groesse("pc")
        for name, pid in self.projekte():
            x, p = self.x[pid], pfad(self.con, pid, self.x[pid])
            paket = f"document.querySelector('.pjw-paket[data-paket=\"{x['aid']}\"]')"
            self.projekt(name, paket)
            self.assertEqual(self.tab.js(f"{paket}.querySelector('.pjw-pfad').textContent"), p, name)
            self.tab.js(f"{paket}.click()")
            self.warten(FENSTER)
            self.assertIn(p, self.tab.js(f"{FENSTER}.querySelector('.pjw-pfad').textContent"), name)
            self.esc()
            self.warten(f"!{FENSTER}")


if __name__ == "__main__":
    unittest.main()
