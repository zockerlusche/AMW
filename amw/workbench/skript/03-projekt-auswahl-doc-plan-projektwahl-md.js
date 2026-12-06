/* --- Projekt-Auswahl (doc/plan-projektwahl.md) ----------------------------------------------- */
const FARBEN = { bernstein: "var(--bernstein)", gruen: "var(--gruen)", blau: "var(--blau)", violett: "#a68bd6", tuerkis: "#5fb5a8",
  rot: "var(--rot)", grau: "var(--leise)" };
const farbe = p => FARBEN[p?.farbe] || FARBEN.bernstein;
const pcHinweis = () => projekte.length > 1 ? t("pc_marke_h") : null;       /* erste Zeile: als Hinweistext statt als Kürzel */
const pcMarke = () => el("span", { class: "pc-marke", title: t("pc_marke_h") }, t("pc_marke"));
async function projekteLaden() {
  let d; try { d = await abrufen("/api/projekte"); } catch (e) { return; }   /* A1907: das gewählte Projekt gilt für jede Seite */
  projekte = d.projekte || [];
  let gewollt = null, ausLink = false;
  try { gewollt = new URLSearchParams(location.search).get("projekt"); ausLink = !!gewollt; } catch (e) {}
  if (!gewollt) try { gewollt = localStorage.getItem("amw-projekt"); } catch (e) {}
  const eigene = projekte.filter(x => !x.fern);
  const p = eigene.find(x => x.uid === gewollt || x.name === gewollt) || eigene.find(x => x.aktiv) || eigene[0];
  if (!p) return;
  projekt = p.uid;
  document.documentElement.style.setProperty("--projekt-farbe", farbe(p));
  if (ausLink && p.uid !== gewollt && p.name !== gewollt) toast(t("pw_unbekannt", { x: p.name }), true);
  try { if (sessionStorage.getItem("amw-gewechselt") === p.uid) { sessionStorage.removeItem("amw-gewechselt"); toast(t("pw_jetzt", { x: p.name })); } } catch (e) {}
  try { const k = JSON.parse(sessionStorage.getItem("amw-konzept") || "null");   /* A2315: nach „Aus vorhandenem Bestand“ gleich die Vorschau */
    if (k && k.uid === p.uid) { sessionStorage.removeItem("amw-konzept"); if (k.pfad && !API) setTimeout(() => konzeptUebernahmeDialog(k.pfad), 0); } } catch (e) {}
  projektwahlZeigen(p);
}
function projektwahlZeigen(p) {
  const knopf = el("button", { class: "pw" + (!projekte.length ? " still" : ""), type: "button", title: t("pw_nur_ansicht"),
    onclick: e => projektListe(e.currentTarget) },
    el("span", { class: "pw-farbe", style: `background:${farbe(p)}` }),
    el("span", {}, el("span", { class: "pw-klein" }, t("pw_projekt")), el("span", { class: "pw-name" }, p.name)),
    el("span", { class: "pw-pfeil" }, "▾"));
  $("#projektwahl").replaceChildren(knopf);
  const chip = $("#projekt-chip"); chip.hidden = false;
  const alle = zustand.sicht === "projekte";                              /* A2014: Gesamtsicht – der Knopf sagt „Alle Projekte“ */
  chip.replaceChildren(el("span", { class: "pw-farbe", style: `background:${alle ? "var(--leise)" : farbe(p)}` }),
    el("span", { class: "pk-name" }, alle ? t("kz_alle") : p.name), el("span", { class: "pw-pfeil" }, "▾"));
  chip.onclick = e => projektListe(e.currentTarget);
  chip.setAttribute("aria-label", `${t("pw_projekt")}: ${alle ? t("kz_alle") : p.name}`);
}
function projektListe(anker) {
  const r = anker.getBoundingClientRect();
  const mehrRechner = new Set(projekte.map(x => x.rechner).filter(Boolean)).size > 1;
  /* fremd = Projekt eines anderen Rechners: am PC über die Online-Seite (dort auch dirigierbar), online wie jedes andere */
  const oeffnen = p => { hg.remove(); if (p.uid === projekt) { if (zustand.sicht === "projekte") zeige("start"); return; }
    if (p.rest) { if (API) toast(t("pw_rest_pc"), true); else restDialog(p); return; }   /* A2363: Rest eines gelöschten Projekts */
    if (!p.fern) projektWechseln(p.uid);
    else if (p.online) window.open(p.online, "_blank", "noopener");
    else toast(t("pw_fern_ohne_link"), true); };
  /* A2014 (Kleinprobe A2010, D1904): je Projekt Name und „für dich“ – Farbe nur bei einer Zahl; Rechner/Halt/nicht erreichbar nur,
     wenn es zutrifft */
  const zahl = n => n ? el("span", { class: "kz-zahl", title: t("kz_fuer_dich", { n }) }, String(n)) : el("span");
  const fuer = p => p.fuer_dich ?? p.fragen ?? 0;                           /* online aus dem Verzeichnis: die offenen Fragen */
  const eintrag = p => el("button", { class: "pw-eintrag" + (p.uid === projekt && zustand.sicht !== "projekte" ? " an" : ""), type: "button",
      "data-uid": p.uid, onclick: () => oeffnen(p) },
    el("span", { class: "pw-farbe", style: `background:${farbe(p)}` }),
    el("span", {}, el("b", {}, p.name, p.fern && !p.rest ? " ↗" : ""), p.rest ? el("small", {}, t("pw_rest")) :
      [mehrRechner ? p.rechner : null, p.halt ? t("pw_halt") : null,
      p.erreichbar === false ? t("pw_weg") : null].some(Boolean) ? el("small", {}, [mehrRechner ? p.rechner : null, p.halt ? t("pw_halt") : null,
      p.erreichbar === false ? t("pw_weg") : null].filter(Boolean).join(" · ")) : null),
    /* A2363 (TL P1138): „Entfernen“ als kleiner Knopf erkennbar – nur am PC, online entfernt man Reste nicht */
    p.rest ? (API ? el("span") : el("span", { class: "klein-knopf pw-rest-k" }, t("pw_rest_k"))) : zahl(fuer(p)));
  const alleZeile = projekte.length > 1 ? el("button", { class: "pw-eintrag kz-alle" + (zustand.sicht === "projekte" ? " an" : ""), type: "button",
      onclick: () => { hg.remove(); zeige("projekte"); } },
    el("span", { class: "pw-farbe", style: "background:var(--leise)" }), el("span", {}, el("b", {}, t("kz_alle"))),
    zahl(projekte.reduce((s, p) => s + (fuer(p) || 0), 0))) : null;
  const liste = el("div", { class: "pw-liste karte", style: `left:${Math.round(r.left)}px;top:${Math.round(r.bottom + 6)}px`, role: "dialog",
      "aria-label": t("pw_waehlen") },
    el("h3", {}, t("pw_waehlen")), alleZeile, ...projekte.map(eintrag),
    el("div", { class: "pw-fuss" }, el("span", { class: "sehrleise", style: "font-size:12px" }, t("pw_nur_ansicht")),
      el("span", { style: "display:flex;gap:6px;align-items:center;flex-wrap:wrap" },
        API ? el("span", { class: "sehrleise", style: "font-size:12px" }, t("pw_neu_pc"))
          : el("button", { class: "klein-knopf", type: "button", onclick: () => { hg.remove(); projektNeuDialog(); } }, "+ " + t("pw_neu")),
        el("button", { class: "klein-knopf", type: "button", onclick: () => { hg.remove(); projektAnleitung(); } }, "? " + t("npa_link")))));
  const hg = el("div", { class: "dialog-hg pw-hg", onclick: e => { if (e.target === hg) hg.remove(); } }, liste);
  document.body.append(hg);
  (liste.querySelector(".pw-eintrag.an") || liste.querySelector(".pw-eintrag"))?.focus();
}
/* A2363: Reste eines gelöschten Projekts im Online-Speicher entfernen – dieselbe Abfrage mit dem Namen wie beim Löschen; der
   Mensch klickt, vorher wird gesichert (KR17). */
