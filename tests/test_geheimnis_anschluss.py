"""A2832 (TH169, G13): der Geheimnis-Prüfer aus A2826 (amw/geheimnis.py) in den gesperrten Wegen – Prüfung C prüft den Diff jedes
Pakets mit ihm (ein Treffer ist ein Befund wie heute, die Prüfbitte geht an den Lead), und die Schreibwege für Dokumente, Beschlüsse
und Nachrichten weisen einen Eintrag mit Geheimnis ab. Die Meldung nennt Art und Ort, nie den Wert. Nur der Anschluss.
Beispiel-Schlüssel zur Laufzeit zusammengesetzt (sonst stünde im Repo ein Muster, das wie ein Geheimnis aussieht)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os

from amw import dokumente, kern, pruefung_c, wissen
from tests.test_leitstand_daten import Grund

OPENAI = "sk-" + "proj-" + "q7Lm2Xv9Rt4Kp8Wn3Bz6Hc1Ys5Jd0FgUa2Ve7Qi"
PASSWORT = "password=" + "Kq9#mZ2vLp"                      # ohne Anführungszeichen – das alte Muster in Prüfung C sah das nicht


class PruefungC(Grund):
    def test_diff_mit_dem_pruefer(self):
        zeilen = [("lib/a.py", f"API_KEY = '{OPENAI}'"), ("lib/b.py", PASSWORT), ("doc/c.md", "api_key=<key> eintragen")]
        self.assertEqual(pruefung_c.geheimnisse(zeilen), [("lib/a.py", "openai"), ("lib/b.py", "zuweisung")])


class KeineFehlalarmeAufMain(Grund):
    """P1851 ROT (Schutzbericht D3786): vor dem Anschluss keine Fehlalarme auf main – CSS-Variablen, Platzhalter der gebauten Seite,
    Wörter und Bezeichner als Wert, f-Strings, ein PEM-Platzhalter ohne Schlüssel."""
    STELLEN = ("  --token: #c9a0ff;", 'const TOKEN = "__AMW_TOKEN__";', 'e_token: "Schlüssel", e_token_da: "gespeichert"',
               'p_token: "Zugangstoken", p_optional: "optional"', 'headers: { "X-AMW-Token": frischesZeichen || TOKEN }',
               'plo_schluessel: "MCP-Schlüssel des Projekts fällt weg: {x}"', '{ schluessel: "letzte", nach: l }',
               """aus.append({"art": "server", "schluessel": f"server:{s['name']}:{s['seit_utc']}"})""",
               '<textarea placeholder="-----BEGIN PRIVATE KEY-----"></textarea>', 'token = f"{praefix}-{nr}"')

    def test_genau_diese_stellen(self):
        from amw import geheimnis
        for z in self.STELLEN:
            with self.subTest(z=z):
                self.assertEqual(geheimnis.pruefen(z), [])

    def test_null_funde_in_den_dateien_auf_main(self):
        from amw import geheimnis
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("web/inc/seite.html", "web/sso.php", "amw/ueberwachung.py"):
            with self.subTest(rel=rel), open(os.path.join(wurzel, rel), encoding="utf-8", errors="replace") as f:
                self.assertEqual([(x["art"], x["zeile"]) for x in geheimnis.pruefen(f.read(), rel)], [])

    def test_echte_werte_weiter_erkannt(self):
        from amw import geheimnis
        privat = "-----BEGIN " + "PRIVATE KEY-----\nMIIEvQ" + "q7Lm2Xv9Rt4Kp8Wn3Bz6Hc1Ys5Jd0FgUa2Ve7Qi" * 2 + "\n-----END PRIVATE KEY-----"
        self.assertEqual([f["art"] for f in geheimnis.pruefen(privat)], ["privater_schluessel"])
        self.assertEqual([f["art"] for f in geheimnis.pruefen(PASSWORT)], ["zuweisung"])

    def test_anzeige_verdeckt_mit_dem_pruefer(self):
        """gespraech.verdecken (Anzeige des Gesprächs) nimmt die Stellen aus geheimnis.pruefen statt dokumente.GEHEIM."""
        from amw import gespraech
        t = gespraech.verdecken(f"Schlüssel {OPENAI} und {PASSWORT}")
        self.assertNotIn(OPENAI[:12], t)
        self.assertNotIn("Kq9#", t)
        self.assertIn("password=" + gespraech.VERDECKT, t)


class Schreibwege(Grund):
    def nachrichten(self):
        return self.con.execute("SELECT count(*) FROM nachricht").fetchone()[0]

    def test_nachricht_abgewiesen_ohne_wert(self):
        vorher = self.nachrichten()
        with self.assertRaises(kern.AmwFehler) as e:
            kern.posten(self.con, self.pid, "CC1", "TL", "info", "Zugang", text=f"hier der Schlüssel: {OPENAI}")
        self.assertIn("openai", str(e.exception))
        self.assertNotIn(OPENAI[:12], str(e.exception))
        with self.assertRaises(kern.AmwFehler):
            kern.posten(self.con, self.pid, "CC1", "TL", "info", PASSWORT)        # auch im Kurztext
        self.assertEqual(self.nachrichten(), vorher)
        kern.posten(self.con, self.pid, "CC1", "TL", "info", "Anleitung", text="api_key=<key> eintragen")   # Platzhalter: geht
        self.assertEqual(self.nachrichten(), vorher + 1)

    def test_beschluss_abgewiesen(self):
        with self.assertRaises(kern.AmwFehler) as e:
            wissen.beschluss_neu(self.con, self.pid, "TL", "Zugang", f"Server-Zugang: {PASSWORT}", "Entwickler")
        self.assertIn("zuweisung", str(e.exception))
        self.assertNotIn("Kq9#", str(e.exception))
        self.assertEqual(self.con.execute("SELECT count(*) FROM beschluss").fetchone()[0], 0)

    def test_dokument_abgewiesen(self):
        pfad = os.path.join(self.ordner.name, "notiz.md")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(f"# Notiz\n\nDatenbank: {PASSWORT}\n")
        with self.assertRaises(kern.AmwFehler) as e:
            dokumente.ablegen(self.con, self.pid, "CC1", pfad)
        self.assertIn("zuweisung", str(e.exception))
        self.assertIn("Zeile 3", str(e.exception))
        self.assertNotIn("Kq9#", str(e.exception))
        self.assertEqual(self.con.execute("SELECT count(*) FROM dokument").fetchone()[0], 0)


if __name__ == "__main__":
    import unittest
    unittest.main()
