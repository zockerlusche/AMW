"""A2033 (TH164 F2, Kleinprobe D1516 v3): die Seite „Projektweg“ – fünf Schritte (A2408: als ein Baum, aufklappbar), Ansicht je
Schritt, Verlauf (A2408: hinten im Seitenfenster),
Seitenfenster mit Hinweis an den Planer (Esc schließt), Fortschritt eines laufenden Planers als Überlagerung. Die Daten kommen
aus projektweg_seite.daten (nichts im Browser gespeichert), die Handlungen über /api/projektweg/… bzw. die vorhandenen Wege.
Rundgang PC/Handy hell/dunkel (Bilder für die Prüfbitte über AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import aktionen, arbeitspaket, db, feinplanung, grobplan, kern, planer_fortschritt, planhinweis, planung, projektweg, projektweg_seite, themen
from tests import mit_thema
from tests.rundgang import Rundgang

THEMEN = (("Aquarium-Ansicht der Welt", "Die Welt liegt wie ein Aquarium vor dir; Kamera frei drehbar."),
          ("Bewohner mit lokaler KI", "Jeder Bewohner denkt mit einem kleinen Modell auf deinem Rechner."),
          ("Speichern und Laden", "Die Welt bleibt erhalten, auch nach einem Neustart."),
          ("Spieler greift ein", "Du stellst Dinge ins Aquarium oder nimmst sie heraus."))


def grobplan_entwurf(t, zweite=False):
    """Ein gültiges Planer-Ergebnis über die vier Themen; Fassung 2 zieht M3 vor (gleichzeitig mit M2)."""
    th = [f"TH{x}" for x in t]
    return {"befunde": [{"art": "zu_gross", "themen": [th[1]], "text": "Grundverhalten und Gedächtnis sind zwei Stücke.",
                         "vorschlag": "Grundverhalten in M2, Gedächtnis später"},
                        {"art": "abdeckung", "themen": th, "text": "4 von 4 Themen in mindestens einem Meilenstein.", "vorschlag": None}],
            "fragen": [] if zweite else [{"frage": "Wie viele Bewohner sollen flüssig laufen?", "optionen": {"A": "10", "B": "20"},
                                          "empfehlung": "A", "grund": "reicht und läuft auf einem normalen PC", "themen": [th[1]]}],
            "meilensteine": [
                {"schluessel": "M1", "titel": "Welt sichtbar", "ziel": f"{th[0]} startet und {th[2]} speichert", "themen": [th[0], th[2]],
                 "fertig_wenn": "das Aquarium startet, sieht nach Stil aus und speichert", "endet_mit": "vorfuehrung", "nach": [],
                 "gleichzeitig": [], "aufwand": "M", "tage": 1, "usd": 28},
                {"schluessel": "M2", "titel": "Ein Bewohner lebt", "ziel": f"{th[1]} über einen Tag", "themen": [th[1]],
                 "fertig_wenn": "ein Bewohner erfüllt seine Bedürfnisse über einen Tag", "endet_mit": "vorfuehrung", "nach": ["M1"],
                 "gleichzeitig": [], "aufwand": "L", "tage": 3, "usd": 70},
                {"schluessel": "M3", "titel": "Spieler greift ein", "ziel": f"{th[3]}", "themen": [th[3]],
                 "fertig_wenn": "du stellst etwas ins Aquarium und die Bewohner reagieren", "endet_mit": "vorfuehrung",
                 "nach": ["M1"] if zweite else ["M2"], "gleichzeitig": ["M2"] if zweite else [], "aufwand": "M", "tage": 2, "usd": 40}],
            "grund": "erst die Welt, dann ein Bewohner" + ("; M3 gleichzeitig mit M2" if zweite else "")}


def demo(con, pid, bis="grob2"):
    """Beispielprojekt bis zu einem Stand: konzept (Themen frei) · grob1 · grob2 (mit Hinweis) · fein (Grobplan-Ja, Pakete in M1)."""
    t = []
    for name, text in THEMEN:
        tid = themen.neu(con, pid, "TL", name, pfleger="CC1")
        themen.pflegen(con, pid, "CC1", tid, text)
        themen.freigeben(con, pid, kern.ENTWICKLER, tid)
        t.append(tid)
    if bis == "konzept":
        return t
    grobplan.abschliessen(con, pid, kern.ENTWICKLER)
    grobplan.entwurf_eintragen(con, pid, 1, json.dumps(grobplan_entwurf(t)), modell="opus", usd=1.2)
    if bis == "grob1":
        return t
    from amw import planhinweis
    planhinweis.hinweis(con, pid, kern.ENTWICKLER, "grob", "M3 früher – ich will schnell selbst eingreifen können.", "M3")
    grobplan.anstossen(con, pid, von=kern.ENTWICKLER)
    grobplan.entwurf_eintragen(con, pid, 2, json.dumps(grobplan_entwurf(t, zweite=True)), modell="opus", usd=0.6)
    if bis == "grob2":
        return t
    grobplan.annehmen(con, pid, kern.ENTWICKLER, 2)
    m1 = con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Welt sichtbar'", (pid,)).fetchone()[0]
    ids = {}
    for key, titel, nach, p in (("p1", "Projekt anlegen, Godot-Gerüst", [], False), ("p2", "Aquarium-Szene mit Kamera", ["p1"], False),
                                ("p3", "Farben und Schrift nach Stil", ["p1"], True), ("p4", "Speichern und Laden", ["p1"], False),
                                ("p5", "Tests für Speichern", ["p4"], True)):
        aid = planung.schritt_setzen(con, pid, "TL", titel=titel, nach=[ids[x] for x in nach] or None, bogen_id=m1, groesse="S",
                                     art="mechanisch" if p else "oberflaeche", agent=None if p else "CC1")
        if p:
            arbeitspaket.setzen(con, pid, "TL", aid, art="p", modell="sonnet")
        ids[key] = aid
    if bis == "fein":
        return t
    from amw import feinplanung, planautomatik, abschluss
    feinplanung.plan_starten(con, pid, kern.ENTWICKLER, m1)
    for aid in ids.values():
        with db.schreiben(con):                                              # Umsetzung im Zeitraffer: alle Pakete fertig
            con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (db.jetzt(), aid))
    kern.projekt_einstellen(con, pid, "TL", plan_automatik="an")
    if bis == "abschluss-ohne":                                              # bereit wie vor A2029: ohne Prüf-Ergebnis
        kern.projekt_einstellen(con, pid, "TL", plan_automatik="an")
        with mock.patch.object(abschluss, "vor_bereit", return_value="melden"):
            planautomatik.meilenstein_projekt(con, pid)
        return t
    from amw import abschlusslage                                            # A2082: das Ergebnis gilt nur für den geprüften Stand
    stand = abschlusslage.stand(con, con.execute("SELECT * FROM bogen WHERE id = ?", (m1,)).fetchone())
    with db.schreiben(con):                                                  # Ergebnis des Prüfers, wie abschluss.eintragen es schreibt
        abschluss._ereignis(con, pid, abschluss.ERGEBNIS, bogen=m1, stand=stand, test={"befehl": "godot --headless -s tests/alle.gd", "lauf": 7, "rc": 0},
                            themen=[{"thema": f"TH{t[0]}", "erfuellt": True, "beleg": "Aquarium-Szene mit Kamera"},
                                    {"thema": f"TH{t[2]}", "erfuellt": True, "beleg": "Speichern und Laden"}],
                            ziel={"erfuellt": True, "zustand": "erfuellt", "beleg": "Aquarium läuft und speichert"},                            # A2098
                            vorfuehrung=["Aquarium starten", "Welt speichern", "neu laden – alles ist noch da"], ok=True, angelegt={},
                            belege={"zweig": "main", "sha": "c" * 40, "pakete": []})         # A2088: mit geprüften Belegen
    with mock.patch.object(abschluss, "vor_bereit", return_value="melden"):  # Gesamttest und Prüfer: hier schon durch
        planautomatik.meilenstein_projekt(con, pid)
    return t


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel, name in ((grobplan, "STARTER"), (feinplanung, "STARTER")):     # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, name, lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)

    def daten(self):
        return projektweg_seite.daten(self.con, self.pid)


class Daten(Grund):
    def test_grobplan_mit_fassungen_aenderungen_und_hinweis(self):
        demo(self.con, self.pid, "grob2")
        d = self.daten()
        self.assertEqual(d["dran"], "grob")
        self.assertEqual([s["schritt"] for s in d["schritte"]], ["konzept", "grob", "fein", "umsetzung", "abschluss"])
        self.assertTrue(d["schritte"][1]["bei_dir"])                         # der Mensch gibt den Grobplan frei
        g = d["grob"]
        self.assertEqual([f["fassung"] for f in g["fassungen"]], [1, 2])
        self.assertIsNone(g["fassungen"][0]["aenderung"])
        self.assertEqual(g["fassungen"][1]["aenderung"]["geaendert"], [{"titel": "Spieler greift ein", "felder": ["nach", "gleichzeitig"]}])
        self.assertEqual(len(g["fassungen"][0]["fragen"]), 1)
        self.assertEqual([h["bezug"] for h in g["hinweise"]], ["M3"])
        self.assertFalse(g["hinweise"][0]["offen"])                          # Fassung 2 kam danach
        self.assertEqual(d["konzept"]["n"], 4)
        self.assertTrue(any("Grobplan" in e["text"] or "Konzept" in e["text"] for e in d["verlauf"]))

    def test_feinplan_in_stufen_mit_wer(self):
        demo(self.con, self.pid, "fein")
        d = self.daten()
        self.assertEqual(d["dran"], "fein")
        m = d["fein"]["meilensteine"][0]
        self.assertEqual(m["titel"], "Welt sichtbar")
        self.assertFalse(m["frei"])
        st = {p["titel"]: (p["stufe"], p["wer"]) for p in m["pakete"]}
        self.assertEqual(st["Projekt anlegen, Godot-Gerüst"], (1, "Fenster · CC1"))
        self.assertEqual(st["Farben und Schrift nach Stil"], (2, "Headless · Sonnet"))   # TL #31722: Wörter, nicht „-p sonnet“
        self.assertEqual(st["Tests für Speichern"][0], 3)
        self.assertTrue(d["schritte"][2]["bei_dir"])
        self.assertEqual(d["grob"]["angenommen"]["fassung"], 2)

    def test_laufender_planer_und_frage_vom_lead(self):
        demo(self.con, self.pid, "fein")
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung="Feinplaner", status="laeuft",
                               angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        planer_fortschritt.melden(self.con, self.pid, lid, art="feinplaner", modell="opus", was="Thema 1 von 2", nr=1, gesamt=2)
        aid = self.con.execute("SELECT id FROM aufgabe WHERE titel = 'Speichern und Laden'").fetchone()[0]
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Speichern als Textdatei oder binär?", [("A", "Textdatei"), ("B", "binär")],
                       empfehlung="A", grund="lesbar, bei 10 Bewohnern egal", aufgabe_id=aid, pruefen=False)
        d = self.daten()
        self.assertEqual([x["art"] for x in d["laeufe"]], ["feinplaner"])
        f = d["fragen"][0]
        self.assertEqual((f["paket"], f["vom_lead"]), ("Speichern und Laden", True))

    def test_handlungen_am_pc_und_nicht_online(self):
        t = demo(self.con, self.pid, "konzept")
        self.assertTrue(self.daten()["schritte"][0]["zustand"] == "erledigt" or self.daten()["konzept"]["zu"])
        r = aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/konzept-abschliessen", {})
        self.assertTrue(r["abgeschlossen"])
        grobplan.entwurf_eintragen(self.con, self.pid, 1, json.dumps(grobplan_entwurf(t)), modell="opus", usd=1.0)
        from amw import benutzer                                                        # A2224: online nur ein System-Admin
        name = self.con.execute("SELECT name FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        benutzer.neu(self.con, kern.ENTWICKLER, "bert", "bearbeiter", projekte=[name])
        with self.assertRaisesRegex(aktionen.Ungueltig, "Nicht erlaubt"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/grob-freigeben", {"fassung": 1, "_benutzer": "bert"}, kanal="netz")
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/hinweis", {"plan": "grob", "zu": "M2", "text": "M2 kleiner schneiden"})
        self.assertEqual([h["text"] for h in self.daten()["grob"]["hinweise"] if h["offen"]], ["M2 kleiner schneiden"])
        with mock.patch.object(grobplan, "anstossen", return_value="Grob-Planer angestoßen") as an:
            r = aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/ueberarbeiten", {"plan": "grob", "text": "und M3 später"})
        self.assertEqual(r["text"], "Grob-Planer angestoßen")
        an.assert_called_once()
        with self.assertRaisesRegex(aktionen.Ungueltig, "Text fehlt"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/hinweis", {"plan": "grob", "text": " "})
        fr = grobplan.offen(self.con, self.pid, 1)
        self.assertTrue(fr)                                                                  # die Demo hat eine Frage des Planers
        with self.assertRaisesRegex(aktionen.Ungueltig, "unter „Fragen“ beantworten"):     # A2936: nur offene Fragen sperren, auch am Server
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/grob-freigeben", {"fassung": 1})
        for i in fr:
            opt = next(iter((grobplan.entwurf(self.con, self.pid, 1) or {})["entwurf"]["fragen"][i]["optionen"]))
            grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, i, opt)
        self.assertEqual(grobplan.offen(self.con, self.pid, 1), [])
        r = aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/grob-freigeben", {"fassung": 1})
        self.assertTrue(r["angenommen"])
        self.assertEqual(self.daten()["dran"], "fein")
        with self.assertRaises(LookupError):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/gibtesnicht", {})


class FeinFehler(Grund):
    def test_jede_art_hat_texte_in_beiden_sprachen(self):
        from amw import planfunde, workbench
        arten = {a for _, a in planfunde._ARTEN} | {"sonst"}
        for sp in ("de", "en"):
            self.assertEqual([a for a in arten if "pjw_fx_" + a not in workbench.texte(sp)], [])

    def test_abgelehnter_feinplan_ist_sichtbar(self):
        """A2056: passt der Feinplan nicht (z. B. gesperrte Bereiche), legt die AMW nichts an – die Seite zeigt den Grund statt
        „Noch kein Feinplan“, und „Überarbeiten lassen“ plant mit Hinweis neu."""
        from amw import feinplanung
        demo(self.con, self.pid, "grob2")
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 2)
        m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        feinplanung.entwurf_eintragen(self.con, self.pid, [m1], 1, None, modell="sonnet", usd=0.07,
                                      fehler="Paket P1: Bereiche enthalten gesperrte Pfade (tests/x.py)")
        m = self.daten()["fein"]["meilensteine"][0]
        self.assertEqual((m["bogen"], m["pakete"], m["fassung"]), (m1, [], 1))
        self.assertIn("gesperrte Pfade", " ".join(m["fehler"]))

    def test_leiste_wartet_auf_dich_und_menschensprache(self):
        """A2076 (5), B2938: zuerst klärt es der Lead (Leiste ohne „wartet auf dich“), ohne Lead der Mensch; Gründe ohne „Sperre Bash(…)“."""
        from amw import feinplanung, planfunde
        demo(self.con, self.pid, "grob2")
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 2)
        m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        thema = feinplanung.themen_der(self.con, self.pid, self.con.execute("SELECT * FROM bogen WHERE id = ?", (m1,)).fetchone())[0]
        plan = {"pakete": [{"schluessel": "P1", "meilenstein": "M1", "thema": f"TH{thema}", "titel": "Gerüst", "auftrag": "Gerüst anlegen.",
                            "groesse": "S", "art": "mechanisch", "ausfuehrung": "p", "fertig_quelle": "commit", "bereiche": "welt.gd",
                            "abnahme_befehl": "python -c \"import welt\""}]}
        feinplanung.entwurf_eintragen(self.con, self.pid, [m1], 1, plan, modell="sonnet", usd=0.07)
        d = self.daten()
        m = d["fein"]["meilensteine"][0]
        self.assertIn({"art": "sperre", "x": {}}, m["gruende"])
        self.assertNotIn("Bash(", " ".join(planfunde.saetze(self.con, self.pid, m["fehler"])))
        fein = next(s for s in d["schritte"] if s["schritt"] == "fein")
        self.assertEqual((fein["zustand"], fein["wer"], fein["bei_dir"]), ("dran", ["TL"], False))
        with mock.patch.object(kern, "lead", return_value=None):
            fein = next(s for s in self.daten()["schritte"] if s["schritt"] == "fein")
            self.assertEqual((fein["zustand"], fein["bei_dir"]), ("dran", True))


def bestand(con, pid):
    """Projekt mit Bestand (A2061): Themen frei, alte Meilensteine mit Paketen – einer läuft, einer fertig –, kein Grobplan."""
    t = demo(con, pid, "konzept")
    alt = mit_thema.bogen_neu(con, pid, "TL", "Altbestand fertig")
    neu = mit_thema.bogen_neu(con, pid, "TL", "Laufender Bestand")
    for bid, n, status in ((alt, 2, "fertig"), (neu, 3, "laeuft")):
        for i in range(n):
            aid = planung.schritt_setzen(con, pid, "TL", titel=f"Paket {bid}-{i}", bogen_id=bid, groesse="S", art="mechanisch", agent="CC1")
            if status == "fertig" or i == 0:
                with db.schreiben(con):
                    con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (db.jetzt(), aid))
    with db.schreiben(con):
        con.execute("UPDATE bogen SET status = 'fertig' WHERE id = ?", (alt,))
        con.execute("UPDATE bogen SET status = 'aktiv' WHERE id = ?", (neu,))
    return t, alt, neu


class Bestand(Grund):
    def test_bestand_ohne_grobplan(self):
        """A2061 (Marcel 24.11.): bei Bestand kein „Konzept abschließen“ (A2030 legte alles neu an), Grob zeigt den Bestand, ein
        laufender Meilenstein ohne Plan-Ja ist Umsetzung und nicht „Feinplan wartet auf dich“."""
        _, alt, neu = bestand(self.con, self.pid)
        d = self.daten()
        self.assertEqual(d["konzept"]["bestand"], 2)
        self.assertEqual([(b["bogen"], b["status"], b["pakete"], b["fertig"]) for b in d["grob"]["bestand"]], [(neu, "aktiv", 3, 1), (alt, "fertig", 2, 2)])
        self.assertEqual([m["bogen"] for m in d["umsetzung"]["meilensteine"]], [neu])
        demo2 = projektweg_seite.bestand(self.con, self.pid)
        self.assertEqual(len(demo2), 2)

    def test_neues_projekt_ohne_bestand(self):
        demo(self.con, self.pid, "grob2")
        self.assertEqual((self.daten()["konzept"]["bestand"], self.daten()["grob"]["bestand"]), (0, []))


class KartenUndVerlauf(Grund):

    def test_verlauf_je_schritt_in_menschensprache(self):
        """A2063: jeder Eintrag hat einen Schritt; TH-Nummern werden zum Thema mit Namen, interne Kürzel fallen weg, Langes auf Klick."""
        t = demo(self.con, self.pid, "grob2")
        v = self.daten()["verlauf"]
        schritte = {e["art"]: e["schritt"] for e in v}
        self.assertEqual((schritte["thema_freigegeben"], schritte["grobplan_entwurf"], schritte["konzept_abschluss"]), ("konzept", "grob", "konzept"))
        frei = next(e for e in v if e["art"] == "thema_freigegeben")
        self.assertTrue(frei["zeile"].startswith("Thema „"), frei["zeile"])
        self.assertNotIn(f"TH{t[0]} ", frei["zeile"])
        x = projektweg_seite.verlauf_lesbar([{"art": "protokoll", "rolle": "agent", "text": "P4 fertig – siehe #31234 " + "lang " * 60}], {})[0]
        self.assertEqual(x["schritt"], "umsetzung")
        self.assertNotIn("P4", x["zeile"])
        self.assertNotIn("#31234", x["zeile"])
        self.assertTrue(x["zeile"].endswith("…") and x["lang"])
        self.assertEqual(projektweg_seite.verlauf_lesbar([{"art": "plan_hinweis", "rolle": "mensch", "text": "Hinweis an den Planer – Grobplan: mehr"}], {})[0]["schritt"], "grob")
        self.assertEqual(projektweg_seite.verlauf_lesbar([{"art": "meilenstein_frei", "rolle": "mensch", "text": "M3: Abschluss freigegeben"}], {})[0]["schritt"], "abschluss")


class Ausloeser(Grund):
    """A2078: wer einen Lauf ausgelöst hat – das Fenster nur beim eigenen Klick auf der Seite."""
    def setUp(self):
        super().setUp()
        from amw import abschluss, feinplanung, gegenlesen, schalter
        u = mock.patch.dict(os.environ)
        u.start()
        self.addCleanup(u.stop)
        os.environ["AMW_GEGENLESEN_AUS"] = "1"                                             # nur ein Test lässt gegenlesen
        os.environ.pop("AMW_PLANER_AUS", None)
        for ziel in (gegenlesen, feinplanung, abschluss):
            m = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            m.start()
            self.addCleanup(m.stop)
        with db.schreiben(self.con):
            schalter._setzen(self.con, self.pid, "an")

    def an(self, art):
        return [json.loads(r[0]) for r in self.con.execute("SELECT text FROM plan_ereignis WHERE art = ? ORDER BY id", (art,))]

    def lauf(self):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="x", status="laeuft", angemeldet_utc=db.jetzt(), start_utc=db.jetzt())

    def test_gegenleser_eines_agenten(self):
        os.environ.pop("AMW_GEGENLESEN_AUS")
        tid = themen.neu(self.con, self.pid, "TL", "Neu", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", tid, "Ein Text.")
        e = self.an("thema_gegenlesen")[-1]
        self.assertEqual((e["ausloeser"], e.get("anlass")), ("CC1", None))

    def test_klick_auf_der_seite_und_kein_klick_danach(self):
        demo(self.con, self.pid, "konzept")
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/konzept-abschliessen", {})
        e = self.an("grobplan_angestossen")[-1]
        self.assertEqual((e["ausloeser"], e["anlass"], e["prozess"]), (kern.ENTWICKLER, "klick", 4711))   # bleibt auch nach dem Start stehen
        self.assertIsNone(planer_fortschritt.KLICK.get())
        grobplan.entwurf_eintragen(self.con, self.pid, 1, None, fehler="x")
        grobplan.anstossen(self.con, self.pid, von="TL")
        e = self.an("grobplan_angestossen")[-1]
        self.assertEqual((e["ausloeser"], e.get("anlass")), ("TL", None))

    def test_themen_ja_ist_eine_folge_kein_fenster(self):
        t = demo(self.con, self.pid, "fein")
        themen.pflegen(self.con, self.pid, "CC1", t[2], "Neue Fassung.")
        aktionen.ausfuehren(self.con, self.pid, "/api/thema/freigeben", {"thema": t[2]})
        self.assertEqual(self.an("thema_planer"), [])                                     # A2950: kein Planer je Thema mehr
        for e in self.an(feinplanung.ANGESTOSSEN):                                        # die Folge (nach_freigabe) stößt die AMW an
            self.assertEqual((e["ausloeser"], e.get("anlass")), ("AMW", None))

    def test_laeufe_mit_schritt_rolle_und_mein(self):
        kern.agent_neu(self.con, self.pid, "Co")
        kern.projekt_einstellen(self.con, self.pid, "TL", co_entwickler="Co")
        faelle: list[dict] = [dict(art="gegenlesen", thema=3, fassung=8, ausloeser="TL"), dict(art="planer", thema=3, fassung=2, ausloeser="Co"),
                   dict(art="feinplaner", ziel="M1", ausloeser="AMW"), dict(art="grobplaner", fassung=1, ausloeser=kern.ENTWICKLER, anlass="klick"),
                   dict(art="grobplaner", fassung=1, ausloeser=kern.ENTWICKLER), dict(art="grobplaner", fassung=1)]   # zuletzt: ohne Klick, alter Eintrag
        for kw in faelle:
            planer_fortschritt.melden(self.con, self.pid, self.lauf(), was="x", sofort=True, **kw)
        x = {(l["art"], l["ausloeser"], l["anlass"]): (l["schritt"], l["rolle"], l["mein"]) for l in self.daten()["laeufe"]}
        self.assertEqual(x[("gegenlesen", "TL", None)], ("konzept", "lead", False))
        self.assertEqual(x[("planer", "Co", None)], ("fein", "co", False))
        self.assertEqual(x[("feinplaner", "AMW", None)], ("fein", "amw", False))
        self.assertEqual(x[("grobplaner", kern.ENTWICKLER, "klick")], ("grob", "mensch", True))
        self.assertEqual(x[("grobplaner", kern.ENTWICKLER, None)], ("grob", "mensch", False))
        self.assertEqual(x[("grobplaner", None, None)], ("grob", None, False))

    def test_pruefung_starten_laeuft_als_mein(self):
        demo(self.con, self.pid, "abschluss-ohne")
        x = self.daten()["abschluss"][0]
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/pruefung-starten", {"bogen": x["bogen"]})
        l = [y for y in self.daten()["laeufe"] if y["art"] == "abschluss"]
        self.assertEqual([(y["ziel"], y["schritt"], y["mein"]) for y in l], [(f"M{x['nr']}", "abschluss", True)])


class UebernahmeImVerlauf(Grund):
    """A2075: die Übernahme des Bestands ist EINE Zeile in der Grobplanung; echte Freigaben bleiben einzeln."""
    def test_eine_zeile_in_der_grobplanung(self):
        from amw import planansicht
        _, alt, neu = bestand(self.con, self.pid)
        self.assertTrue(grobplan.uebernehmen(self.con, self.pid))
        v = self.daten()["verlauf"]
        x = [e for e in v if "Bestand übernommen" in (e["text"] or "")]
        self.assertEqual([(e["zeile"], e["schritt"], e["rolle"]) for e in x], [("Bestand übernommen: 2 Meilensteine", "grob", "amw")])
        self.assertEqual(x[0]["lang"], "M1, M2")
        self.assertEqual([e for e in v if e["schritt"] == "fein"], [])
        planansicht.zurueck(self.con, self.pid, kern.ENTWICKLER, neu, "grob", "nochmal")            # eine echte Entscheidung
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, neu, "grob")
        v = self.daten()["verlauf"]
        self.assertEqual(sum("Bestand übernommen" in (e["text"] or "") for e in v), 1)
        self.assertEqual([e["schritt"] for e in v if e["art"] == "meilenstein_frei"], ["grob", "grob"])

    def test_leiste_zaehlt_verworfene_nicht_mit(self):
        _, alt, neu = bestand(self.con, self.pid)
        weg = mit_thema.bogen_neu(self.con, self.pid, "TL", "Verworfen")
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'verworfen' WHERE id = ?", (weg,))
        grobplan.uebernehmen(self.con, self.pid)
        a = self.daten()["grob"]["angenommen"]
        self.assertEqual((a["n"], len(a["angelegt"])), (2, 3))                              # wie „Bestand übernommen: 2 Meilensteine“
        self.assertIn("Bestand übernommen: 2 Meilensteine", [e["zeile"] for e in self.daten()["verlauf"]])

    def test_verworfene_auch_nicht_in_liste_und_zuordnung(self):
        """A2086 (1): nur die Anzeige – der angenommene Grobplan selbst bleibt, wie er ist."""
        _, alt, neu = bestand(self.con, self.pid)
        weg = mit_thema.bogen_neu(self.con, self.pid, "TL", "Verworfen")
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (weg,)).fetchone()[0]
        grobplan.uebernehmen(self.con, self.pid)
        ja = grobplan.angenommen(self.con, self.pid) or {}
        schluessel = next(k for k, v in ja["angelegt"].items() if v == f"M{nr}")
        d = (grobplan.entwurf(self.con, self.pid, ja["fassung"]) or {})["entwurf"]
        erster = d["meilensteine"][0]["schluessel"]
        with db.schreiben(self.con):                                                        # ein anderer Meilenstein kommt „nach“ dem verworfenen
            for r in self.con.execute("SELECT id, text FROM plan_ereignis WHERE art = ?", (grobplan.ENTWURF,)).fetchall():
                x = json.loads(r["text"])
                x["entwurf"]["meilensteine"][0]["nach"] = [schluessel]
                self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(x), r["id"]))

        def ms():
            return {m["schluessel"]: m for m in self.daten()["grob"]["fassungen"][-1]["meilensteine"]}
        self.assertEqual((len(ms()), ms()[erster]["nach"]), (3, [schluessel]))
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'verworfen' WHERE id = ?", (weg,))
        self.assertEqual((sorted(set(ms())), ms()[erster]["nach"]), (sorted(set(ja["angelegt"]) - {schluessel}), []))
        self.assertEqual(len((grobplan.entwurf(self.con, self.pid, ja["fassung"]) or {})["entwurf"]["meilensteine"]), 3)

    def test_naechster_meilenstein_ohne_plan(self):
        """A2086 (8): nach der Abnahme nennt die Feinplanung den Meilenstein, der als Nächstes geplant wird."""
        bestand(self.con, self.pid)
        self.assertIsNone(self.daten()["fein"]["naechster"])
        m = mit_thema.bogen_neu(self.con, self.pid, "TL", "Noch ohne Plan")
        n = self.daten()["fein"]["naechster"]
        self.assertEqual((n["bogen"], n["titel"]), (m, "Noch ohne Plan"))

    def test_zahl_stimmt_auch_wenn_die_grenze_schneidet(self):
        from amw import verlauf
        bestand(self.con, self.pid)
        grobplan.uebernehmen(self.con, self.pid)
        e = verlauf.projektweg(self.con, self.pid, grenze=1, buendeln=True)
        self.assertEqual([x["text"] for x in e], ["Bestand übernommen: 2 Meilensteine"])
        self.assertGreater(len(verlauf.projektweg(self.con, self.pid)), len(verlauf.projektweg(self.con, self.pid, buendeln=True)))

    def test_langer_auftrag_ist_als_gekuerzt_markiert(self):
        _, _, neu = bestand(self.con, self.pid)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET auftrag = ? WHERE bogen_id = ? AND status != 'fertig'", ("Satz. " * 300, neu))
        p = [x for m in self.daten()["fein"]["meilensteine"] if m["bogen"] == neu for x in m["pakete"]]
        self.assertEqual({(x["auftrag_mehr"], len(x["auftrag"])) for x in p if x["status"] != "fertig"}, {(True, projektweg_seite.AUFTRAG_KURZ)})
        self.assertEqual({x["auftrag_mehr"] for x in p if x["status"] == "fertig"}, {False})


class Gespeichert(Grund):
    def test_nach_dem_speichern_weiss_die_seite_was_gilt(self):
        """A2086 (7): eigene Bearbeitung gilt als freigegeben. A2950: ein Feld „planer“ (Planer je Thema) gibt es nicht mehr."""
        t = demo(self.con, self.pid, "fein")[2]
        f = self.con.execute("SELECT max(nr) FROM thema_fassung WHERE thema_id = ?", (t,)).fetchone()[0]
        r = aktionen.ausfuehren(self.con, self.pid, "/api/thema/bearbeiten", {"thema": t, "text": "Neu", "fassung": f})
        self.assertEqual(r["status"], "frei")
        self.assertNotIn("planer", r)


class PruefungNachholen(Grund):
    def test_pruefung_starten_fuer_alte_meilensteine(self):
        """A2064 (TL #32217): bereit, aber nie geprüft – „Prüfung starten“ holt Gesamttest und Prüfer nach (abschluss.vor_bereit)."""
        from amw import abschluss
        demo(self.con, self.pid, "abschluss-ohne")
        x = self.daten()["abschluss"][0]
        self.assertEqual((x["bereit"], x["pruefung"], x["pruefung_laeuft"]), (True, None, False))
        gestartet = []
        from amw import schalter
        with db.schreiben(self.con):
            schalter._setzen(self.con, self.pid, "an")                       # Planer an (sonst „melden“ wie ohne Planer)
        with mock.patch.object(abschluss, "STARTER", lambda pid, bid, stand: gestartet.append((bid, stand)) or 4711),                 mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""}):
            r = aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/pruefung-starten", {"bogen": x["bogen"]})
        self.assertEqual(r, {"ergebnis": "pruefung"})
        self.assertEqual(gestartet[0][0], x["bogen"])
        self.assertTrue(self.daten()["abschluss"][0]["pruefung_laeuft"])
        with self.assertRaisesRegex(aktionen.Ungueltig, "am PC"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/pruefung-starten", {"bogen": x["bogen"]}, kanal="netz")

    def test_nicht_bei_ergebnis_und_nicht_wenn_nicht_bereit(self):
        demo(self.con, self.pid, "abschluss")
        x = self.daten()["abschluss"][0]
        with self.assertRaisesRegex(aktionen.Ungueltig, "schon ein Prüf-Ergebnis"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/pruefung-starten", {"bogen": x["bogen"]})
        m3 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Spieler greift ein'").fetchone()[0]
        with self.assertRaisesRegex(aktionen.Ungueltig, "nicht bereit"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/pruefung-starten", {"bogen": m3})


class AbnahmeDran(Grund):
    def schritt(self, name, d=None):
        return next(s for s in (d or self.daten())["schritte"] if s["schritt"] == name)

    def test_abschluss_dran_umsetzung_nicht_mehr(self):
        """A2080 (7): alle Pakete fertig, M1 wartet auf Abnahme – die Leiste sagt es (vorher ○ grau, Umsetzung ● bei 5 von 5)."""
        demo(self.con, self.pid, "abschluss")
        d = self.daten()
        self.assertEqual((self.schritt("abschluss", d)["zustand"], self.schritt("abschluss", d)["bei_dir"]), ("dran", True))
        self.assertNotEqual(self.schritt("umsetzung", d)["zustand"], "dran")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, abschluss_freigabe="co+lead", co_entwickler="CC1")
        x = self.schritt("abschluss")
        self.assertEqual((x["zustand"], x["bei_dir"]), ("dran", False))

    def test_umsetzung_bleibt_dran_solange_ein_paket_offen_ist(self):
        from amw import feinplanung
        demo(self.con, self.pid, "fein")
        m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        feinplanung.plan_starten(self.con, self.pid, kern.ENTWICKLER, m1)
        self.assertEqual(self.schritt("umsetzung")["zustand"], "dran")
        self.assertEqual(self.schritt("abschluss")["zustand"], "offen")


class KonzeptWiederOffen(Grund):
    """A2091 (10): wird das Konzept wieder offen, zeigt die Leiste weiter, was läuft."""
    def zeichen(self):
        d = self.daten()
        return d["dran"], {s["schritt"]: s["zeichen"] for s in d["schritte"]}, {s["schritt"]: s["bei_dir"] for s in d["schritte"]}

    def test_laufende_pakete_bleiben_dran(self):
        from amw import feinplanung, planansicht
        t = demo(self.con, self.pid, "fein")
        m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        feinplanung.plan_starten(self.con, self.pid, kern.ENTWICKLER, m1)
        vorher = self.zeichen()[1]
        themen.pflegen(self.con, self.pid, "CC1", t[3], "Neue Fassung, wartet auf das Ja.")
        dran, z, dir_ = self.zeichen()
        self.assertEqual(dran, "konzept")                                                   # wer dran ist, bleibt
        self.assertEqual((vorher["grob"], z["konzept"], z["grob"], z["umsetzung"], z["abschluss"]), ("✓", "●", "✓", "●", "○"))
        self.assertEqual((dir_["konzept"], dir_["grob"], dir_["umsetzung"]), (True, False, False))
        m3 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Spieler greift ein'").fetchone()[0]
        planansicht.zurueck(self.con, self.pid, kern.ENTWICKLER, m3, "grob", "nochmal")     # ein Meilenstein ohne Ja: Grobplanung ist nicht ✓
        self.assertEqual(self.zeichen()[1]["grob"], "○")
        with self.assertRaises(kern.AmwFehler):                                             # die Regel selbst bleibt: erst das Konzept
            projektweg.uebergang_pruefen(self.con, self.pid, "umsetzung")

    def test_ohne_laufende_pakete_bleibt_es_offen(self):
        t = demo(self.con, self.pid, "fein")
        themen.pflegen(self.con, self.pid, "CC1", t[3], "Neue Fassung, wartet auf das Ja.")
        self.assertEqual([self.zeichen()[1][s] for s in ("grob", "umsetzung")], ["○", "○"])


class Abschluss(Grund):
    def test_abnehmen_ist_das_ja_zum_abschluss(self):
        demo(self.con, self.pid, "abschluss")
        d = self.daten()
        x = d["abschluss"][0]
        self.assertEqual((x["bereit"], x["frei"], x["status"]), (True, False, "aktiv"))
        self.assertIsNotNone(x["bericht"])
        aktionen.ausfuehren(self.con, self.pid, "/api/meilenstein/freigeben", {"bogen": x["bogen"], "art": "abschluss"})
        x = self.daten()["abschluss"][0]
        self.assertEqual((x["frei"], x["status"]), (True, "fertig"))


FENSTER = "document.querySelector('#pjw-fenster .pjw-fenster')"


class Seite(Rundgang):
    STAND = "grob2"

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, self.STAND)

    def test_leiste_ansicht_seitenfenster_esc(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")       # A2408: ein Baum statt der Leiste
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-kacheln > .pjw-kachel').length"), 5)   # A2935: Kacheln
        self.assertTrue(self.tab.js("document.querySelector('.pjw-kachel[data-schritt=grob] .pjw-dich')?.textContent > 0"))   # offene Zahl
        self.assertIn("gewaehlt", self.tab.js("document.querySelector('.pjw-kachel[data-schritt=grob]').className"))
        # A2936 (TH200 E9): Kopf „n Themen → m Meilensteine“ mit „Meilensteine anlegen“; Thema vorne, seine Meilensteine darunter
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-ast-leiste .sg-anlegen') && document.querySelector('.pjw-ast-leiste').innerText.includes('→')"))
        self.assertEqual(self.tab.js("document.querySelector('.sg-liste .pjw-zeile').className.includes('sg-thema')"), True)
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-ms-passt, .pjw-ms-frage, .pjw-fund, .pjw-hinweise')"))   # KR28: weg
        self.tab.js("document.querySelector('.sg-ms[data-ms=M2]').click()")
        self.warten(f"{FENSTER} && {FENSTER}.innerText.includes('Ein Bewohner lebt')")
        namen = self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-sf-feld > h4')].map(x => x.textContent.trim())")
        self.assertEqual(namen[:3], ["Ziel", "Fertig, wenn", "Themen"])                   # A2072 (CCamwTL #32485): nicht „Ziel und …“
        self.tab.js("[...document.querySelectorAll('#pjw-fenster button')].find(b => b.textContent === 'Bearbeiten').click()")
        self.warten("document.querySelector('.rueckfrage-hg input')")
        self.tab.js("{ const i = document.querySelector('.rueckfrage-hg input'); i.value = 'M2 mit zwei Bewohnern';"
                    " i.dispatchEvent(new Event('input')); }"                      # wie Tippen: erst dann ist der Knopf frei
                    " document.querySelector('.rueckfrage-hg .knopf.haupt').click(); true")
        self.warten(f"!{FENSTER}")
        self.assertEqual([(h["bezug"], h["text"]) for h in planhinweis.offene(self.con, self.pid, "grob")], [("M2", "M2 mit zwei Bewohnern")])
        self.stabil("!document.querySelector('main[aria-hidden]')", ruhe=1)              # das Neuzeichnen nach dem Hinweis ist durch
        self.tab.js("document.querySelector('.sg-thema[data-th]').click()")
        self.warten(FENSTER)
        self.esc()
        self.warten(f"!{FENSTER}")
        self.tab.js("document.querySelector('.pjw-schritt[data-schritt=konzept]').click()")
        self.warten("document.querySelectorAll('.pjw-ansicht .pjw-zeile[data-th]').length === 4")

    def test_fortschritt_als_ueberlagerung_schliesst_beim_ergebnis(self):
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung="Grob-Planer", status="laeuft",
                               angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        planer_fortschritt.melden(self.con, self.pid, lid, art="grobplaner", modell="opus", was="Thema 2 von 4", nr=2, gesamt=4, usd=0.3,
                                  ausloeser=kern.ENTWICKLER, anlass="klick")                 # A2078: nur der eigene Klick öffnet das Fenster
        self.oeffnen("projektweg", "document.querySelector('#pjw-ueber .pjw-lauf')")
        self.assertIn("Thema 2 von 4", self.tab.js("document.querySelector('#pjw-ueber').innerText"))
        planer_fortschritt.melden(self.con, self.pid, lid, zustand="fertig", sofort=True)
        self.warten("!document.querySelector('#pjw-ueber')", 10)              # schließt sich von selbst, ohne Klick

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                fehler = self.besuchen("projektweg", "projektweg-grob", bereit="document.querySelector('.sg-ms[data-ms=M3]')"
                                       + (" || document.querySelector('.pjw-schritt')" if g == "handy" else ""), g=g, t=th)
                self.assertEqual(fehler, [], f"{g} {th}")
                fehler = self.besuchen("projektweg", "projektweg-grob-offen", bereit="document.querySelector('.pjw-schritt')",
                                       tun="zustand.pwSicht = 1; zustand.pwOffen = true; zeige('projektweg', true)",
                                       danach="document.querySelector('.pjw-ast-leiste .sg-anlegen')",
                                       g=g, t=th)                         # TL #31991: die Handlung steht oben neben der Überschrift
                self.assertEqual(fehler, [], f"offen {g} {th}")
                fehler = self.besuchen("projektweg", "projektweg-fenster", bereit="document.querySelector('.pjw-schritt')",
                                       tun="zustand.pwSicht = 1; zustand.pwOffen = true; zeige('projektweg', true).then(() => pwOeffne({art: 'ms', id: 'M3'}))",
                                       danach=FENSTER, g=g, t=th)
                self.assertEqual(fehler, [], f"Fenster {g} {th}")


class SeiteFein(Seite):
    STAND = "fein"

    def test_leiste_ansicht_seitenfenster_esc(self):
        self.oeffnen("projektweg", "document.querySelector('.fu-ag')")             # A2941: Arbeitsgänge in Stufen (TH200 F)
        self.assertEqual(self.tab.js("document.querySelector('.pjw-schritt[data-schritt=fein]').className.includes('gewaehlt')"), True)
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.fu-ag')].some(p => p.innerText.includes('Headless'))"))
        self.assertEqual(self.tab.js("document.querySelectorAll('.fu-stufe').length"), 3)
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.pjw-ansicht button')].some(b => b.textContent === 'Umsetzung starten')"))
        self.tab.js("[...document.querySelectorAll('.fu-ag')].find(p => p.innerText.includes('Fenster')).click()")
        self.warten(f"{FENSTER} && {FENSTER}.innerText.includes('Fenster')")
        self.esc()
        self.warten(f"!{FENSTER}")

    def test_fortschritt_als_ueberlagerung_schliesst_beim_ergebnis(self):
        pass                                                                  # schon in Seite

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                fehler = self.besuchen("projektweg", "projektweg-fein", bereit="document.querySelector('.pjw-schritt')",
                                       tun="zustand.pwSicht = 2; zustand.pwOffen = true; zeige('projektweg', true)",
                                       danach="document.querySelector('.fu-ag')", g=g, t=th)
                self.assertEqual(fehler, [], f"{g} {th}")


class SeiteAbschluss(Rundgang):
    """Der Klick auf „Abnehmen“ macht den Meilenstein fertig (vorher ging er an /api/bogen/abnehmen und scheiterte bei „aktiv“)."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "abschluss")

    def test_abnehmen_klicken(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt[data-schritt=abschluss]')")
        self.tab.js("zustand.pwSicht = 4; zeige('projektweg', true)")
        knopf = "[...document.querySelectorAll('.pjw-ansicht > .pjw-kopf button')].find(b => /abnehmen/.test(b.textContent))"           # „M… abnehmen“ (A2064)
        self.warten(knopf)
        self.tab.js(knopf + ".click()")
        self.rueckfrage(True)                                                            # A2894: erst die Rückfrage
        self.warten("document.querySelector('.pjw-ansicht .pjw-a-zuletzt') &&document.querySelector('.pjw-ansicht .pjw-a-zuletzt').textContent.includes('Zuletzt abgenommen')")
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0], "fertig")

    def test_rundgang(self):
        for g, th in (("pc", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "projektweg-abschluss", bereit="document.querySelector('.pjw-schritt')",
                                   tun="zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true)",
                                   danach="document.querySelector('.pjw-pruefung')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")


FD = "document.querySelector('.pjw-kachel[data-schritt=fein] .pjw-dich')"
UW = "document.querySelector('.pjw-ast[data-schritt=umsetzung] .pjw-ast-leiste .pjw-wert')"


class SeiteBestand(Rundgang):
    """A2061 in der Seite: Nummern wie überall (M<Id>), kein „Konzept abschließen“ bei Bestand, Grob zeigt den Bestand.
    A2060: ohne Änderung wird nichts neu gezeichnet (das Element bleibt dasselbe), mit Änderung schon."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        _, self.alt, self.neu = bestand(self.con, self.pid)
        self.nr_neu = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (self.neu,)).fetchone()[0]

    def test_bestand_und_kein_flackern(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 0; zeige('projektweg', true)")
        self.warten("document.querySelectorAll('.pjw-zeile[data-th]').length === 4")
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.pjw-ansicht button')].some(b => b.textContent === t('pjw_k_abschliessen'))"))
        self.assertIn("Meilensteine", self.tab.js("document.querySelector('.pjw-ansicht').innerText"))
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-kachel[data-schritt=fein] .pjw-dich')"))   # A2935: keine offene Zahl
        self.tab.js("zustand.pwSicht = 1; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-ansicht .pjw-liste') && document.querySelector('.pjw-ansicht .pjw-liste').innerText.includes('M{self.nr_neu}')")
        # A2060: zweimal „still“ neu zeichnen ohne Änderung – das Element bleibt dasselbe (nichts verschwindet)
        self.tab.js("window._seite = document.querySelector('.pjw-seite'); zeige('projektweg', true).then(() => zeige('projektweg', true)).then(() => window._fertig = 1)")
        self.warten("window._fertig === 1")
        self.assertTrue(self.tab.js("window._seite === document.querySelector('.pjw-seite')"))
        self.tab.js("zustand.pwSicht = 3; zeige('projektweg', true)")         # A2935: der Wert steht im Kopf des gewählten Schritts
        self.warten(f"{UW}?.innerText.includes('M{self.nr_neu}')")
        self.tab.js("window._seite = document.querySelector('.pjw-seite')")
        with db.schreiben(self.con):                                         # eine echte Änderung: jetzt wird neu gezeichnet
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'x', fertig_utc = ? WHERE bogen_id = ? AND status != 'fertig'",
                             (db.jetzt(), self.neu))
        wert = self.tab.js(f"{UW}.innerText")
        self.tab.js("window._fertig = 0; zeige('projektweg', true).then(() => window._fertig = 1)")
        self.warten("window._fertig === 1")
        # A2519 (TH156 Regel 12): die Änderung ist zu sehen, die Seite selbst bleibt dasselbe Element – getauscht wird nur Geändertes
        self.warten(f"{UW}.innerText !== {wert!r}")
        self.assertTrue(self.tab.js("window._seite === document.querySelector('.pjw-seite')"))

    def test_rundgang(self):
        for g, th in (("pc", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "projektweg-bestand", bereit="document.querySelector('.pjw-schritt')",
                                   tun="zustand.pwSicht = 1; zustand.pwOffen = true; zeige('projektweg', true)",
                                   danach="document.querySelector('.pjw-ansicht .pjw-liste')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")


class SeiteReste(Rundgang):
    """A2091: Konzept wieder offen bei laufenden Paketen; Handy ohne Seitwärts-Scrollen und mit Verlauf im geöffneten Schritt."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        from amw import planansicht
        t = demo(self.con, self.pid, "fein")
        m1, m3 = (self.con.execute("SELECT id FROM bogen WHERE titel = ?", (x,)).fetchone()[0] for x in ("Welt sichtbar", "Spieler greift ein"))
        feinplanung.plan_starten(self.con, self.pid, kern.ENTWICKLER, m1)
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET titel = ? WHERE id = ?", ("Spieler greift ein: Gegenstände stellen, Bewohner reagieren, Möbel und Pflanzen verschieben", m3))
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, m3, "grob")               # der neue Titel braucht das Ja noch einmal
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Gegenstand stellen", bogen_id=m3, groesse="S", art="mechanisch", agent="CC1")
        themen.pflegen(self.con, self.pid, "CC1", t[3], "Neue Fassung, wartet auf das Ja.")

    def test_leiste(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        z = self.tab.js("[...document.querySelectorAll('.pjw-kachel')].map(x => x.dataset.schritt)")   # A2935: Kacheln statt Schrittzeilen
        self.assertEqual(z, ["konzept", "grob", "fein", "umsetzung", "abschluss"])
        self.assertIn("gewaehlt", self.tab.js("document.querySelector('.pjw-schritt[data-schritt=konzept]').className"))

    def test_handy_verlauf_im_schritt_und_kein_seitwaerts(self):
        self.groesse("handy")
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 2; zustand.pwOffen = true; zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-ast[data-schritt=fein] .pjw-ast-inhalt')")
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.pjw-ast[data-schritt=fein] .pjw-ast-inhalt *')]"
                                     ".some(x => x.getBoundingClientRect().right > innerWidth + 1)"))
        # A2408: kein Verlauf mehr im Schritt – „Verlauf“ steht hinten im Baum, sichtbar unter dem offenen Schritt, und öffnet im Seitenfenster
        self.assertTrue(self.tab.js("document.querySelector('.pjw-ansicht').offsetParent !== null"))        # der offene Schritt ist am Handy zu sehen
        self.assertTrue(self.tab.js("(v => v.offsetParent !== null && v.getBoundingClientRect().top >= document.querySelector('.pjw-ansicht').getBoundingClientRect().bottom)"
                                    "(document.querySelector('.pjw-hinten button[data-was=verlauf]'))"))
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.pjw-hinten .pjw-chip')].some(x => x.getBoundingClientRect().right > innerWidth)"))
        self.tab.js("document.querySelector('.pjw-hinten button[data-was=verlauf]').click(); 1")
        self.warten("document.querySelector('#pjw-fenster .pjw-hinten-inhalt[data-was=verlauf] .pjw-eintrag')")
        self.assertIn("Verlauf", self.tab.js("document.querySelector('#pjw-fenster h3').innerText"))
        self.assertFalse(self.tab.js("document.querySelector('#pjw-fenster .pjw-fenster').getBoundingClientRect().right > innerWidth + 1"))

    def test_rundgang(self):
        for g, th in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "projektweg-reste", bereit="document.querySelector('.pjw-schritt')",
                                   tun="zustand.pwSicht = 2; zustand.pwOffen = true; zeige('projektweg', true)",
                                   danach="document.querySelector('.pjw-ast[data-schritt=fein] .pjw-ast-inhalt')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")


class SeiteUebernahme(Rundgang):
    """A2075: Übernahme im Verlauf und der ganze Auftrag im Seitenfenster."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        _, _, self.neu = bestand(self.con, self.pid)
        grobplan.uebernehmen(self.con, self.pid)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET auftrag = ? WHERE bogen_id = ?", ("Ein Satz im Auftrag. " * 60 + "Das ist das Ende.", self.neu))

    def test_verlauf_und_mehr(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 3; zustand.pwOffen = true; zeige('projektweg', true)")   # A2569 (9): der laufende Meilenstein steht unter Umsetzung
        self.warten("document.querySelector('.fu-ums-kopf')")
        self.tab.js("document.querySelector('.fu-ums-kopf').click(); 1")                         # A2941 (G9): erst aufgeklappt geladen
        self.warten("document.querySelector('.fu-ums-inhalt .fu-ag')", 15)
        self.tab.js("document.querySelector('.fu-ums-inhalt .fu-ag').click(); 1")
        self.warten("document.querySelector('#pjw-fenster .pjw-mehr')")
        self.assertNotIn("Das ist das Ende.", self.tab.js("document.querySelector('#pjw-fenster').innerText"))
        self.tab.js("document.querySelector('#pjw-fenster .pjw-mehr').click(); 1")
        self.warten("document.querySelector('#pjw-fenster').innerText.includes('Das ist das Ende.')")
        self.assertFalse(self.tab.js("!!document.querySelector('#pjw-fenster .pjw-mehr')"))
        # A2408: der Verlauf steht hinten im Baum (alle Schritte, nicht mehr je Schritt) und öffnet im Seitenfenster
        self.tab.js("zustand.pwFenster = null; document.getElementById('pjw-fenster').remove(); document.querySelector('.pjw-hinten button[data-was=verlauf]').click(); 1")
        self.warten("(x => x && x.innerText.includes('Bestand übernommen: 2 Meilensteine'))(document.querySelector('#pjw-fenster .pjw-hinten-inhalt[data-was=verlauf]'))")

    def test_rundgang(self):
        for g, th in (("pc", "hell"), ("handy", "dunkel")):
            for schritt in (1, 2):
                fehler = self.besuchen("projektweg", f"projektweg-uebernahme-{schritt}", bereit="document.querySelector('.pjw-schritt')",
                                       tun=f"zustand.pwSicht = {schritt}; zustand.pwOffen = true; zeige('projektweg', true)",
                                       danach="document.querySelector('.pjw-ast.auf')", g=g, t=th)   # A2573: leerer Schritt ohne Inhaltsfläche
                self.assertEqual(fehler, [], f"{g} {th}")


class SeiteLaeuft(Rundgang):
    """A2078: Lauf eines Agenten = Zeile am Schritt, kein Fenster; eigener Klick = Fenster, auch nach Neuladen; alter Eintrag = kein Fenster."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.t = demo(self.con, self.pid, "grob1")

    def melden(self, **kw):
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="x", status="laeuft", angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        planer_fortschritt.melden(self.con, self.pid, lid, modell="opus", was="Thema wird gelesen", sofort=True, **kw)

    def test_agent_zeile_klick_fenster_alter_eintrag(self):
        self.melden(art="gegenlesen", thema=self.t[2], fassung=8, ausloeser="TL")
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 0; zustand.pwOffen = true; zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-laeuft')")
        zeile = self.tab.js("document.querySelector('.pjw-laeuft').innerText")
        self.assertIn(f"Gegenleser prüft TH{self.t[2]} Fassung 8", zeile)
        self.assertIn("TL (Lead)", zeile)
        self.assertNotIn("opus", zeile)
        self.assertFalse(self.tab.js("!!document.querySelector('#pjw-ueber')"))
        self.tab.js("document.querySelector('.pjw-laeuft').click(); 1")
        self.warten("document.querySelector('#pjw-fenster') && document.querySelector('#pjw-fenster').innerText.includes('opus')")
        self.tab.js("zustand.pwFenster = null; document.getElementById('pjw-fenster').remove(); 1")
        self.melden(art="grobplaner", fassung=2)                                       # alter Eintrag ohne Auslöser
        self.tab.js("zeige('projektweg', true)")
        self.warten("zustand.pwDaten.laeufe.length === 2")
        self.assertFalse(self.tab.js("!!document.querySelector('#pjw-ueber')"))
        self.melden(art="grobplaner", fassung=2, ausloeser=kern.ENTWICKLER, anlass="klick")
        self.tab.js("zeige('projektweg', true)")
        self.warten("document.querySelector('#pjw-ueber')")
        self.assertIn("Grob-Planer plant Fassung 2", self.tab.js("document.querySelector('#pjw-ueber').innerText"))
        self.oeffnen("projektweg", "document.querySelector('#pjw-ueber .pjw-lauf')")    # wieder geöffnet: noch da, solange er läuft

    def test_rundgang(self):
        self.melden(art="gegenlesen", thema=self.t[2], fassung=8, ausloeser="TL")
        for g, th in (("pc", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "projektweg-laeuft", bereit="document.querySelector('.pjw-schritt')",
                                   tun="zustand.pwSicht = 0; zustand.pwOffen = true; zeige('projektweg', true)",
                                   danach="document.querySelector('.pjw-laeuft')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")


class SeiteOhnePruefung(Rundgang):
    """A2064: „ohne Abschlussprüfung“ und der Klick auf „Prüfung starten“ – danach „läuft“ statt Knopf."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        from amw import abschluss
        p = mock.patch.object(abschluss, "STARTER", lambda *a, **k: 4711)
        p.start()
        self.addCleanup(p.stop)
        demo(self.con, self.pid, "abschluss-ohne")
        from amw import schalter
        with db.schreiben(self.con):
            schalter._setzen(self.con, self.pid, "an")                       # Planer an: der Prüfer würde wirklich starten (Starter ersetzt)
        p = mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""})
        p.start()
        self.addCleanup(p.stop)

    def test_pruefung_starten_klicken(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 4; zeige('projektweg', true)")
        knopf = "[...document.querySelectorAll('.pjw-ab-karte button')].find(b => b.textContent === t('pjw_a_starten'))"
        self.warten(knopf)
        self.assertIn(self.tab.js("t('pjw_a_ohne')"), self.tab.js("document.querySelector('.pjw-ab-karte').innerText"))
        self.tab.js(knopf + ".click()")
        self.warten("document.querySelector('.pjw-ab-karte') && document.querySelector('.pjw-ab-karte').innerText.includes(t('pjw_a_laeuft'))")
        self.assertFalse(self.tab.js(f"!!({knopf})"))


class SeitePruefungErneut(Rundgang):
    """A2072 (P633): die Prüfung ging nicht – die Karte nennt den Grund in Menschensprache, ein nicht eingestellter Gesamttest hat
    keinen Haken, und der Klick auf „Prüfung erneut starten“ startet sie wirklich (danach „läuft“)."""
    FEHLER = "kein JSON: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"

    def daten(self):
        from amw import abschluss, abschlusslage, schalter
        kern.agent_neu(self.con, self.pid, "CC1")
        self.gestartet = []
        for ziel, f in ((grobplan, lambda *a, **k: 4711), (feinplanung, lambda *a, **k: 4711),
                        (abschluss, lambda pid, bid, stand: self.gestartet.append(bid) or 4711)):
            p = mock.patch.object(ziel, "STARTER", f)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "abschluss-ohne")
        self.m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        with db.schreiben(self.con):
            schalter._setzen(self.con, self.pid, "an")
            b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m1,)).fetchone()
            abschluss._ereignis(self.con, self.pid, abschluss.ERGEBNIS, bogen=self.m1, stand=abschlusslage.stand(self.con, b),
                                test={"befehl": None, "lauf": None, "rc": None}, themen=[], vorfuehrung=[], ok=False, angelegt={},
                                fehler=self.FEHLER, roh="{nicht: json}")
        p = mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""})
        p.start()
        self.addCleanup(p.stop)

    KNOPF = "[...document.querySelectorAll('.pjw-ab-karte button')].find(b => b.textContent === t('pjw_a_erneut'))"     # A2082: mit Lead kein Hauptknopf oben

    def test_grund_und_klick(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 4; zeige('projektweg', true)")
        self.warten(self.KNOPF)
        text = self.tab.js("document.querySelector('.pjw-ab-karte').innerText")
        self.assertIn("Prüfung ging nicht: Antwort des Prüfers nicht lesbar", text)
        for wort in ("JSON", "Expecting", "column", "(char"):
            self.assertNotIn(wort, text)
        erste = "document.querySelector('.pjw-pruefung > div > span')"
        self.assertEqual(self.tab.js(erste + ".textContent"), "–")                       # nicht gelaufen: kein Haken
        self.assertNotIn("pjw-ok", self.tab.js(erste + ".className"))
        self.tab.js(self.KNOPF + ".click()")
        self.warten("document.querySelector('.pjw-ab-karte') && document.querySelector('.pjw-ab-karte').innerText.includes(t('pjw_a_laeuft'))")
        self.assertFalse(self.tab.js(f"!!({self.KNOPF})"))
        self.assertEqual(self.gestartet, [self.m1])

    def test_rundgang(self):
        for g, th in (("pc", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "projektweg-pruefung-erneut", bereit="document.querySelector('.pjw-schritt')",
                                   tun="zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true)",
                                   danach="document.querySelector('.pjw-pruefung')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")


if __name__ == "__main__":
    unittest.main()
