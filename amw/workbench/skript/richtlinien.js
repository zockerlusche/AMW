/* --- Einstellungen › Richtlinien (A2877, TH195 Punkt 15; Mockup D3861, abgenommen in F5617) ------------------------------------
   Alle Richtlinien aus der Datenbank (A2867) in drei Reitern: die Arbeitsregeln dieses Projekts (KR), die Grundregeln der Vorlage,
   die festen Sätze im Auftrag ohne Fenster. Je Richtlinie Kennung, Kurztitel und Fassung; aufgeklappt der Wortlaut, die Herkunft und
   der Verlauf. Ändern nur der Mensch am PC (/api/richtlinie/aendern liegt nur in der Workbench, nicht im Abgleich): neue Fassung,
   die alte bleibt, dazu ein Beschluss. Der Zustand (Reiter, Suche, Aufgeklapptes) bleibt beim Neuzeichnen in zustand.rl. */
const RL_REITER = ["kr", "g", "ap"];
function richtlinienKarte(d) {
  const r = d.richtlinien || { kr: [], g: [], ap: [] };
  const z = zustand.rl ||= { reiter: "kr", suche: "", offen: new Set(), aendern: null, verlauf: new Set() };
  const karte = el("div", { class: "karte rl-karte" });
  /* Kurztitel wie in der AMW (richtlinien_db._titel): Titel, sonst der erste Satz, gekürzt */
  const kurz = x => { if (x.titel) return x.titel; const s = (x.text || "").trim().split(/(?<=[.!?])\s/)[0].replace(/\.$/, "");
    return s.length > 48 ? s.slice(0, 46).replace(/\s\S*$/, "") + " …" : s; };
  const am = x => datumKurz((x || "").slice(0, 10));
  const wer = f => f.von === "Import" ? t("rl_uebernommen") + " – " + t("rl_import_" + z.reiter)
    : (f.von === "Entwickler" ? d.projekt?.entwickler_name || t("rl_mensch") : f.von) + (f.grund ? " – " + f.grund : "");
  const neu = () => karte.replaceChildren(...inhalt().filter(Boolean));     /* null (am PC kein Online-Hinweis) nicht als Text */
  function herkunft(x) {
    if (z.reiter === "g") return t("rl_gruppe", { x: x.gruppe });
    if (z.reiter === "ap") return t("rl_im_auftrag");
    if (!x.vorlage) return t("rl_eigen");
    return [t("rl_aus_g"), " ", el("b", {}, x.vorlage), " – ", x.abweichend ? el("span", { class: "abw" }, t("rl_abw")) : t("rl_gleich")];
  }
  function aendernForm(x) {
    const n = x.fassung + 1;
    const ta = el("textarea", { "aria-label": t("rl_wortlaut") }); ta.value = x.text;
    const grund = el("input", { type: "text", maxlength: 500, placeholder: t("rl_grund_ph"), "aria-label": t("rl_grund_ph") });
    const meldung = el("div", { class: "feld-meldung", role: "alert" });
    const sp = el("button", { class: "knopf haupt", type: "button" }, t("rl_speichern", { n }));
    sp.addEventListener("click", () => {
      const text = ta.value.trim();
      if (!text) { meldung.textContent = t("rl_leer"); return; }
      if (text === x.text) { meldung.textContent = t("rl_unveraendert"); return; }
      einmalTun("richtlinie/" + x.kennung, async () => {
        const a = await schicken("/api/richtlinie/aendern", { kennung: x.kennung, text, grund: grund.value.trim() });
        z.aendern = null; z.verlauf.add(x.kennung);
        toast(t("rl_ok", { k: x.kennung, n: a.fassung ?? n }));
        await zeige("einstellungen", true);
      });
    });
    return el("div", { class: "rl-aendern" }, ta, grund, meldung,
      el("div", { class: "rl-knoepfe" }, sp, el("button", { class: "klein-knopf", type: "button", onclick: () => { z.aendern = null; neu(); } }, t("abbrechen"))),
      el("div", { class: "sehrleise", style: "font-size:12px" }, t("rl_bleibt", { n: x.fassung })));
  }
  function zeile(x) {
    const f = x.fassungen || [], n = f.length || 1;
    const det = el("details", { class: "rl-zeile", "data-k": x.kennung });
    det.open = z.offen.has(x.kennung);
    det.addEventListener("toggle", () => { det.open ? z.offen.add(x.kennung) : z.offen.delete(x.kennung); });
    const innen = el("div", { class: "rl-innen" },
      el("p", { class: "rl-text" }, z.reiter === "g" && x.titel ? el("b", {}, x.titel + ". ") : null, x.text),
      el("p", { class: "rl-meta" }, t(x.fassung === 1 ? "rl_meta_import" : "rl_meta_neu", { n: x.fassung, d: am(x.stand_utc) }), " · ", herkunft(x)));
    if (z.aendern === x.kennung && !API) innen.append(aendernForm(x));
    else innen.append(el("div", { class: "rl-knoepfe" },
      API ? null : el("button", { class: "klein-knopf", type: "button", onclick: () => { z.aendern = x.kennung; z.offen.add(x.kennung); neu();
        setTimeout(() => {          /* Bild L8441: langer Wortlaut – das Feld wächst mit (bis 500 px) und steht am Anfang, nicht am Ende */
          const ta = karte.querySelector(`.rl-zeile[data-k="${x.kennung}"] textarea`);
          if (!ta) return;
          ta.style.height = Math.min(ta.scrollHeight + 4, 500) + "px";
          ta.focus({ preventScroll: true }); ta.setSelectionRange(0, 0); ta.scrollTop = 0;
        }, 0); } }, t("rl_aendern")),
      el("button", { class: "klein-knopf", type: "button", "aria-expanded": z.verlauf.has(x.kennung) ? "true" : "false",
        onclick: () => { z.verlauf.has(x.kennung) ? z.verlauf.delete(x.kennung) : z.verlauf.add(x.kennung); z.offen.add(x.kennung); neu(); } },
        n === 1 ? t("rl_verlauf1") : t("rl_verlauf", { n }))));
    if (z.verlauf.has(x.kennung)) innen.append(el("div", { class: "rl-verlauf" }, ...[...f].reverse().map((v, i) => el("div", { class: "vf" + (i === 0 ? " gilt" : "") },
      el("div", { class: "vf-kopf" }, el("b", {}, t("rl_fassung", { n: v.fassung })), i === 0 ? " · " + t("rl_gilt") : "", ` · ${am(v.stand_utc)} · `, wer(v)),
      el("div", { class: "vf-text" }, z.reiter === "g" && v.titel ? v.titel + ". " : "", v.text)))));
    det.append(el("summary", {}, el("span", { class: "rl-kennung" }, x.kennung), el("span", { class: "rl-titel" }, kurz(x)),
      el("span", { class: "rl-fassung" + (x.fassung > 1 ? " geaendert" : "") }, t("rl_fassung", { n: x.fassung }))), innen);
    return det;
  }
  function inhalt() {
    const alle = r[z.reiter] || [], s = z.suche.toLowerCase();
    const liste = alle.filter(x => !s || `${x.kennung} ${x.titel || ""} ${x.text}`.toLowerCase().includes(s));
    const such = el("input", { type: "search", placeholder: t("rl_suchen"), "aria-label": t("rl_suchen"), value: z.suche });
    such.addEventListener("input", () => { z.suche = such.value; neu(); const f = karte.querySelector(".rl-werkzeug input"); f?.focus(); f?.setSelectionRange(f.value.length, f.value.length); });
    const reiter = el("div", { class: "reiter", role: "tablist" }, RL_REITER.map(k => el("button", { type: "button", role: "tab", class: k === z.reiter ? "an" : "",
      "aria-selected": k === z.reiter ? "true" : "false", onclick: () => { z.reiter = k; z.aendern = null; neu(); } }, t("rl_r_" + k), " ", el("span", { class: "zahl" }, (r[k] || []).length))));
    const teile = [];
    let gruppe = null;
    for (const x of liste) { if (z.reiter === "g" && x.gruppe !== gruppe) { teile.push(el("div", { class: "rl-gruppe" }, x.gruppe)); gruppe = x.gruppe; } teile.push(zeile(x)); }
    const art = z.reiter === "kr" ? "projekt" : "alle";
    return [el("h3", {}, t("rl_titel"), " ", el("span", { class: "wirkt", title: t("wirkt_h_" + art) }, t("wirkt_" + art))),
      el("p", { class: "leise", style: "margin:0 0 8px" }, t("rl_h")),
      el("p", { class: "bernstein-text", style: "margin:0 0 12px;font-size:13px" }, t("rl_noch_nicht")),
      API ? el("p", { class: "leise", style: "margin:0 0 12px" }, t("nur_pc")) : null,
      reiter, el("p", { class: "leise rl-erkl" }, t("rl_e_" + z.reiter, { p: d.projekt?.name || "" })),
      el("div", { class: "rl-werkzeug" }, such, el("span", { class: "sehrleise" }, liste.length === alle.length ? t("rl_anzahl", { n: alle.length }) : t("rl_von", { n: liste.length, m: alle.length }))),
      !alle.length ? el("div", { class: "rl-leer sehrleise" }, t("rl_noch_leer"))
        : teile.length ? el("div", {}, ...teile) : el("div", { class: "rl-leer sehrleise" }, t("rl_keine"))];
  }
  neu();
  return karte;
}
