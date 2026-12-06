"""A2555 (Marcel 17:36 über den Lead; geschnitten F5472: hier nur Daten und Regeln, die Konzept-Zeile baut A2520): ein Thema stand auf
„wartet auf Ja: Lead“ – Marcel sah nicht, wessen Ja fehlt, und konnte nicht freigeben. Jetzt: der Status nennt den Prüfer mit Namen
(„wartet auf Ja von TL (Lead)“, Feld ja_wer), der Mensch darf trotzdem freigeben (KR12; Feld freigeben_ohne_ja für die Seite) – das
fehlende Ja steht danach im Verlauf als „vom Menschen übergangen“, der Prüfer erfährt es. Agenten geben weiter nur über ihr Ja frei.
Dazu (TL #42001: Marcel gab TH152, TH156, TH177 frei, obwohl sie veraltet waren): Feld veraltet {b, titel}; die Freigabe eines
veralteten Themas heißt „gilt trotzdem weiter“ (danach nicht mehr veraltet); freigegeben wird nur die neueste Fassung – nennt die Seite
eine ältere, gibt die AMW nichts frei. Die Seite (Projektweg) bekommt zur Freigabe die neueste Fassung (zur_freigabe; P1292 bleibt)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import aktionen, db, kern, projektweg_seite, themen, verlauf, wissen
from tests.test_thema_freigabe_ablauf import Grund


def pw(test, tid):
    return next(x for x in projektweg_seite.konzept(test.con, test.pid)["themen"] if x["id"] == tid)


class Ja(Grund):
    def test_status_nennt_den_pruefer_mit_namen(self):
        tid = self.thema("CO")
        s = self.st(tid)
        self.assertEqual((s["status"], s["text"]), ("ja", "wartet auf Ja von TL (Lead)"))
        self.assertEqual(s["ja_wer"], [{"rolle": "lead", "wer": "TL"}])
        self.assertEqual(pw(self, tid)["ja_wer"], [{"rolle": "lead", "wer": "TL"}])
        t2 = self.thema("TL", name="Abmelden")
        self.assertEqual(self.st(t2)["text"], "wartet auf Ja von CO (Co-Entwickler)")

    def test_mensch_gibt_trotzdem_frei(self):
        tid = self.thema("CO")
        self.assertTrue(self.st(tid)["freigeben_ohne_ja"])
        self.assertTrue(pw(self, tid)["freigeben_ohne_ja"])
        self.assertNotIn("freigeben", themen.handlungen(self.st(tid)))     # der Hauptknopf bleibt weg – die Seite fragt eigens (A2520)
        z = themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
        self.assertEqual((z["status"], z["freigegeben"]), ("frei", 1))
        e = [x for x in themen._ereignisse(self.con, self.pid, tid) if x["art"] == "thema_freigegeben"][-1]
        self.assertEqual((e["von"], e["ja_uebergangen"]), (kern.ENTWICKLER, [{"rolle": "lead", "wer": "TL"}]))
        texte = [x["text"] for x in verlauf.projektweg(self.con, self.pid)]
        self.assertIn(f"TH{tid} freigegeben – Ja von TL (Lead) vom Menschen übergangen", texte)
        self.assertTrue(any(f"TH{tid}" in k and "ohne dein Ja" in k for k, _ in self.post("TL", "info")))   # der Prüfer erfährt es

    def test_ueber_die_seite(self):
        tid = self.thema("CO")
        r = aktionen.ausfuehren(self.con, self.pid, "/api/thema/freigeben", {"thema": tid, "fassung": 1}, kanal="seite")
        self.assertEqual(r["status"], "frei")

    def test_agenten_weiter_nur_ueber_das_ja(self):
        tid = self.thema("CO")
        for wer in ("TL", "CO", "CC1"):
            with self.assertRaisesRegex(kern.AmwFehler, "nur der Mensch"):
                themen.freigeben(self.con, self.pid, wer, tid)
        self.assertEqual(self.st(tid)["status"], "ja")

    def test_normale_freigabe_ohne_vermerk(self):
        tid = self.thema("CO")
        themen.ja_geben(self.con, self.pid, "TL", tid)
        self.assertFalse(self.st(tid).get("freigeben_ohne_ja"))
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
        e = [x for x in themen._ereignisse(self.con, self.pid, tid) if x["art"] == "thema_freigegeben"][-1]
        self.assertNotIn("ja_uebergangen", e)
        self.assertNotIn("übergangen", " ".join(x["text"] for x in verlauf.projektweg(self.con, self.pid)))


def frueher(con, tid):
    """Fassungen und Ereignisse des Themas zurückdatieren – ein Beschluss „danach“ liegt dann sicher später (keine gleiche Sekunde)."""
    with db.schreiben(con):
        con.execute("UPDATE thema_fassung SET zeit_utc = '2026-01-01T00:00:00Z' WHERE thema_id = ?", (tid,))
        con.execute("UPDATE plan_ereignis SET zeit_utc = '2026-01-01T00:00:01Z' WHERE text LIKE ?", (f'{{"thema": {tid},%',))


class Veraltet(Grund):
    def setUp(self):
        super().setUp()
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, thema_freigabe="mensch")

    def veraltet_machen(self):
        tid = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="TL")
        themen.pflegen(self.con, self.pid, "TL", tid, "Fassung eins.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
        frueher(self.con, tid)
        return tid, wissen.beschluss_neu(self.con, self.pid, "TL", "Anmeldung nur mit Firmenkonto", "Regel", "Entwickler", thema="Anmeldung")

    def test_veraltet_mit_titel_und_gilt_trotzdem_weiter(self):
        tid, bid = self.veraltet_machen()
        t = themen.finden(self.con, self.pid, tid)
        soll = {"b": bid, "titel": "Anmeldung nur mit Firmenkonto"}
        self.assertEqual(themen.veraltet(self.con, t), soll)
        self.assertEqual(pw(self, tid)["veraltet"], soll)
        self.assertEqual(themen.seite(self.con, self.pid, tid)["veraltet"], soll)
        self.assertEqual(next(x for x in themen.liste(self.con, self.pid) if x["id"] == tid)["veraltet"], soll)
        self.assertEqual(themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)["status"], "frei")   # „gilt trotzdem weiter“
        t = themen.finden(self.con, self.pid, tid)
        self.assertIsNone(themen.veraltet(self.con, t))                                 # nicht mehr veraltet
        self.assertEqual(themen.stand(self.con, t)[0], "aktuell")
        e = [x for x in themen._ereignisse(self.con, self.pid, tid) if x["art"] == "thema_freigegeben"][-1]
        self.assertEqual(e["gilt_weiter"], bid)
        self.assertIn(f"TH{tid} gilt trotzdem weiter (trotz B{bid})", [x["text"] for x in verlauf.projektweg(self.con, self.pid)])

    def test_nur_die_neueste_fassung(self):
        tid = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="TL")
        themen.pflegen(self.con, self.pid, "TL", tid, "Fassung eins.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
        frueher(self.con, tid)
        themen.pflegen(self.con, self.pid, "TL", tid, "Fassung zwei.")
        z = pw(self, tid)
        self.assertEqual((z["status"], z["fassung"]), ("dich", 1))                       # P1292: zum Lesen die freigegebene …
        self.assertEqual(z["zur_freigabe"], {"fassung": 2, "text": "Fassung zwei."})    # … zur Freigabe nur die neueste
        with self.assertRaisesRegex(kern.AmwFehler, "Fassung 2"):
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid, erwartet=1)       # die Seite zeigte noch Fassung 1
        self.assertEqual(themen.status(self.con, themen.finden(self.con, self.pid, tid))["status"], "dich")
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.pid, "/api/thema/freigeben", {"thema": tid, "fassung": 1}, kanal="seite")
        self.assertEqual(themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid, erwartet=2)["freigegeben"], 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
