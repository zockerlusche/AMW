/* A2733 (Marcel 09.12. 17:28, Mockup D3675): jede Nummer M/TH/A/F/D/B ist ein Link – EINE Stelle: el() schickt jeden Text durch
   nrKnoten (wie nrText, A2350). Verlinkt wird nur, was es in diesem Projekt gibt (/api/nummern, kompakt als Bereiche interner ids;
   M: Meilenstein-Nummer; kommt mit /api/start); Nummern anderer Projekte bleiben Text. In Knöpfen, Verweisen, Auswahl- und Eingabefeldern nie ein Link
   (nrEntlinken). Ein Klick öffnet die Karte im Seitenfenster (/api/karte); Links in der Karte führen weiter, „‹ zurück zu …“ zurück.
   Online gibt es keine Karte (die Online-Seite hat nur feste Abzüge) – dort bleibt alles Text. */
const NR_MUSTER = /(^|[^\p{L}\d_#&./-])(TH|[MAFBD])(\d+)(?![\p{L}\d_]|[.,]\d)/gu;
function nrDa(art, id) {                                                      /* gibt es diese Nummer im Projekt? */
  const b = zustand.start?.nr_bereiche?.[art]; if (!b) return false;
  let lo = 0, hi = b.length - 1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (id < b[m][0]) hi = m - 1; else if (id > b[m][1]) lo = m + 1; else return true; }
  return false;
}
/* ein angezeigter Text (schon mit Nummern im Projekt) → Textknoten und Links; ohne Nummern-Bereiche oder Treffer: der Text */
function nrKnoten(s) {
  if (API || !zustand.start?.nr_bereiche || typeof s !== "string" || !/(TH|[MAFBD])\d/.test(s)) return [document.createTextNode(s)];
  const aus = []; let rest = 0;
  for (const m of s.matchAll(NR_MUSTER)) {
    const art = m[2], id = art === "M" ? +m[3] : nrId(art, m[3]);
    if (id == null || !nrDa(art, id)) continue;
    const start = m.index + m[1].length;
    if (start > rest) aus.push(document.createTextNode(s.slice(rest, start)));
    aus.push(Object.assign(document.createElement("a"), { className: "verweis nr", textContent: art + m[3] }));
    aus.at(-1).dataset.ref = art + id;
    rest = start + art.length + m[3].length;
  }
  if (!aus.length) return [document.createTextNode(s)];
  if (rest < s.length) aus.push(document.createTextNode(s.slice(rest)));
  return aus;
}
/* in Knöpfen und Verweisen kein Link im Link: a.nr → Text */
function nrEntlinken(k) { for (const a of k.querySelectorAll?.("a.nr") || []) a.replaceWith(document.createTextNode(a.textContent)); }

/* Klick auf eine Nummer: vor jedem anderen Klick (Zeile, Karte, Knopf drum herum) – Karte öffnen */
document.addEventListener("click", e => {
  const a = e.target.closest?.("a.nr[data-ref]"); if (!a) return;
  e.preventDefault(); e.stopPropagation();
  const imFenster = !!a.closest("#nr-fenster");
  karteOeffnen(a.dataset.ref, imFenster);
}, true);

/* --- die Karte im Seitenfenster ---------------------------------------------------------------------------------- */
function karteZu() { zustand.karteStapel = []; document.getElementById("nr-fenster")?.remove(); }
document.addEventListener("keydown", e => { if (e.key === "Escape" && document.getElementById("nr-fenster")) karteZu(); });
async function karteOeffnen(ref, weiter) {
  zustand.karteStapel = weiter ? [...(zustand.karteStapel || []), ref] : [ref];
  return karteZeichnen();
}
function karteZurueck() { (zustand.karteStapel || []).pop(); return karteZeichnen(); }
async function karteZeichnen() {
  const stapel = zustand.karteStapel || [], ref = stapel.at(-1);
  if (!ref) return karteZu();
  let k; try { k = await holen(`/api/karte?ref=${encodeURIComponent(ref)}`); } catch (e) { toast(t("fehler", { x: e.message || e }), true); stapel.pop(); return; }
  if (zustand.karteStapel?.at(-1) !== ref) return;                            /* inzwischen weiter geklickt */
  const vorher = stapel.length > 1 ? stapel.at(-2) : null;
  const kenn = refZeigen(k.ref) || k.ref;
  const wert = (s, v) => s === "stand" ? (TEXTE[sprache]?.[`kt_s_${k.art}_${v}`] ? t(`kt_s_${k.art}_${v}`) : v)
    : (s === "seit" || s === "zeit") ? zeit(v) : s === "art_dok" ? (TEXTE[sprache]?.["dok_art_" + v] ? t("dok_art_" + v) : v) : v;
  const teile = [
    el("div", { class: "pjw-kopf" }, el("h3", {}, document.createTextNode(`${kenn} ${nrText(k.titel)}`)),   /* die eigene Nummer kein Link */
      el("button", { class: "knopf still pjw-zu", type: "button", onclick: karteZu, "aria-label": t("pjw_schliessen") }, "✕")),
    vorher ? el("a", { class: "verweis nr-zurueck", onclick: karteZurueck }, t("kt_zurueck_zu", { x: refZeigen(vorher) || vorher })) : null,
    el("div", { class: "sehrleise nr-art" }, t("kt_art_" + k.art), k.pfad ? " · " : "", k.pfad || ""),
    k.felder.length ? el("div", { class: "pjw-felder" }, k.felder.flatMap(([s, v]) => [el("span", {}, t("kt_" + s)), el("span", {}, wert(s, v) || "–")])) : null,
    ...k.listen.map(([s, refs]) => el("div", { class: "nr-liste" }, el("span", { class: "pjw-lbl" }, t("kt_l_" + s)), el("div", {}, refs.join("  ")))),
  ];
  if (k.fortsetzen && !API) teile.push(el("div", { class: "pjw-handlungen" }, el("button", { class: "klein-knopf", type: "button", "data-eg": "fortsetzen", onclick: async () => {
    try { await schicken("/api/plan/parken", { [k.fortsetzen.art]: k.fortsetzen.id, an: false }); toast(t("egr_fortsetzen_ok", { a: kenn.replace(/^\D+/, "") }));
      if (typeof pwStand !== "undefined") pwStand = null; zeige(zustand.sicht, true); karteZeichnen(); } catch (e) { toast(t("fehler", { x: e.message || e }), true); } } }, t("egr_fortsetzen"))));
  if (k.frage) {                                                               /* offene Frage: die vorhandene Karte mit ihren Antwortknöpfen */
    const platz = el("div", { class: "nr-frage" });
    teile.push(platz);
    holen("/api/fragen?alle=1").then(l => { const f = (l || []).find(x => x.id === k.frage.id); if (f && typeof frageKarte === "function") platz.replaceChildren(frageKarte(f)); }).catch(() => {});
  }
  if (k.dokument) teile.push(el("div", { class: "pjw-handlungen" }, el("button", { class: "klein-knopf", type: "button", onclick: () => dokumentDialog(k.dokument) }, t("kt_oeffnen"))));
  document.getElementById("nr-fenster")?.remove();
  document.body.append(el("div", { id: "nr-fenster" }, el("div", { class: "pjw-schleier", onclick: karteZu }),
    el("div", { class: "pjw-fenster nr-karte", role: "dialog", "data-ref": k.ref }, ...teile.filter(Boolean))));
}
