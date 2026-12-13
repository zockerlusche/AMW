"""A2826 (TH169, G13 „Keine Geheimnisse“): amw/geheimnis.py erkennt Geheimnisse in Texten – Schlüssel und Tokens bekannter Anbieter,
private Schlüssel, Zuweisungen passwort=/token=/secret= mit Wert, lange zufällige Zeichenfolgen in Schlüsselnähe – und gibt nur Art,
Ort und Zeile zurück, den Wert nie (nur maskiert). Dazu Dateien eines Arbeitsstands, ein Diff und Text-Einträge der Datenbank, nur
lesend und ohne Aufruf nach außen. Beispielwerte und Platzhalter (<key>, xxx, ${VAR} …) sind keine Treffer.
Die Beispiel-Schlüssel unten sind zur Laufzeit zusammengesetzt – sonst stünde in diesem Repo ein Muster, das selbst wie ein Geheimnis aussieht."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import sqlite3
import tempfile
import unittest

from amw import db, geheimnis
from tests.test_leitstand_daten import Grund

# zufällig aussehende Teile, zur Laufzeit verbunden
Z40 = "q7Lm2Xv9Rt4Kp8Wn3Bz6Hc1Ys5Jd0Fg" + "Ua2Ve7Qi"
ANTHROPIC = "sk-" + "ant-api03-" + Z40 + "AA"
OPENAI = "sk-" + "proj-" + Z40
GITHUB = "gh" + "p_" + Z40[:36]
AWS = "AK" + "IA" + "Q7LM2XV9RT4KP8WN"
SLACK = "xo" + "xb-" + "1234567890-" + Z40[:24]
GOOGLE = "AI" + "za" + Z40[:35]
STRIPE = "sk_" + "live_" + Z40[:28]
JWT = "ey" + "JhbGciOiJIUzI1NiJ9." + "ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0." + Z40[:30]
PRIVAT = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + Z40 + "\n-----END RSA PRIVATE KEY-----"


def arten(text):
    return sorted({f["art"] for f in geheimnis.pruefen(text)})


class Erkennen(unittest.TestCase):
    def test_bekannte_anbieter(self):
        for wert, art in ((ANTHROPIC, "anthropic"), (OPENAI, "openai"), (GITHUB, "github"), (AWS, "aws"), (SLACK, "slack"),
                          (GOOGLE, "google"), (STRIPE, "stripe"), (JWT, "jwt")):
            with self.subTest(art=art):
                self.assertEqual(arten(f"Konfiguration: {wert} – bitte nicht weitergeben"), [art])

    def test_privater_schluessel(self):
        self.assertEqual(arten(PRIVAT), ["privater_schluessel"])

    def test_zuweisungen(self):
        for zeile in ('password = "Sommer2026!x"', "DB_PASSWORT=Kq9#mZ2v", "secret: 'w8Hn3Lp0Qz'", "api_key=7f3a9c2e1b8d",  # geheimnis: beispiel
                      '"token": "Zr4Mb7Xq2Np9"', "export CLIENT_SECRET=Hz7Qk2Lm9Wp4"):  # geheimnis: beispiel
            with self.subTest(zeile=zeile):
                self.assertEqual(arten(zeile), ["zuweisung"])

    def test_zufaellige_zeichenfolge_in_schluesselnaehe(self):
        self.assertEqual(arten(f"Der Schlüssel für den Dienst lautet {Z40}"), ["zufall"])
        self.assertEqual(arten(f"Authorization: Bearer {Z40}"), ["zufall"])

    def test_art_ort_zeile_und_nie_der_wert(self):
        text = "erste Zeile\nzweite\nkey: x " + ANTHROPIC + "\n"
        f, = geheimnis.pruefen(text, ort="notiz.txt")
        self.assertEqual((f["art"], f["ort"], f["zeile"]), ("anthropic", "notiz.txt", 3))
        alles = json.dumps(geheimnis.pruefen(text, ort="notiz.txt"))
        self.assertNotIn(ANTHROPIC, alles)
        self.assertNotIn(Z40[:12], alles)                                        # auch kein längeres Stück
        self.assertIn("…", f["maske"])
        f, = geheimnis.pruefen('password = "Sommer2026!x"')  # geheimnis: beispiel
        self.assertNotIn("Sommer", json.dumps(f))

    def test_ein_fund_je_stelle(self):
        self.assertEqual(len(geheimnis.pruefen(f"ANTHROPIC_API_KEY={ANTHROPIC}")), 1)    # Anbieter-Schlüssel in einer Zuweisung: einmal
        self.assertEqual(arten(f"ANTHROPIC_API_KEY={ANTHROPIC}"), ["anthropic"])


class KeineFalschenTreffer(unittest.TestCase):
    def test_platzhalter_und_beispiele(self):
        for zeile in ("api_key=<key>", "password=${DB_PASSWORT}", "token: $TOKEN", "secret=%SECRET%", "password=xxxxxx",
                      "api_key=XXXXXXXXXXXX", "token=••••••", "password=********", "secret=...", "api_key=your_api_key_here",
                      "password=changeme", "token=<dein Token>", "password: beispiel123", "api_key=example", "token=REDACTED",
                      "AWS: AKIAIOSFODNN7EXAMPLE", "sk-ant-xxxxxxxxxxxxxxxxxxxxxxxx", "password = os.environ['PW']",
                      "token = einstellungen.wert('token')", "token=None", "password=", 'secret=""', "api_key = lesen(pfad)",
                      "ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "token = schluessel.erzeugen(projekt)"):
            with self.subTest(zeile=zeile):
                self.assertEqual(geheimnis.pruefen(zeile), [])

    def test_normaler_text_und_code(self):
        for text in ("Der Token-Verbrauch lag heute bei 12 000 Tokens.", "Passwort vergessen? Neu setzen unter Einstellungen.",
                     "sha256 " + "a3f1c9e2b7d4" * 5 + " in dokument_version", "Commit 4826f6061f2e9c3a7b1d0e5f8a9b2c4d6e7f8091",
                     "uid 0f3a9c2e1b8d4f7a6c5e3b2a1d0f9e8c", "def token_zaehlen(text): return len(text.split())",
                     "https://claude.ai/code/session_01H3o9e5niibGGxhY8fv556E"):
            with self.subTest(text=text[:40]):
                self.assertEqual(geheimnis.pruefen(text), [])


class Fehlalarme(unittest.TestCase):
    """A2947 (Schutzbericht D3877, G13): fünf Arten von Fehlalarmen – je Regel der Fehlalarm (kein Fund) und ein echtes
    Schlüssel-Muster in gleicher Form (Fund)."""

    def test_n1_f_string_ausdruck(self):
        for zeile in ('f"X-AMW-Token: {self.token}\\r\\n"', 'f"ANTHROPIC_API_KEY={ANTHROPIC}"', "token={zugang.wert}"):
            with self.subTest(zeile=zeile):
                self.assertEqual(geheimnis.pruefen(zeile), [])
        self.assertEqual(arten("f\"X-AMW-Token: {'Zr4Mb7Xq2Np9'}\\r\\n\""), ["zuweisung"])   # geheimnis: beispiel – fester Wert im Ausdruck
        self.assertEqual(arten('f"X-AMW-Token: Zr4Mb7Xq2Np9{rest}"'), ["zuweisung"])  # geheimnis: beispiel

    def test_n2_deutsche_anfuehrungszeichen(self):
        for zeile in ("CSS „--token: #c9a0ff“ bleibt", "CSS “--token: #c9a0ff” bleibt", "Wert „token: none“"):
            with self.subTest(zeile=zeile):
                self.assertEqual(geheimnis.pruefen(zeile), [])
        f, = geheimnis.pruefen("Zugang „token: Kq9#mZ2vLp“ bitte")  # geheimnis: beispiel
        self.assertEqual((f["art"], f["maske"]), ("zuweisung", "… (10 Zeichen)"))              # ohne die Anführungszeichen

    def test_n3_wortliste_mit_schraegstrichen(self):
        self.assertEqual(geheimnis.pruefen("Rückkehr mit Prüfung Signatur RS256/iss/aud/azp/exp/iat/nbf/nonce, Zugang über Token"), [])
        self.assertEqual(arten("Zugang über Token q7Lm2Xv9/Rt4Kp8Wn3/Bz6Hc1Ys5Jd0Fg"), ["zufall"])   # geheimnis: beispiel – Base64 mit Schrägstrichen

    def test_n5_pfade(self):
        for zeile in ('statusLine = {"command":"C:/Users/name/AppData/Local/Programs/Python/Python312/python.exe F:/x/s.py"} token',
                      "Zugang: /home/name/Projekte/Werkzeug2026/bin/starten.sh",
                      r"api_key = C:\Users\name\AppData\Roaming\Werkzeug\schluessel.txt",
                      r"token = D:\Daten\Zugang\token2026.json"):
            with self.subTest(zeile=zeile[:40]):
                self.assertEqual(geheimnis.pruefen(zeile), [])
        self.assertEqual(arten("Zugang: q7Lm2Xv9Rt4Kp8Wn3Bz6Hc1Ys5Jd0Fg/Ua2Ve7Qi"), ["zufall"])        # geheimnis: beispiel – Schlüssel, kein Pfad
        self.assertEqual(arten(r"token = Kq9mZ2vLp\Rt4Kp8"), ["zuweisung"])  # geheimnis: beispiel

    def test_n4_zeilenvermerk_beispiel_nur_in_dateien_unter_tests(self):
        """P1945: der Vermerk gilt nur beim Prüfen von Dateien unter tests/ – nie für Nachrichten, Dokumente, Gespräche, nie in amw/."""
        mit = 'password = "Sommer2026!x"  # geheimnis: beispiel\nkey = "' + ANTHROPIC + '"  #geheimnis:beispiel\n'
        ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(ordner.cleanup)
        for rel in ("tests/x.py", "amw/x.py"):
            os.makedirs(os.path.join(ordner.name, os.path.dirname(rel)), exist_ok=True)
            with open(os.path.join(ordner.name, rel), "w", encoding="utf-8") as f:
                f.write(mit + ('a = 1  # geheimnis: beispiel\npassword = "Sommer2026!x"\n' if rel.startswith("tests") else ""))
        f = geheimnis.dateien_pruefen(ordner.name, ["tests/x.py", "amw/x.py"])
        self.assertEqual(sorted((x["ort"], x["art"], x["zeile"]) for x in f),
                         [("amw/x.py", "anthropic", 2), ("amw/x.py", "zuweisung", 1), ("tests/x.py", "zuweisung", 4)])  # nur die eigene Zeile
        f = geheimnis.dateien_pruefen(ordner.name)                                  # ohne Liste: Pfade mit os.sep
        self.assertEqual(sorted(x["ort"].replace(os.sep, "/") for x in f), ["amw/x.py", "amw/x.py", "tests/x.py"])
        # Nachricht, Dokument, Gespräch: der Vermerk bringt keinen Schlüssel durch
        self.assertEqual(arten(mit), ["anthropic", "zuweisung"])
        self.assertEqual(arten("key " + ANTHROPIC + "  # geheimnis: beispiel"), ["anthropic"])
        self.assertNotIn(ANTHROPIC, geheimnis.verdecken("key " + ANTHROPIC + "  # geheimnis: beispiel"))


class Dateien(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)

    def schreiben(self, rel, inhalt, binaer=False):
        p = os.path.join(self.ordner.name, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(inhalt if binaer else inhalt.encode("utf-8"))

    def test_arbeitsstand(self):
        self.schreiben("src/einstellung.py", "x = 1\nAPI_KEY = '" + OPENAI + "'\n")
        self.schreiben("doc/anleitung.md", "Trag deinen Schlüssel ein: api_key=<key>\n")
        self.schreiben(".git/config", "token=" + GITHUB + "\n")                       # Git-Interna nicht
        self.schreiben("node_modules/x/index.js", "var k='" + OPENAI + "'")            # fremde Pakete nicht
        self.schreiben("bild.png", b"\x89PNG\x00\x00" + ANTHROPIC.encode(), binaer=True)   # Binärdateien nicht
        f = geheimnis.dateien_pruefen(self.ordner.name)
        self.assertEqual([(x["art"], x["ort"].replace(os.sep, "/"), x["zeile"]) for x in f], [("openai", "src/einstellung.py", 2)])

    def test_diff_nur_hinzugefuegte_zeilen(self):
        diff = ("diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -10,3 +10,4 @@ def f():\n     a = 1\n"
                "-    password = 'Alt2025!xyz'\n+    password = 'Neu2026!xyz'\n+    b = 2\n     c = 3\n")  # geheimnis: beispiel
        f, = geheimnis.diff_pruefen(diff)
        self.assertEqual((f["art"], f["ort"], f["zeile"]), ("zuweisung", "app.py", 11))


class Datenbank(Grund):
    def test_text_eintraege_nur_lesend(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=db.jetzt(), von="CC1", art="info", kurz="Zugang",
                         text="hier der Schlüssel: " + ANTHROPIC + "  # geheimnis: beispiel")   # P1945: Vermerk zählt hier nicht
            db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=db.jetzt(), von="CC1", art="info", kurz="harmlos",
                         text="api_key=<key> eintragen")
            db.einfuegen(self.con, "beschluss", projekt_id=self.pid, zeit_utc=db.jetzt(), stichwort="Zugang", regel="password: Kq9#mZ2vLp",  # geheimnis: beispiel
                         quelle="Test", angelegt_von="TL", angelegt_utc=db.jetzt())
            did = db.einfuegen(self.con, "dokument", projekt_id=self.pid, titel="Notiz", art="bericht", angelegt_von="CC1",
                               angelegt_utc=db.jetzt())
            db.einfuegen(self.con, "dokument_version", dokument_id=did, nr=1, sha256="0" * 64, endung=".md", groesse=1, von="CC1",
                         zeit_utc=db.jetzt(), suchtext="Zeile eins\nAWS " + AWS)
        lesen = sqlite3.connect(f"file:{os.environ['AMW_DB']}?mode=ro", uri=True)        # schreiben ginge gar nicht
        self.addCleanup(lesen.close)
        f = geheimnis.datenbank_pruefen(lesen, self.pid)
        self.assertEqual(sorted((x["art"], x["ort"].split(" ")[0][0], x["zeile"]) for x in f),
                         [("anthropic", "#", 1), ("aws", "D", 2), ("zuweisung", "B", 1)])
        self.assertNotIn(ANTHROPIC, json.dumps(f))
        self.assertEqual(lesen.total_changes, 0)


class OhneAussen(unittest.TestCase):
    def test_kein_netz_kein_prozess_kein_schreiben(self):
        with open(geheimnis.__file__, encoding="utf-8") as f:
            quelle = f.read()
        for wort in ("urllib", "requests", "socket", "http.client", "subprocess", "os.system", "db.schreiben", "INSERT", "UPDATE ",
                     "DELETE"):
            self.assertNotIn(wort, quelle, wort)


if __name__ == "__main__":
    unittest.main()
