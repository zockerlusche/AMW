"""A2335 (TH177 F7 A2): Ordner über den Windows-Dialog „Ordner auswählen“, den der Dienst auf dem PC öffnet – nur am PC, Abbruch
ändert nichts, ein Dialog zur Zeit, das Textfeld bleibt. Der echte Dialog lief in der Kleinprobe L4760 (D2430); hier ersetzt
eine Attrappe den Dialog-Prozess (_starten)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import abnahme, aktionen, db, kern, ordnerdialog, workbench


class antwort:
    """Attrappe des Dialog-Prozesses: schreibt, was der Mensch gewählt hätte ("" = Abbrechen)."""
    def __init__(self, pfad):
        self.pfad, self.aufrufe = pfad, []

    def __call__(self, titel, start, ziel, frist_s):
        self.aufrufe.append((titel, start, frist_s))
        with open(ziel, "w", encoding="utf-8") as f:
            f.write(self.pfad)


@unittest.skipUnless(os.name == "nt", "Ordnerdialog nur unter Windows")
class Waehlen(unittest.TestCase):
    def test_gewaehlter_ordner_in_windows_schreibweise(self):
        a = antwort("F:/projekte/webshop")
        with mock.patch.object(ordnerdialog, "_starten", a):
            self.assertEqual(ordnerdialog.waehlen("Projektordner"), {"pfad": os.path.normpath("F:/projekte/webshop")})
        self.assertEqual(a.aufrufe, [("Projektordner", "", ordnerdialog.FRIST_S)])

    def test_abbrechen_liefert_leer(self):
        with mock.patch.object(ordnerdialog, "_starten", antwort("")):
            self.assertEqual(ordnerdialog.waehlen(), {"pfad": ""})

    def test_start_nur_wenn_es_den_ordner_gibt(self):
        with tempfile.TemporaryDirectory() as d:
            a = antwort("")
            with mock.patch.object(ordnerdialog, "_starten", a):
                ordnerdialog.waehlen("x", f'"{d}"')
                ordnerdialog.waehlen("x", os.path.join(d, "gibt-es-nicht"))
            self.assertEqual([s for _, s, _ in a.aufrufe], [d, ""])

    def test_frist_schliesst_wie_abbrechen(self):
        def haengt(titel, start, ziel, frist_s):
            raise subprocess.TimeoutExpired("pythonw", frist_s)
        with mock.patch.object(ordnerdialog, "_starten", haengt):
            self.assertEqual(ordnerdialog.waehlen(), {"pfad": "", "frist": True})
        with mock.patch.object(ordnerdialog, "_starten", antwort("C:/a")):
            self.assertEqual(ordnerdialog.waehlen()["pfad"], os.path.normpath("C:/a"))     # danach geht der nächste wieder

    def test_ein_dialog_zur_zeit(self):
        self.assertTrue(ordnerdialog._OFFEN.acquire(blocking=False))
        try:
            with self.assertRaisesRegex(kern.AmwFehler, "schon offen"):
                ordnerdialog.waehlen()
        finally:
            ordnerdialog._OFFEN.release()

    def test_temp_datei_bleibt_nicht_liegen(self):
        ziele = []

        def merken(titel, start, ziel, frist_s):
            ziele.append(ziel)
        with mock.patch.object(ordnerdialog, "_starten", merken):
            ordnerdialog.waehlen()
        self.assertFalse(os.path.exists(ziele[0]))

    def test_dialog_prozess_ist_gueltiges_python_und_liegt_oben(self):
        compile(ordnerdialog.KIND, "kind", "exec")
        self.assertIn("askdirectory", ordnerdialog.KIND)
        self.assertIn("'-topmost', True", ordnerdialog.KIND)
        self.assertIn("FlashWindowEx", ordnerdialog.KIND)                     # Lead #37336: Taskleiste blinkt
        self.assertNotIn("SetForegroundWindow", ordnerdialog.KIND)            # kein Fokus-Trick
        self.assertNotIn("AttachThreadInput", ordnerdialog.KIND)
        with mock.patch.object(ordnerdialog.subprocess, "run") as run:
            ordnerdialog._starten("T", "", "z.txt", 5)
        befehl, k = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(befehl[1:], ["-c", ordnerdialog.KIND, "T", "", "z.txt"])
        self.assertEqual(k["timeout"], 5)
        self.assertIn("creationflags", k)


class NurAmPc(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": pfad})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Laden", angelegt_utc=db.jetzt())

    def test_am_pc_der_dienst_oeffnet_den_dialog(self):
        with mock.patch.object(ordnerdialog, "waehlen", return_value={"pfad": "F:\\laden"}) as w:
            r = aktionen.ausfuehren(self.con, self.pid, "/api/ordner/waehlen", {"titel": "Projektordner", "start": "F:\\"}, "seite")
        self.assertEqual(r, {"pfad": "F:\\laden"})
        w.assert_called_once_with("Projektordner", "F:\\")

    def test_online_nicht(self):
        with mock.patch.object(ordnerdialog, "waehlen") as w:
            with self.assertRaisesRegex(aktionen.Ungueltig, "am PC"):
                aktionen.ausfuehren(self.con, self.pid, "/api/ordner/waehlen", {}, "bruecke")
            with self.assertRaises(aktionen.Ungueltig):                                    # online: Rechte oder „am PC“
                aktionen.ausfuehren(self.con, self.pid, "/api/ordner/waehlen", {}, "netz")
        w.assert_not_called()

    def test_fehler_als_meldung(self):
        with mock.patch.object(ordnerdialog, "waehlen", side_effect=kern.AmwFehler("Ein Ordnerdialog ist schon offen")):
            with self.assertRaisesRegex(aktionen.Ungueltig, "schon offen"):
                aktionen.ausfuehren(self.con, self.pid, "/api/ordner/waehlen", {}, "seite")


class Seite(unittest.TestCase):
    def test_knopf_neben_dem_feld_textfeld_bleibt(self):
        html = workbench.seite()
        self.assertIn('schicken("/api/ordner/waehlen", { titel: t("np_ordner"), start: ordner.value.trim() })', html)
        self.assertIn("if (r.pfad) { ordner.value = r.pfad;", html)                       # Abbrechen: Feld bleibt, wie es war
        self.assertIn("np-ordner-wahl", html)
        self.assertIn("ordner.replaceWith(wahl);", html)                                    # neben das Feld, das Textfeld bleibt
        for x in ("Ordner wählen …", "Der Ordnerdialog ist offen – einmal anklicken",
                  "Choose folder …", "The folder dialog is open – click it once"):
            self.assertIn(x, html)

    def test_warten_auf_den_menschen_ist_keine_langsame_anfrage(self):
        import inspect
        self.assertIn('"/api/ordner/waehlen" else 1e9)', inspect.getsource(workbench))

    def test_gesperrt(self):
        self.assertIn("amw/ordnerdialog.py", [m for m, _, _ in abnahme.GESPERRT])


if __name__ == "__main__":
    unittest.main()
