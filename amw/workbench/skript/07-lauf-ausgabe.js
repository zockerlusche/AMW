/* --- Lauf-Ausgabe ------------------------------------------------------------------------- */
/* A2862 (F5570=A): die Seite #arbeit (Liste je Agent, Board, Pakete, Merge-Liste) ist aufgelöst – die Liste je Agent steht im Ablauf als
   Filter, alte Wege führen auf den Projektweg (zeige). Übrig aus der Datei ist das Fenster der Lauf-Ausgabe, das Planung und Suche nutzen. */
/* A2044 (V4, D1531 §3): ein Fenster, das sich im Takt selbst nachlädt, solange es offen ist (und bis der Lauf zu Ende ist). Unten
   bleibt es unten, wenn du unten warst; hast du hochgescrollt, bleibt die Stelle. */
const MITLESEN_TAKT_MS = 3000;
function imTakt(hg, kasten, laden) {
  let ende = false;
  const schritt = async () => {
    if (!hg.isConnected || ende) return;
    const unten = kasten.scrollHeight - kasten.scrollTop - kasten.clientHeight < 24;
    ende = await laden();
    if (unten) kasten.scrollTop = kasten.scrollHeight;
    if (!ende && hg.isConnected) setTimeout(schritt, MITLESEN_TAKT_MS);
  };
  schritt();
}
async function laufAusgabeDialog(lid) {
  const inhalt = el("div", { class: "pk-mitlesen mono" }, t("lade_text"));
  const kopf = el("p", { class: "leise", style: "margin:0 0 8px" }, t("la_h"));
  const hg = dialog(t("la_titel", { l: lid }), kopf, inhalt);
  imTakt(hg, inhalt, async () => {
    try { const r = await abrufen("/api/lauf/ausgabe?lauf=" + lid);
      const fertig = !["angemeldet", "laeuft"].includes(r.status);
      kopf.textContent = [r.beschreibung, fertig ? t("la_ende", { x: t("la_" + r.status) || r.status, rc: r.rc ?? "–" }) : t("la_laeuft"),
        r.gekuerzt ? t("la_gekuerzt", { n: r.zeilen.length }) : null].filter(Boolean).join(" · ");
      inhalt.replaceChildren(...(r.zeilen.length ? r.zeilen.map(z => el("div", {}, z)) : (r.datei ? [] : [el("div", { class: "sehrleise" }, t("la_ohne"))])));
      return fertig; }
    catch (e) { inhalt.replaceChildren(el("div", { class: "rot-text" }, String(e.message || e))); return true; } });
}

