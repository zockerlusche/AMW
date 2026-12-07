/* A2596 (Marcel F5478 A, Mockup D3335 aus A2574): der Begleiter auf jeder Seite – ersetzt den Begleiter, der nur im Projektweg stand.
   (1) Icon rechts unten, ohne Zahl. (2) Am PC eine Leiste rechts als eigene Spalte des Rahmens: sie schiebt den Inhalt zur Seite statt
   ihn zu verdecken; Breite am linken Rand ziehbar und gemerkt; bleibt offen (auch über Seitenwechsel und Neuladen), bis man sie zuklappt.
   (3) Am Handy Vollbild mit „Zurück“. (4) Derselbe Begleiter auf jeder Seite: er kennt die Stelle (die zuletzt angeklickte Zeile der
   Seite, im Projektweg sonst den offenen Schritt) und zeigt oben 2–3 passende Vorschläge; jede Frage bekommt Stelle und Stand mit
   (Stand wie die Schrittzeilen, pwBgStand aus A2574). (5) „Wunsch aufnehmen“: der Wortlaut geht als Konzeptpunkt an den Lead, ohne
   Lead an den Menschen – der Begleiter gibt nie selbst frei. Online (API) gibt es ihn nicht: der Agent läuft nur am PC.
   Er steht außerhalb von #inhalt – der stille Tausch der Seiten (A2217) berührt ihn nicht. */
var bgZ = null;                                      /* { auf, breite, daten, denkt, wunsch: null | "offen" | {an, lead, text}, stelle: {sicht, text} } */
const BG_MIN = 280, BG_MAX = 720, BG_MUSTER = /\b(?:TH\d+|[AFMLPD]\d+)(?!\d)|\bCC[A-Za-z0-9]+/g;
function bgLesen(k, v) { try { const x = localStorage.getItem(k); return x === null ? v : x; } catch (e) { return v; } }
function bgMerken(k, v) { try { localStorage.setItem(k, String(v)); } catch (e) {} }
const bgHandy = () => matchMedia("(max-width: 1100px)").matches;            /* bis 1100 px Vollbild (12-begleiter.css) */
const bgBreiteGrenze = b => Math.round(Math.max(BG_MIN, Math.min(BG_MAX, innerWidth - 480, b)));

function bgStart() {
  if (API || bgZ) return;
  bgZ = { auf: bgLesen("amw-bg-auf", "0") === "1", breite: Number(bgLesen("amw-bg-breite", "360")) || 360, daten: null, denkt: null, wunsch: null, stelle: null, kennungen: null, pw: null };
  const icon = el("button", { id: "bg-icon", type: "button", class: "bg-icon", title: t("bg_icon_titel"), "aria-label": t("bg_icon_titel"), onclick: bgOeffnen }, "✦");
  const aside = el("aside", { id: "begleiter", class: "begleiter", "aria-label": t("pjw_bg_titel") });
  $(".rahmen").append(aside, icon);
  /* die Stelle: die zuletzt angeklickte Zeile der Seite (nicht der Begleiter, nicht das Menü) */
  document.addEventListener("click", e => {
    const inhalt = $("#inhalt"); if (!inhalt || !inhalt.contains(e.target)) return;
    const s = bgStelleAus(e.target, inhalt); if (!s) return;
    bgZ.stelle = { sicht: zustand.sicht, text: s }; if (bgZ.auf) { bgZeichnen(); bgKennungen(); }
  }, true);
  addEventListener("resize", () => bgBreite());
  bgBreite(); bgZeichnen();
  if (bgZ.auf) bgLaden();
}
/* Text der angeklickten Stelle: die nächste Zeile mit einer Kennung (A12, F7, M3, TH156, L6343, CC1) – kurz ganz, sonst nur die Kennungen */
function bgStelleAus(ziel, inhalt) {
  for (let e = ziel, i = 0; e && e !== inhalt && i < 8; e = e.parentElement, i++) {
    const d = e.dataset || {};
    if (d.paket) return kennung("A", d.paket);
    const x = bgText(e);
    if (!x || x.length > 2000) continue;
    const k = x.slice(0, 240).match(BG_MUSTER); if (!k) continue;              /* lange Karten: die Kennungen vorn (Nummer, wer) */
    return x.length <= 60 ? x : [...new Set(k)].slice(0, 2).join(" · ");
  }
  return null;
}
/* Text einer Zeile mit Leerzeichen zwischen den Teilen – textContent klebte „F5478“ und „von CCamwTL“ zusammen (Bild L6485) */
function bgText(e) {
  const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), teile = []; let n = 0;
  while (w.nextNode() && n < 2100) { const v = w.currentNode.nodeValue.trim(); if (v) { teile.push(v); n += v.length + 1; } }
  return teile.join(" ");
}
const bgBereich = () => BEREICH[zustand.sicht] || zustand.sicht || "start";
const bgSeitenName = () => (document.querySelector(`nav a[data-sicht="${bgBereich()}"] [data-t]`)?.textContent || "").trim() || t("n_start");
function bgStelle() {                                /* nur die Stelle dieser Seite – eine aus einer anderen Seite gilt nicht mehr */
  if (bgZ.stelle && bgZ.stelle.sicht === zustand.sicht) return bgZ.stelle.text;
  if (bgBereich() === "projektweg" && Array.isArray(zustand.pwAuf) && zustand.pwAuf.length) return t("pjw_s_" + PW_SCHRITTE[zustand.pwAuf[0]]);
  return "";
}
const bgOrt = () => [bgSeitenName(), bgStelle()].filter(Boolean).join(" › ");
/* A2652 (3): nur Kennungen, die der Begleiter im Projekt der Seite lesen kann – sonst kein „F… erklären“ (er sähe die Frage nicht) */
const bgLesbar = k => { const z = bgZ.kennungen; return z && z.text === bgStelle() ? z.je[k] || null : null; };
const bgIds = (re) => (bgStelle().match(BG_MUSTER) || []).filter(x => re.test(x) && bgLesbar(x));
async function bgKennungen() {
  const s = bgStelle();
  if (!(s.match(BG_MUSTER) || []).length) { bgZ.kennungen = { text: s, je: {} }; return; }
  let je = {};
  try { je = await schicken("/api/onboarding/stelle", { stelle: s }) || {}; } catch (e) { je = {}; }
  bgZ.kennungen = { text: s, je };
  if (bgZ.auf && s === bgStelle()) bgZeichnen();
}

