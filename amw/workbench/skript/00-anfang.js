"use strict";
const TOKEN = "__AMW_TOKEN__";
/* A2366: die Version, mit der diese Seite ausgeliefert wurde – weicht der Dienst ab, ist das Skript im Tab veraltet */
const SEITE_VERSION = "__AMW_VERSION__";
/* Online (doc/online.md): API = "api.php?weg=", sonst leer = lokale Workbench am PC */
const API = "__AMW_API__".startsWith("__") ? "" : "__AMW_API__";
/* Projekt der Ansicht (uid): jede Anfrage trägt es; Umschalten ändert nur die Ansicht, kein Projekt hält an */
let projekt = null, projekte = [];
const ziel = (weg, p = projekt) => API ? API + encodeURIComponent(weg) + (p ? "&projekt=" + encodeURIComponent(p) : "")
  : p ? weg + (weg.includes("?") ? "&" : "?") + "projekt=" + encodeURIComponent(p) : weg;
/* Merken je Projekt (Sicht, letzter Besuch); ohne Eintrag gilt der bisherige Wert ohne Projekt */
const ablage = k => projekt ? `${k}:${projekt}` : k;
/* Absender in der Anzeige: Meldungen der Workbench selbst tragen in der Datenbank die Kennung „AMW“ – verwechselbar mit dem
   Projekt AMW; gezeigt wird „System“ (B2691). Die Kennung selbst bleibt. */
const wer = k => k === "AMW" ? t("absender_system") : rufname(k);
/* A2395 (Marcel 04.12. 15:41): die Oberfläche zeigt den Rufnamen statt der Agenten-ID – EINE Stelle. Leer = ID; die ID bleibt Schlüssel. */
function rufname(k) { const a = (typeof zustand === "object" && zustand?.start?.agenten || []).find(x => x.kennung === k); return (a && a.rufname) || k; }
const gemerkt = k => { try { return localStorage.getItem(ablage(k)) ?? localStorage.getItem(k); } catch (e) { return null; } };
const $ = (s, w = document) => w.querySelector(s);
/* A2350 (TH177 P4b-3): Kennungen A, TH, F, B, D anzeigen – EINE Stelle. Projekte mit nummern=je_projekt zählen ab 1; die Karte
   intern → Nummer im Projekt kommt mit /api/start (A2344, wie bogen_nr für M). Gespeichert, gesendet, verglichen und geöffnet
   wird immer die interne id. Ohne Karte (AMW …) und für Zeilen anderer Projekte bleibt die id stehen – wie bisher. */
const nrKarte = art => zustand.start?.nummern?.[art];
const kennung = (art, id) => art + (nrKarte(art)?.[id] ?? id);
const refZeigen = ref => { const m = /^(TH|[AFBD])(\d+)$/.exec(ref || ""); return m ? kennung(m[1], m[2]) : ref; };
/* Ein Text vom Server (Titel, Nachricht …): jede interne id dieses Projekts → Nummer im Projekt; ohne Karte unverändert. el()
   schickt jeden Text hierdurch. Was schon eine Nummer im Projekt ist, bleibt: eine Zahl, die zugleich Nummer einer anderen Zeile
   ist, wird nie umgeschrieben (nur möglich, wenn die ids eines Projekts klein sind – dann lieber die id als eine falsche Nummer). */
const nrText = s => {
  if (typeof s !== "string" || !zustand?.start?.nummern || !/(TH|[AFBD])\d/.test(s)) return s;
  return s.replace(/(^|[^\p{L}\d_#&./-])(TH|[AFBD])(\d+)(?![\p{L}\d_]|[.,]\d)/gu, (g, v, art, n) => {
    const k = nrKarte(art), z = k?.[n];
    return z === undefined || (z !== +n && Object.values(k).includes(+n)) ? g : v + art + z; });
};
/* Nummer im Projekt → interne id (null: gibt es nicht); ohne Karte ist die Nummer die id */
const nrId = (art, nr) => { const k = nrKarte(art); if (!k) return +nr; const id = Object.keys(k).find(i => k[i] === +nr); return id ? +id : null; };
/* Eingabe (Suche): „A3“ → „A2401“, wenn es A3 im Projekt gibt; alles andere bleibt, wie es ist */
const refEin = s => { const m = /^\s*(TH|[AFBD])\s*(\d+)\s*$/i.exec(s || ""), art = m && m[1].toUpperCase();
  if (!m || !nrKarte(art)) return s; const id = nrId(art, m[2]); return id ? art + id : s; };

