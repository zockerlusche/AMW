/* A2935 (TH200 Abschnitt D, Fassung 8; Kleinprobe D3911 Fassung 4, Marcel 13.12. F5655 A): Projektweg › 1 Konzept – füllt den Rahmen
   aus 23-projektweg-rahmen.js (Kopf des Schritts: pwKopfZusatz/pwHaupt, Liste: pwListe, Seitenfenster: pwSeitenfenster/pwFeld).
   Kopf: Themen · freigegeben · anzupassen und „Neues Thema“. EINE Liste nach Nummer, Zurückgestellte und Abgelöste/Zurückgezogene
   darunter eingeklappt. Je Zeile Nr · Titel · ein Zustand – muss der Mensch handeln, steht dort der Knopf statt des Worts; ohne
   Verknüpfung zu einem Meilenstein bleibt die Stelle leer. Die Zustände leitet amw/schritt_konzept.py ab.
   Seitenfenster: fester Kopf mit den Knöpfen (Freigeben nur, wenn du dran bist · Bearbeiten · ⋯ Ablösen/Zurückziehen · Passt so nur,
   wenn veraltet), darunter ein Hinweis nur bei Bedarf, dann Text der Fassung, Beschlüsse, Baum M › A und Verlauf (aufgeklappt bei Bedarf). */
