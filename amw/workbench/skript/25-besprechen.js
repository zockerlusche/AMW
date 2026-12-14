/* A2937 (Kleinprobe D3960, Marcel 13.12. F5673 A): „Besprechen“ unten im Seitenfenster jedes Stücks – Thema (TH), Meilenstein (M),
   Arbeitsgang (A) – und das Fenster „Neues Thema“ in Schritt 1 (ohne Stück: NEU). Verlauf, Zug und „Ja, so“ liegen in amw/besprechen.py
   (/api/besprechen/kontext|anfragen|ja, nur am PC – online kein Feld). Solange der Projektassistent einordnet, steht „ordnet ein … ca. n min“,
   das Feld ist gesperrt, und die Seite fragt alle BSP_TAKT_MS nach. Ein Vorschlag trägt „Ja, so“ (führt ihn als du aus) und „Anders …“
   (ins Textfeld); nur der neueste offene, auf den noch keine Antwort von dir folgt. Neu gezeichnet wird nur das Feld selbst. */
const BSP_TAKT_MS = 4000;
let bspTimer = null;
const bspKennung = (art, nr) => art === "NEU" ? "NEU" : art + nr;
function bspLaden(art, nr) {
  const k = bspKennung(art, nr);
  if (zustand.pwBespr?.kennung !== k) zustand.pwBespr = { kennung: k, daten: null };
  return schickenRoh("/api/besprechen/kontext", { art, nr }, projekt).then(d => bspNeu(k, d))
    .catch(() => { if (zustand.pwBespr?.kennung === k) zustand.pwBespr.laedt = false; });   /* beim nächsten Zeichnen neu versuchen */
}
function bspNeu(k, d) {                                                  /* neue Daten: nur das Feld tauschen, bei „läuft“ weiter nachfragen */
  if (zustand.pwBespr?.kennung !== k) return;
  const gleich = JSON.stringify(zustand.pwBespr.daten) === JSON.stringify(d);
  zustand.pwBespr.daten = d;
  const alt = document.querySelector(`.pjw-bespr[data-stueck="${k}"]`);
  if (alt && !gleich) alt.replaceWith(bspFeld(d.stueck.art, d.stueck.nr, alt.dataset.basis));
  clearTimeout(bspTimer);
  if (d.laeuft) bspTimer = setTimeout(() => { if (document.querySelector(`.pjw-bespr[data-stueck="${k}"]`)) bspLaden(d.stueck.art, d.stueck.nr); }, BSP_TAKT_MS);
}
function bspVorschlag(v, i, aktiv, basis, art, nr) {
  const neu = v.aktion === "thema_fassung" && basis && v.text.startsWith(basis) ? v.text.slice(basis.length).trim() : null;
  const ganz = () => el("details", { class: "bsp-ganz" }, el("summary", {}, t("bsp_ganz")), el("div", { class: "bsp-vtext" }, v.text || v.hinweis || ""));
  const inhalt = v.status === "ja" ? [ganz()]                             /* erledigt (P2091): nur Titel, zugeklappt, „✓ Ergebnis“ */
    : neu ? [el("div", { class: "bsp-vneu" }, el("span", { class: "bsp-neu-tag" }, t("bsp_neu")), " " + neu), ganz()]
    : [el("div", { class: "bsp-vtext" }, v.text || v.hinweis || "")];
  const ende = v.status === "ja" ? el("span", { class: "bsp-ok" }, "✓ " + (v.ergebnis || ""))
    : aktiv ? el("div", { class: "bsp-vk" },
      el("button", { type: "button", class: "knopf haupt", "data-bsp": "ja", onclick: () => einmalTun("bsp-ja" + bspKennung(art, nr) + i, async () => {
        const d = await schicken("/api/besprechen/ja", { art, nr, index: i });
        toast((d.verlauf.at(-1) || {}).text || t("bsp_ja")); bspNeu(bspKennung(art, nr), d); zeige("projektweg", true); }) }, t("bsp_ja")),
      el("button", { type: "button", class: "knopf", "data-bsp": "anders", onclick: e => {
        const f = e.target.closest(".pjw-bespr").querySelector(".bsp-eingabe textarea"); f.placeholder = t("bsp_ph_anders"); f.focus(); } }, t("bsp_anders")))
    : v.status === "offen" ? el("span", { class: "bsp-anders sehrleise" }, t("bsp_anders_gewuenscht")) : null;
  return el("div", { class: "bsp-vorschlag" + (v.status === "ja" ? " erledigt" : "") },
    el("b", {}, t("bsp_v_" + v.aktion) + (v.titel ? ` „${v.titel}“` : "")), ...inhalt, ende);
}
/* Das Feld: Überschrift, Verlauf (älteste zuerst), „ordnet ein“, Eingabe. basis: der geltende Text des Themas – daran erkennt der
   Vorschlag einer neuen Fassung, was neu ist. */
