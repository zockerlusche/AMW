"""A2725 (Nachtrag A2705; Marcel 09.12. 02:08 über TL #43966, Entscheidung F5561 = A 06:10: „wartet auf Entwickler“ als Ziel streichen,
global): was auf den Menschen wartet, kommt nur über eine Frage aus der Datenbank – alle Projekte.
1. Den Grund „Entwickler“ (oder den Namen des Menschen) nimmt die AMW auf keinem Weg mehr an (wartegrund.anlegen – Befehlszeile, MCP,
   Workbench, kern.aufgabe_status); der Text nennt den Weg. „frage neu --an entwickler --aufgabe N“ mit Optionen setzt den Grund F…
   selbst (auch über den Lead).
2. Mockup-Abnahme startet aus dem Mockup-Dokument (offene Aufgabe), nicht mehr aus dem Grund.
4. „Anhalten“ in einem Projekt ohne Lead parkt, statt auf den Menschen zu warten.
5. Alte offene Gründe „Entwickler“: einmal je Projekt eine Liste an dessen Lead („Frage stellen oder parken“) – nichts umgeschrieben.
6. Projektweg: „wartet auf dich“, Knopf und Menüzahl nur bei einer offenen Frage (der Knopf öffnet sie) oder einem Eintrag, dessen
   Paket auf nichts anderes mehr wartet (SweepIt3D A2716 wartete noch auf ein Paket); online kein gefüllter Knopf, wo der Eintrag dort
   keine Knöpfe hat („am PC entscheiden“); ohne Thema „ohne Thema“ im Pfad.
Je Test zwei Projekte mit Attrappen-Daten (eins wie AMW, eins „Spiel“ wie SweepIt3D mit Nummern im Projekt); keine festen Nummern."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import unittest
from unittest import mock

from amw import (cli, db, dokumente, feinplanung, fertigquelle, grobplan, kern, nummern, planansicht, planer, themen,
                 urteil, wartegrund, workbench)
from tests import test_projektweg_seite as pws
from tests.rundgang import OnlineRundgang, Rundgang
from tests import test_k8_folgen
from tests.test_wartegrund import altfall_entwickler, frage_an_menschen

SPIEL = "Spiel"


def zweites_projekt(con):
    with db.schreiben(con):
        pid = db.einfuegen(con, "projekt", name=SPIEL, angelegt_utc=db.jetzt(), einstellungen=json.dumps({"nummern": nummern.JE_PROJEKT}))
    kern.agent_neu(con, pid, "TL", rolle="lead")
    kern.agent_neu(con, pid, "CC1")
    return pid


def urteil_bereit(con, pid):
    """Demo bis Feinplan, der erste Meilenstein läuft; ein Paket (CC1, mit Thema) ist bereit zur Abnahme (Urteil des Menschen).
    Rückgabe: {"bogen", "aid", "andere"} – andere: ein Paket desselben Meilensteins ohne Thema."""
    t = pws.demo(con, pid, "fein")
    b = con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Welt sichtbar'", (pid,)).fetchone()[0]
    feinplanung.plan_starten(con, pid, kern.ENTWICKLER, b)
    aid = con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND titel = 'Aquarium-Szene mit Kamera'", (pid,)).fetchone()[0]
    andere = con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND titel = 'Speichern und Laden'", (pid,)).fetchone()[0]
    themen.verweise_setzen(con, pid, "TL", aid, [str(t[0])])
    fertigquelle.setzen(con, pid, "TL", aid, "ja")
    urteil.bereit_melden(con, pid, "CC1", aid)
    return {"bogen": b, "aid": aid, "andere": andere}


def gruende(con, aid):
    return [g["bezug"] for g in wartegrund.offene(con, aid)]


class Grund(pws.Grund):
    def setUp(self):
        super().setUp()
        self.spiel = zweites_projekt(self.con)
        self.x = {pid: urteil_bereit(self.con, pid) for pid in (self.pid, self.spiel)}

    def dich(self, pid):
        d = workbench.daten_start(self.con, pid)
        return d, [x for s in d["pw_dich_ms"].values() for v in s.values() for x in v]


class OhneGrundEntwickler(Grund):
    """Punkt 1."""

    def test_auf_keinem_weg_mehr(self):
        for pid in (self.pid, self.spiel):
            aid = self.x[pid]["aid"]
            for auf in ("Entwickler", kern.entwickler_name(self.con, pid), f"A{self.x[pid]['andere']},Entwickler"):
                with self.assertRaises(kern.AmwFehler) as e:
                    kern.aufgabe_status(self.con, pid, "CC1", aid, "wartet", auf=auf)
                self.assertIn("Stell die Frage mit amw frage neu --an entwickler", str(e.exception), (pid, auf))
                self.assertIn(f"--aufgabe {aid}", str(e.exception))
                self.assertIn("der Wartegrund F… setzt sich dann selbst", str(e.exception))
            with self.assertRaises(kern.AmwFehler), db.schreiben(self.con):
                wartegrund.anlegen(self.con, pid, "TL", aid, "Entwickler")                   # auch direkt (MCP, Workbench …)
            self.assertNotIn("Entwickler", gruende(self.con, aid))

    def test_befehlszeile(self):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["aufgabe", "wartet", str(self.x[self.pid]["aid"]), "--auf", "Entwickler", "--von", "CC1", "--projekt", "P"])
        self.assertEqual(rc, 1)
        self.assertIn("Stell die Frage mit amw frage neu --an entwickler", aus.getvalue())

    def test_frage_setzt_den_grund_selbst(self):
        for pid in (self.pid, self.spiel):
            aid = self.x[pid]["aid"]
            fid = frage_an_menschen(self.con, pid, aid)
            self.assertIn(f"F{fid}", gruende(self.con, aid), pid)
            self.assertEqual(kern.aufgabe_status(self.con, pid, "CC1", aid, "wartet"), "wartet")   # ohne --auf: der Grund steht schon
        ueber = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Kamera fest?", [("A", "ja"), ("B", "nein")], "A", "weil",
                               geprueft="keine Treffer", aufgabe_id=self.x[self.pid]["andere"])
        self.assertEqual(self.con.execute("SELECT an FROM frage WHERE id = ?", (ueber,)).fetchone()[0], "tl")   # über den Lead
        self.assertIn(f"F{ueber}", gruende(self.con, self.x[self.pid]["andere"]))

    def test_ohne_aufgabe_kein_grund(self):
        frei = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Allgemein?", [("A", "ja"), ("B", "nein")], "A", "weil",
                              geprueft="keine Treffer")
        self.assertIsNone(self.con.execute("SELECT 1 FROM wartegrund WHERE bezug = ?", (f"F{frei}",)).fetchone())


    def test_mensch_schreibt_zur_aufgabe_erledigt_keinen_grund_mehr(self):
        """Punkt 3: das Schreiben des Menschen erledigt nichts mehr – auf ihn wartet nur eine Frage, und die erledigt seine Antwort."""
        aid = self.x[self.pid]["andere"]
        with db.schreiben(self.con):
            altfall_entwickler(self.con, self.pid, aid)
        kern.posten(self.con, self.pid, kern.ENTWICKLER, "CC1", "antwort", "So bauen", aufgabe_id=aid)
        self.assertEqual(gruende(self.con, aid), ["Entwickler"])
        fid = frage_an_menschen(self.con, self.pid, aid)
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")
        self.assertEqual(gruende(self.con, aid), [])                                            # die Antwort erledigt wie bisher


class MockupUndAnhalten(Grund):
    """Punkte 2 und 5."""

    def test_mockup_abnahme_aus_dem_dokument(self):
        for pid in (self.pid, self.spiel):
            aid = self.x[pid]["andere"]                                                         # läuft nicht, wartet auf nichts
            pfad = os.path.join(self.ordner.name, f"m{pid}.html")
            with open(pfad, "w", encoding="utf-8", newline="\n") as f:
                f.write("<p>Mockup</p>")
            dokumente.ablegen(self.con, pid, "CC1", pfad, "Speicher-Dialog", "mockup", aufgabe=aid)
            f = self.con.execute("SELECT id, kurz FROM frage WHERE projekt_id = ? AND aufgabe_id = ? AND von = 'AMW'", (pid, aid)).fetchone()
            self.assertIsNotNone(f, pid)
            self.assertIn("Mockup „Speicher-Dialog“", f["kurz"])
            self.assertIn(f"F{f['id']}", gruende(self.con, aid), pid)

    def test_altfaelle_einmal_je_projekt_an_den_lead(self):
        for pid in (self.pid, self.spiel):
            with db.schreiben(self.con):
                altfall_entwickler(self.con, pid, self.x[pid]["andere"])
                self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (self.x[pid]["andere"],))
        wartegrund.leerlauf(self.con)
        wartegrund.leerlauf(self.con)                                                           # zweite Runde: nicht noch einmal
        for pid in (self.pid, self.spiel):
            post = [n for n in kern.offene(self.con, pid, "TL") if "gibt es nicht mehr" in n["kurz"]]
            self.assertEqual(len(post), 1, pid)
            text = self.con.execute("SELECT text FROM nachricht WHERE id = ?", (post[0]["id"],)).fetchone()[0]
            self.assertIn(f"A{self.x[pid]['andere']}", text)
            self.assertIn("amw aufgabe parken", text)
            self.assertEqual(gruende(self.con, self.x[pid]["andere"]), ["Entwickler"], pid)   # nichts umgeschrieben


class AnhaltenOhneLead(test_k8_folgen.K8):
    """Punkt 4: ohne Lead parkt „anhalten“ die nicht begonnenen Pakete, statt sie auf den Menschen warten zu lassen."""

    def test_ohne_lead_geparkt(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET rolle = NULL WHERE projekt_id = ? AND kennung = 'TL'", (self.pid,))
        self.assertIsNone(kern.lead(self.con, self.pid))
        themen.pflegen(self.con, self.pid, "CC1", self.th, "Neu.")
        weg = planansicht.anhalten(self.con, self.pid, kern.ENTWICKLER, self.th, self.m)
        self.assertIn(self.offen, weg)
        a = self.con.execute("SELECT status, einstufung FROM aufgabe WHERE id = ?", (self.offen,)).fetchone()
        self.assertEqual(a["einstufung"], "geparkt")
        self.assertNotIn("Entwickler", gruende(self.con, self.offen))


class NurEchteEntscheidung(Grund):
    """Punkt 6 (Daten)."""

    def test_urteil_zaehlt_erst_wenn_das_paket_auf_nichts_anderes_wartet(self):
        for pid in (self.pid, self.spiel):
            x = self.x[pid]
            d, dinge = self.dich(pid)
            self.assertIn(f"A{x['aid']}", dinge, pid)                                      # das Urteil allein: echte Abnahme mit Knöpfen
            vorher = d["zaehler"]["projektweg"]
            kern.aufgabe_status(self.con, pid, "CC1", x["aid"], "wartet", auf=f"A{x['andere']}")   # wie A2716 → A2724
            d, dinge = self.dich(pid)
            self.assertNotIn(f"A{x['aid']}", dinge, pid)
            self.assertEqual(d["zaehler"]["projektweg"], vorher - 1, pid)                  # Zahl und Markierung aus einer Quelle
            self.assertEqual(sum(d["pw_dich"].values()), d["zaehler"]["projektweg"], pid)
            kern.aufgabe_status(self.con, pid, "CC1", x["aid"], "wartet", erledigt=f"A{x['andere']}")
            self.assertIn(f"A{x['aid']}", self.dich(pid)[1], pid)

    def test_frage_dahinter_der_knopf_oeffnet_sie(self):
        for pid in (self.pid, self.spiel):
            x = self.x[pid]
            fid = frage_an_menschen(self.con, pid, x["aid"])
            d, dinge = self.dich(pid)
            self.assertIn(f"A{x['aid']}", dinge, pid)
            self.assertEqual(d["pw_frage"], {f"A{x['aid']}": fid}, pid)

    def test_alter_grund_entwickler_zaehlt_nicht(self):
        for pid in (self.pid, self.spiel):
            x = self.x[pid]
            with db.schreiben(self.con):
                altfall_entwickler(self.con, pid, x["aid"])
            self.assertNotIn(f"A{x['aid']}", self.dich(pid)[1], pid)


FENSTER = "document.querySelector('#pjw-fenster')"


def starter(test):
    kern.agent_neu(test.con, test.pid, "CC1")
    for ziel in (grobplan, planer):
        p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
        p.start()
        test.addCleanup(p.stop)


class Seite(Rundgang):
    def daten(self):
        starter(self)
        self.spiel = zweites_projekt(self.con)
        self.x = {pid: urteil_bereit(self.con, pid) for pid in (self.pid, self.spiel)}
        self.fid = frage_an_menschen(self.con, self.pid, self.x[self.pid]["aid"], kurz="Kamera frei drehbar?")   # erstes: Frage dahinter
        kern.aufgabe_status(self.con, self.spiel, "CC1", self.x[self.spiel]["aid"], "wartet",
                            auf=f"A{self.x[self.spiel]['andere']}")                         # Spiel: wartet noch auf ein Paket (A2716)

    def projekt(self, name, bereit):
        self.oeffnen("start", "true")
        self.tab.js(f"localStorage.setItem('amw-projekt', {json.dumps(name)}); true")
        self.oeffnen("projektweg", bereit)

    def name(self):
        return self.con.execute("SELECT name FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]

    def test_frage_dahinter_entscheiden_oeffnet_sie(self):
        x = self.x[self.pid]
        zeile = f"document.querySelector('.pjw-ums[data-bogen=\"{x['bogen']}\"]')"
        for g in ("pc", "handy"):
            self.groesse(g)
            self.projekt(self.name(), f"{zeile} && {zeile}.querySelector('.pjw-entscheidung')")
            self.assertIn("wartet auf dich (1)", self.tab.js(f"{zeile}.querySelector('.pjw-ums-kopf').innerText"), g)
            self.tab.js(f"{zeile}.querySelector('.pjw-entscheidung button.option.haupt').click()")
            self.warten("document.querySelector('.dialog-hg') && document.querySelector('.dialog-hg').textContent.includes('Kamera frei drehbar')")
            self.assertGreaterEqual(self.tab.js("document.querySelectorAll('.dialog-hg .option').length"), 2, g)   # Optionen der Frage
            self.esc()
            self.warten("!document.querySelector('.dialog-hg')")

    def test_wartet_noch_auf_ein_paket_keine_entscheidung_und_ohne_thema_im_pfad(self):
        x = self.x[self.spiel]
        paket = f"document.querySelector('.pjw-paket[data-paket=\"{x['aid']}\"]')"
        for g in ("pc", "handy"):
            self.groesse(g)
            self.projekt(SPIEL, paket)
            self.assertFalse(self.tab.js("!!document.querySelector('.pjw-entscheidung')"), g)
            self.assertNotIn("wartet auf dich", self.tab.js("document.querySelector('.pjw-ums-liste').innerText"), g)
            andere = f"document.querySelector('.pjw-paket[data-paket=\"{x['andere']}\"] .pjw-pfad')"
            self.assertIn(" › ohne Thema › ", self.tab.js(f"{andere}.textContent"), g)
        self.tab.js(f"document.querySelector('.pjw-paket[data-paket=\"{x['andere']}\"]').click()")
        self.warten(FENSTER)
        self.assertIn(" › ohne Thema › ", self.tab.js(f"{FENSTER}.querySelector('.pjw-pfad').textContent"))   # auch im Seitenfenster


class SeiteOnline(OnlineRundgang):
    """Online hat die Urteil-Zeile keine Knöpfe („nur am PC“) – dann auch kein gefüllter „Entscheiden“-Knopf (TL #43974)."""

    def daten(self):
        starter(self)
        self.x = urteil_bereit(self.con, self.pid)

    def test_am_pc_entscheiden_statt_knopf(self):
        self.oeffnen("start")
        self.tab.js("void zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-entscheidung')", 20)
        self.assertEqual(self.tab.js("document.querySelector('.pjw-entscheidung .pjw-am-pc').textContent"), "am PC entscheiden")
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-entscheidung button.option.haupt')"))


if __name__ == "__main__":
    unittest.main()
