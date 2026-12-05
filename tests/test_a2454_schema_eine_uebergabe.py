"""A2454 (Befund A2445: DB-lastige Testmodule bis 7× langsamer unter paralleler Last): db.anlegen legt das Schema in EINER Übergabe an
statt je Anweisung einzeln – das Ergebnis ist dasselbe Schema, Anweisung für Anweisung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import sqlite3
import tempfile
import unittest

from amw import db


class EineUebergabe(unittest.TestCase):
    def test_gleiches_schema_wie_einzeln(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            con = db.anlegen(os.path.join(d, "neu.db"))
            neu = sorted(tuple(x) for x in con.execute("SELECT type, name, tbl_name, coalesce(sql, '') FROM sqlite_master"))
            version = con.execute("PRAGMA user_version").fetchone()[0]
            con.close()
            alt = sqlite3.connect(os.path.join(d, "alt.db"))
            with open(os.path.join(db.HIER, "schema.sql"), encoding="utf-8") as f:
                alt.executescript(f.read())                                      # wie vorher: jede Anweisung für sich
            vorher = sorted(tuple(x) for x in alt.execute("SELECT type, name, tbl_name, coalesce(sql, '') FROM sqlite_master"))
            alt.close()
        self.assertEqual(neu, vorher)
        self.assertEqual(version, db.SCHEMA_VERSION)
        self.assertGreater(len(neu), 100)


if __name__ == "__main__":
    unittest.main()
