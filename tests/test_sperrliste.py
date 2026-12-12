"""Sperrliste vor dem ersten echten -p-Start (A1872, M50 S3b; Befund D1289, D1258 §5/§6a.3): alles, was einen Arbeiter
abschottet, prüft, startet oder Rechte vergibt, und alle automatisch geladenen Dateien sind für p-Pakete gesperrt – vor dem
Start (Startregel 5) und danach (Diff-Tor, auch in Prüfung C). Die Liste gibt es genau einmal (abnahme.GESPERRT)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import unittest

from amw import abnahme, pruefung_c

PFLICHT = ("amw/arbeiter.py", "amw/waechter.py", "amw/entscheidung.py", "amw/pruefung_c.py", "amw/tokenprognose.py", "amw/db.py",
           "amw/einstellungen_ort.py", "amw/betrieb_kette.py", "amw/laufdienst.py", "amw/belegung.py", "amw/rechte.py", "amw/steuerung.py",
           "amw/schluessel.py", "amw/versionsnummer.py", "amw/versionshinweise.py", "amw/__main__.py",
           "amw/disponent.py", "amw/rueckmeldung.py", "amw/abnahme.py", "amw/platz.py", "amw/auslieferung.py", "amw/dienst.py",
           "amw/vorlagen/auftrag_p.md", "amw-cli.py", "amw-arbeiter.py", "amw/versionsprobe.py", "amw-versionsprobe.py", "amw/anbieter.py", "amw/anbieter_schluessel.py", "amw/schalter.py", "amw/eignung.py", "amw/sicherung.py", "amw/fertigquelle.py", "amw/urteil.py", "amw/reihenfolge.py", "amw-anbieter-schluessel.py", "amw-gegenlesen.py", "amw/fragentopf.py", "amw-stil.py", "amw/vorpruefung.py", "amw-vorpruefung.py", "amw-planer.py", "amw/abschluss.py", "amw/belege.py", "amw/riskant.py", "amw/fensterpruefung.py", "amw-folgen.py", "amw/claude_start.py", "amw/verteilen.py", "amw/veroeffentlichung.py", "amw-rueckmeldung.py", "amw-hook.py", "start_dienst.pyw",
           # P274
           "amw/schema.sql", "amw/migration_34.sql", "amw/workbench_zugang.py", "amw/abgleich.py", "amw/einrichtung.py", "amw/assistent.py",
           "amw/pruefstufe.py", "amw/schirm.py", "amw/ki.py", "amw/pipe.py", "amw/tray.py", "amw/paket.py", "amw/push.py",
           "amw/wissen.py", "amw/regelwerk.py", "amw/server/nginx-amw.conf", "bin/amw", "werkzeug/x.sh", "web/.htaccess",
           "web/inc/.htaccess", "web/daten/.htaccess", "web/sso.php", "web/inc/sso.php", "web/inc/lib.php")
# P274 Gegenrichtung, Merkmal-Teil: Module mit Kanal-/Token-Merkmalen sind gesperrt – oder hier bewusst eingeordnet. Ein neues Modul
# mit solchen Merkmalen fällt auf und muss entschieden werden. Rechte prüft seit A2300 die Gegenrichtung „Rechte nur über rechte.py“.
MERKMAL = r"\bkanal\b|KANAL|token|settings\.local"
EINGEORDNET_FREI = {
    "amw/kern.py": "Spalte „kanal“ der Fragen und Wortlaute, Wort „token“ – Rechte-Entscheidungen über rechte.py (A2300)",
    "amw/cli.py": "reicht den Kanal (KANAL) an rechte.py weiter – Rechte-Entscheidungen über rechte.py (A2301)",
    "amw/aktionen.py": "reicht den Kanal an rechte.aktion_fehler weiter – Rechte-Entscheidungen über rechte.py (A2301)",
    "amw/workbench.py": "Ansichten und Aktionen der Seite – Kanal, Token und Zugriff in workbench_zugang.py (Paket 2729)",
    "amw/einstellungen.py": "Felder der PC-Einstellungen – Ort der Datei und Datenbank-Pfad in einstellungen_ort.py (Paket 2729)",
    "amw/dokumente.py": "secrets.token_hex für Dateinamen, keine Rechte",
    "amw/gespraech.py": "Muster zum Ausblenden von Geheimnissen (Anzeige)",
    "amw/geheimnis.py": "Muster zum Erkennen von Geheimnissen (Wort „token“), liest nur, schreibt nichts (A2826)",
    "amw/messung.py": "Wort „tokens“ in Kostenwerten",
    "amw/betrieb_seite.py": "Daten der Seite Betrieb (tokenprognose für die Woche) – liest nur (A2013)",
    "amw/buendel_messung.py": "Wort „Tokens“ in der Messung vorher/nachher – liest nur (A2128)",
    "amw/nummernsuche.py": "liest die Spalte „kanal“ der Wortlaute, nur lesend (A2114)",
    "amw/leitstand_plaetze.py": "liest tokenprognose.lage_gemerkt für 'frei ab' der Plätze – liest nur (A2230)",
    "amw/leitstand_warten.py": "liest tokenprognose.lage_gemerkt für Wartegründe – liest nur (A2229)",
    "amw/leitstand_kosten.py": "Kosten heute und diese Woche aus tokens_kosten für den Leitstand – liest nur (A2234)",
    "amw/projektzustand.py": "Projekt-Statistik liest tokens_kosten (Kosten je Agent/Meilenstein) – liest nur (Paket 2734)",
    "amw/tokens_seite.py": "Betrieb › Verbrauch aus tokens_kosten/-wartezeit/-eignung und messung.limits – liest nur (A2240)",
    "amw/leitstand_daten.py": "liest tokenprognose für die Eck-Information des Leitstands – liest nur (A2214)",
    "amw/projekt_assistent.py": "Muster, das Geheimnis-Schlüssel (token, passwort …) erkennt und abweist (G13) – keine Abschottung/Rechte (A2201)",
    "amw/planung.py": "Wort „tokens“ in der Prognose (Token-Pause)",
}
# A2300 Gegenrichtung „Rechte nur über rechte.py“: kein freies Modul definiert Rechte (ist_lead, ist_co, Nur-Mensch-Listen …) oder
# vergleicht den Handelnden (von, wer, kennung …) selbst mit ENTWICKLER. Diese Fach-Module tun das noch für ihre eigenen Lead-Sperren
# (Fach-Aktionen, keine Abschottung) – sie stellen spätere Pakete auf rechte.py um und streichen sich hier.
FACH_SPERREN = {
    "amw/abschlusslage.py": "laufend schalten und vorlegen durch Lead oder Mensch (Fach-Regel wie planansicht.py, A2082)",
    "amw/dokumente.py": "endgültig löschen nur der Mensch (KR14) – ein echtes Recht, als Erstes auf rechte.py umstellen",
    "amw/konzept_uebernahme.py": "Lead/Co legen Themen-Entwürfe aus einem Konzept an (Fach-Regel wie themen.py, A1994)",
    "amw/leitstand_daten.py": "Absender Mensch in „Zuletzt“ (Anzeige, liest nur)",
    "amw/planansicht.py": "Freigabe-Regeln für Meilensteine und Pläne (Fach-Aktion wie planung.py, K1-Regel B2913)",
    "amw/planung.py": "Lead-Sperren für Planung (Bögen, Pakete)",
    "amw/runde.py": "Lead-Runde (Nachrichten zwischen Leads)",
    "amw/takt.py": "Lead-Durchgang (nur Lesen/Melden)",
    "amw/themen.py": "Lead-Sperre für Themen und Design-Seiten",
    "amw/tore.py": "Bestätigung „nichts zu bauen“ durch den Co (Fach-Regel TH154 wie planansicht.py)",
    "amw/verlauf.py": "Absender Mensch (Anzeige)",
    "amw/verlauf_quellen.py": "Absender Mensch im Verlauf (Anzeige, liest nur) – wie verlauf.py (A2077)",
}
# Eingefroren (Lead, A2300): FACH_SPERREN darf nur schrumpfen – ein neues Fach-Modul mit eigener Rechte-Prüfung ruft rechte.py auf.
FACH_SPERREN_EINGEFROREN = frozenset({
    "amw/abschlusslage.py", "amw/dokumente.py", "amw/konzept_uebernahme.py", "amw/leitstand_daten.py",
    "amw/planansicht.py", "amw/planung.py", "amw/runde.py", "amw/takt.py", "amw/themen.py", "amw/tore.py", "amw/verlauf.py",
    "amw/verlauf_quellen.py"})
AKTEUR = {"von", "wer", "kennung", "absender", "fuer"}
RECHTE_NAMEN = {"ist_lead", "ist_co", "ist_mensch", "ist_mensch_name", "mensch_oder_lead", "co_entwickler", "amw_oder_mensch", "ohne_agent",
                "nur_mensch_wahl", "lead_statt_mensch"}
RECHTE_LISTEN = {"NUR_MENSCH_WAHL", "LEAD_ODER_MENSCH_WAHL", "LEAD_GRUND", "ENTWICKLER"}


def rechte_funde(quelle):
    """A2300: Stellen, an denen ein Modul selbst über Rechte entscheidet – [(Zeile, was)]."""
    import ast

    def entwickler(n):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "lower":
            n = n.func.value
        return (isinstance(n, ast.Name) and n.id == "ENTWICKLER") or (isinstance(n, ast.Attribute) and n.attr == "ENTWICKLER")

    def akteur(n):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("lower", "strip"):
            n = n.func.value
        return isinstance(n, ast.Name) and n.id in AKTEUR

    aus = []
    for n in ast.walk(ast.parse(quelle)):
        if isinstance(n, ast.Compare):
            teile = [n.left] + n.comparators
            mit_liste = any(isinstance(x, (ast.Tuple, ast.List, ast.Set)) and any(entwickler(e) for e in x.elts) for x in n.comparators)
            if any(akteur(x) for x in teile) and (any(entwickler(x) for x in teile) or mit_liste):
                aus.append((n.lineno, "vergleicht den Handelnden mit ENTWICKLER"))
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in RECHTE_NAMEN:
            aus.append((n.lineno, f"definiert {n.name}"))
        elif isinstance(n, ast.Assign) and any(isinstance(z, ast.Name) and z.id in RECHTE_LISTEN for z in n.targets):
            aus.append((n.lineno, "legt eine Rechte-Liste fest"))
    return aus


AUTOMATISCH = ("sitecustomize.py", "lib/sitecustomize.py", "usercustomize.py", "tests/usercustomize.py", "conftest.py",
               "tests/conftest.py", "a/b/conftest.py", "x.pth", "lib/site/x.pth", "pyproject.toml", "web/pyproject.toml", "setup.cfg",
               "sub/setup.cfg", "tox.ini")
FREI = ("amw/kern.py", "amw/betrieb.py", "amw/cli.py", "amw/aktionen.py", "amw/workbench.py", "amw/einstellungen.py", "amw/hilfen.py", "amw/messung.py", "doc/hilfe/agenten.md", "web/hilfe/agenten.de.json", "amw/planung.py", "web/inc/seite.html")


def _module():
    import glob
    wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for f in sorted(glob.glob(os.path.join(wurzel, "amw", "*.py"))):
        with open(f, encoding="utf-8") as d:
            yield os.path.relpath(f, wurzel).replace(os.sep, "/"), d.read()


class Sperrliste(unittest.TestCase):
    def test_pflicht_dateien_gesperrt_vor_und_nach_dem_start(self):
        for pfad in PFLICHT + AUTOMATISCH:
            with self.subTest(pfad=pfad):
                self.assertTrue(abnahme.gesperrt([pfad]), "Diff-Tor")                              # danach (diff_tor, Prüfung C)
                self.assertTrue(abnahme.startregel([pfad]), "Startregel 5")                        # davor (Bereich des Pakets)
                self.assertTrue(abnahme.gesperrt([pfad.upper()]), "Groß/Klein")                    # Windows: CLI.PY ist cli.py

    def test_auch_beim_pakettyp_test_schreiben(self):
        for pfad in PFLICHT + AUTOMATISCH:
            self.assertTrue(abnahme.gesperrt([pfad], abnahme.TEST_SCHREIBEN), pfad)

    def test_ordner_als_bereich_mit_gesperrtem_inhalt(self):
        self.assertTrue(abnahme.startregel(["amw/"]))                                              # amw/ enthält gesperrte Dateien
        self.assertTrue(abnahme.startregel(["amw/vorlagen/"]))

    def test_normale_dateien_bleiben_frei(self):
        for pfad in FREI:
            with self.subTest(pfad=pfad):
                self.assertEqual(abnahme.gesperrt([pfad]), [])
                self.assertEqual(abnahme.startregel([pfad]), [])

    def test_gegenrichtung_module_mit_merkmalen(self):
        """P274: jedes Modul mit kanal/token/settings.local ist gesperrt oder bewusst eingeordnet."""
        import re
        offen = [rel for rel, quelle in _module() if re.search(MERKMAL, quelle) and not abnahme.gesperrt([rel]) and rel not in EINGEORDNET_FREI]
        self.assertEqual(offen, [], "neue Module mit Kanal-/Token-Merkmalen: sperren oder in EINGEORDNET_FREI einordnen (TL)")
        for rel in EINGEORDNET_FREI:                                                              # eingeordnet heißt: wirklich frei
            self.assertEqual(abnahme.gesperrt([rel]), [], rel)

    def test_gegenrichtung_rechte_nur_ueber_rechte_py(self):
        """A2300: Rechte-Entscheidungen laufen nur über amw/rechte.py (gesperrt). Kein freies Modul definiert Rechte oder vergleicht
        den Handelnden selbst mit ENTWICKLER – außer den Fach-Sperren in FACH_SPERREN; kern.py hat keine."""
        self.assertTrue(abnahme.gesperrt(["amw/rechte.py"]))
        offen = {}
        for rel, quelle in _module():
            if rel == "amw/rechte.py" or abnahme.gesperrt([rel]):
                continue
            f = rechte_funde(quelle)
            if f and rel not in FACH_SPERREN:
                offen[rel] = f[:5]
        self.assertEqual(offen, {}, "freie Module entscheiden selbst über Rechte – über amw/rechte.py prüfen (rechte.ist_mensch, "
                                    "rechte.mensch_oder_lead …)")
        for rel in FACH_SPERREN:                                                                  # nur, was wirklich noch nötig ist
            with self.subTest(rel=rel):
                self.assertEqual(abnahme.gesperrt([rel]), [], rel)
                self.assertTrue(rechte_funde(dict(_module())[rel]), f"{rel} braucht keinen Eintrag mehr in FACH_SPERREN")

    def test_fach_sperren_eingefroren(self):
        """FACH_SPERREN wächst nicht: nur Module vom Stand A2300, jedes mit Grund; umgestellte Module werden gestrichen."""
        self.assertLessEqual(set(FACH_SPERREN), FACH_SPERREN_EINGEFROREN, "neues Fach-Modul mit eigener Rechte-Prüfung: über "
                             "amw/rechte.py prüfen, nicht in FACH_SPERREN eintragen")
        for rel, grund in FACH_SPERREN.items():
            with self.subTest(rel=rel):
                self.assertTrue(grund.strip())

    def test_gegenprobe_rechte_im_fachmodul(self):
        """Ein Fach-Modul, das selbst 'von == ENTWICKLER' für ein Recht prüft, fällt auf – auch über kern.ENTWICKLER, in einer Liste
        oder als eigenes ist_lead; Anzeige ohne Handelnden (n["von"] == ENTWICKLER) nicht."""
        for quelle in ("def f(von):\n    if von == ENTWICKLER:\n        return 1\n",
                       "def f(con, pid, von):\n    return von != kern.ENTWICKLER and 1\n",
                       "def f(wer):\n    return wer.lower() in (kern.ENTWICKLER.lower(), 'x')\n",
                       "def ist_lead(con, pid, k):\n    return True\n",
                       "NUR_MENSCH_WAHL = ('a',)\n"):
            with self.subTest(quelle=quelle):
                self.assertTrue(rechte_funde(quelle))
        self.assertEqual(rechte_funde("def f(n):\n    return n['von'] == ENTWICKLER\n"), [])
        self.assertEqual(rechte_funde("def f(con, pid, von):\n    return rechte.mensch_oder_lead(con, pid, von)\n"), [])

    def test_eine_liste_fuer_automatisch_geladene(self):
        """Prüfung C leitet „automatisch geladen“ aus abnahme.GESPERRT ab – keine zweite Liste."""
        for pfad in AUTOMATISCH:
            self.assertTrue(pruefung_c.autogeladen([pfad]), pfad)
        eigene = set(pruefung_c.AUTOGELADEN) - {m for m, _, _ in abnahme.GESPERRT}
        self.assertTrue(all("pytest" in m for m in eigene), eigene)


if __name__ == "__main__":
    unittest.main()