/* Vorschläge je Seite und Stelle (2–3, der erste empfohlen): eine Frage an den Begleiter – „Thema ergänzen“ öffnet den Wunsch */
function bgVorschlaege() {
  const v = (k, x, art) => ({ titel: t("bg_v_" + k, { x }), folge: t("bg_f_" + k), art });
  const [agent] = bgIds(/^CC/), [a] = bgIds(/^A\d/), [f] = bgIds(/^F\d/), [m] = bgIds(/^M\d/), [th] = bgIds(/^TH/), [l] = bgIds(/^L\d/);
  const b = bgBereich(), aus = [];
  if (b === "projektweg") {
    for (const w of bgZ.daten?.angebot || []) aus.push({ titel: w.titel, folge: w.folge });          /* was der Projektweg anbietet (A2408) */
    if (m) aus.push(v("ms", m)); if (a) aus.push(v("halt", a));
    if (pwDich("abschluss") > 1) aus.push(v("abnahmen"));
    aus.push(v("naechstes"), v("ueberblick"));
  } else if (b === "fuerdich") {
    if (f) aus.push(v("frage", f)); if (f && bgLesbar(f).offen) aus.push(v("antwort")); aus.push(v("fragen"), v("ueberblick"));
  } else if (b === "ablauf") {
    if (a) aus.push(v("halt", a)); aus.push(v("reihenfolge"), v("naechstes"));
  } else if (b === "wissen") {
    if (th) aus.push(v("thema", th)); aus.push(v("heute"), v("wunsch", null, "wunsch"));
  } else if (b === "betrieb") {
    aus.push(v("laeufe")); if (l) aus.push(v("lauf", l)); aus.push(v("ueberblick"));
  } else if (b === "einstellungen") {
    aus.push(v("einst"), v("ueberblick"));
  } else {
    if (agent) aus.push(v("agent", agent)); if (a) aus.push(v("halt", a)); aus.push(v("naechstes"), v("ueberblick"));
  }
  const gesehen = new Set();
  return aus.filter(x => !gesehen.has(x.titel) && gesehen.add(x.titel)).slice(0, 3).map((x, i) => ({ ...x, nr: String(i + 1), empfohlen: i === 0 }));
}

function bgOeffnen() { if (!bgZ) return; bgZ.auf = true; bgMerken("amw-bg-auf", 1); bgBreite(); bgZeichnen(); bgLaden(); bgKennungen(); }
function bgZu() { bgZ.auf = false; bgZ.wunsch = null; bgMerken("amw-bg-auf", 0); bgBreite(); bgZeichnen(); }
function bgBreite() {
  const r = $(".rahmen"); if (!r || !bgZ) return;
  r.classList.toggle("bg-auf", bgZ.auf);
  r.style.setProperty("--bg-breite", bgBreiteGrenze(bgZ.breite) + "px");
}
function bgSeite() { if (bgZ?.auf) { bgZeichnen(); bgLaden(); bgKennungen(); } }      /* zeige(): andere Seite – Ort, Vorschläge und Stand neu */
async function bgLaden() {
  try { const r = await fetch(ziel("/api/begleiter")); if (!r.ok) return; bgZ.daten = await r.json(); } catch (e) { return; }
  bgZeichnen();
  if (bgBereich() !== "projektweg") bgPwLaden();
}
/* A2654: die Daten des Projektwegs im Hintergrund – eigener Abruf wie /api/begleiter: holen() verwirft die Antwort, wenn die Seite
   inzwischen still neu lädt (mit echten Daten dauert /api/projektweg länger als dieser Takt, Bild L6570), und zeigt kein Lade-Logo */
