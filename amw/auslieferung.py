"""Release-Kette als ein Befehl (A1644): `amw release ausliefern --zweig X` – erst alle Vorbedingungen prüfen, dann ohne
weiteres Nachdenken: Sicherung, Fast-Forward, Tag, Dienst neu (Version und Schema prüfen), Push, GitHub-Release,
Web-Abzug (rechnet die Kette selbst als leichten Lauf), Versionszeile aus dem CHANGELOG und EINE
Meldung „Version x live“ (Info, weckt nicht).

Vorbedingungen (alle vor dem ersten verändernden Schritt): Prüfung GRÜN auf genau diesem Stand; Merge-OK des Leads für
die Aufgabe der Prüfung; Gesamtlauf mit rc 0 auf diesem Stand (oder ausdrücklich angegebener Lauf; ohne Lauf nur mit einer
Ausnahme, die der Lead in der AMW vermerkt hat: freigabe merge … --ausnahme „Grund“); main lässt sich per
Fast-Forward nachziehen; Arbeitsbaum sauber; Tag gibt es noch nicht.
Fehler: Stopp mit einer klaren Zeile – was schon erledigt ist und was fehlt. Nichts wird zurückgedreht (ein gepushter Tag
bleibt), es geht auch nichts halb weiter.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

from . import betrieb, db, freigabereif, kern

# Web-Abzug: die Kette rechnet ihn selbst als leichten Lauf (Befund 14.11.: als Dienst-Lauf lehnte der Dienst ihn ab, wenn
# für den Agenten kein Arbeitsordner eingetragen ist – zu Recht, der Dienst rechnet nur in eingetragenen Ordnern).
# Seit 1.118.1: kein Subtree-Split mehr (läuft die ganze Geschichte ab – 15.11. zweimal über 10 bzw. 30 Minuten), sondern ein
# Commit mit dem Baum <Stand>:web und origin/web als Eltern – Sekunden, immer Fast-Forward, der Inhalt ist derselbe.
WEB_AUTOR = ["-c", "user.name=AMW", "-c", "user.email=amw@invalid"]
DIENST_WARTEN_S = 90
WEB_FRIST_S = 600
KETTE = "AMW"                    # A1952: Läufe der Kette selbst (Web-Abzug) – nie gegen die Läufe des ausliefernden Agenten


def web_commit(lauf, version, sha, kurz):
    """Den web-Zweig auf den Stand bringen: Baum <sha>:web als neuer Commit über origin/web (Fast-Forward), Push.
    lauf(befehl) → (rc, Ausgabe). Rückgabe (rc, Ausgabe). Unverändert: nichts zu tun."""
    rc, aus = lauf(["git", "fetch", "origin", "web"])
    eltern = []
    if rc == 0:
        rc, alt = lauf(["git", "rev-parse", "origin/web"])
        if rc == 0 and alt.strip():
            eltern = ["-p", alt.strip()]
    rc, baum = lauf(["git", "rev-parse", f"{sha}:web"])
    if rc != 0:
        return rc, baum
    baum = baum.strip()
    if eltern:
        rc, alter_baum = lauf(["git", "rev-parse", "origin/web^{tree}"])
        if rc == 0 and alter_baum.strip() == baum:
            return 0, "web unverändert"
    rc, neu = lauf(["git", *WEB_AUTOR, "commit-tree", baum, *eltern, "-m", f"web {version} ({sha[:8]})"])
    if rc != 0:
        return rc, neu
    neu = neu.strip()
    lauf(["git", "branch", "-f", f"web-{kurz}", neu])
    return lauf(["git", "push", "origin", f"{neu}:refs/heads/web"])


def patch_ids(repo, basis, sha):
    """{Commit: patch-id} der Commits basis..sha – gleicher Inhalt ergibt dieselbe ID, auch nach dem Neu-Aufsetzen (A1814).
    Leeres Ergebnis, wenn git nicht antwortet."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        log = subprocess.run(["git", "log", "-p", "--no-color", "--no-ext-diff", "--format=commit %H", f"{basis}..{sha}"], cwd=repo,
                             capture_output=True, timeout=120, stdin=subprocess.DEVNULL, creationflags=flags)
        if log.returncode != 0:
            return {}
        ids = subprocess.run(["git", "patch-id", "--stable"], cwd=repo, input=log.stdout, capture_output=True, timeout=120,
                             creationflags=flags)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    aus = {}
    for z in ids.stdout.decode("utf-8", "replace").splitlines():
        teile = z.split()
        if len(teile) == 2:
            aus[teile[1]] = teile[0]
    return aus


class Stopp(kern.AmwFehler):
    """Die Kette hält an – mit Schritt und Grund."""


class PLaufend(Stopp):
    """A2895: die Kette hält an, weil p-Pakete noch laufen – nichts ist kaputt, der Stand bleibt geprüft. Das Bündel der AMW stellt
    ihn zurück und liefert ihn ohne neuen Gesamtlauf aus, sobald keine p-Pakete mehr laufen."""


