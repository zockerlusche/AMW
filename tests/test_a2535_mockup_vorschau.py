"""A2535 (Beobachtung P1410, #41805, Korrektur #41843): die Vorschau eines Mockups in der Antwort-Karte einer Frage (Varianten-Rahmen,
06-fragen.js) schien leer – ein Sperr-Symbol. Ursache war die Bilder-Aufnahme: ihre Kopie der Sicherung hatte keine Dokument-Ablage
(neben der Datenbank), der Rahmen bekam 404 (Antwort mit X-Frame-Options DENY). Im Betrieb lädt der Rahmen; dieser Test wacht darüber
über den echten Weg (Mockup ablegen, Frage mit Variante, Seite im Browser – das Mockup meldet sich per postMessage).
Dazu (A2420): der Fragetitel nennt die A-Nummer nicht doppelt, wenn der Dokumenttitel schon mit „A…“ beginnt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import shutil
import tempfile
import unittest
from unittest import mock

from amw import db, dokumente, kern
from tests.rundgang import Rundgang

MELDET = ("<!doctype html><html><body><p>Probe-Mockup</p>"
          "<script>parent.postMessage('mockup-da', '*')</script></body></html>")


def datei(ordner, name, inhalt):
    p = os.path.join(ordner, name)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(inhalt)
    return p


class Titel(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_PROJEKT", "AMW_AGENT"):
            os.environ.pop(k, None)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC1", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)

    def frage(self, titel):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Projektweg als Baum", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "start")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "wartet", auf="Entwickler")
        dokumente.ablegen(self.con, self.pid, "CC1", datei(self.ordner, f"m{a}.html", "<html><body>x</body></html>"), titel=titel.format(a=a),
                          art="mockup", aufgabe=a)
        r = self.con.execute("SELECT kurz FROM frage WHERE aufgabe_id = ? AND status = 'offen' ORDER BY id DESC", (a,)).fetchone()
        return a, r["kurz"]

    def test_a_nummer_nicht_doppelt(self):
        a, kurz = self.frage("A{a} Mockup: Projektweg-Baum")
        self.assertEqual(kurz.count(f"A{a}"), 1, kurz)
        a, kurz = self.frage("A{a}: Projektweg-Baum")
        self.assertEqual(kurz.count(f"A{a}"), 1, kurz)

    def test_ohne_a_nummer_im_titel_wie_bisher(self):
        a, kurz = self.frage("Projektweg-Baum")
        self.assertTrue(kurz.startswith(f"A{a}: "), kurz)
        self.assertEqual(kurz.count(f"A{a}"), 1, kurz)


class Vorschau(Rundgang):
    def daten(self):
        ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ordner, True)
        kern.agent_neu(self.con, self.pid, "CC1")
        self.did = dokumente.ablegen(self.con, self.pid, "CC1", datei(ordner, "probe.html", MELDET), titel="Probe-Mockup", art="mockup")
        self.fid = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Welche Fassung nehmen wir?", [("A", "diese"), ("B", "eine andere")],
                                  "A", "weil", geprueft="keine Treffer")
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (self.fid,))
        dokumente.anhaenge_setzen(self.con, self.pid, "CC1", self.fid, [("A", ("dokument", self.did))])

    GRUPPE = "document.querySelector('#fuer-dich .fd-gruppe[data-art=frage]')"

    def test_vorschau_in_der_antwort_karte_laedt(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("fuerdich", self.GRUPPE)
            self.tab.js("window.__mockup = []; addEventListener('message', e => window.__mockup.push(e.data)); true")
            self.tab.js(f"[...{self.GRUPPE}.querySelectorAll('.fd-zeile')].find(z => z.dataset.id === 'F{self.fid}').click(); true")
            self.warten("document.querySelector('#fuer-dich .fd-frage .variante-bild iframe')", 15)
            self.warten("window.__mockup.includes('mockup-da')", 15)                                # das Mockup lief im Rahmen
            self.pruefen("a2535-vorschau", g, "hell")
