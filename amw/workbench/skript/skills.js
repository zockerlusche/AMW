/* --- Einstellungen › Skills (A2878, TH195 P13; Mockup D3872, abgenommen in F5621) ----------------------------------------------
   Vier Reiter: Sammlung (A2866: lesen, Neuer Skill, Ändern → neue Fassung, Verlauf mit Grund), Zuordnung (A2871: je Projekt
   Paketart – seit A2967 die Art der Aufgabe – bzw. Rolle → ein Skill), Katalog (A2869/A2870: Quellen-Liste, „Katalog holen“ nur auf
   Knopfdruck, Vorschlag mit Prüfung und Freigabe), Messwerte (A2876: vorher/nachher je Skill und Paketart). Schreiben, Holen und Übernehmen nur am PC (/api/skill/… liegt
   nur in der Workbench, nicht im Abgleich); online nur lesen. Ein eigener Skill trägt als Quelle d.skills.eigen_quelle (F5624) – die
   Seite erkennt ihn an der Kennzeichnung „eigen“ aus den Daten, nicht am Text. Zustand (Reiter, Aufgeklapptes …) in zustand.sk. */
const SK_REITER = ["sammlung", "zuordnung", "katalog", "messwerte"];
const SK_NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
function skillsKarte(d) {
  const sk = d.skills;
  if (!sk) return null;
  const z = zustand.sk ||= { reiter: "sammlung", suche: "", offen: new Set(), aendern: null, verlauf: new Set(), neu: false,
    projekt: sk.projekt, vorschlag: null, vd: null, messSkill: null };
  const karte = el("div", { class: "karte rl-karte sk-karte" });
  const S = sk.sammlung, alleKat = sk.kataloge.flatMap(k => k.eintraege);
  const neu = () => karte.replaceChildren(...inhalt().filter(Boolean));
  const am = x => datumKurz((x || "").slice(0, 10));
  const pa = w => sk.paketarten.includes(w) ? t("ga_" + w) : w;       // A2967: Paketart = Art der Aufgabe, Texte wie in der Planung
  const projName = id => (sk.projekte.find(p => p.id === id) || {}).name || "#" + id;
  const marken = werte => werte.length ? werte.map(w => el("span", { class: "sk-marke" }, w)) : el("span", { class: "sehrleise" }, t("sk_alle"));
  const feld = (name, ...wert) => [el("dt", {}, name), el("dd", {}, ...wert)];
  const knopf = (text, tun, extra) => el("button", { class: "klein-knopf", type: "button", onclick: tun, ...(extra || {}) }, text);
  const haken = (name, werte, gewaehlt) => el("div", { class: "sk-projekte" }, ...werte.map(([w, text]) => el("label", {},
    el("input", { type: "checkbox", name, value: w, checked: gewaehlt.includes(w) }), text)));
  const gewaehlt = box => [...box.querySelectorAll("input:checked")].map(i => i.value);
  const ebenen = wahl => el("select", { "aria-label": t("sk_ebene") }, ...["allgemein", "projektart", "projekt"].map(w =>
    el("option", { value: w, selected: w === wahl }, t("sk_eb_" + w))));

  /* ---------------------------------------------------------------- Sammlung */
  function herkunft(s) {
    if (s.eigen) return [feld(t("sk_herkunft"), t("sk_eigen"))];
    return [feld(t("sk_quelle"), el("span", { class: "mono" }, s.quelle || "–")),
      feld(t("sk_stand"), el("span", { class: "mono", title: s.stand || "" }, (s.stand || "–").slice(0, 12)),
        el("span", { class: "sehrleise" }, " · " + t("sk_uebernommen_am", { d: am(s.angelegt_utc) })))];
  }
  function formular(s) {
    const istNeu = !s, x = s || { name: "", wofuer: "", ebene: "allgemein", inhalt: "", projekte: [], kategorien: { taetigkeit: [], rolle: [], projektart: [] } };
    const name = el("input", { type: "text", name: "name", placeholder: t("sk_name_ph"), "aria-label": t("sk_name") });
    const wofuer = el("input", { type: "text", name: "wofuer", value: x.wofuer, "aria-label": t("sk_wofuer") });
    const text = el("textarea", { "aria-label": t("sk_inhalt") }); text.value = x.inhalt;
    const ebene = ebenen(x.ebene);
    const rolle = el("input", { type: "text", name: "rolle", value: x.kategorien.rolle.join(", "), placeholder: t("sk_rolle_ph"), "aria-label": t("sk_rolle") });
    const projektart = el("input", { type: "text", name: "projektart", value: x.kategorien.projektart.join(", "), placeholder: t("sk_projektart_ph"), "aria-label": t("sk_projektart") });
    const grund = el("input", { type: "text", name: "grund", maxlength: 500, placeholder: t("rl_grund_ph"), "aria-label": t("rl_grund_ph") });
    const paw = haken("pa", sk.paketarten.map(w => [w, pa(w)]), x.kategorien.taetigkeit);
    const proj = haken("proj", sk.projekte.map(p => [String(p.id), p.name]), x.projekte.map(String));
    const projFeld = el("label", {}, t("sk_projekte_nur"), proj);
    const sicht = () => { projFeld.hidden = ebene.value !== "projekt"; };
    ebene.addEventListener("change", sicht); sicht();
    const meldung = el("div", { class: "feld-meldung", role: "alert" });
    const n = istNeu ? 1 : x.fassung + 1;
    const liste = v => v.split(",").map(r => r.trim()).filter(Boolean);
    const sp = el("button", { class: "knopf haupt", type: "button" }, istNeu ? t("sk_anlegen") : t("rl_speichern", { n }));
    sp.addEventListener("click", async () => {
      const nm = istNeu ? name.value.trim() : x.name, w = wofuer.value.trim().replace(/\s+/g, " ");
      if (istNeu && !SK_NAME.test(nm)) { meldung.textContent = t("sk_name_falsch"); return; }
      if (istNeu && S.some(q => q.name === nm)) { meldung.textContent = t("sk_name_da", { k: nm }); return; }
      if (!w) { meldung.textContent = t("sk_wofuer_leer"); return; }
      if (!text.value.trim()) { meldung.textContent = t("sk_inhalt_leer"); return; }
      if (ebene.value === "projekt" && !gewaehlt(proj).length) { meldung.textContent = t("sk_projekt_fehlt"); return; }
      const daten = { name: nm, wofuer: w, inhalt: text.value, ebene: ebene.value, grund: grund.value.trim(),
        kategorien: { taetigkeit: gewaehlt(paw), rolle: liste(rolle.value), projektart: liste(projektart.value) },
        projekte: ebene.value === "projekt" ? gewaehlt(proj).map(Number) : [] };
      meldung.textContent = "";
      try {
        const a = await schicken("/api/skill/" + (istNeu ? "anlegen" : "aendern"), daten);
        if (istNeu) { z.neu = false; z.offen.add(nm); toast(t("sk_ok_neu", { k: nm })); }
        else { z.aendern = null; z.verlauf.add(nm); toast(t("rl_ok", { k: nm, n: a.fassung ?? n })); }
        await zeige("einstellungen", true);
      } catch (e) { meldung.textContent = e.message; }
    });
    return el("div", { class: "sk-formular" },
      istNeu ? el("label", {}, t("sk_name"), name) : null,
      el("label", {}, t("sk_wofuer_satz"), wofuer),
      el("label", {}, t("sk_inhalt_lang"), text),
      el("div", { class: "sk-zwei" }, el("label", {}, t("sk_ebene"), ebene), el("label", {}, t("sk_rolle_komma"), rolle)),
      el("label", {}, t("sk_paketart_leer"), paw), el("label", {}, t("sk_projektart_komma"), projektart), projFeld,
      grund, meldung,
      el("div", { class: "rl-knoepfe" }, sp, knopf(t("abbrechen"), () => { z.aendern = null; z.neu = false; neu(); })),
      el("div", { class: "sehrleise", style: "font-size:12px" }, istNeu ? t("sk_neu_h") : t("rl_bleibt", { n: x.fassung })));
  }
  function zeile(s) {
    const f = s.fassungen || [], n = f.length || 1;
    const det = el("details", { class: "rl-zeile sk-zeile", "data-k": s.name });
    det.open = z.offen.has(s.name);
    det.addEventListener("toggle", () => { det.open ? z.offen.add(s.name) : z.offen.delete(s.name); });
    const innen = el("div", { class: "rl-innen sk-innen" });
    if (!s.eigen) innen.append(el("p", { class: "sk-fest" }, t("sk_fest")));
    innen.append(el("dl", { class: "sk-felder" },
      feld(t("sk_art"), t(s.art === "regel" ? "sk_art_regel" : "sk_art_fach")),
      feld(t("sk_ebene"), t("sk_eb_" + s.ebene)),
      feld(t("sk_paketart"), marken(s.kategorien.taetigkeit.map(pa))),
      feld(t("sk_rolle"), marken(s.kategorien.rolle)),
      feld(t("sk_projektart"), marken(s.kategorien.projektart)),
      s.ebene === "projekt" ? feld(t("sk_projekte"), s.projekte.length ? marken(s.projekte.map(projName)) : "–") : null,   /* online: nur das eigene */
      ...herkunft(s),
      feld(t("sk_lizenz"), s.lizenz || "–", s.urheber ? el("span", { class: "sehrleise" }, " · " + t("sk_urheber_x", { x: s.urheber })) : null),
      feld(t("sk_fassung_t"), t("sk_fassung_vom", { n: s.fassung, d: am(s.geaendert_utc) }))),
      el("details", {}, el("summary", { class: "leise sk-auf" }, t("sk_inhalt_zeilen", { n: s.inhalt.split("\n").length })),
        el("div", { class: "sk-inhalt" }, s.inhalt)));
    if (z.aendern === s.name && !API) innen.append(formular(s));
    else innen.append(el("div", { class: "rl-knoepfe" },
      API ? null : knopf(t("rl_aendern"), () => { z.aendern = s.name; z.offen.add(s.name); neu(); }),
      knopf(n === 1 ? t("rl_verlauf1") : t("rl_verlauf", { n }), () => { z.verlauf.has(s.name) ? z.verlauf.delete(s.name) : z.verlauf.add(s.name); z.offen.add(s.name); neu(); },
        { "aria-expanded": z.verlauf.has(s.name) ? "true" : "false" })));
    if (z.verlauf.has(s.name)) innen.append(el("div", { class: "rl-verlauf" }, ...[...f].reverse().map((v, i) => el("div", { class: "vf" + (i === 0 ? " gilt" : "") },
      el("div", { class: "vf-kopf" }, el("b", {}, t("rl_fassung", { n: v.fassung })), i === 0 ? " · " + t("rl_gilt") : "", " · " + am(v.am), v.grund ? " – " + v.grund : "")))));
    det.append(el("summary", {}, el("span", { class: "sk-name" }, s.name),
      el("span", { class: "sk-art" + (s.art === "regel" ? " regel" : "") }, t(s.art === "regel" ? "sk_regel" : "sk_fach") + " · " + t("sk_ebk_" + s.ebene)),
      el("span", { class: "rl-fassung" + (s.fassung > 1 ? " geaendert" : "") }, t("rl_fassung", { n: s.fassung })),
      el("span", { class: "sk-wofuer" }, s.wofuer)), innen);
    return det;
  }
  function sammlung() {
    const s = z.suche.toLowerCase();
    const liste = S.filter(x => !s || `${x.name} ${x.wofuer} ${x.inhalt}`.toLowerCase().includes(s));
    const such = el("input", { type: "search", placeholder: t("sk_suchen"), "aria-label": t("sk_suchen"), value: z.suche });
    such.addEventListener("input", () => { z.suche = such.value; neu(); const q = karte.querySelector(".rl-werkzeug input"); q?.focus(); q?.setSelectionRange(q.value.length, q.value.length); });
    return [el("div", { class: "rl-werkzeug" }, such, el("span", { class: "sehrleise" }, liste.length === S.length ? t("sk_anzahl", { n: S.length }) : t("rl_von", { n: liste.length, m: S.length })),
        z.neu || API ? null : knopf(t("sk_neuer"), () => { z.neu = true; neu(); }, { style: "margin-left:auto" })),
      z.neu && !API ? el("div", { class: "sk-vorschlag" }, el("h4", {}, t("sk_neuer")), formular(null)) : null,
      !S.length ? el("div", { class: "rl-leer sehrleise" }, t("sk_leer"))
        : liste.length ? el("div", {}, ...liste.map(zeile)) : el("div", { class: "rl-leer sehrleise" }, t("sk_keiner"))];
  }

  /* ---------------------------------------------------------------- Zuordnung */
  const passt = (s, p) => s.ebene === "allgemein" || (s.ebene === "projekt" && s.projekte.includes(p.id))
    || (s.ebene === "projektart" && !!p.projektart && s.kategorien.projektart.includes(p.projektart));
  function zuordnung() {
    const p = sk.projekte.find(x => x.id === z.projekt) || sk.projekte[0];
    if (!p) return [];
    const wahl = el("select", { "aria-label": t("sk_projekt") }, ...sk.projekte.map(x => el("option", { value: x.id, selected: x.id === p.id }, x.name)));
    wahl.addEventListener("change", () => { z.projekt = Number(wahl.value); neu(); });
    const auswahl = (kat, wert) => {
      const moegl = S.filter(s => s.kategorien[kat].includes(wert) && passt(s, p));
      const jetzt = (S.find(s => s.id === p.zuordnung[kat][wert]) || {}).name || "";
      const sel = el("select", { "aria-label": kat === "taetigkeit" ? pa(wert) : wert, "data-wert": wert },
        el("option", { value: "" }, moegl.length ? t("sk_kein") : t("sk_kein_wert")),
        ...moegl.map(s => el("option", { value: s.name, selected: s.name === jetzt }, `${s.name} – ${s.wofuer.length > 60 ? s.wofuer.slice(0, 58) + " …" : s.wofuer}`)));
      sel.disabled = !moegl.length || !!API;
      sel.addEventListener("change", () => einmalTun("skill-zuo/" + wert, async () => {
        await schicken("/api/skill/zuordnung", { projekt: p.id, kategorie: kat, wert, skill: sel.value || null });
        toast(t("sk_zuo_ok")); await zeige("einstellungen", true);
      }));
      return sel;
    };
    const rollen = [...new Set(S.flatMap(s => s.kategorien.rolle))].sort();
    return [el("div", { class: "sk-kopf" }, el("label", { class: "sk-wahl" }, t("sk_projekt"), wahl),
        el("span", { class: "sehrleise" }, p.projektart ? t("sk_projektart_ist", { x: p.projektart }) : t("sk_projektart_keine"))),
      el("p", { class: "leise sk-klein" }, t("sk_zuo_h")),
      el("div", { class: "sk-zuo" }, el("div", { class: "rl-gruppe" }, t("sk_paketart")),
        ...sk.paketarten.flatMap(w => [el("span", {}, pa(w)), auswahl("taetigkeit", w)]),
        el("div", { class: "rl-gruppe" }, t("sk_rolle")),
        ...(rollen.length ? rollen.flatMap(r => [el("span", {}, r), auswahl("rolle", r)]) : [el("span", { class: "sehrleise sk-ganz" }, t("sk_keine_rolle"))]))];
  }

  /* ---------------------------------------------------------------- Katalog */
  function quellen() {
    const eingabe = el("input", { type: "text", placeholder: t("sk_quelle_ph"), "aria-label": t("sk_quelle_neu") });
    const meldung = el("div", { class: "feld-meldung", role: "alert" });
    const dazu = knopf(t("sk_quelle_dazu"), () => einmalTun("skill-quelle", async () => {
      const q = eingabe.value.trim();
      if (!q) { meldung.textContent = t("sk_quelle_leer"); return; }
      await schicken("/api/skill/quelle", { quelle: q }); toast(t("sk_quelle_ok")); await zeige("einstellungen", true);
    }));
    const holen = el("button", { class: "knopf haupt", type: "button", disabled: !sk.quellen.length }, t("sk_holen"));
    holen.addEventListener("click", () => einmalTun("skill-holen", async () => {
      let n = 0, m = 0;
      for (const q of sk.quellen) { const a = await schicken("/api/skill/holen", { quelle: q }); n += a.eintraege; m += a.abgelehnt; }
      toast(t("sk_holen_ok", { n, m })); await zeige("einstellungen", true);
    }));
    return el("div", { class: "sk-quellen" }, el("div", { class: "rl-gruppe sk-oben" }, t("sk_quellen_n", { n: sk.quellen.length })),
      ...sk.quellen.map(q => el("div", { class: "sk-quelle" }, el("span", {}, q, q === sk.vorgabe ? el("span", { class: "sehrleise sk-vorgabe" }, " · " + t("sk_vorgabe")) : null),
        API ? null : knopf(t("sk_entfernen"), () => einmalTun("skill-quelle-weg", async () => {
          await schicken("/api/skill/quelle", { quelle: q, weg: true }); toast(t("sk_quelle_weg")); await zeige("einstellungen", true); })))),
      sk.quellen.length ? null : el("div", { class: "sehrleise sk-klein" }, t("sk_keine_quelle")),
      API ? null : el("div", { class: "sk-holen" }, eingabe, dazu), API ? null : meldung,
      API ? null : el("div", { class: "sk-holen" }, holen, el("span", { class: "sehrleise sk-klein" }, t("sk_holen_h"))));
  }
  function vorschlag(e, k) {
    const v = z.vd;
    const schliessen = knopf(t("sk_schliessen"), () => { z.vorschlag = null; z.vd = null; neu(); });
    if (!v || v.name !== e.name) return el("div", { class: "sk-vorschlag" }, el("p", { class: "leise" }, t("lade_text")));
    const kopf = el("h4", {}, t(v.art === "update" ? "sk_v_update" : "sk_v_neu", { k: v.name }));
    const felder = el("dl", { class: "sk-felder" },
      feld(t("sk_lizenz"), v.lizenz || "–", v.lizenz ? el("span", { class: "sehrleise" }, " – " + t("sk_lizenz_ok")) : null),
      feld(t("sk_urheber"), v.urheber || "–"),
      feld(t("sk_quelle"), el("span", { class: "mono" }, v.quelle || "–"), v.pfad ? el("span", { class: "sehrleise" }, " · " + v.pfad) : null),
      feld(t("sk_stand"), el("span", { class: "mono", title: v.stand || "" }, (v.stand || "–").slice(0, 12))));
    if (!v.uebernehmbar) return el("div", { class: "sk-vorschlag" }, kopf, felder,
      el("div", { class: "rot-text sk-klein" }, t("sk_v_nicht")), el("ul", { class: "sk-gruende" }, ...v.gruende.map(g => el("li", {}, g))), schliessen);
    const gelesen = el("input", { type: "checkbox", name: "gelesen" });
    const wofuer = el("input", { type: "text", name: "wofuer", value: v.wofuer || "", "aria-label": t("sk_wofuer") });
    const ebene = ebenen("allgemein");
    const paw = haken("vpa", sk.paketarten.map(w => [w, pa(w)]), []);
    const proj = haken("vproj", sk.projekte.map(p => [String(p.id), p.name]), []);
    const projFeld = el("label", {}, t("sk_projekte_nur"), proj);
    ebene.addEventListener("change", () => { projFeld.hidden = ebene.value !== "projekt"; }); projFeld.hidden = true;
    const meldung = el("div", { class: "feld-meldung", role: "alert" });
    const frei = el("button", { class: "knopf haupt", type: "button", disabled: v.skripte.length > 0 }, t("sk_freigeben"));
    gelesen.addEventListener("change", () => { frei.disabled = !gelesen.checked; });
    frei.addEventListener("click", async () => {
      const daten = { quelle: k.quelle, name: v.name, art: v.art, fingerabdruck: v.fingerabdruck, skripte_gelesen: gelesen.checked };
      if (v.art !== "update") Object.assign(daten, { wofuer: wofuer.value.trim(), ebene: ebene.value,
        kategorien: { taetigkeit: gewaehlt(paw), rolle: [], projektart: [] }, projekte: ebene.value === "projekt" ? gewaehlt(proj).map(Number) : [] });
      meldung.textContent = "";
      try {
        const a = await schicken("/api/skill/uebernehmen", daten);
        z.vorschlag = null; z.vd = null; z.offen.add(v.name);
        toast(t("sk_ok_uebernommen", { k: v.name, n: a.fassung })); await zeige("einstellungen", true);
      } catch (x) { meldung.textContent = x.message; }
    });
    return el("div", { class: "sk-vorschlag" }, kopf, el("p", { class: "leise sk-klein" }, t("sk_v_h")), felder,
      v.art === "update" ? el("div", { class: "sk-inhalt" }, v.unterschied) :
        el("details", {}, el("summary", { class: "leise sk-auf" }, t("sk_v_inhalt", { n: v.inhalt.split("\n").length })), el("div", { class: "sk-inhalt" }, v.inhalt)),
      el("details", {}, el("summary", { class: "leise sk-auf" }, t("sk_v_lizenztext", { n: (v.lizenztext || "").length })), el("div", { class: "sk-inhalt" }, v.lizenztext || "")),
      v.skripte.length ? el("div", { class: "sk-skr" },
        el("div", { class: "bernstein-text sk-klein" }, v.skripte.length === 1 ? t("sk_v_skripte1") : t("sk_v_skripte", { n: v.skripte.length })),
        el("ol", { class: "sk-skripte" }, ...v.skripte.map(x => el("li", {}, x))),
        el("label", { class: "sk-wahl" }, gelesen, t("sk_v_gelesen"))) : null,
      v.art === "update" ? null : el("div", { class: "sk-formular" }, el("div", { class: "rl-gruppe sk-oben" }, t("sk_einordnung")),
        el("label", {}, t("sk_wofuer_satz"), wofuer), el("label", {}, t("sk_ebene"), ebene), el("label", {}, t("sk_paketart_leer"), paw), projFeld),
      meldung, el("div", { class: "rl-knoepfe sk-luft" }, frei, knopf(t("abbrechen"), () => { z.vorschlag = null; z.vd = null; neu(); })));
  }
  function oeffnen(e, k) {
    z.vorschlag = e.name; z.vd = null; neu();
    einmalTun("skill-vorschlag", async () => {
      z.vd = await schicken("/api/skill/vorschlag", { quelle: k.quelle, name: e.name, art: e.in_sammlung ? "update" : "neu" }); neu();
    }).then(r => { if (r === null && z.vorschlag === e.name && !z.vd) { z.vorschlag = null; neu(); } });
  }
  function katalog() {
    const teile = [quellen()];
    for (const k of sk.kataloge) {
      teile.push(el("div", { class: "sk-kopf" }, el("span", {}, sk.kataloge.length > 1 ? el("b", { class: "mono" }, k.quelle + " · ") : null,
          el("b", {}, t("sk_uebernehmbar", { n: k.eintraege.length })), el("span", { class: "sehrleise" }, " · " + t("sk_nicht_n", { n: k.abgelehnt.length }))),
        el("span", { class: "sehrleise sk-klein" }, k.geholt_utc ? (k.stand ? t("sk_geholt", { d: zeit(k.geholt_utc), s: k.stand.slice(0, 12) }) : t("sk_geholt_ohne", { d: zeit(k.geholt_utc) })) : t("sk_nie_geholt"))));
      for (const e of k.eintraege) teile.push(el("div", { class: "rl-zeile sk-katalog", "data-k": e.name },
        el("div", { class: "sk-kopf sk-dicht" }, el("span", { class: "sk-name" }, e.name),
          el("span", { class: "sk-art" }, e.lizenz + " · " + (e.skripte.length === 1 ? t("sk_skript1") : e.skripte.length ? t("sk_skripte_n", { n: e.skripte.length }) : t("sk_keine_skripte")),
            e.in_sammlung ? " · " + t("sk_in_sammlung") : "")),
        el("div", { class: "sk-wofuer sk-unter" }, e.wofuer),
        z.vorschlag === e.name ? vorschlag(e, k) : API ? null : knopf(t(e.in_sammlung ? "sk_aenderung" : "sk_pruefen"), () => oeffnen(e, k))));
      if (k.abgelehnt.length) teile.push(el("details", { class: "sk-abgelehnt" }, el("summary", { class: "leise" }, t("sk_nicht_uebernehmbar", { n: k.abgelehnt.length })),
        ...k.abgelehnt.map(a => el("div", { class: "sk-abg" }, el("span", { class: "sk-name" }, a.pfad), el("div", { class: "sehrleise" }, a.grund)))));
    }
    return teile;
  }

  /* ---------------------------------------------------------------- Messwerte */
  function messwerte() {
    if (!S.length) return [el("div", { class: "rl-leer sehrleise" }, t("sk_leer"))];
    const s = S.find(x => x.name === z.messSkill) || S[0];
    const wahl = el("select", { "aria-label": t("sk_skill") }, ...S.map(x => el("option", { value: x.name, selected: x.name === s.name }, x.name)));
    wahl.addEventListener("change", () => { z.messSkill = wahl.value; neu(); });
    const reihen = sk.messung.filter(m => m.skill === s.name);
    const geld = x => x == null ? "–" : x.toLocaleString(gebiet(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " $";
    const anteil = x => x == null ? "–" : Math.round(x * 100) + " %";
    const dauer = x => x == null ? "–" : t("sk_min", { n: Math.round(x / 60) });
    const werte = w => [w.n, geld(w.kosten_median), anteil(w.rot_anteil), anteil(w.nachtrag_anteil), dauer(w.dauer_median_s)];
    const spalten = ["sk_pakete", "sk_kosten", "sk_rot", "sk_nachtrag", "sk_dauer"];     /* data-l: Beschriftung am Handy (TH156 Regel 8) */
    const reihe = (art, wann, w) => el("tr", {}, el("td", {}, el("b", {}, pa(art) + " – " + t("sk_" + wann))),   /* P1950: am Handy die Überschrift */
      ...werte(w).map((x, i) => el("td", { "data-l": t(spalten[i]) }, x)));
    const ein = reihen[0]?.einfuehrung_utc;
    return [el("div", { class: "sk-kopf" }, el("label", { class: "sk-wahl" }, t("sk_skill"), wahl),
        el("span", { class: "sehrleise" }, ein ? t("sk_eingefuehrt", { d: am(ein) }) : t("sk_nicht_eingefuehrt"))),
      el("p", { class: "leise sk-klein" }, t("sk_mess_h")),
      reihen.length ? el("div", { class: "sk-mess-huelle" }, el("table", { class: "sk-mess" },
        el("thead", {}, el("tr", {}, ...["sk_paketart", "sk_pakete", "sk_kosten", "sk_rot", "sk_nachtrag", "sk_dauer"].map(x => el("th", {}, t(x))))),
        el("tbody", {}, ...reihen.flatMap(m => [reihe(m.paketart, "vorher", m.vorher), reihe(m.paketart, "nachher", m.nachher)]))))
        : el("div", { class: "rl-leer sehrleise" }, t("sk_keine_pakete"))];
  }

  function inhalt() {
    const zahl = { sammlung: S.length, katalog: alleKat.length };
    const reiter = el("div", { class: "reiter", role: "tablist" }, SK_REITER.map(k => el("button", { type: "button", role: "tab", class: k === z.reiter ? "an" : "",
      "aria-selected": k === z.reiter ? "true" : "false", onclick: () => { z.reiter = k; z.aendern = null; z.vorschlag = null; z.vd = null; z.neu = false; neu(); } },
      t("sk_r_" + k), k in zahl ? [" ", el("span", { class: "zahl" }, zahl[k])] : null)));
    const teil = { sammlung, zuordnung, katalog, messwerte }[z.reiter] || sammlung;
    return [el("h3", {}, t("sk_titel"), " ", el("span", { class: "wirkt", title: t("wirkt_h_alle") }, t("wirkt_alle"))),
      el("p", { class: "bernstein-text sk-klein sk-hinweis" }, t("sk_noch_nicht")),
      API ? el("p", { class: "leise sk-hinweis" }, t("nur_pc")) : null,
      reiter, el("p", { class: "leise rl-erkl" }, t("sk_e_" + z.reiter)), ...teil()];
  }
  neu();
  return karte;
}