function restDialog(p) {
  const eingabe = el("input", { type: "text", autocomplete: "off", spellcheck: "false", placeholder: p.name, "aria-label": t("plo_eintippen", { x: p.name }) });
  const meldung = el("div", { class: "pl-meldung" });
  const los = el("button", { class: "klein-knopf rot", type: "button", disabled: true, onclick: async () => {
    los.disabled = true; eingabe.disabled = true;
    try {
      const r = await schicken("/api/projekt/rest-entfernen", { uid: p.uid, bestaetigung: eingabe.value.trim() });
      meldung.replaceChildren(...String(r.text || "").split("\n").filter(z => z.trim()).map(z => el("p", { style: "margin:0 0 4px;overflow-wrap:anywhere" }, z)));
      toast(t("pw_rest_ok", { x: p.name }));
      projekte = projekte.filter(x => x.uid !== p.uid);
    } catch (e) { toast(t("fehler", { x: e.message }), true); eingabe.disabled = false; los.disabled = eingabe.value.trim() !== p.name; }
  } }, t("pw_rest_los"));
  eingabe.addEventListener("input", () => { los.disabled = eingabe.value.trim() !== p.name; });
  dialog(t("pw_rest_titel", { x: p.name }), el("div", { class: "pw-rest" }, el("p", { class: "leise" }, t("pw_rest_h")),
    el("label", {}, t("plo_eintippen", { x: p.name })), eingabe, el("div", { class: "aktionen" }, los), meldung));
  eingabe.focus();
}
/* Schritt-für-Schritt-Hilfe – ein Baustein für alle Themen. Inhalt: doc/hilfe/<thema>.md (Deutsch) und doc/hilfe/en/
   (Englisch) in festem Aufbau; am PC und online unter derselben Adresse hilfe/<thema>.<sprache>.json (→ amw/hilfen.py,
   amw web bauen). Im Text gelten nur **fett** und `Befehl` – beides wird als Element gesetzt, nie als HTML. */
