"""A2927 (TH200 J1): Alle Schreibstellen des Meilenstein-Status laufen über den Sollwert (planung.bogen_soll, A2926). Ein Aufrufer
nennt nur noch seine Entscheidung (Plan-Ja → aktiv, Abnahme → fertig, verwerfen, zurückstellen); sie steht im Verlauf
(plan_ereignis bogen_status). Gespeichert wird, was die Sollwert-Funktion daraus und aus den Arbeitsgängen ergibt. Keine Stelle
schreibt bogen.status selbst – außer dem einen Schreiber in amw/planung.py."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import os
import re

from amw import db, kern, planansicht, planung
from tests.test_leitstand_daten import Grund

AMW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw")


class Schreiber(Grund):
    def bid(self, **kw):
        return planung.bogen_neu(self.con, self.pid, "TL", "Kern", ziel="Z", abnahme="Vorführung", **kw)

    def gespeichert(self, bid):
        return planung.bogen_zeile(self.con, self.pid, bid)["status"]

    def entscheidungen(self, bid):
        return [t for (t,) in self.con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_status' ORDER BY id",
                                               (bid,))]

    def test_gespeichert_wird_der_sollwert_nicht_der_uebergebene_wert(self):
        """Entscheidung „geplant“, aber ein Arbeitsgang läuft schon: der Sollwert ist aktiv – das wird gespeichert."""
        bid = self.bid()
        aid = self.paket("läuft schon", bogen=bid)
        self.setzen(aid, status="laeuft", begonnen_utc=db.jetzt())
        r = planung.bogen_status(self.con, self.pid, "TL", bid, "geplant") or {}
        self.assertEqual(self.gespeichert(bid), "aktiv")
        self.assertEqual(self.gespeichert(bid), planung.bogen_soll(self.con, bid)[0])
        self.assertEqual((r["entscheidung"], r["status"]), ("geplant", "aktiv"))
        self.assertIn("begonnen", r["grund"])
        self.assertEqual(self.entscheidungen(bid)[-1], "geplant → geplant")              # die Entscheidung steht im Verlauf

    def test_entscheidungen_der_aufrufer_landen_als_sollwert(self):
        bid = self.bid(zieldatum="2027-03-01")
        for entscheidung, erwartet in (("aktiv", "aktiv"), ("zurueckgestellt", "zurueckgestellt"), ("aktiv", "aktiv"),
                                       ("verworfen", "verworfen")):
            with self.subTest(entscheidung=entscheidung):
                r = planung.bogen_status(self.con, self.pid, "TL", bid, entscheidung) or {}
                self.assertEqual((r["status"], self.gespeichert(bid)), (erwartet, erwartet))
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["baseline_datum"], "2027-03-01")   # beim Aktivieren eingefroren

    def test_fertig_setzt_fertig_utc_und_zuruecknehmen_leert_es(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "fertig", erzwingen=True)
        b = planung.bogen_zeile(self.con, self.pid, bid)
        self.assertEqual(b["status"], "fertig")
        self.assertTrue(b["fertig_utc"])
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, bid, "Knopf fehlt")
        b = planung.bogen_zeile(self.con, self.pid, bid)
        self.assertEqual((b["status"], b["fertig_utc"]), ("aktiv", None))
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE bogen_id = ? AND art = ?",
                                          (bid, planung.ABGLEICH)).fetchone()[0], 0)    # eine Entscheidung, keine Korrektur

    def test_pruefungen_bleiben(self):
        bid = self.bid()
        self.paket("offen", bogen=bid)
        with self.assertRaisesRegex(kern.AmwFehler, "offenes Paket"):
            planung.bogen_status(self.con, self.pid, "TL", bid, "fertig")
        with self.assertRaises(kern.AmwFehler):
            planung.bogen_status(self.con, self.pid, "TL", bid, "laeuft")
        self.assertEqual(self.gespeichert(bid), "geplant")
        self.assertEqual(self.entscheidungen(bid), [])


class Parken(Schreiber):
    """P1962 / #47600 (2), KR28: Parken ist die Entscheidung „zurückgestellt“ – es schreibt den Sollwert, und die Park-Anzeige
    (parken.geparkte_boegen, projektweg_seite.zurueckgestellt) liest den gespeicherten Status, keine eigenen Ereignisse mehr."""

    def test_parken_speichert_zurueckgestellt_und_aufnehmen_den_sollwert(self):
        from amw import parken
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        parken.bogen_parken(self.con, self.pid, "TL", bid, "bis nach M17")
        self.assertEqual(self.gespeichert(bid), "zurueckgestellt")
        g = parken.geparkte_boegen(self.con, self.pid)[bid]
        self.assertEqual((g["grund"], g["von"]), ("bis nach M17", "TL"))
        parken.bogen_parken(self.con, self.pid, "TL", bid, an=False)
        self.assertEqual(self.gespeichert(bid), "aktiv")
        self.assertNotIn(bid, parken.geparkte_boegen(self.con, self.pid))

    def test_anzeige_liest_den_gespeicherten_status(self):
        from amw import parken, projektweg_seite
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "zurueckgestellt")          # Entscheidung ohne Park-Ereignis
        self.assertEqual(parken.geparkte_boegen(self.con, self.pid)[bid]["von"], "TL")
        self.assertEqual([x["id"] for x in projektweg_seite.zurueckgestellt(self.con, self.pid)["grob"]], [bid])
        anderer = self.bid()
        with db.schreiben(self.con):                                                    # nur ein Ereignis, Status nicht zurückgestellt
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="TL", art=parken.BOGEN,
                         bogen_id=anderer, text='{"an": true, "grund": "alt"}')
        self.assertNotIn(anderer, parken.geparkte_boegen(self.con, self.pid))
        self.assertNotIn(anderer, [x["id"] for x in projektweg_seite.zurueckgestellt(self.con, self.pid)["grob"]])

    def test_kein_zweiter_weg_ueber_die_ereignisse(self):
        from amw import parken
        self.assertNotIn("_juengste(", inspect.getsource(parken.geparkte_boegen))
        self.assertIn("zurueckgestellt", inspect.getsource(parken.geparkte_boegen))


class Quelltext(Grund):
    """Keine zweite Schreibstelle: bogen.status schreibt nur _soll_setzen in planung.py; die Aufrufer rufen bogen_status."""

    def test_nur_ein_schreiber_fuer_bogen_status(self):
        stellen = []
        for name in sorted(os.listdir(AMW)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(AMW, name), encoding="utf-8") as f:
                quelle = f.read()
            for m in re.finditer(r"UPDATE bogen SET ([^\"]*)", quelle):
                if "status" in m.group(1) or "{" in m.group(1):
                    stellen.append(name)
        self.assertEqual(sorted(set(stellen)), ["planung.py"])
        writer = inspect.getsource(planung._soll_setzen)
        self.assertIn("UPDATE bogen SET", writer)
        for f in (planung.bogen_status, planung._soll_schreiben, planansicht.abnahme_zuruecknehmen):
            with self.subTest(f=f.__name__):
                self.assertNotIn("UPDATE bogen", inspect.getsource(f))

    def test_aufrufer_gehen_ueber_den_zentralen_schreiber(self):
        for name in ("cli.py", "aktionen.py", "reihenfolge.py", "planautomatik.py", "planansicht.py", "projektweg_seite.py"):
            with open(os.path.join(AMW, name), encoding="utf-8") as f:
                quelle = f.read()
            with self.subTest(datei=name):
                self.assertIn("planung.bogen_status(", quelle)
                self.assertNotRegex(quelle, r"UPDATE bogen SET[^\"]*status")