async function bgPwLaden() {
  try { const r = await fetch(ziel("/api/projektweg")); if (!r.ok) return; bgZ.pw = await r.json(); } catch (e) { return; }
  bgZeichnen();
}
/* A2654 (Bild D3367): auf jeder Seite derselbe Stand wie die Schrittzeilen des Projektwegs – dieselbe Rechnung (pwBgStand) aus denselben
   Daten (/api/projektweg, pw_dich); vorher fiel er außerhalb des Projektwegs auf den Server-Stand aus den Tor-Texten zurück */
const bgPwDich = s => ((bgZ.daten && bgZ.daten.pw_dich) || zustand.start?.pw_dich || {})[s] || 0;
const bgPwStand = () => bgBereich() === "projektweg" && zustand.pwDaten ? pwBgStand() : pwBgStand(bgZ.pw, bgPwDich);
function bgStand() {                                 /* derselbe Stand wie die Schrittzeilen (A2574); die Stelle vorn – sie geht mit jeder Frage mit */
  return [t("bg_stelle_zeile", { x: bgOrt() }), ...(bgPwStand() || bgZ.daten?.stand || [])];
}
async function bgFrage(text) {
  const b = bgZ.daten; if (!b || !text || bgZ.denkt) return;
  bgZ.denkt = text; bgZeichnen();
  try {
    if (!b.sitzung) b.sitzung = await schicken("/api/onboarding/begleiter-anlegen", {});   /* A2520 (5): im Bestand erst mit dem ersten Satz */
    await schicken("/api/onboarding/frage", { id: b.sitzung.id, text, stand: bgStand(), stelle: bgOrt() });   /* A2652: ihr Inhalt geht mit */
  } catch (e) { toast(fehlerSatz(e), true); }
  bgZ.denkt = null; await bgLaden();
}
async function bgWunschSenden(text) {
  text = (text || "").trim(); if (!text) return;
  try { const r = await schicken("/api/onboarding/wunsch", { text, stelle: bgOrt() }); bgZ.wunsch = { ...r, text }; }
  catch (e) { toast(fehlerSatz(e), true); return; }
  bgZeichnen();
}
function bgWahl(w) { if (w.art === "wunsch") { bgZ.wunsch = "offen"; bgZeichnen(); $("#begleiter .bg-wunsch textarea")?.focus(); } else bgFrage(w.titel); }