function bspFeld(art, nr, basis) {
  if (API) return null;
  const k = bspKennung(art, nr), st = zustand.pwBespr?.kennung === k ? zustand.pwBespr : null, d = st?.daten || null;
  if (!d && !st?.laedt) { zustand.pwBespr = { kennung: k, daten: null, laedt: true }; bspLaden(art, nr); }
  const vl = d?.verlauf || [], laeuft = !!d?.laeuft;
  const letzterMensch = vl.map(v => v.wer).lastIndexOf("mensch");
  const aktivIdx = laeuft ? -1 : vl.findLastIndex(v => v.vorschlag?.status === "offen");
  const zeit = z => new Date(z).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit" });
  const ergebnisse = new Set(vl.map(v => v.vorschlag?.status === "ja" ? v.vorschlag.ergebnis : null).filter(Boolean));
  const beitrag = (v, i) => v.wer === "amw" ? (ergebnisse.has(v.text) ? null : el("div", { class: "bsp amw" }, v.text))   /* steht schon am Vorschlag */
    : el("div", { class: "bsp " + v.wer }, el("span", { class: "bsp-wer" }, v.wer === "mensch" ? t("du") : t("bsp_pa"), el("span", { class: "bsp-zeit" }, zeit(v.zeit_utc))),
      v.text, v.vorschlag ? bspVorschlag(v.vorschlag, i, i === aktivIdx && i > letzterMensch, basis, art, nr) : null);
  const feld = el("textarea", { rows: 2, placeholder: laeuft ? "" : t(art === "NEU" ? "bsp_ph_neu" : "bsp_ph"), disabled: laeuft || null });
  const senden = () => { const text = feld.value.trim(); if (!text) { feld.focus(); return; }
    einmalTun("bsp-senden" + k, async () => { const r = await schicken("/api/besprechen/anfragen", { art, nr, text });
      feld.value = ""; feld.defaultValue = ""; bspNeu(k, r); }); };
  feld.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); senden(); } });
  return el("div", { class: "pjw-sf-feld pjw-bespr", "data-stueck": k, "data-basis": basis || null },
    el("h4", {}, t("bsp_titel")),
    !d ? el("div", { class: "sehrleise" }, t("pjw_laedt")) : vl.length ? null : el("div", { class: "bsp-leer sehrleise" }, t(art === "NEU" ? "bsp_leer_neu" : "bsp_leer")),
    vl.length ? el("div", { class: "bsp-verlauf" }, vl.map(beitrag)) : null,
    laeuft ? el("div", { class: "bsp-ordnet", role: "status" }, el("i", { "aria-hidden": "true" }), t("bsp_ordnet", { n: d.laeuft.ca_min || d.ca_min })) : null,
    el("div", { class: "bsp-eingabe" }, feld, el("button", { type: "button", class: "knopf", "data-bsp": "senden", disabled: laeuft || null, onclick: senden }, t("senden"))));
}
/* „Neues Thema“ in Schritt 1: ein Seitenfenster nur mit Besprechen – der Projektassistent schlägt das Thema vor, „Ja, so“ legt es an */
function pwNeuFenster() {
  const zu = () => { zustand.pwFenster = null; document.getElementById("pjw-fenster")?.remove(); };
  return pwSeitenfenster({ titel: t("pjw_k_neu"), inhalt: [bspFeld("NEU", null)], zu, attr: { "data-neu": "thema" } });
}
