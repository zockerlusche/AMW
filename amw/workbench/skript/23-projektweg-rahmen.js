/* A2935 (TH200 Abschnitt D, Lead #48502 „eine Stelle für den Rahmen“): gemeinsamer Rahmen der Seitenfenster im Projektweg –
   Schritt 1 Konzept (24-schritt-konzept.js) und die folgenden Schritte füllen ihn nur. Fester Kopf (Nummer, Titel, ✕, eine Zeile Angaben,
   Knöpfe und ⋯ für Seltenes), darunter ein Hinweis nur bei Bedarf, dann der eigene Scrollbereich mit Feldern.
   pwSeitenfenster({ nr, titel, meta, knoepfe: [Knopf…], mehr: [{ text, tun, gefahr }], hinweis, hinweisArt: "dran", inhalt: [Element…], zu, attr })
   pwFeld(titel, inhalt, { auf }) – ohne auf: Überschrift und Inhalt; mit auf (true/false): aufklappbar. */
function pwSeitenfenster({ nr, titel, meta, knoepfe = [], mehr = [], hinweis, hinweisArt, inhalt = [], zu, attr = {} }) {
  const selten = mehr.filter(Boolean);
  const menue = selten.length ? el("details", { class: "pjw-sf-mehr" },
    el("summary", { class: "knopf", title: t("pjw_weitere"), "aria-label": t("pjw_weitere") }, "⋯"),
    el("div", { class: "pjw-sf-menue" }, selten.map(m => el("button", { type: "button", class: m.gefahr ? "gefahr" : null, onclick: m.tun }, m.text)))) : null;
  const angaben = [].concat(meta || []).filter(Boolean);
  const kopf = el("div", { class: "pjw-sf-kopf" },
    el("div", { class: "pjw-kopf" }, nr ? el("span", { class: "pjw-nr" }, nr) : null, el("h3", {}, titel),
      el("button", { class: "knopf still pjw-zu", type: "button", onclick: zu, "aria-label": t("pjw_schliessen") }, "✕")),
    angaben.length ? el("div", { class: "pjw-sf-meta sehrleise" }, ...angaben) : null,
    el("div", { class: "pjw-handlungen pjw-sf-knoepfe" }, ...knoepfe.filter(Boolean), menue));
  return el("div", { id: "pjw-fenster" }, el("div", { class: "pjw-schleier", onclick: zu }),
    el("div", { class: "pjw-fenster pjw-sf", role: "dialog", ...attr }, kopf,
      hinweis ? el("div", { class: "pjw-sf-hinweis" + (hinweisArt ? " " + hinweisArt : "") }, hinweis) : null,
      el("div", { class: "pjw-sf-inhalt" }, ...inhalt.filter(Boolean))));
}
function pwFeld(titel, inhalt, { auf, klasse } = {}) {
  const k = "pjw-sf-feld" + (klasse ? " " + klasse : ""), teile = [].concat(inhalt).filter(Boolean);
  if (auf === undefined) return el("div", { class: k }, el("h4", {}, titel), ...teile);
  return el("details", { class: k, open: auf || null }, el("summary", {}, titel), ...teile);
}