function bgZeichnen() {
  const aside = $("#begleiter"), icon = $("#bg-icon"); if (!aside) return;
  aside.classList.toggle("auf", bgZ.auf); icon.hidden = false;
  if (!bgZ.auf) { aside.replaceChildren(); return; }
  const alt = aside.querySelector(".bg-eingabe")?.value || "", altW = aside.querySelector(".bg-wunsch textarea")?.value || "";
  const b = bgZ.daten || { angebot: [], stand: [], grenze_usd: 0 }, handy = bgHandy();
  const z = b.sitzung || { verlauf: [], kosten_usd: 0, grenze_usd: b.grenze_usd };
  const wahl = bgVorschlaege();
  const eingabe = el("input", { class: "bg-eingabe", placeholder: t("bg_ph"), "aria-label": t("bg_ph"), onkeydown: e => {
    if (e.key !== "Enter") return; const v = e.target.value.trim(); if (!v) return; e.target.value = "";
    const w = /^\d$/.test(v) ? wahl.find(x => x.nr === v) : null; w ? bgWahl(w) : bgFrage(v); } });
  eingabe.value = alt;
  const kopf = el("div", { class: "bg-kopf" },
    handy ? el("button", { class: "klein-knopf bg-zu", type: "button", onclick: bgZu }, t("bg_zurueck")) : null,
    el("span", { class: "punkt gruen" }), el("b", {}, t("pjw_bg_titel")), el("span", { class: "bg-ort" }, bgOrt()),
    handy ? null : el("button", { class: "klein-knopf bg-zu", type: "button", title: t("bg_zu"), "aria-label": t("bg_zu"), onclick: bgZu }, "»"));
  const stand = bgPwStand() || (bgBereich() === "projektweg" ? b.stand : null) || [];   /* A2654: außerhalb lieber kurz keinen als den alten Stand */
  const verlauf = z.verlauf.slice(-8);
  const liste = el("div", { class: "bg-verlauf" }, verlauf.length || bgZ.denkt
    ? [...verlauf.map(v => el("div", { class: "ob-nachricht ob-" + (v.wer === "mensch" ? "mensch" : v.wer === "amw" ? "amw" : "agent") }, v.text)),
       bgZ.denkt ? el("div", { class: "ob-nachricht ob-mensch" }, bgZ.denkt) : null, bgZ.denkt ? el("div", { class: "ob-nachricht ob-agent ob-denkt" }, t("pjw_bg_denkt")) : null]
    : el("div", { class: "leise bg-leer" }, t("bg_leer")));
  const lead = b.lead;
  let wunsch = null;
  if (bgZ.wunsch && bgZ.wunsch !== "offen") wunsch = el("div", { class: "bg-wunsch" },
    el("b", { class: "bg-wunsch-fertig" }, bgZ.wunsch.lead ? t("bg_wunsch_ok", { x: bgZ.wunsch.an }) : t("bg_wunsch_ok_ohne")),
    el("div", { class: "leise bg-weg" }, `„${bgZ.wunsch.text}“ · ${bgOrt()}`),
    el("button", { class: "knopf", type: "button", onclick: () => { bgZ.wunsch = null; bgZeichnen(); } }, t("bg_fertig")));
  else if (bgZ.wunsch === "offen") {
    const feld = el("textarea", { placeholder: t("bg_wunsch_ph"), "aria-label": t("bg_wunsch_titel") }); feld.value = altW;
    wunsch = el("div", { class: "bg-wunsch" }, el("b", {}, t("bg_wunsch_titel")), feld,
      el("div", { class: "leise bg-weg" }, lead ? t("bg_wunsch_weg", { x: lead, s: bgOrt() }) : t("bg_wunsch_weg_ohne", { s: bgOrt() })),
      el("div", { class: "bg-knoepfe" },
        el("button", { class: "knopf haupt bg-wunsch-senden", type: "button", onclick: () => bgWunschSenden(feld.value) }, lead ? t("bg_wunsch_vorlegen") : t("bg_wunsch_festhalten")),
        el("button", { class: "knopf", type: "button", onclick: () => { bgZ.wunsch = null; bgZeichnen(); } }, t("abbrechen"))));
  }
  const griff = el("div", { class: "bg-griff", role: "separator", "aria-orientation": "vertical", title: t("bg_breite"), onpointerdown: bgZiehen });
  aside.replaceChildren(...[griff, kopf,
    stand.length ? el("div", { class: "bg-stand" }, stand.map(x => el("div", {}, x))) : null,
    el("div", { class: "bg-vorschlaege" }, wahl.map(w => el("button", { type: "button", "data-nr": w.nr, class: "bg-vorschlag" + (w.empfohlen ? " empfohlen" : ""),
      disabled: bgZ.denkt ? true : null, onclick: () => bgWahl(w) },
      el("b", {}, w.nr), el("span", { class: "bg-v-titel" }, w.titel, w.empfohlen ? el("span", { class: "leise" }, " · " + t("bg_empfohlen")) : null),
      el("span", { class: "bg-folge" }, w.folge)))),
    liste, wunsch,
    el("div", { class: "bg-zeile" }, eingabe, el("button", { class: "knopf haupt bg-senden", type: "button", disabled: bgZ.denkt ? true : null,
      onclick: () => { const v = eingabe.value.trim(); eingabe.value = ""; if (v) bgFrage(v); } }, t("pjw_bg_senden"))),
    el("div", { class: "bg-fuss" }, el("span", { class: "sehrleise" }, t("bg_kosten", { x: zahlKurz(z.kosten_usd || 0), g: zahlKurz(z.grenze_usd || b.grenze_usd || 0) })),
      bgZ.wunsch ? null : el("button", { class: "klein-knopf bg-wunsch-knopf", type: "button", onclick: () => { bgZ.wunsch = "offen"; bgZeichnen(); } }, t("bg_wunsch")))]
    .filter(Boolean));                                                            /* replaceChildren schriebe null als Text */
  liste.scrollTop = liste.scrollHeight;
}
/* Breite am linken Rand ziehen (PC); gemerkt im Browser */
function bgZiehen(e) {
  if (bgHandy()) return;
  e.preventDefault();
  const x0 = e.clientX, b0 = $("#begleiter").getBoundingClientRect().width;
  const zieh = m => { bgZ.breite = bgBreiteGrenze(b0 + (x0 - m.clientX)); bgBreite(); };
  const los = m => { zieh(m); removeEventListener("pointermove", zieh); removeEventListener("pointerup", los); bgMerken("amw-bg-breite", bgZ.breite); };
  addEventListener("pointermove", zieh); addEventListener("pointerup", los);
}
bgStart();