function mitAuszeichnung(text) {
  const aus = [], roh = String(text || ""), muster = /\*\*(.+?)\*\*|`([^`]+)`/g;
  let m, i = 0;
  while ((m = muster.exec(roh))) {
    if (m.index > i) aus.push(roh.slice(i, m.index));
    aus.push(m[1] != null ? el("b", {}, m[1]) : el("code", {}, m[2])); i = muster.lastIndex;
  }
  if (i < roh.length) aus.push(roh.slice(i));
  return aus;
}
async function hilfe(thema) {
  let d;
  try { const r = await lesenMitWiederholung(`hilfe/${thema}.${sprache}.json`); if (!r.ok) throw new Error(r.status); d = await r.json(); }
  catch (e) { toast(t("h_fehlt", { x: thema }), true); return; }
  const liste = (titel, eintraege, zeile) => eintraege?.length
    ? [el("h4", {}, titel), el("ul", { class: "npa-liste" }, eintraege.map(x => el("li", {}, zeile ? zeile(x) : mitAuszeichnung(x))))] : [];
  dialog(d.titel, el("div", { class: "npa hilfe", "data-thema": thema },
    d.sprache !== sprache ? el("p", { class: "hinweis-zeile" }, t("h_nur_de")) : null,
    d.kurz ? el("p", { class: "leise" }, mitAuszeichnung(d.kurz)) : null,
    ...liste(t("h_brauchst"), d.brauchst),
    el("ol", { class: "npa-schritte" }, d.schritte.map(x => el("li", {}, x.titel ? el("b", {}, x.titel) : null, el("p", {}, mitAuszeichnung(x.text)),
      x.bilder.map(b => el("img", { src: `hilfe/${b.name}.webp`, alt: b.alt, loading: "lazy", class: "npa-bild" }))))),
    ...(d.werte.length ? [el("h4", {}, t("h_werte")), el("table", { class: "hilfe-werte" }, el("tbody", {},
      d.werte.map(([feld, woher]) => el("tr", {}, el("td", {}, el("b", {}, feld)), el("td", {}, mitAuszeichnung(woher))))))] : []),
    ...liste(t("h_fehler"), d.fehler, ([was, hilft]) => [el("b", {}, was), " – ", ...mitAuszeichnung(hilft)]),
    ...liste(t("h_danach"), d.danach),
    ...(d.fragen.length ? [el("h4", {}, t("h_fragen")), ...d.fragen.map(([frage, antwort]) => el("details", { class: "npa-frage" }, el("summary", {}, frage), el("p", {}, mitAuszeichnung(antwort))))] : [])));
}
/* „? Anleitung“ neben einem Feld oder Abschnitt, der etwas außerhalb der AMW verlangt */
const hilfeKnopf = (thema, text) => el("button", { class: "klein-knopf hilfe-knopf", type: "button", title: t("h_knopf_h"),
  onclick: e => { e.stopPropagation(); hilfe(thema); } }, "? " + (text || t("npa_link")));
const projektAnleitung = () => hilfe("neues-projekt");
const mitHilfe = (thema, karte) => { karte?.querySelector("h3")?.append(hilfeKnopf(thema)); return karte; };
/* Neues Projekt (nur am PC): wie `amw einrichten` – Projekt, Lead, Agenten, Projektordner, Startskript, Regel-Kopie */
/* A2431: was jedes Bündel braucht – aus dem Onboarding (Vorschlag aus dem Bestand, gewählt vom Menschen) */
const AUSLIEFERUNG = ["gesamtlauf_befehl", "version_datei", "changelog_datei", "buendel_ausliefern", "veroeffentlichen", "live_befehl", "gesundheit_befehl", "sofort_zurueck"];   /* A2466: Live-Weg und nach dem Live */

function projektNeuDialog() {
  const feld = (b, x, h) => el("div", { class: "feld" }, el("label", {}, b), el("div", {}, x, h ? el("div", { class: "sehrleise", style: "font-size:12px;margin-top:2px" }, h) : null));
  const name = el("input", { maxlength: 60, autocomplete: "off" }), ordner = el("input", { placeholder: t("np_ordner_ph"), autocomplete: "off" });
  const lead = el("input", { value: "TL", maxlength: 30 }), agenten = el("input", { value: "CC1,CC2" });
  const arbeitsordner = el("input", { id: "np-arbeitsordner", placeholder: t("np_ordner_ph"), autocomplete: "off" });   /* A2406 */
  /* A2335: den Windows-Dialog „Ordner auswählen“ öffnet der Dienst auf dem PC; Abbrechen ändert nichts, das Feld bleibt die Alternative */
  const ordnerOffen = el("div", { class: "sehrleise np-ordner-offen", hidden: true }, t("np_ordner_offen"));
  const ordnerKnopf = el("button", { class: "knopf", type: "button", id: "np-ordner-waehlen", onclick: async () => {
    ordnerKnopf.disabled = true; ordnerOffen.hidden = false;
    try {
      const r = await schicken("/api/ordner/waehlen", { titel: t("np_ordner"), start: ordner.value.trim() });
      if (r.pfad) { ordner.value = r.pfad; ordner.focus(); }
    } catch (e) { toast(t("fehler", { x: e.message }), true); }
    ordnerKnopf.disabled = false; ordnerOffen.hidden = true; } }, t("np_ordner_waehlen"));
  const leadChat = el("input", { type: "checkbox" });
  const rechte = el("select", {}, ["vorgabe", "auto", "umgehen"].map(r => el("option", { value: r }, t("np_rechte_" + r))));
  /* Regelwerk: das mitgelieferte Grund-Regelwerk (Vorgabe) · Kopie der Arbeitsregeln eines anderen Projekts · ohne */
  const regeln = el("select", { id: "np-regeln" }, el("option", { value: "grund" }, t("np_regeln_grund")),
    projekte.filter(p => !p.fern).map(p => el("option", { value: "kopie:" + p.name }, t("np_regeln_von", { x: p.name }))),
    el("option", { value: "" }, t("np_regeln_keine")));
  const rw = el("div", { class: "np-regelwerk" }), haken = {}, wortlaut = {};
  let vorl = null;
  const regeltext = r => `${r.titel}. ${r.text}`, gewaehlt = () => vorl ? vorl.vorlage.regeln.filter(r => haken[r.nr].checked) : [];
  const rwZahl = el("span", {});
  const rwZaehlen = () => { if (vorl) rwZahl.textContent = t("np_rw_zahl", { a: gewaehlt().length, b: vorl.vorlage.regeln.length }); };
  const rwZeichnen = () => {
    if (regeln.value !== "grund" || !vorl) { rw.replaceChildren(); return; }
    const v = vorl.vorlage;
    rw.replaceChildren(el("details", {}, el("summary", {}, rwZahl),
        Object.entries(v.gruppen).map(([k, name]) => el("div", { class: "np-rw-gruppe" }, el("h4", {}, name),
          v.regeln.filter(r => r.gruppe === k).map(r => el("details", { class: "np-rw-regel", "data-nr": r.nr },   /* A2334: je Regel eine Zeile, Wortlaut aufklappbar */
            el("summary", { title: r.erfahrung || r.warum }, el("label", { onclick: e => e.stopPropagation() }, haken[r.nr]), el("span", { class: "ref" }, r.nr), el("b", {}, r.titel)), wortlaut[r.nr],
            el("div", { class: "gr-warum" }, el("b", {}, t(r.erfahrung ? "gr_erfahrung" : "gr_warum") + " "), r.erfahrung || r.warum)))))),
      el("div", { class: "sehrleise", style: "font-size:12px;margin-top:6px" },
        t("np_rw_dod") + ": " + v.dod.join(" · ") + " — " + t("np_rw_version", { v: v.versionen.erste, s: v.versionen.schema })));
    rwZaehlen();
  };
  regeln.addEventListener("change", rwZeichnen);
  abrufen("/api/regelwerk?sprache=" + sprache).then(d => { vorl = d;
    for (const r of d.vorlage.regeln) {
      haken[r.nr] = el("input", { type: "checkbox" }); haken[r.nr].checked = d.vorgabe.includes(r.nr) || (leadChat.checked && !!r.chat_lead);
      haken[r.nr].addEventListener("change", rwZaehlen);
      wortlaut[r.nr] = el("textarea", { rows: 2 }, regeltext(r)); }
    rwZeichnen(); }).catch(() => { regeln.value = ""; });
  leadChat.addEventListener("change", () => { for (const r of vorl?.vorlage.regeln || []) if (r.chat_lead) haken[r.nr].checked = leadChat.checked; rwZaehlen(); });
  const frb = el("select", {}, Object.keys(FARBEN).map(f => el("option", { value: f }, t("farbe_" + f))));
  frb.value = Object.keys(FARBEN).find(f => !projekte.some(p => p.farbe === f)) || "bernstein";   /* eine noch freie Farbe */
  /* A2315 (Marcel 29.11.): ein Assistent über denselben Aufruf – fünf Schritte mit Leiste wie im Projektweg; Weiter erst, wenn der Schritt gültig ist */
  const SCHRITTE = ["grund", "ordner", "team", "regeln", "pruefen"];
  let s = 0, weg = null;                        /* A2315 (Marcel 13:06): erst die Wahl leer · aus Bestand; s = -1 ist die Konzept-Datei */
  const kpfad = el("input", { id: "np-konzept", placeholder: t("npw_k_pfad_ph"), autocomplete: "off" });
  const besch = el("textarea", { id: "np-beschreibung", rows: 2, maxlength: 300 });
  const kfehler = el("div", {});
  let kGeholt = "";
  const kHolen = async () => {                  /* Vorschlag Name/Satz aus dem Anfang der Datei – liest nur, nichts wird verändert */
    const p = kpfad.value.trim();
    if (!p) { kpfad.focus(); return; }
    kWeiter.disabled = true; kfehler.replaceChildren();
    try {
      const r = await schicken("/api/konzept/kopf", { pfad: p });
      if (kGeholt !== p) { name.value = r.name; besch.value = r.satz; kGeholt = p; }
      zeigen(0);
    } catch (e) { kfehler.replaceChildren(el("div", { class: "pjw-fehler" }, e.message)); }
    kWeiter.disabled = false;
  };
  const kWeiter = el("button", { class: "knopf haupt", type: "button", onclick: kHolen }, t("npw_weiter"));
  kpfad.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); kHolen(); } });
  const kSeite = el("div", { class: "npw-seite npw-k", "data-schritt": "K", hidden: true },
    el("h4", { class: "npw-k-kopf" }, t("npw_k_titel")), el("p", { class: "leise npw-satz" }, t("npw_k_satz")),
    feld(t("npw_k_pfad"), kpfad, el("span", { class: "npw-k-kopie" }, t("npw_k_kopie"))), kfehler);
  const beschFeld = feld(t("npw_beschreibung"), besch, t("npw_beschreibung_h"));
  /* A2341: am PC beginnen beide Wege mit dem Onboarding-Agenten (links Chat, rechts Felder); „ohne Agent ausfüllen“ führt wie
     bisher durch die Schritte. Online gibt es den Agenten nicht (er läuft im Dienst auf dem PC). */
  let mitAgent = !API;
  const wahlH = k => t("npw_wahl_" + k + "_h" + (mitAgent ? "_agent" : ""));
  const wahlKnopf = k => el("button", { class: "npw-wahl-k", type: "button", "data-weg": k, onclick: () => mitAgent ? agentStarten(k) : waehlen(k) },
    el("b", {}, t("npw_wahl_" + k)), el("span", { class: "leise" }, wahlH(k)));
  const ohneAgent = el("button", { class: "klein-knopf npw-ohne-agent", type: "button", hidden: !!API, onclick: () => {
    mitAgent = !mitAgent; ohneAgent.textContent = t(mitAgent ? "npw_ohne_agent" : "npw_mit_agent");
    wahl.querySelectorAll(".npw-wahl-k").forEach(b => { b.querySelector("span").textContent = wahlH(b.dataset.weg); }); } }, t("npw_ohne_agent"));
  const wahl = el("div", { class: "npw-wahl" }, el("p", { class: "npw-satz" }, t("npw_wahl_frage")),
    el("div", { class: "npw-wahl-liste" }, wahlKnopf("leer"), wahlKnopf("bestand")), el("div", { class: "npw-wahl-unten" }, ohneAgent));
  const waehlen = k => { weg = k; beschFeld.hidden = k !== "bestand"; zeigen(k === "bestand" ? -1 : 0); };
  let ob = null;
  const agentStarten = k => {
    obWeg = k;
    ob = onboardingAnsicht(k, {
      zurueck: () => { agentZu(); zeigen(-2); },
      abbrechen: () => hg.remove(),
      weiter: (f, fertig) => {                                     /* was in den Feldern steht, geht in die Schritte – vorschlagen allein reicht nicht */
        if (f.name) name.value = f.name;
        if (f.beschreibung) besch.value = f.beschreibung;
        if (f.projektordner) ordner.value = f.projektordner;
        if (f.arbeitsordner) arbeitsordner.value = f.arbeitsordner;   /* A2406: Arbeitsordner, Sitzung (Themen-Entwurf) */
        obSid = f.onboarding || null; obThemen = f.themen || [];
        obAusl = Object.fromEntries(AUSLIEFERUNG.filter(k => f[k]).map(k => [k, f[k]]));   /* A2431: gewählt im Onboarding */
        obKennung = f.kennung || ""; obSprache = f.sprache || "";   /* A2342: gehen beim Anlegen mit */
        agentZu(); weg = "agent"; beschFeld.hidden = false; zeigen(0);
        agentFertig = fertig; } });
    wahl.hidden = true; unten.hidden = true;
    hg.querySelector(".dialog").classList.add("npw-breit");
    kasten.append(ob);
  };
  let agentFertig = null, obWeg = null, obKennung = "", obSprache = "", obSid = null, obThemen = [], obAusl = {};
  const agentZu = () => { ob?.remove(); ob = null; unten.hidden = false; hg.querySelector(".dialog").classList.remove("npw-breit"); };
  const grund = () => regeln.value === "grund" && vorl;
  const gueltig = i => i === 0 ? !!name.value.trim() : i === 1 ? !!ordner.value.trim() : i === 3 ? !(grund() && !gewaehlt().length) : true;
  const fehlt = i => { if (i === 0) name.focus(); else if (i === 1) ordner.focus(); else if (i === 3) toast(t("np_rw_keine"), true); };
  const summe = el("dl", { class: "npw-summe" });
  const summeZeichnen = () => summe.replaceChildren(...[
    [t("np_name"), name.value.trim()],
    ...(weg === "agent" && besch.value.trim() ? [[t("npw_beschreibung"), besch.value.trim()]] : []),
    ...(weg === "agent" && obKennung ? [[t("npw_kennung"), obKennung]] : []),
    ...(weg === "agent" && obSprache ? [[t("npw_sprache"), obSprache]] : []),
    ...(weg === "bestand" ? [[t("npw_beschreibung"), besch.value.trim() || "–"],
      [t("npw_konzept"), kpfad.value.trim() + " → konzept/" + kpfad.value.trim().split(/[\\/]/).pop()]] : []),
    [t("e_farbe"), t("farbe_" + frb.value)], [t("np_ordner"), ordner.value.trim()],
    ...(arbeitsordner.value.trim() ? [[t("np_arbeitsordner"), arbeitsordner.value.trim()]] : []),
    ...(weg === "agent" ? AUSLIEFERUNG.filter(k => obAusl[k]).map(k => [t("npw_" + k), obAusl[k]]) : []),
    ...(weg === "agent" && obThemen.length ? [[t("npw_themen"), el("ol", { class: "npw-themen" }, obThemen.map(n => el("li", {}, n)))]] : []),
    [t("np_lead"), lead.value.trim() ? lead.value.trim() + (leadChat.checked ? " · " + t("np_lead_chat") : "") : t("npw_lead_du")],
    [t("np_agenten"), agenten.value.trim() || "–"], [t("np_rechte"), rechte.selectedOptions[0]?.textContent || ""],
    [t("np_regeln"), (regeln.selectedOptions[0]?.textContent || "") + (grund() ? " · " + t("np_rw_zahl", { a: gewaehlt().length, b: vorl.vorlage.regeln.length }).split(" – ")[0] : "")]]
    .flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
  const inhalt = {
    grund: [feld(t("np_name"), name), beschFeld, feld(t("e_farbe"), frb)],
    ordner: [feld(t("np_ordner"), ordner), feld(t("np_arbeitsordner"), arbeitsordner, t("np_arbeitsordner_h"))],
    team: [feld(t("np_lead"), lead, t("np_lead_h")),                /* A2334 (W2514): ohne Textblöcke und interne Begriffe */
      feld(t("np_lead_chat"), el("label", { style: "display:flex;gap:8px;align-items:center" }, leadChat, t("np_lead_chat_l"))),
      feld(t("np_agenten"), agenten, t("np_agenten_h")), feld(t("np_rechte"), rechte)],
    regeln: [feld(t("np_regeln"), el("div", {}, el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" }, regeln, hilfeKnopf("regelwerk")), rw))],
    pruefen: [summe] };
  const seiten = SCHRITTE.map((k, i) => el("div", { class: "npw-seite", "data-schritt": "A" + (i + 1) },
    el("h4", { class: "npw-kopf" }, `A${i + 1} · ${t("npw_s_" + k)}`), el("p", { class: "leise npw-satz" }, t("npw_satz_" + k)), ...inhalt[k]));
  { /* A2335: Knopf „Ordner wählen …“ neben das Feld Projektordner, der Satz darunter – das Textfeld bleibt */
    const wahl = el("div", { class: "np-ordner-wahl", style: "display:flex;gap:8px;align-items:center" });
    ordner.replaceWith(wahl);
    ordner.style.flex = "1";
    wahl.append(ordner, ordnerKnopf);
    wahl.after(ordnerOffen); }
  const leiste = el("div", { class: "npw-leiste" });
  const zurueck = el("button", { class: "knopf", type: "button", onclick: () => zeigen(s === 0 && weg === "leer" ? -2 : s - 1) }, t("npw_zurueck"));
  const weiter = el("button", { class: "knopf haupt", type: "button", onclick: () => zeigen(s + 1) }, t("npw_weiter"));
  const knopf = el("button", { class: "knopf haupt", type: "button", onclick: async () => {
    for (let i = 0; i < 4; i++) if (!gueltig(i)) { zeigen(i); fehlt(i); return; }
    knopf.disabled = true;
    try {
      const g = grund();
      const r = await schicken("/api/projekt/neu", { name: name.value.trim(), ordner: ordner.value.trim(), lead: lead.value.trim(),
        agenten: agenten.value, lead_chat: leadChat.checked, rechte: rechte.value, farbe: frb.value,
        ...(weg === "bestand" ? { konzept_pfad: kpfad.value.trim() } : {}), beschreibung: besch.value.trim(),
        ...(weg === "agent" ? { kennung: obKennung, sprache: obSprache, ...(obSid ? { onboarding: obSid } : {}), ...obAusl } : {}),
        arbeitsordner: arbeitsordner.value.trim(),
        regeln_von: regeln.value.startsWith("kopie:") ? regeln.value.slice(6) : "",
        ...(g ? { regelwerk: { sprache, auswahl: gewaehlt().map(x => x.nr),      /* eigener Wortlaut nur, wo er geändert wurde */
          texte: Object.fromEntries(gewaehlt().filter(x => wortlaut[x.nr].value.trim() !== regeltext(x)).map(x => [x.nr, wortlaut[x.nr].value.trim()])) } } : {}) });
      /* A2315: aus Bestand – die Kopie liegt im Projektordner; nach dem Wechsel öffnet die Übernahme mit Vorschau (projektwahlZeigen) */
      const zumKonzept = () => { if (r.konzept) try { sessionStorage.setItem("amw-konzept", JSON.stringify({ uid: r.uid, pfad: r.konzept })); } catch (e) {}
        projektWechseln(r.uid, "projektweg"); };
      const fertig = () => [el("h3", {}, t("np_fertig", { x: name.value.trim() })),
        el("details", { class: "npw-erledigt" }, el("summary", {}, t("npw_erledigt", { n: r.schritte.length })), el("ul", { class: "np-schritte" }, r.schritte.map(x => el("li", {}, "✓ " + x))))];
      /* A2315 (Marcel 13:13): erst „So geht es weiter“ (Co-Entwickler als Chat über den Connector), dann der Abschluss von Teil A.
         A2334 (TH177 A6): das Projekt ist pausiert (Schalter aus, beim Anlegen gesetzt) – ein Satz, ein Knopf */
      const appWeg = () => kasten.replaceChildren(...fertig(), projektWeiterSeite(r.uid, () => kasten.replaceChildren(...fertig(),
        el("p", { class: "npw-satz npw-pausiert" }, t("npw_pausiert")),
        el("div", { class: "aktionen" }, el("button", { class: "knopf haupt", type: "button", onclick: zumKonzept }, t("npw_konzept_co"))))));
      if (agentFertig && obWeg) {                                  /* A2342: derselbe Chat – Wahl 1/2/3, bei 3 weiter als Co */
        const fertigAgent = agentFertig;
        const ende = sicht => { fertigAgent(); if (sicht === "konzept") zumKonzept(); else projektWechseln(r.uid, sicht); };
        hg.querySelector(".dialog").classList.add("npw-breit");
        kasten.replaceChildren(...fertig(), onboardingAnsicht(obWeg, { abbrechen: () => hg.remove(), co: { uid: r.uid,
          wahl: w => ende(w === "1" ? "themen" : r.konzept ? "konzept" : "projektweg"),
          app: () => { fertigAgent(); hg.querySelector(".dialog").classList.remove("npw-breit"); appWeg(); },
          fertig: () => ende("themen") } }));
      } else { agentFertig?.(); appWeg(); }
    } catch (e) { toast(t("fehler", { x: e.message }), true); knopf.disabled = false; } } }, t("np_anlegen"));
  const zeigen = i => {
    if (weg === null || (i < 0 && weg !== "bestand") || i < -1) {          /* Startbild: zwei Wahlen */
      weg = null; s = 0; [leiste, kSeite, kWeiter, zurueck, weiter, knopf, ...seiten].forEach(x => { x.hidden = true; }); wahl.hidden = false;
      wahl.querySelector("button").focus(); return; }
    wahl.hidden = true; leiste.hidden = i < 0; kSeite.hidden = i >= 0; kWeiter.hidden = i >= 0;
    if (i < 0) { s = -1; seiten.forEach(x => { x.hidden = true; }); zurueck.hidden = false; weiter.hidden = knopf.hidden = true; kpfad.focus(); return; }
    if (s < 0) s = 0;
    if (i > s) for (let j = s; j < i; j++) if (!gueltig(j)) { if (j !== s) zeigen(j); fehlt(j); return; }
    s = Math.max(0, Math.min(SCHRITTE.length - 1, i));
    if (s === 4) summeZeichnen();
    seiten.forEach((x, j) => { x.hidden = j !== s; });
    leiste.replaceChildren(...SCHRITTE.map((k, j) => el("button", { type: "button", class: "npw-schritt" + (j === s ? " gewaehlt" : j < s ? " ok-z" : " offen-z"),
      "data-schritt": "A" + (j + 1), "aria-current": j === s ? "step" : null, onclick: () => zeigen(j) },
      el("span", { class: "npw-zeichen" }, j < s ? "✓" : j === s ? "●" : "○"), el("span", { class: "npw-nr" }, `A${j + 1}`), el("span", { class: "npw-name" }, "· " + t("npw_s_" + k)))));
    zurueck.hidden = false; weiter.hidden = s === 4; knopf.hidden = s !== 4;
    (seiten[s].querySelector("input:not([type=checkbox]), select") || weiter).focus?.();
  };
  [name, ordner].forEach(x => x.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); zeigen(s + 1); } }));
  const unten = el("div", { class: "aktionen" }, zurueck, kWeiter, weiter, knopf, el("button", { class: "knopf", type: "button", onclick: () => hg.remove() }, t("abbrechen")));
  const kasten = el("div", { class: "einst npw" }, el("p", { class: "leise", style: "margin:0" }, t("np_h"), " ",
      el("button", { class: "klein-knopf", type: "button", onclick: projektAnleitung }, "? " + t("npa_link"))),
    wahl, leiste, ...seiten, kSeite, unten);
  const hg = dialog(t("np_titel"), kasten);
  zeigen(0);
}
/* A2315 (Marcel 13:13): „So geht es weiter“ nach dem Anlegen – der Co-Entwickler arbeitet als Chat in der Claude-App über den
   Connector des Projekts (Hilfe „mcp“). Geführt: Schlüssel (nur hier, einmal), Projekt-Anweisung und Konfig-Block zum Kopieren,
   „Verbindung prüfen“ liest den letzten Aufruf (/api/mcp/stand). Alles für das neue Projekt uid, nicht das gerade gewählte. */
function projektWeiterSeite(uid, weiter) {
  const kopieren = async text => { try { await navigator.clipboard.writeText(text); toast(t("e_mcp_kopiert")); } catch (e) { prompt(t("e_mcp_zeile"), text); } };
  const block = text => el("div", { class: "sgw-block" }, el("pre", { class: "mono" }, text),
    el("button", { class: "klein-knopf", type: "button", onclick: () => kopieren(text) }, t("sgw_kopieren")));
  const schritt = (nr, x, ...rest) => el("li", { class: "sgw-schritt", "data-sgw": nr }, el("span", { class: "sgw-nr" }, nr),
    el("div", {}, el("b", {}, t("sgw_s" + nr)), el("p", { class: "leise" }, t("sgw_s" + nr + "_h", x)), ...rest));
  const liste = el("ol", { class: "sgw-schritte" });          /* A2334: keine Ladeanzeige im Ablauf – die Schritte kommen gleich */
  const status = el("p", { class: "sgw-status", "aria-live": "polite" });
  const zeichnen = d => {
    const schl = el("div", { class: "sgw-schluessel" });
    const erzeugen = el("button", { class: "knopf", type: "button", onclick: async () => {
      if ((d.da || schl.childNodes.length) && !confirm(t("e_mcp_neu_frage"))) return;
      erzeugen.disabled = true;
      try { const r = await schicken("/api/mcp/schluessel", {}, uid); d.da = true;
        schl.replaceChildren(el("p", { class: "leise" }, t("e_mcp_neu_h")), block(r.schluessel)); erzeugen.textContent = t("e_mcp_erneuern"); }
      catch (e) { toast(t("fehler", { x: e.message }), true); }
      erzeugen.disabled = false; } }, t(d.da ? "e_mcp_erneuern" : "e_mcp_erzeugen"));
    liste.replaceChildren(
      schritt(1, {}, el("div", { class: "aktionen" }, erzeugen), schl),
      schritt(2, {}, block(t("sgw_anweisung", { lead: d.lead, projekt: d.projekt, x: d.name }))),
      schritt(3, {}, block(d.konfig)),
      schritt(4, {}),
      schritt(5, { x: d.name }),
      schritt(6, {}, el("div", { class: "aktionen" }, el("button", { class: "knopf", type: "button", onclick: pruefen }, t("sgw_pruefen"))), status));
  };
  const pruefen = async () => {
    try { const d = await schicken("/api/mcp/stand", {}, uid), l = d.letzter;
      status.className = "sgw-status " + (!l ? "leise" : l.ok ? "gruen-text" : "bernstein-text");
      status.textContent = !l ? t(d.da ? "sgw_noch_keiner" : "sgw_ohne_schluessel", { x: d.name })
        : t(l.ok ? "sgw_verbunden" : "sgw_abgelehnt", { z: zeit(l.zeit_utc), x: l.text }); }
    catch (e) { status.className = "sgw-status bernstein-text"; status.textContent = t("fehler", { x: e.message }); }
  };
  schicken("/api/mcp/stand", {}, uid).then(zeichnen).catch(e => liste.replaceChildren(el("li", { class: "pjw-fehler" }, e.message)));
  return el("div", { class: "sgw" }, el("h4", {}, t("sgw_titel")), el("p", { class: "sgw-wie" }, t("sgw_wie")), liste,
    el("p", { class: "sehrleise" }, t("sgw_spaeter"), " ", el("button", { class: "klein-knopf", type: "button", onclick: () => hilfe("mcp") }, "? " + t("npa_link"))),
    el("div", { class: "aktionen" }, el("button", { class: "knopf haupt", type: "button", onclick: weiter }, t("npw_weiter"))));
}
function projektWechseln(uid, sicht) {
  try { localStorage.setItem("amw-projekt", uid); sessionStorage.setItem("amw-gewechselt", uid); } catch (e) {}
  const u = new URL(location.href); u.searchParams.set("projekt", uid);
  let s = "start"; try { s = localStorage.getItem(`amw-sicht:${uid}`) || "start"; } catch (e) {}
  u.hash = sicht || s; location.href = u.toString();          /* neue Adresse = neu laden: die ganze Oberfläche zeigt das Projekt */
}

