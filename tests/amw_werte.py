"""A3076 (ein Kern für alle Projekte): Hilfe für Tests. Die AMW hat ihre Bündel- und Testbefehle seit migration_48 als Projektwerte –
wie jedes Projekt. Tests, die „das Projekt AMW“ nachstellen, schreiben dieselben Werte in die Test-DB, statt den Ordner der AMW
vorzutäuschen (der Ordner spielt keine Rolle mehr)."""
import json

from amw import db

# genau die Werte, die migration_48 dem Projekt im AMW-Ordner gibt
WERTE = {"version_datei": "amw/__init__.py", "changelog_datei": "CHANGELOG.md",
         "buendel_schritt": json.dumps({"befehl": "python -X utf8 amw-cli.py web bauen",
                                        "dateien": ["web/inc/VERSION", "web/hilfe/*.json", "web/inc/seite.html"]}),
         "gesamtlauf_befehl": "python -X utf8 -m amw.testlauf", "dienst_meldungen": "an"}


def setzen(con, pid, **mehr):
    """Die Projektwerte der AMW (WERTE, dazu mehr) direkt in projekt.einstellungen der Test-DB schreiben."""
    with db.schreiben(con):
        e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({**e, **WERTE, **mehr}), pid))


def entfernen(con, pid):
    """Die Werte wieder weg – für ein Projekt, das sie nicht hat."""
    with db.schreiben(con):
        e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({k: v for k, v in e.items() if k not in WERTE}), pid))