const PW_K_ART = { dich: "dran", anpassen: "dran", umsetzung: "laeuft", fertig: "frei", plan: "frei" };
const pwKFreigebbar = x => !API && x.k === "dich" && x.status !== "pruefen" && !x.markiert && (x.freigeben || x.freigeben_ohne_ja);   /* A2408: nicht bei „wird geprüft“ */
const pwKPasstSo = x => !API && x.k === "anpassen" && (x.handlungen || []).includes("freigeben");
const pwJaWer = x => (x.ja_wer || []).map(w => `${w.wer} (${w.rolle === "co" ? t("co_entwickler") : "Lead"})`).join(", ");
const pwVeraltetText = x => x.veraltet ? `${kennung("B", x.veraltet.b)}${x.veraltet.titel ? " " + x.veraltet.titel : ""}` : (x.grund || "").split(" · ")[0];
function pwKWort(x) {                                                      /* das eine Wort an der Zeile (leer: nichts) */
  if (x.k === "leer") return null;
  if (x.k === "markiert") return pwStatus(t("th2_markiert"));
  if (x.k === "dich" && x.status === "ja") return pwStatus(t("pjw_th_ja", { x: pwJaWer(x) || thStatus(x) }), "dran");
  return pwStatus(t(x.k === "nichts" ? "pm_entwurf_nichts" : "pjw_k_" + x.k), PW_K_ART[x.k] || "");   /* der Vermerk heißt überall gleich */
}
function pwKonzept(d) {
  const k = d.konzept;
  if (!k.themen.length) return [el("p", { class: "leise", style: "margin:0" }, t("pjw_k_leer_wege")), el("div", { class: "npw-wege pjw-k-wege" },   /* A2315: Wege ins Konzept */
    el("div", { class: "npw-weg", "data-weg": "brainstorm" }, el("b", {}, t("npw_weg_brainstorm")), el("p", { class: "leise" }, t("pjw_k_brainstorm_h")),
      el("a", { class: "verweis", href: "#themen", onclick: e => { e.preventDefault(); zeige("themen"); } }, t("pjw_zu_themen"))),
    el("div", { class: "npw-weg", "data-weg": "uebernahme" }, el("b", {}, t("npw_weg_uebernahme")), el("p", { class: "leise" }, t(API ? "ku_nur_pc" : "pjw_k_uebernahme_h")),
      API ? null : el("div", { class: "aktionen" }, pwKnopf(t("npw_weg_uebernahme"), konzeptUebernahmeDialog))),
    el("div", { class: "npw-weg", "data-weg": "bestand" }, el("b", {}, t("bst_weg")), el("p", { class: "leise" }, t(API ? "bst_nur_pc" : "bst_weg_h")),   /* A2110 */
      API ? null : el("div", { class: "aktionen" }, pwKnopf(t("bst_weg"), bestandDialog))))];
  const z = k.zaehler, zahl = (n, w, art) => el("span", { class: art || null }, el("b", {}, String(n)), " " + t(w));
  pwKopfZusatz = [el("div", { class: "pjw-zaehler" }, zahl(z.themen, "pjw_k_z_themen"), zahl(z.frei, "pjw_k_z_frei"), zahl(z.anpassen, "pjw_k_z_anpassen", z.anpassen ? "rot" : "")),
    API ? null : el("button", { class: "knopf pjw-k-neu", type: "button", onclick: () => { zustand.pwThemaNeu = !zustand.pwThemaNeu; pwStand = null; zeige("projektweg", true); } }, t("pjw_k_neu"))];
  const zeilen = l => pwListe(l.map(x => ({ nr: kennung("TH", x.id), titel: x.name, rk: "pjw-th-tun",
    attr: { "data-th": x.id, "data-k": x.k, role: "button", tabindex: "0", ...(zustand.pwFenster?.art === "thema" && zustand.pwFenster.id === x.id ? { class: "pjw-zeile gewaehlt" } : {}) },
    rechts: [pwKFreigebbar(x) && x.status !== "ja" ? el("button", { class: "knopf haupt pjw-frei-knopf", type: "button",            /* der Knopf öffnet das Fenster – dort wird freigegeben */
      onclick: e => { e.stopPropagation(); pwOeffne({ art: "thema", id: x.id }); } }, t("pjw_k_freigeben_zeile")) : pwKWort(x)],
    klick: () => pwOeffne({ art: "thema", id: x.id }) })), "pjw-th-liste");
  const unten = g => { const l = k.themen.filter(x => x.gruppe === g);
    return l.length ? el("details", { class: "pjw-wartet pjw-th-unten", "data-gruppe": g }, el("summary", {}, t("pjw_k_g_" + g, { n: l.length })), zeilen(l)) : null; };
  const teile = [zustand.pwThemaNeu && !API ? pwThemaNeu() : null, zeilen(k.themen.filter(x => !x.gruppe)), unten("zurueck"), unten("abgeloest")];
  if (!k.zu) { /* noch nicht alle frei: kein „Konzept abschließen“ */ }
  else if (k.bestand) teile.push(el("div", { class: "leise" }, pwN("pjw_k_bestand", k.bestand)));   /* A2061: A2030 kennt keine Übernahme */
  else if (!k.abgeschlossen && !k.grob_angenommen && !k.grob_laeuft) {
    teile.push(pwEinrichten());                                         /* A2315: vor dem Abschließen – was einzustellen ist */
    if (!API) pwHaupt = pwKnopf(t("pjw_k_abschliessen"), () => pwTun("/api/projektweg/konzept-abschliessen", {}, t("pjw_ok_abgeschlossen")), true);
  }
  return teile;
}
/* „Neues Thema“: bis zum Projektassistenten (A2934/A2937) der Weg der Themen-Seite – Titel und Text, danach „in Arbeit“ (F5360 A) */
function pwThemaNeu() {
  const name = el("input", { class: "th-feld th-titel", id: "pjw-th-neu", placeholder: t("th2_neu_titel") }), text = el("textarea", { class: "pjw-hinweis th-feld", placeholder: t("th2_neu_text") });
  return el("div", { class: "pjw-th-neu" }, name, text, pwHandlungen(
    pwKnopf(t("th2_anlegen"), async () => { if (!name.value.trim()) { name.focus(); return; }
      const r = await pwTun("/api/thema/neu", { name: name.value.trim(), text: text.value }, t("th2_ok_neu"));
      zustand.pwThemaNeu = false; if (r?.thema) pwOeffne({ art: "thema", id: r.thema }); }, true),
    el("button", { type: "button", class: "knopf still", onclick: () => { zustand.pwThemaNeu = false; pwStand = null; zeige("projektweg", true); } }, t("abbrechen"))));
}
async function pwThemaFreigeben(x, frage, ok) {                         /* wie auf der Themen-Seite: Rückfrage, wenn es das Konzept schließt */
  if (frage && !await rueckfrage(frage, { ja: t("th2_h_freigeben") })) return;   /* ohne Ja / Passt so – eigens nachfragen */
  const s = await holen(`/api/thema?id=${x.id}`).catch(() => null);
  if ((s?.tor?.schliesst || []).includes("freigeben") && !await rueckfrage(t("th2_tor_frage"), { ja: t("th2_h_freigeben") })) return;
  pwTun("/api/thema/freigeben", { thema: x.id, fassung: x.zur_freigabe?.fassung ?? x.fassung }, ok || t("th2_ok_freigeben"));   /* A2555: nur die gesehene Fassung */
}
async function pwThemaAbloesen(x, art) {                               /* A2931 über /api/thema/abloesen|zurueckziehen – nur der Mensch, mit Grund */
  let durch = null;
  if (art === "abloesen") { durch = await rueckfrage(t("pjw_k_durch", { t: kennung("TH", x.id) }), { ja: t("weiter"), eingabe: "TH…", pflicht: false });
    if (durch === null) return; durch = durch.replace(/^TH/i, "").trim() || null; }
  const grund = await rueckfrage(t("pjw_k_" + art + "_frage", { t: kennung("TH", x.id), x: x.name }), { ja: t("pjw_k_" + art), eingabe: t("pjw_k_grund") });
  if (!grund) return;
  pwTun("/api/thema/" + art, { thema: x.id, grund, durch }, t("pjw_k_ok_" + art));
}
/* Seitenfenster eines Themas; Baum, Beschlüsse und Verlauf holt es beim Öffnen (/api/thema → konzept, schritt_konzept.fenster) */
function pwThemaFenster(d, w) {
  const x = d.konzept.themen.find(y => y.id === w.id);
  if (!x) return null;
  const mehr = zustand.pwThemaMehr?.id === x.id ? zustand.pwThemaMehr.daten : null;
  if (zustand.pwThemaMehr?.id !== x.id) { zustand.pwThemaMehr = { id: x.id, daten: null };
    abrufen(`/api/thema?id=${x.id}`).then(s => { if (zustand.pwThemaMehr?.id === x.id) { zustand.pwThemaMehr.daten = s.konzept || {}; pwFensterZeichnen(); } }).catch(() => {}); }
  const zu = () => { zustand.pwFenster = null; zustand.pwThemaMehr = null; document.getElementById("pjw-fenster")?.remove(); pwZeileWahl(null); };
  const h = API ? [] : x.handlungen || [], offen = zustand.pwThemaTun?.id === x.id ? zustand.pwThemaTun.was : null;
  const umschalten = was => () => { zustand.pwThemaTun = offen === was ? null : { id: x.id, was }; pwFensterZeichnen(); };
  const fassung = x.zur_freigabe?.fassung ?? x.fassung, text = x.zur_freigabe?.text ?? x.text;
  const knoepfe = [
    pwKFreigebbar(x) ? (x.status === "ja" ? pwKnopf(t("pjw_th_ohne_ja"), () => pwThemaFreigeben(x, t("pjw_th_ohne_ja_frage", { t: kennung("TH", x.id), x: pwJaWer(x) })))   /* A2555: ohne Ja – mit Rückfrage */
      : pwKnopf(t("th2_h_freigeben"), () => pwThemaFreigeben(x), true)) : null,
    h.includes("bearbeiten") ? pwKnopf(t("th2_h_bearbeiten"), umschalten("bearbeiten")) : null,
    pwKPasstSo(x) ? pwKnopf(t("pjw_k_passt"), () => pwThemaFreigeben(x, t("pjw_th_gilt_frage", { t: kennung("TH", x.id), b: pwVeraltetText(x) }), t("pjw_ok_gilt_weiter"))) : null];
  const mehrMenue = API || x.gruppe === "abgeloest" ? [] : [h.includes("zurueck") ? { text: t("pjw_k_zurueck"), tun: umschalten("zurueck") } : null,
    { text: t("pjw_k_abloesen") + " …", tun: () => pwThemaAbloesen(x, "abloesen") },
    { text: t("pjw_k_zurueckziehen") + " …", tun: () => pwThemaAbloesen(x, "zurueckziehen"), gefahr: true }];
  const meta = [fassung ? t("pjw_fassung", { n: fassung }) + (x.freigegeben && x.freigegeben !== fassung ? " " + t("pjw_k_frei_n", { n: x.freigegeben }) : "") : null,
    x.pfleger ? t("pjw_k_pfleger", { x: x.pfleger }) : null].filter(Boolean).join(" · ");
  /* Hinweis nur bei Bedarf: veraltet · Gegenlesen/Einwände (A2345: warum noch kein Knopf – wie die Themen-Seite) · wessen Ja fehlt · wartet auf dich */
  const hinweis = x.k === "anpassen" ? t("pjw_k_h_anpassen", { b: pwVeraltetText(x) })
    : x.gegenlesen ? thLiest(x.gegenlesen) : x.einwaende_offen ? thEinw(x.einwaende_offen)
    : x.status === "ja" ? t("pjw_th_ja", { x: pwJaWer(x) || thStatus(x) })
    : x.k === "dich" ? t("pjw_k_h_dich", { n: fassung ?? "–", x: x.grund || x.pfleger || "–" }) : null;
  const teile = [];
  if (offen === "bearbeiten" || offen === "zurueck") {                    /* Bearbeiten bleibt der heutige Weg (Lead #48052), bis A2934/A2937 */
    const feld = el("textarea", { id: "pjw-th-feld", class: "pjw-hinweis th-feld", rows: offen === "bearbeiten" ? 12 : 3, placeholder: offen === "zurueck" ? t("th2_notiz_ph") : "" });
    if (offen === "bearbeiten") feld.value = text ?? "";
    teile.push(feld, pwHandlungen(
      pwKnopf(t(offen === "zurueck" ? "th2_zurueckgeben" : "th2_speichern"), () => { zustand.pwThemaTun = null;
        if (offen === "zurueck") pwTun("/api/thema/zurueck", { thema: x.id, notiz: feld.value }, t("th2_ok_zurueck"));
        else pwTun("/api/thema/bearbeiten", { thema: x.id, text: feld.value, fassung }, t("th2_ok_bearbeiten")); }, true),
      el("button", { type: "button", class: "knopf still", onclick: umschalten(offen) }, t("abbrechen"))));
  } else teile.push(pwFeld(t("pjw_k_text", { n: fassung ?? "–" }) + (x.zur_freigabe && x.freigegeben && x.freigegeben !== fassung ? " " + t("pjw_k_gilt_n", { n: x.freigegeben }) : ""),
    text ? el("div", { class: "pjw-thementext" }, text) : el("div", { class: "sehrleise" }, "–")));
  if (mehr) {
    if ((mehr.beschluesse || []).length) teile.push(pwFeld(t("pjw_k_beschluesse"), el("ul", {}, mehr.beschluesse.map(b => el("li", {}, `${kennung("B", b.id)} ${b.stichwort}`)))));
    const ms = mehr.meilensteine || [];
    if (ms.length) teile.push(pwFeld(t("pjw_k_baum", { m: ms.length, a: ms.reduce((n, m) => n + m.arbeitsgaenge.length, 0) }),
      el("ul", {}, ms.map(m => el("li", {}, el("a", { class: "verweis", onclick: () => pwOeffne({ art: "bogen", id: m.bogen }) }, `M${m.nr} ${m.titel}`), " · " + t("pjw_k_ms_" + m.status),
        m.arbeitsgaenge.length ? el("ul", {}, m.arbeitsgaenge.map(a => el("li", {}, `${kennung("A", a.id)} ${a.titel} · ${t("pjw_p_" + (["laeuft", "fertig", "blockiert", "wartet"].includes(a.status) ? a.status : "offen"))}`))) : null))),
      { auf: false, klasse: "pjw-k-baum" }));
    const fs = mehr.fassungen || [], ev = mehr.ereignisse || [];
    if (fs.length || ev.length) teile.push(pwFeld(t("pjw_k_verlauf", { n: fs.length }),
      el("ul", {}, fs.map(f => el("li", {}, t("pjw_k_v_fassung", { n: f.nr, v: f.von, z: zeit(f.zeit_utc) }))),
        ev.map(e => el("li", {}, `${zeit(e.zeit_utc)} · ${e.von} · ${t("pjw_k_e_" + e.art.replace(/^thema_/, ""))}`))), { auf: false, klasse: "pjw-k-verlauf" }));
  } else teile.push(el("div", { class: "sehrleise" }, t("pjw_laedt")));
  return pwSeitenfenster({ nr: kennung("TH", x.id), titel: x.name, meta: [meta, x.k === "dich" || x.k === "leer" ? null : pwKWort(x)], knoepfe, mehr: mehrMenue,
    hinweis, hinweisArt: x.k === "anpassen" || x.k === "dich" ? "dran" : null, inhalt: teile, zu, attr: { "data-th": x.id } });
}
function pwZeileWahl(id) {                                                 /* die offene Zeile ist markiert */
  document.querySelectorAll("#inhalt .pjw-th-liste .pjw-zeile").forEach(z => z.classList.toggle("gewaehlt", id != null && z.dataset.th === String(id)));
}
document.addEventListener("keydown", e => {                               /* Zeile mit Enter/Leertaste öffnen (role=button) */
  const z = e.target.closest?.(".pjw-th-liste .pjw-zeile[data-th]");
  if (z && (e.key === "Enter" || e.key === " ") && e.target === z) { e.preventDefault(); z.click(); }
});