def _laufen(befehl, ordner, frist=600):
    """(rc, Ausgabe) eines externen Befehls; nie interaktiv – auch keine Anmeldeabfrage von git (A2976)."""
    from . import sicherung
    try:
        r = subprocess.run(befehl, cwd=ordner, capture_output=True, text=True, encoding="utf-8", errors="replace", env=sicherung.umgebung(),
                           stdin=subprocess.DEVNULL, timeout=frist, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"{type(e).__name__}: {e}"


def versions_fehler(con, pid, ordner, sha):
    """A2103: dieselbe Prüfung wie in der Kette (Kette.versions_commits), bevor ein Gesamtlauf rechnet oder jemand prüft – schon bei der
    Prüfbitte und vor dem Start eines Gesamtlaufs. [] auch, wenn git dort nichts vergleichen kann (kein Ordner, kein main)."""
    if not ordner or not sha:
        return []
    k = Kette(con, pid, "AMW", ordner, ausgabe=lambda _: None)
    try:
        return k.versions_commits(sha, k.release_art())
    except Stopp:
        return []


class Kette:
    """extern(befehl, ordner) → (rc, Ausgabe) für git/gh/Dienst; start_version() → Version, die der Dienst meldet (Tests)."""

    def __init__(self, con, pid, von, repo, extern=None, start_version=None, ausgabe=print, amw=None):
        """amw (A1933): liefert die Kette die AMW selbst aus (Dienst, Schema, Versionszeile, Web) oder ein anderes Projekt
        (Fast-Forward, Tag, Push und Release-Notiz)? Die CLI sagt es (pruefung_c.ist_amw des Projektordners); ohne Angabe
        nach der Versionsquelle: amw/__init__.py im Modus datei = die AMW."""
        self.con, self.pid, self.von, self.repo = con, pid, von, os.path.abspath(repo)
        self.extern = extern or _laufen
        self.start_version = start_version or self._start_version
        self.ausgabe = ausgabe
        self.erledigt = []
        self.amw = self.nur_amw() if amw is None else bool(amw)

    # --- Hilfen --------------------------------------------------------------------------------------------------------
    def git(self, *args, schritt):
        rc, aus = self.extern(["git", *args], self.repo)
        if rc != 0:
            from . import sicherung
            self.stopp(schritt, (f"{sicherung.ANMELDUNG_FEHLT} – " if sicherung.ANMELDUNG.search(aus) else "")   # A2976
                       + f"git {' '.join(args)}: {aus[-300:]}")
        return aus

    def stopp(self, schritt, grund, art=Stopp):
        fertig = ", ".join(self.erledigt) or "noch nichts"
        wartung = (" – der Wartungsmodus bleibt an (keine neuen p-Starts); aufheben: amw waechter weiter"
                   if getattr(self, "wartung_an", False) else "")
        raise art(f"Stopp bei „{schritt}“: {grund} – erledigt: {fertig}{wartung}")

    def schritt(self, name):
        self.erledigt.append(name)
        self.ausgabe(f"✓ {name}")

    def uebertragen(self, sha, zweig):
        """A1814 (Nacht 15./16.11.: nach dem Neu-Aufsetzen brauchte jeder neue Stand wieder Grün und Merge-OK – 8 h Stillstand):
        Für jeden Commit main..sha ohne grüne Prüfung sucht die AMW eine grüne Prüfung mit demselben Inhalt (git patch-id) –
        nur wenn auch alle Commits darunter im neuen Stand stecken. Dann gelten Grün (neue Zeile, Quelle vermerkt) und – falls
        es für den alten Zweig galt – das Merge-OK auch für den neuen Stand bzw. Zweig. Geänderte Patches: nichts. Rückgabe: Texte."""
        neu = patch_ids(self.repo, "main", sha)
        if not neu:
            return []
        neu_ids = set(neu.values())
        commit_zu = {pid: c for c, pid in neu.items()}
        reihe = self.reihe(sha)
        aus = []
        while True:                                      # A1834: wiederholen – eine Übernahme weiter unten kann die nächste decken
            n = len(aus)
            aus += self._uebertragen_runde(zweig, neu, neu_ids, commit_zu, reihe)
            if len(aus) == n:
                return aus

    def baum(self, sha):
        """A1932: Baum eines Stands (git rev-parse <sha>^{tree}) oder None."""
        rc, aus = self.extern(["git", "rev-parse", f"{sha}^{{tree}}"], self.repo)
        return aus.strip() if rc == 0 and aus.strip() else None

    def reihe(self, sha):
        """Commits main..sha, älteste zuerst."""
        rc, aus = self.extern(["git", "rev-list", "--reverse", f"main..{sha}"], self.repo)
        return [z.strip() for z in aus.splitlines() if z.strip()] if rc == 0 else []

    def ungeprueft(self, reihe, bis=None):
        """A1834: Commits der Reihe (bis einschließlich `bis`), die kein grüner Stand deckt – ein Grün auf einem Commit deckt
        ihn und alle darunter."""
        reihe = reihe[:reihe.index(bis) + 1] if bis in reihe else list(reihe)
        letzte = max((i for i, c in enumerate(reihe) if betrieb.ist_gruen(self.con, self.pid, c)), default=-1)
        return reihe[letzte + 1:]

    def _uebertragen_runde(self, zweig, neu, neu_ids, commit_zu, reihe):
        aus = []
        for p in self.con.execute("SELECT * FROM pruefung WHERE projekt_id = ? AND ergebnis = 'gruen' AND aufgabe_id IS NOT NULL"
                                  " ORDER BY id DESC LIMIT 60", (self.pid,)).fetchall():
            if p["sha"] in neu or len(p["sha"]) < 40:
                continue                                 # schon auf diesem Stand (oder alter kurzer SHA: nicht sicher)
            a = self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (p["aufgabe_id"],)).fetchone()
            if not a or a["status"] in ("fertig", "verworfen"):
                continue
            if self.extern(["git", "merge-base", "--is-ancestor", p["sha"], "main"], self.repo)[0] == 0:
                continue                                 # schon draußen
            rc, basis = self.extern(["git", "merge-base", p["sha"], "main"], self.repo)
            if rc != 0:
                continue
            alt = patch_ids(self.repo, basis.strip().splitlines()[-1], p["sha"])
            eigene = alt.get(p["sha"])
            if not eigene or eigene not in commit_zu or not set(alt.values()) <= neu_ids:
                continue                                 # Inhalt geändert oder nicht vollständig im neuen Stand
            ziel = commit_zu[eigene]
            # A1964 (#30495, 1.162.0): hat die Aufgabe schon ein Grün auf einem SPÄTEREN Commit desselben Stands (z. B. auf der
            # Stapel-Spitze mit dem Versions-Commit), deckt das auch das Ziel – eine neue Zeile auf dem inneren Commit würde jenes
            # Grün als neueste Prüfung verdrängen, und „Stände“ hielte an. Seit A1936 (Einzelzweige ohne Version) trifft das jeden Stapel.
            if ziel in reihe:
                spaeter = reihe[reihe.index(ziel) + 1:]
                if spaeter and any(any(c.startswith(r["sha"]) for c in spaeter) for r in self.con.execute(
                        "SELECT sha FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND ergebnis = 'gruen' AND length(sha) >= 7",
                        (self.pid, p["aufgabe_id"])).fetchall()):
                    continue
            # A1912 (21.11., S8: nach einem abgebrochenen Bündel und neuer Freigabe ging nur das Grün ins neue Bündel, das
            # Merge-OK nicht – die jüngste grüne Prüfung kam aus dem alten Bündel, dessen OK nicht mehr galt, und die Prüfung
            # mit gültigem OK wurde übersprungen, weil das Ziel schon grün war): ist das Ziel eines Bündels schon grün, geht
            # noch das OK mit. Nur für buendel-*: sonst bleibt es dabei, dass ein schon grüner Stand sein eigenes OK braucht.
            ok_mit = bool(betrieb.merge_ok(self.con, self.pid, p["aufgabe_id"], p["zweig"])) and \
                not betrieb.merge_ok(self.con, self.pid, p["aufgabe_id"], zweig)
            # A1932 (22.11., stapel2): „schon grün“ je Aufgabe – teilen mehrere Aufgaben einen Stapel-SHA, bekommt jede ihre Zeile
            schon_gruen = bool(self.con.execute("SELECT 1 FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND sha = ?"
                                                " AND ergebnis = 'gruen'", (self.pid, p["aufgabe_id"], ziel)).fetchone())
            if schon_gruen and not (ok_mit and str(zweig).startswith("buendel-")):
                continue
            alt_ids = set(alt.values())                  # A1834 (16.11.: 99df76e ging ungeprüft mit): jeder Commit bis zum Ziel muss
            gedeckt = set(reihe) - set(self.ungeprueft(reihe))   # A1974: auch ein Grün ÜBER dem Ziel (Stapel-Spitze, vom Lead geprüft)
            if any(neu.get(c) not in alt_ids for c in self.ungeprueft(reihe, ziel)[:-1] if c not in gedeckt):   # deckt alles darunter
                continue                                 # im geprüften alten Stand stecken oder unter einem grünen Stand liegen
            jetzt = db.jetzt()
            with db.schreiben(self.con):
                if schon_gruen:
                    text = f"P{p['id']}: {p['sha'][:8]} → {ziel[:8]} schon grün"
                else:
                    prid = db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=p["aufgabe_id"], zweig=zweig, sha=ziel,
                                        bauer=p["bauer"], pruefer=p["pruefer"], ergebnis="gruen", angefragt_utc=jetzt, ergebnis_utc=jetzt,
                                        punkte=f"Übernommen aus P{p['id']} ({p['zweig']}@{p['sha'][:8]}) – gleicher Inhalt (git patch-id),"
                                               " nur neu aufgesetzt", bemerkung=f"automatisch von der AMW (A1814), Quelle P{p['id']}")
                    text = f"P{prid} ← P{p['id']}: {p['sha'][:8]} → {ziel[:8]} gleicher Inhalt"
                    betrieb.pruefungen_veraltet(          # A2169: ältere offene Prüfbitten der Aufgabe sind damit überholt
                        self.con, self.pid, p["aufgabe_id"], f"ersetzt durch P{prid} (grün, übernommen)", neu=prid)
                if ok_mit:
                    db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=jetzt, von="AMW", art="merge_ok",
                                 aufgabe_id=p["aufgabe_id"], text=zweig)
                    text += f", Merge-OK für {zweig} übernommen"
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=jetzt, von="AMW", art="freigabe_uebernommen",
                             aufgabe_id=p["aufgabe_id"], text=text[:300])
            aus.append(f"A{p['aufgabe_id']}: {text}")
        return aus

    def web_abzug(self, version, sha, kurz):
        lauf = (lambda b: _laufen(b, self.repo, WEB_FRIST_S)) if self.extern is _laufen else (lambda b: self.extern(b, self.repo))
        return web_commit(lauf, version, sha, kurz)

    @staticmethod
    def _start_version():
        try:
            with urllib.request.urlopen("http://127.0.0.1:8780/api/start", timeout=5) as r:
                return json.load(r).get("version")
        except (OSError, ValueError):
            return None

    def stand(self, zweig):
        """Commit eines Zweigs. Erst refs/heads/<zweig> (ein Name wie „a1848“ ist sonst auch ein abgekürzter Hash, git warnt
        „refname is ambiguous“), sonst der Name wie gegeben; aus der Ausgabe zählt nur die 40-stellige Hex-Zeile (17.11.)."""
        for ref in (f"refs/heads/{zweig}", zweig):
            rc, aus = self.extern(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], self.repo)
            treffer = re.findall(r"^[0-9a-f]{40}$", aus or "", re.M)
            if rc == 0 and treffer:
                return treffer[-1]
        self.stopp("Stand bestimmen", f"Zweig {zweig} nicht gefunden")

    def datei(self, sha, pfad):
        return self.git("show", f"{sha}:{pfad}", schritt="Stand lesen")

    def release_art(self):
        """A1923: woher die Version kommt – {"modus": datei | tag, "version_datei", "changelog"} aus den Projekt-Einstellungen
        (release_modus, version_datei, changelog_datei); ohne Einstellung wie die AMW (amw/__init__.py, CHANGELOG.md)."""
        r = self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()
        e = json.loads((r[0] if r else None) or "{}")
        return {"modus": kern.projekt_wahl(self.con, self.pid, "release_modus"),
                "version_datei": e.get("version_datei") or "amw/__init__.py", "changelog": e.get("changelog_datei") or "CHANGELOG.md"}

    def nur_amw(self):
        """A1923: Versionsquelle wie die AMW (amw/__init__.py, Modus datei)? Vorgabe für Kette(amw=None)."""
        a = self.release_art()
        return a["modus"] == "datei" and a["version_datei"] == "amw/__init__.py"

    def notizen(self, sha, version):
        """Abschnitt der Version aus dem CHANGELOG des Stands: (Titel, Text). A1923: auch Keep a Changelog („## [X.Y.Z] - Datum“)."""
        text = self.datei(sha, self.release_art()["changelog"])
        m = re.search(rf"^## \[?{re.escape(version)}\]?(?![\d.])[^\n]*?(?:·\s*(?P<titel>[^\n]+))?\n(?P<text>.*?)(?=^## |\Z)",
                      text, re.M | re.S)
        if not m:
            self.stopp("Versionshinweise", f"im CHANGELOG fehlt „## {version}“")
        return (m.group("titel") or version).strip(), m.group("text").strip()

    def server_code(self, sha):
        """Online-Server-Code (web/*.php), den der Stand gegenüber main ändert (A1858, B2900)."""
        from . import mergeliste
        rc, aus = self.extern(["git", "-c", "core.quotepath=off", "diff", "--no-renames", "--name-only", f"main...{sha}"], self.repo)
        return mergeliste.server_code([z.strip() for z in aus.splitlines() if z.strip()]) if rc == 0 else []

    def version_an(self, sha):
        """Version an einem Stand, None wenn nicht lesbar: __version__ aus amw/__init__.py (die AMW). A1923: aus der
        version_datei des Projekts (erste Nummer X.Y.Z) bzw. bei release_modus = tag aus dem obersten Abschnitt des CHANGELOG
        unter [Unreleased] – dort schreibt das Bündel die Nummer hin."""
        a = self.release_art()
        pfad = a["changelog"] if a["modus"] == "tag" else a["version_datei"]
        rc, text = self.extern(["git", "show", f"{sha}:{pfad}"], self.repo)
        if rc != 0:
            return None
        if a["modus"] == "tag":
            m = re.search(r"^## \[?v?(\d+\.\d+\.\d+)\b", text, re.M)
        elif pfad == "amw/__init__.py":
            m = re.search(r'__version__ = "([^"]+)"', text)
        else:
            m = re.search(r"\b(\d+\.\d+\.\d+)\b", text)
        return m.group(1) if m else None

    def zwischenversionen(self, sha, version):
        """Versionen zwischen main und dem Release-Stand (TL #24530): [(version, [Commits mit dieser Nummer, alt → neu])]
        aufsteigend – die Kette taggt und trägt sie mit ein, damit keine Versionszeile fehlt. Welcher Commit getaggt wird,
        entscheidet vorbereiten() (A1878: der neueste mit grüner Prüfung – nicht einfach der letzte mit der Nummer, denn die
        nächste Aufgabe committet oft erst Arbeit und hebt die Nummer später)."""
        rc, aus = self.extern(["git", "rev-list", "--reverse", f"main..{sha}"], self.repo)
        if rc != 0:
            self.stopp("Zwischenversionen", aus[-200:])
        jetzt = kern.version_teile(self.version_an("main"))
        je = {}
        for c in aus.split():
            v = self.version_an(c)
            if v and v != version and kern.version_teile(v) and (not jetzt or kern.version_teile(v) > jetzt):
                je.setdefault(v, []).append(c)
        return sorted(je.items(), key=lambda x: kern.version_teile(x[0]))

    def staende(self, sha, ausnahme_aufgabe=None):
        """A1875 (P275/#29058): jeder Stand unter der Spitze ist geprüft. Für jeden Commit in main..sha: die Aufgaben aus seiner
        Betreffzeile („1.141.0: A1872 – …“) müssen als NEUESTE Prüfung GRÜN haben, auf einem Stand, der diesen Commit enthält –
        sonst ginge ein roter Stand mit einer grünen Spitze live. Ausnahme: die Aufgabe einer Auslieferung ohne Prüfbitte
        (Prüfstufe niedrig, --aufgabe). Rückgabe: Liste der Mängel (Aufgabe, Commit, Prüfung)."""
        rc, aus = self.extern(["git", "log", "--format=%H%x09%s", f"main..{sha}"], self.repo)
        if rc != 0:
            return [f"Stände: git log main..{sha[:8]} ging nicht"]
        mangel, gesehen = [], {}
        gruene = [r["sha"] for r in self.con.execute("SELECT DISTINCT sha FROM pruefung WHERE projekt_id = ? AND ergebnis = 'gruen'"
                                                      " AND length(sha) = 40 ORDER BY id DESC LIMIT 60", (self.pid,)).fetchall()]
        for zeile in aus.splitlines():
            if "\t" not in zeile:
                continue
            c, betreff = zeile.split("\t", 1)
            if not re.fullmatch(r"[0-9a-f]{40}", c):
                continue
            versions_commit = re.match(r"\d+\.\d+\.\d+:", betreff) is not None
            for nr in dict.fromkeys(int(x) for x in re.findall(r"\bA(\d{1,6})\b", betreff)):
                if nr == ausnahme_aufgabe:
                    continue
                if not self.con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND projekt_id = ?", (nr, self.pid)).fetchone():
                    continue                                    # keine Aufgabe dieses Projekts (z. B. Zitat)
                if nr not in gesehen:
                    gesehen[nr] = self.con.execute("SELECT id, sha, ergebnis FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ?"
                                                   " ORDER BY id DESC LIMIT 1", (self.pid, nr)).fetchone()
                p = gesehen[nr]
                if not p:
                    mangel.append(f"Stände: A{nr} hat einen Commit {c[:8]} im Bereich, aber keine Prüfung")
                elif p["ergebnis"] != "gruen":
                    mangel.append(f"Stände: A{nr} – neueste Prüfung P{p['id']} ist {p['ergebnis']} (Commit {c[:8]})")
                elif self.extern(["git", "merge-base", "--is-ancestor", c, p["sha"]], self.repo)[0] != 0:
                    # A1974 (Befund 1.165.0): der Versions-Commit eines Stapels nennt alle Aufgaben im Betreff. Ist die Aufgabe selbst
                    # grün geprüft (oben) und enthält ein grüner Stand den Versions-Commit (die Spitze, vom Lead geprüft), ist er
                    # geprüft – sonst bräuchte jede Aufgabe ein eigenes Grün auf der Spitze. Rot oder ohne Prüfung hält weiter an.
                    if versions_commit and any(self.extern(["git", "merge-base", "--is-ancestor", c, s], self.repo)[0] == 0
                                               for s in gruene):
                        continue
                    mangel.append(f"Stände: A{nr} – Commit {c[:8]} steckt nicht im grün geprüften Stand P{p['id']} ({p['sha'][:8]})")
        return list(dict.fromkeys(mangel))

    def reihenfolge(self, sha, version):
        """Liegt eine kleinere Version grün und mit Merge-OK bereit, die dieser Stand NICHT enthält? Dann zuerst sie (TL #24530)."""
        ziel = kern.version_teile(version)
        live = kern.version_teile(self.version_an("main"))
        gesehen, aufgaben, fehlt = set(), set(), []
        for p in self.con.execute("SELECT * FROM pruefung WHERE projekt_id = ? AND ergebnis = 'gruen' AND aufgabe_id IS NOT NULL"
                                  " ORDER BY id DESC LIMIT 60", (self.pid,)).fetchall():
            if p["aufgabe_id"] in aufgaben:
                continue                                 # je Aufgabe zählt nur die neueste grüne Prüfung (17.11.: P246 vor P249)
            aufgaben.add(p["aufgabe_id"])
            if p["sha"] in gesehen or not betrieb.merge_ok(self.con, self.pid, p["aufgabe_id"], p["zweig"]):
                continue
            gesehen.add(p["sha"])
            a = self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (p["aufgabe_id"],)).fetchone()
            if a and a["status"] in ("fertig", "verworfen"):
                continue                                 # Aufgabe abgeschlossen: ihre Prüfung ist überholt (Befund CCamw2 14.11.)
            if self.extern(["git", "merge-base", "--is-ancestor", p["sha"], "main"], self.repo)[0] == 0:
                continue                                 # schon draußen
            if self.extern(["git", "merge-base", "--is-ancestor", p["sha"], sha], self.repo)[0] == 0:
                continue                                 # kommt mit diesem Stand mit
            v = self.version_an(p["sha"])
            if not v or not kern.version_teile(v) or (live and kern.version_teile(v) <= live):
                continue                                 # Nummer schon live (z. B. neu aufgesetzt und unter anderem Stand ausgeliefert)
            if self.extern(["git", "rev-parse", "-q", "--verify", f"refs/tags/v{v}"], self.repo)[0] == 0:
                continue                                 # Tag gibt es: ausgeliefert
            if kern.version_teile(v) < ziel:
                fehlt.append(f"Reihenfolge: {v} (A{p['aufgabe_id']}, {p['zweig']}@{p['sha'][:8]}) ist grün mit Merge-OK, aber nicht"
                             f" ausgeliefert und nicht in {sha[:8]} enthalten – erst {v} ausliefern oder neu aufsetzen")
        return fehlt

    # --- Vorbedingungen -------------------------------------------------------------------------------------------------
    def pruefpunkte(self, *aufgaben):
        """A2096: ein Prüfpunkt-Paket („Stand packen“) stößt keine Auslieferung an. Ein Commit des Packers darf mitgehen, sein Paket schließt er
        nicht (kern.aufgabe_status)."""
        from . import zwischenpruefung
        return [f"Prüfpunkt: A{n} packt nur den Stand zum Testen und liefert nichts aus" for n in dict.fromkeys(int(x) for x in aufgaben if x)
                if zwischenpruefung.ist(self.con, n)]

    def versions_commits(self, sha, art):
        """A2054: ein Commit, der die Versionsdatei ändert (der Versions-Commit), ändert nur CHANGELOG, Versionsdatei und
        web/inc/VERSION – mechanisch geprüft, damit kein Code ungeprüft im Versions-Commit mitfährt. Rückgabe: fehlende Punkte."""
        erlaubt = {x for x in (art.get("changelog"), art.get("version_datei"), "web/inc/VERSION") if x}
        versionsdatei = art.get("version_datei")
        if not versionsdatei:
            return []
        aus = []
        for c in self.git("rev-list", f"main..{sha}", schritt="Versions-Commit").split():
            dateien = set(self.git("show", "--no-renames", "--name-only", "--format=", c, schritt="Versions-Commit").split())
            if versionsdatei in dateien and dateien - erlaubt:
                aus.append(f"Versions-Commit {c[:8]} ändert mehr als {', '.join(sorted(erlaubt))}: {', '.join(sorted(dateien - erlaubt)[:5])}"
                           " – Code gehört in einen eigenen, geprüften Commit")
        return aus

    def pruefen(self, zweig, gesamtlauf=None, aufgabe=None):
        sha = self.stand(zweig)
        a = self.release_art()                           # A1923: Versionsquelle des Projekts
        quelle = f"{a['changelog']} (release_modus tag)" if a["modus"] == "tag" else a["version_datei"]
        if a["modus"] != "tag":
            self.datei(sha, a["version_datei"])          # fehlt die Datei: Stopp „Stand lesen“ wie bisher
        version = self.version_an(sha)
        if not version:
            self.stopp("Version", f"{quelle} nennt keine Version")
        for z in self.uebertragen(sha, zweig):           # A1814: gleicher Inhalt nach dem Neu-Aufsetzen – Grün/Merge-OK gehen mit
            self.ausgabe(f"Freigabe übernommen – {z}")
        fehlt = []                                       # A1814: alle fehlenden Freigaben auf einmal nennen
        g = betrieb.ist_gruen(self.con, self.pid, sha)
        niedrig = False                                 # A1656: Prüfstufe niedrig (nur Doku/Tests) geht ohne Prüfbitte
        if g:
            p = self.con.execute("SELECT * FROM pruefung WHERE id = ?", (g["id"],)).fetchone()
        else:
            from . import kern, pruefstufe
            an = kern.projekt_wahl(self.con, self.pid, "pruefstufen") == "an"
            stufe, _ = pruefstufe.einstufen(pruefstufe.dateien(self.repo, sha), pruefstufe.muster(self.con, self.pid)) if an else (None, None)
            if stufe != "niedrig":
                offen = self.ungeprueft(self.reihe(sha))  # A1834: welche Commits keine Prüfung deckt
                fehlt.append(f"Prüfung: keine grüne Prüfung auf genau {sha[:8]} – erst Prüfbitte, dann GRÜN"
                             + (f" (Prüfstufe {stufe})" if an else "")
                             + (f"; ungeprüft: {', '.join(c[:8] for c in offen[:6])}" if len(offen) > 1 else ""))
                p = {"id": None, "aufgabe_id": int(aufgabe) if aufgabe else None, "zweig": zweig}
            elif not aufgabe:
                self.stopp("Prüfung", f"Prüfstufe niedrig: ohne Prüfbitte mit --aufgabe <nr> (für das Merge-OK des Leads)")
            else:
                p, niedrig = {"id": None, "aufgabe_id": int(aufgabe), "zweig": zweig}, True
        ok = None
        if not p["aufgabe_id"]:
            if p["id"]:
                fehlt.append(f"Merge-OK: P{p['id']} hängt an keiner Aufgabe – das Merge-OK gilt je Aufgabe")
        else:
            ok = betrieb.merge_ok(self.con, self.pid, p["aufgabe_id"], p["zweig"])
            if ok and str(p["zweig"] or "").startswith("buendel-") and ok["von"] == "AMW":
                from . import buendel_auslieferung      # A1876 (F3b): ein Bündel gibt der Lead selbst frei – kein übernommenes OK;
                if not buendel_auslieferung.marke(self.con, self.pid, p["zweig"], sha):   # A2123: außer der Bündel-Prozess selbst
                    ok = None
            if not ok:
                fehlt.append(f"Merge-OK: keins für A{p['aufgabe_id']} ({p['zweig']}) – der Lead gibt es mit amw freigabe merge"
                             f" {p['aufgabe_id']} --zweig {p['zweig']}")
        ausnahme = betrieb.gesamtlauf_ausnahme(self.con, self.pid, p["aufgabe_id"], baum_gleich=lambda s: self.baum(s) == self.baum(sha)) \
            if p["aufgabe_id"] else None                 # A1932: ein übertragenes OK hebt sie bei gleichem Baum nicht auf
        ausnahme = f"von {ausnahme['von']}: {ausnahme['text']}" if ausnahme and not niedrig else None   # ohne Prüfbitte: nur echter Lauf
        # Gesamtlauf: zählt nur, wenn der beim tatsächlichen Start gemerkte Stand genau dieser ist und sauber war (TL #24259) –
        # die Beschreibung kann veralten (Arbeitsbaum zwischen Einreihen und Start gewechselt)
        lauf = None
        if gesamtlauf:
            lauf = self.con.execute("SELECT * FROM lauf WHERE id = ? AND projekt_id = ?", (int(str(gesamtlauf).lstrip("Ll")), self.pid)).fetchone()
            if not lauf or lauf["status"] != "fertig" or lauf["rc"] != 0:
                fehlt.append(f"Gesamtlauf: L{gesamtlauf} ist nicht grün fertig")
                lauf = None
            elif betrieb.stand_text(("", sha, True)) not in (lauf["ergebnis"] or ""):
                fehlt.append(f"Gesamtlauf: L{gesamtlauf} hat nicht genau {sha[:8]} sauber geprüft (Ergebnis: {(lauf['ergebnis'] or '')[:80]})")
                lauf = None
            elif not freigabereif.ist_gesamtlauf(self.con, self.pid, lauf, self.amw):   # A1961: nur die ganze Suite
                fehlt.append(f"Gesamtlauf: L{gesamtlauf} ist kein Gesamtlauf – sein Befehl prüft nicht die ganze Suite"
                             f" ({freigabereif._gesamtlauf_befehl(self.con, self.pid, self.amw) or 'gesamtlauf_befehl'})")
                lauf = None
        kurz = None
        if not gesamtlauf:                              # ein grüner Gesamtlauf geht vor; ohne ihn nur die Ausnahme des Leads
            lauf = freigabereif.gruener_gesamtlauf(self.con, self.pid, sha, self.amw)   # A1961: ein Teil-Lauf zählt nie
            if not lauf and not ausnahme:               # A2467 (B3010): oder die grünen Kurztests der Pakete – nur mit der Bündel-Marke
                from . import buendel_auslieferung
                kurz = buendel_auslieferung.kurztest_beleg(self.con, self.pid, zweig, sha)
            if not lauf and not ausnahme and not kurz:
                fehlt.append(f"Gesamtlauf: kein grüner Lauf, der genau {sha[:8]} sauber geprüft hat – --gesamtlauf L<nr>, oder der Lead"
                             f" vermerkt eine Ausnahme: amw freigabe merge {p['aufgabe_id']} --ausnahme \"Grund\"")
        # nur Änderungen an versionierten Dateien halten an (A1663) – unversionierte stören den Fast-Forward nicht; würde eine
        # überschrieben, verweigert git den Merge selbst (dann Stopp bei „Fast-Forward“)
        geaendert = self.git("status", "--porcelain", "--untracked-files=no", schritt="Arbeitsbaum").strip()
        if geaendert:
            self.stopp("Arbeitsbaum", f"{self.repo} hat ungesicherte Änderungen: {' '.join(z[3:] for z in geaendert.splitlines()[:5])}")
        fremd = [z[3:] for z in self.git("status", "--porcelain", schritt="Arbeitsbaum").splitlines() if z.startswith("??")]
        if fremd:
            self.ausgabe(f"Hinweis: unversioniert im Arbeitsbaum (stört nicht): {', '.join(fremd[:5])}")
        rc, _ = self.extern(["git", "merge-base", "--is-ancestor", "main", sha], self.repo)
        if rc != 0:
            self.stopp("Fast-Forward", f"main ist kein Vorfahre von {sha[:8]} – erst neu aufsetzen")
        rc, _ = self.extern(["git", "rev-parse", "-q", "--verify", f"refs/tags/v{version}"], self.repo)
        if rc == 0:
            self.stopp("Tag", f"v{version} gibt es schon")
        titel, text = self.notizen(sha, version)
        server = self.server_code(sha)                  # A1858 (B2900): Online-Server-Code im Stand → eigene Zeile im Versionshinweis
        if server and "Server-Code geändert" not in text:
            text += f"\n- **Server-Code geändert:** {', '.join(server[:6])}" + (" …" if len(server) > 6 else "")
        fehlt += self.reihenfolge(sha, version)
        fehlt += self.versions_commits(sha, a)            # A2054 (TH167 F4 Merge-Tor 4)
        fehlt += self.pruefpunkte(p["aufgabe_id"], aufgabe)       # A2096
        fehlt += self.staende(sha, ausnahme_aufgabe=aufgabe if niedrig else None)
        if fehlt:                                        # A1814: alles auf einmal – nicht eine Freigabe nach der anderen
            self.stopp("Freigaben", f"{len(fehlt)} fehlt: " + " · ".join(fehlt))
        zwischen, aufgegangen = [], []
        gruen = [r[0] for r in self.con.execute("SELECT sha FROM pruefung WHERE projekt_id = ? AND ergebnis = 'gruen'", (self.pid,))]
        for v, commits in self.zwischenversionen(sha, version):
            if self.extern(["git", "rev-parse", "-q", "--verify", f"refs/tags/v{v}"], self.repo)[0] == 0:
                continue                                 # schon getaggt (z. B. von Hand)
            # A1878 (#29128: 1.142.0 grün auf b5359ce, danach A1867-Arbeit noch unter 1.142.0): der neueste geprüfte Commit
            c = next((x for x in reversed(commits)
                      if any(g and len(g) >= 7 and (x.startswith(g) or g.startswith(x)) for g in gruen)), None)   # P265 (a): wie ist_gruen
            if not c:
                aufgegangen.append(v)                    # A1866 (17.11.: 1.132.0/1.133.0 nach Umnummerieren): kein eigenes Release
                continue
            zwischen.append({"version": v, "sha": c, "notizen": self.notizen(c, v)})   # CHANGELOG an ihrem eigenen Stand
        if aufgegangen:
            self.ausgabe(f"Ohne eigene grüne Prüfung auf ihrem Stand, kein eigenes Release: {', '.join(aufgegangen)} – geht in {version} auf")
        return {"sha": sha, "version": version, "lauf": lauf["id"] if lauf else None, "ausnahme": None if lauf else ausnahme, "kurztest": kurz,
                "titel": titel, "text": text, "niedrig": niedrig, "zwischen": zwischen,
                "merge_ok": ok["von"] if ok else None}

    # --- die Kette ------------------------------------------------------------------------------------------------------
    def ausliefern(self, zweig, gesamtlauf=None, aufgabe=None):
        """Die ganze Kette. A1866 (P257): bricht sie mit einem unerwarteten Fehler ab (keine Stopp-Meldung), wird daraus ein Stopp
        mit dem Hinweis auf den Wartungsmodus – sonst bliebe er ohne Hinweis an."""
        try:
            from . import taetigkeit                     # A2058: die Kette fahren ist „stapeln“
            taetigkeit.merken(self.con, self.pid, self.von, "stapeln", int(aufgabe) if aufgabe else None)
        except Exception:                                        # noqa: BLE001 – Messung hält die Kette nie auf
            pass
        try:
            aus = self._ausliefern(zweig, gesamtlauf, aufgabe)
            self._stapel_erledigt(zweig)
            return aus
        except Stopp:
            raise
        except Exception as e:                                   # noqa: BLE001 – jeder andere Fehler wird zum Stopp mit Hinweis
            if not getattr(self, "wartung_an", False):
                raise
            import traceback                                     # P265 (c): der Traceback geht nicht verloren
            try:                                                 # P266: ist die Datenbank selbst der Fehler, bleibt es beim Stopp
                with db.schreiben(self.con):
                    db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=self.von, art="auslieferung_fehler",
                                 text=traceback.format_exc()[-1500:])
            except Exception:                                    # noqa: BLE001
                pass
            self.stopp("Unerwarteter Fehler", f"{type(e).__name__}: {str(e)[:300]} (Traceback im Protokoll: plan_ereignis auslieferung_fehler)")

    def _stapel_erledigt(self, zweig):
        """A2053: wer auf diesen Stapel gewartet hat (Wartegrund stapel:<zweig>), wird geweckt – die Auslieferung ist durch."""
        from . import wartegrund
        try:
            with db.schreiben(self.con):
                art, bezug = wartegrund.stichwort("wartet_stapel", zweig)
                wartegrund.erledige(self.con, self.pid, art, bezug, f"Stapel {zweig} ausgeliefert")
        except Exception:                                        # noqa: BLE001 – ausgeliefert ist ausgeliefert
            pass

    def _ausliefern(self, zweig, gesamtlauf=None, aufgabe=None):
        v = self.pruefen(zweig, gesamtlauf, aufgabe)
        sha, version, ausnahme = v["sha"], v["version"], v["ausnahme"]
        if not v["lauf"] and v.get("kurztest"):          # A2467: Beleg sind die grünen Kurztests der Pakete (B3010 Punkt 1)
            ausnahme = "Kurztest " + ", ".join(f"L{x}" for x in v["kurztest"]) + " grün auf den Paket-Ständen"
        self.ausgabe(f"Version {version} = {sha[:8]} · {'Prüfstufe niedrig (ohne Prüfbitte)' if v['niedrig'] else 'Prüfung grün'} · Merge-OK {v['merge_ok']} · "
                     + (f"Gesamtlauf L{v['lauf']}" if v["lauf"] else "Kurztest " + ", ".join(f"L{x}" for x in v["kurztest"]) if v.get("kurztest")
                        else f"Ausnahme ({ausnahme})"))
        if not self.amw:                                # A1933: ein Projekt, das nicht die AMW ist – ohne Dienst, Schema, Web
            return self._ausliefern_projekt(sha, version, v, ausnahme, zweig)
        if not self.nur_amw():                          # die AMW mit einer anderen Versionsquelle: nicht raten
            self.stopp("Projekt", f"Version {version}: die AMW liest ihre Version aus amw/__init__.py (release_modus datei) –"
                       " Einstellung des Projekts prüfen; nichts geändert, kein Tag gesetzt")
        from . import waechter                         # A1847/P253: während jeder Auslieferung keine neuen p-Starts
        wartung = not waechter.zustand()["wartung"] or waechter.wartung_von_kette()   # von Hand an: bleibt; von einer abgebrochenen Kette (A2136): übernehmen
        if wartung:
            waechter.wartung_an("Auslieferung der AMW", kette=os.getpid())
        self.wartung_an = True                           # bricht die Kette ab, bleibt er an – stopp() sagt es
        if waechter.p_laufend(self.con):                   # A2467 Punkt 13: die Bündel-Runde (von AMW) wartet nicht – nächste Minute neu
            fertig, rest = waechter.vor_auslieferung(self.con, **({"frist_s": 0} if self.von == "AMW" else {}))
            if not fertig:
                self.stopp("Wartungsmodus", "p-Pakete laufen noch: " + ", ".join(f"A{x}" for x in rest)
                           + " – später erneut ausliefern", art=PLaufend)            # A2895: der Stand bleibt geprüft
            self.schritt("Wartungsmodus – keine p-Pakete mehr laufend")
        from . import dokumente
        ziel = db.sichern(None)
        dokumente.sichern(os.path.splitext(ziel)[0] + "-dokumente")
        self.schritt(f"Sicherung {os.path.basename(ziel)}")
        self.git("merge", "--ff-only", "-q", sha, schritt="Fast-Forward")
        self.schritt(f"main → {sha[:8]}")
        for z in v["zwischen"]:                         # Zwischenversionen im selben Stand: eigene Tags (TL #24530)
            self.git("tag", f"v{z['version']}", z["sha"], schritt="Tag")
        self.git("tag", f"v{version}", sha, schritt="Tag")
        self.schritt(f"Tag v{version}" + "".join(f" + v{z['version']}" for z in v["zwischen"]))
        rc, aus = self.extern([sys.executable, "-X", "utf8", os.path.join(self.repo, "amw-cli.py"), "dienst", "neustart",
                              "--von", "AMW"], self.repo)                 # A2039: die Kette startet als AMW neu, nicht als Agent
        if rc != 0:
            self.stopp("Dienst neu", aus[-300:])
        ende = time.time() + DIENST_WARTEN_S
        while self.start_version() != version:
            if time.time() > ende:
                self.stopp("Dienst neu", f"meldet nach {DIENST_WARTEN_S} s nicht {version}")
            time.sleep(3)
        schema = int(re.search(r"SCHEMA_VERSION = (\d+)", self.datei(sha, "amw/db.py")).group(1))
        con = db.verbinde(nur_lesen=True)
        try:
            uv, qc = con.execute("PRAGMA user_version").fetchone()[0], con.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            con.close()
        if uv != schema or qc != "ok":
            self.stopp("Datenbank prüfen", f"Schema {uv} (erwartet {schema}), quick_check {qc}")
        self.schritt(f"Dienst {version}, Schema {schema}, quick_check ok")
        from . import veroeffentlichung                 # A1928 (TH158): Push und GitHub-Release erst bei der Abnahme des Meilensteins
        sofort = veroeffentlichung.modus(self.con, self.pid) == "sofort"
        if not sofort:
            self.schritt("Lokal live – Push und GitHub-Release bei der Abnahme des Meilensteins (veroeffentlichen = meilenstein)")
        else:
            self._veroeffentlichen(version, v)
        self.lokal_live = not sofort
        # A1756: erst Versionszeilen und fertige Aufgaben, dann der Web-Abzug – scheitert er (14.11.: Zeitlimit unter Last),
        # ist alles andere schon eingetragen, und die Meldung nennt, wie er nachgeholt wird.
        return self._nach_dienst(sha, version, v, ausnahme, wartung)

    def _ausliefern_projekt(self, sha, version, v, ausnahme, zweig=None):
        """A1933 (Mehrprojekt 9): ein Projekt, das nicht die AMW ist. Nur der Lead des Projekts oder der Mensch (ein Tag kann im
        Projekt Workflows starten – Außenwirkung, nie automatisch). Projektordner auf main und sauber; Sicherung der Projektdaten
        nur mit release_sicherung = an; Fast-Forward, Tags, dann Push und Release-Notiz nach veroeffentlichen (A1928); Aufgaben
        fertig, Meldung an den Lead. Dienst, Schema, Versionszeile und Web-Abzug gibt es hier nicht."""
        from . import buendel_auslieferung               # A2455: das Bündel der AMW – nur mit ihrer Marke auf genau diesem Stand
        von_buendel = self.von == "AMW" and bool(zweig) and buendel_auslieferung.marke(self.con, self.pid, zweig, sha)
        if not (von_buendel or self.von == kern.ENTWICKLER or kern.ist_lead(self.con, self.pid, self.von)):
            self.stopp("Wer liefert aus", f"ein Projekt, das nicht die AMW ist, liefert nur sein Lead oder der Mensch aus – nicht {self.von}")
        kopf = self.git("symbolic-ref", "--short", "HEAD", schritt="Projektordner").strip()   # sauber: prüft schon pruefen()
        if kopf != "main":
            self.stopp("Projektordner", f"{self.repo} ist auf {kopf or '?'} – für den Fast-Forward muss main ausgecheckt sein;"
                       " nichts geändert")
        if kern.projekt_wahl(self.con, self.pid, "release_sicherung") == "an":
            name = (self.con.execute("SELECT name FROM projekt WHERE id = ?", (self.pid,)).fetchone() or ["projekt"])[0]
            ziel = db.sichern(None, pid=self.pid, name=name)
            self.schritt(f"Sicherung {os.path.basename(ziel)}")
        vorher = self.git("rev-parse", "HEAD", schritt="Fast-Forward").strip()   # A2463: Bereich der Pakete für den Fehlerweg
        self.git("merge", "--ff-only", "-q", sha, schritt="Fast-Forward")
        self.schritt(f"main → {sha[:8]}")
        for z in v["zwischen"]:
            self.git("tag", f"v{z['version']}", z["sha"], schritt="Tag")
        self.git("tag", f"v{version}", sha, schritt="Tag")
        self.schritt(f"Tag v{version}" + "".join(f" + v{z['version']}" for z in v["zwischen"]))
        from . import planautomatik, veroeffentlichung
        sofort = veroeffentlichung.modus(self.con, self.pid) == "sofort" and not von_buendel   # A2455: die AMW pusht nie selbst (Außenwirkung)
        if sofort:
            self._veroeffentlichen(version, v)
        else:
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=self.von, art=veroeffentlichung.LOKAL,
                             text=json.dumps({"version": version, "sha": sha}))
            self.schritt("Lokal fertig – Push und Release-Notiz bei der Abnahme des Meilensteins (veroeffentlichen = meilenstein)")
        try:
            fertig = planautomatik.ausgeliefert(self.con, self.pid, version, sha,
                                                lambda s: self.extern(["git", "merge-base", "--is-ancestor", s, sha], self.repo)[0] == 0)
        except Exception as e:                           # ausgeliefert ist ausgeliefert – nur melden
            fertig = [{"aufgabe": 0, "titel": "", "fehler": f"{type(e).__name__}: {e}"}]
        ok = [x for x in fertig if not x.get("fehler")]
        if fertig:
            self.schritt("Aufgaben fertig: " + (", ".join(f"A{x['aufgabe']}" for x in ok) or "keine")
                         + "".join(f" · A{x['aufgabe']} nicht: {x['fehler'][:120]}" for x in fertig if x.get("fehler")))
        an = kern.lead(self.con, self.pid)
        fertig_liste = ", ".join(f"A{x['aufgabe']}" for x in ok)
        if an and an != self.von:
            liste = ", ".join(f"A{x}" for x in sorted(x["aufgabe"] for x in ok))
            kurz = (f"{version} live" + (f" ({liste})" if liste else "") if von_buendel   # A2455: „x.y.z live (A…)“, aufsteigend
                    else f"Version {version} {'veröffentlicht' if sofort else 'fertig (lokal)'} – {v['titel']}")
            with db.schreiben(self.con):
                kern._posten(self.con, self.pid, "AMW", an, "info", kurz,
                             f"main {sha[:8]}, Tag v{version}, " + ("Push und Release-Notiz" if sofort else
                                                                    "noch nicht gepusht (veröffentlicht wird bei der Abnahme des Meilensteins)")
                             + (f". Gesamtlauf L{v['lauf']}." if v["lauf"] else f". Ohne Gesamtlauf: {ausnahme}.")
                             + (f" Fertig gesetzt: {fertig_liste}." if ok else ""))
        from . import zurueckrollen                      # A2463 (B3011): Gesundheits-Check nach dem Live, rot → Fehlerweg
        g = zurueckrollen.nach_live(self.con, self.pid, self.repo, version, vorher, zurueckrollen.live_ausfuehren(self.con, self.pid, self.repo))
        self.schritt("Gesundheit: " + (g["text"] if g["status"] == "ok" else
                                       f"rot – {', '.join(f'A{n}' for n in g['pakete']) or 'kein Paket'}"
                                       + (f" zurückgenommen" if g["status"] == "zurueck" else
                                          f" an ihre Agenten, Frist {str(g['frist_utc'])[11:16]} UTC" if g["status"] == "frist" else "")))
        self.ausgabe(f"Version {version} {'veröffentlicht' if sofort else 'lokal fertig'}.")
        return {"version": version, "sha": sha, "web_lauf": None, "release": None, "gesundheit": g["status"]}

    def _veroeffentlichen(self, version, v):
        """Wie bis 1.15x bei jeder Auslieferung (veroeffentlichen = sofort): Push main + Tags, GitHub-Release je Version."""
        self.git("push", "-q", "origin", "main", *[f"v{z['version']}" for z in v["zwischen"]], f"v{version}", schritt="Push")
        self.schritt("Push main + Tag")
        for nummer, notiztext, neueste in [(z["version"], z["notizen"][1], False) for z in v["zwischen"]] + [(version, v["text"], True)]:
            notiz = os.path.join(os.path.dirname(db.db_pfad()), f"notizen-{nummer}.md")
            with open(notiz, "w", encoding="utf-8", newline="") as f:
                f.write(notiztext + "\n")
            try:
                rc, aus = self.extern(["gh", "release", "create", f"v{nummer}", "--title", nummer, "--notes-file", notiz,
                                       "--latest" if neueste else "--latest=false"], self.repo)
            finally:
                os.remove(notiz)
            if rc != 0:
                self.stopp("GitHub-Release", f"v{nummer}: {aus[-300:]}")
        self.schritt("GitHub-Release" + (f" (+ {', '.join(z['version'] for z in v['zwischen'])})" if v["zwischen"] else ""))

    def _nach_dienst(self, sha, version, v, ausnahme, wartung):
        from . import planautomatik, waechter, wissen
        # A1985 (Befund 23.11.): erst die Aufgaben dieses Stands fertig, DANN die Versionszeile – sie fasst die seit der letzten
        # Version fertigen Aufgaben zusammen; umgekehrt trug jede Version die Hinweise der vorigen Auslieferung (1.165.1 = 1.165.0 …)
        try:
            fertig = planautomatik.ausgeliefert(self.con, self.pid, version, sha,
                                                lambda s: self.extern(["git", "merge-base", "--is-ancestor", s, sha], self.repo)[0] == 0)
        except Exception as e:                           # ausgeliefert ist ausgeliefert – nur melden
            fertig = [{"aufgabe": 0, "titel": "", "fehler": f"{type(e).__name__}: {e}"}]
        for z in v["zwischen"]:                         # aufsteigend vor der obersten – „größer als die letzte“ bleibt wahr
            if not self.con.execute("SELECT 1 FROM release WHERE projekt_id = ? AND art = 'version' AND version = ?",
                                    (self.pid, z["version"])).fetchone():
                wissen.release_version(self.con, self.pid, self.von, z["version"], z["notizen"][0], z["sha"][:7],
                                       oeffentlich=z["notizen"][1], kette=True)
        rid, _ = wissen.release_version(self.con, self.pid, self.von, version, v["titel"], sha[:7], kette=True)
        if not v["lauf"]:                               # A1961: ohne Gesamtlauf steht die Ausnahme im Protokoll, nie eine L-Nummer
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=self.von, art="auslieferung_ausnahme",
                             text=f"{version} ({sha[:8]}) ohne Gesamtlauf – Ausnahme ({ausnahme})"[:500])
        if self.lokal_live:                             # A1928: was noch nicht veröffentlicht ist (Für dich → Abnehmen)
            from . import veroeffentlichung
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=self.von, art=veroeffentlichung.LOKAL,
                             text=json.dumps({"version": version, "sha": sha}))
        self.schritt(f"Versionszeile R{rid}" + (f" (+ {', '.join(z['version'] for z in v['zwischen'])})" if v["zwischen"] else ""))
        ok = [x for x in fertig if not x.get("fehler")]   # A1738: was dieser Stand enthält, ist fertig (oben, vor der Versionszeile)
        if fertig:
            self.schritt("Aufgaben fertig: " + (", ".join(f"A{x['aufgabe']}" for x in ok) or "keine")
                         + "".join(f" · A{x['aufgabe']} nicht: {x['fehler'][:120]}" for x in fertig if x.get("fehler"))
                         + "".join(f" · A{x['aufgabe']} Paket {x['paket'][:120]}" for x in ok if x.get("paket")))
        fertig_liste = ", ".join(f"A{x['aufgabe']}" for x in ok)
        kriterien = "".join(f" A{x['aufgabe']} hat offene Kriterien: {' | '.join(x['kriterien_offen'][:3])}." for x in ok if x["kriterien_offen"])
        kurz = version.replace(".", "")
        # A1952 (#30271, 1.158.0): der Web-Abzug ist ein Lauf der Kette (Agent „AMW“) – er zählt nicht gegen die Läufe des
        # ausliefernden Agenten („nie zwei Läufe zugleich“), sonst stoppte die Kette, wenn der gerade einen Gesamtlauf hatte
        try:
            lid = betrieb.lauf_start(self.con, self.pid, KETTE, f"Web-Abzug {version} (leicht) – Auslieferung von {self.von}",
                                     schwer=False, ordner=self.repo)
        except kern.AmwFehler as e:
            lid, rc, aus = None, 1, f"Lauf nicht angemeldet: {e}"
        else:
            rc, aus = self.web_abzug(version, sha, kurz)
            betrieb.lauf_ende(self.con, self.pid, KETTE, lid, rc, (f"rc {rc} · " + (aus[-300:] if rc else "web-Zweig aktualisiert"))[:500])
        if rc != 0:
            nachholen = (f"nachholen: ein Commit mit dem Baum {sha[:8]}:web und origin/web als Eltern (git commit-tree), dann"
                         " Fast-Forward-Push nach web")
            an = kern.lead(self.con, self.pid)
            if an and an != self.von:                    # A1952: bricht der Abzug ab, erfährt es der Lead
                with db.schreiben(self.con):
                    kern._posten(self.con, self.pid, "AMW", an, "frage", f"Version {version}: Web-Abzug gescheitert – bitte nachholen",
                                 f"{'L' + str(lid) if lid else 'Kein Lauf'}: {aus[-300:]}. Versionszeilen und Aufgaben sind schon"
                                 f" eingetragen; {nachholen}.")
            self.stopp("Web-Abzug", f"{'L' + str(lid) if lid else 'kein Lauf'}: {aus[-300:]} – Versionszeilen und Aufgaben sind"
                                    f" schon eingetragen; {nachholen}")
        self.schritt(f"Web-Abzug L{lid}")
        an = kern.lead(self.con, self.pid)
        if an and an != self.von:
            with db.schreiben(self.con):
                kern._posten(self.con, self.pid, "AMW", an, "info", f"Version {version} {'lokal ' if self.lokal_live else ''}live – {v['titel']}",
                             f"main {sha[:8]}, Tag v{version}, " + ("lokal (veröffentlicht wird bei der Abnahme des Meilensteins)"
                                                                    if self.lokal_live else "GitHub-Release")
                             + f", Web-Abzug L{lid}, Versionszeile R{rid}."
                             + (f" Gesamtlauf L{v['lauf']}." if v["lauf"] else f" Ohne Gesamtlauf: {ausnahme}.")
                             + (f" Fertig gesetzt: {fertig_liste}." if ok else "") + kriterien)
        if wartung:
            waechter.wartung_aus()
            self.ausgabe("Wartungsmodus aufgehoben")
        self.ausgabe(f"Version {version} {'lokal ' if self.lokal_live else ''}live.")
        return {"version": version, "sha": sha, "web_lauf": lid, "release": rid}
