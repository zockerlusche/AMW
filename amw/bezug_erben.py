"""Bezug für AMW-interne Wege und das Auffang-Thema (A2930, TH200 A5/B5/M2).

Kein Arbeitsgang ohne Thema – auch nicht auf den Wegen, die die AMW selbst geht. Sie erben den Bezug ihres Ursprungs:
- Nachtrag (kern.aufgabe_nachtrag): die Themen der Ursprungs-Aufgabe (themen.erben);
- Nacharbeit und jedes Paket aus dem Feinplan (feinplanung._anlegen): das Thema aus dem Plan, sonst die Themen des Meilensteins;
- Maßnahme aus dem Rückblick (verlauf.massnahme_uebernehmen): die Themen des Meilensteins des Rückblicks.
Ohne erkennbaren Ursprung nehmen diese Wege still das Querschnitt-Thema „gilt für alle“ (Name wörtlich, TH200 B5) – ein Thema je
Projekt, angelegt beim ersten Bedarf. Wer selbst anlegt (amw aufgabe neu), nennt das Thema; ohne --thema bricht die Sperre ab
(sperre_thema), und wer bewusst ins Auffang-Thema will, schreibt --thema "gilt für alle".
"""
import json

from . import db

AUFFANG = "gilt für alle"


def auffang(con, pid, von="AMW", offen=False):
    """Nummer des Auffang-Themas im Projekt – beim ersten Bedarf angelegt (ohne Rechteprüfung: die AMW legt es an).
    offen: der Aufrufer hält schon eine Schreib-Transaktion (db.schreiben ist nicht verschachtelbar)."""
    r = con.execute("SELECT id FROM thema WHERE projekt_id = ? AND name = ? COLLATE NOCASE", (pid, AUFFANG)).fetchone()
    if r:
        return r["id"]
    if offen:
        return _anlegen(con, pid, von)
    with db.schreiben(con):
        return _anlegen(con, pid, von)


def _anlegen(con, pid, von):
    return db.einfuegen(con, "thema", projekt_id=pid, name=AUFFANG, stil=0, angelegt_von=von or "AMW", angelegt_utc=db.jetzt())


def ist_auffang(name):
    return " ".join(str(name or "").split()).casefold() == AUFFANG.casefold()


def namen(con, pid, von, liste):
    """--thema-Angaben: „gilt für alle“ wird zur Nummer des Auffang-Themas (und dabei angelegt, falls es fehlt)."""
    return [f"TH{auffang(con, pid, von)}" if ist_auffang(n) else n for n in liste]


def meilenstein_themen(con, bogen_id):
    """Die mit dem Meilenstein verknüpften Themen (bogen_thema, A2922) – leer ohne Meilenstein."""
    if not bogen_id:
        return []
    from . import verknuepfung
    return [v["thema_id"] for v in verknuepfung.themen_meilenstein(con, bogen_id)]


def verknuepfen(con, pid, von, aid, tids):
    """Die Aufgabe verweist auf diese Themen – in der Transaktion des Aufrufers, ohne Rechteprüfung (der AMW-interne Weg hat sie
    schon gemacht). Derselbe Eintrag wie themen.verweise_setzen (plan_ereignis VERWEIS) – er ist zugleich das Protokoll."""
    from . import themen
    for tid in dict.fromkeys(tids):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=themen.VERWEIS, aufgabe_id=aid,
                     text=json.dumps({"aufgabe": aid, "thema": tid, "an": True}))
        arbeitsgang_eintragen(con, aid, tid, von)


def arbeitsgang_eintragen(con, aid, tid, von):
    """A3008 (TH200 B3/E4): das Thema des Arbeitsgangs steht auch in aufgabe_thema – in der Transaktion des Aufrufers (db.schreiben
    ist nicht verschachtelbar), sonst wie verknuepfung.arbeitsgang_verknuepfen: ein Arbeitsgang ohne Meilenstein bekommt keine
    Zeile (B4), eine vorhandene bleibt."""
    r = con.execute("SELECT a.bogen_id, a.projekt_id, t.projekt_id AS tp FROM aufgabe a, thema t WHERE a.id = ? AND t.id = ?",
                    (aid, tid)).fetchone()
    if r is None or r["bogen_id"] is None or r["projekt_id"] != r["tp"]:
        return
    if not con.execute("SELECT 1 FROM aufgabe_thema WHERE aufgabe_id = ? AND thema_id = ?", (aid, tid)).fetchone():
        db.einfuegen(con, "aufgabe_thema", aufgabe_id=aid, thema_id=tid, angelegt_von=(von or "AMW").strip() or "AMW",
                     angelegt_utc=db.jetzt())


def zuordnen(con, pid, von, aid, tids, offen=False):
    """Ein AMW-interner Weg: die geerbten Themen – ohne sie das Auffang-Thema. Rückgabe: die gesetzten Nummern.
    offen: in der Schreib-Transaktion des Aufrufers."""
    if offen:
        return _zuordnen(con, pid, von, aid, tids)
    with db.schreiben(con):
        return _zuordnen(con, pid, von, aid, tids)


def _zuordnen(con, pid, von, aid, tids):
    tids = list(dict.fromkeys(t for t in tids if t))
    if not tids and not con.execute("SELECT 1 FROM thema WHERE projekt_id = ? LIMIT 1", (pid,)).fetchone():
        return []                                    # ein Projekt ohne Themen bekommt kein Auffang-Thema (sonst griffe dort die Sperre)
    tids = tids or [auffang(con, pid, von, offen=True)]
    verknuepfen(con, pid, von, aid, tids)
    return tids
