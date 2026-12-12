/* --- Wissen -------------------------------------------------------------------------------- */
/* Themen: je System eine Seite „gilt jetzt“ – gepflegte Zusammenfassung + geltende Beschlüsse; Stil mit Bildern */
function themenAnsicht(th, q) {
  q = (q || "").toLowerCase();
  const l = th.filter(x => !q || x.name.toLowerCase().includes(q)).sort((a, b) => (b.stil - a.stil) || (b.gilt - a.gilt));
  const stand = x => x.stand === "veraltet" ? el("span", { class: "etikett bernstein" }, t("th_veraltet", { b: x.veraltet_seit }))
    : x.stand === "aktuell" ? el("span", { class: "etikett gruen" }, t("th_aktuell")) : el("span", { class: "etikett" }, t("th_ohne"));
  return el("div", {}, el("p", { class: "leise", style: "margin:0 0 12px" }, t("th_erkl"), " ", hilfeKnopf("themen")),
    el("div", { class: "themen-raster" }, l.map(x => el("div", { class: "karte thema klickbar", onclick: () => themaDialog(x.id) },
      el("div", { class: "kopfzeile" }, el("span", { class: "ref" }, kennung("TH", x.id)), x.stil ? el("span", { class: "etikett gruen" }, t("th_stil")) : null, stand(x)),
      el("b", {}, x.name),
      el("div", { class: "sehrleise", style: "margin-top:6px" }, t("th_zahlen", { g: x.gilt, p: x.pfleger || "–" })
        + (x.unklar ? " · " + t("th_unklar", { n: x.unklar }) : ""))))));
}
async function themaDialog(id) {
  let s; try { s = await abrufen("/api/thema?id=" + id); } catch (e) { toast(t("fehler", { x: e.message }), true); return; }
  const z = s.zusammenfassung;
  const bilder = s.dokumente.filter(d => d.vorschau === "bild" && (!API || d.online));
  dialog(`${kennung("TH", s.id)} · ${s.name}`, el("div", { class: "thema-seite" },
    el("div", { class: "sehrleise" }, (s.stil ? t("th_stil") + " · " : "") + t("th_pfleger", { p: s.pfleger || "–" })),
    el("h3", {}, t("th_gilt_jetzt"), s.stand === "veraltet" ? el("span", { class: "etikett bernstein", style: "margin-left:8px" }, t("th_veraltet", { b: s.veraltet_seit })) : null),
    z ? el("div", {}, el("div", { class: "sehrleise" }, t("th_fassung", { n: z.nr, v: z.von, x: zeit(z.zeit_utc) })), el("div", { class: "md" }, markdown(z.text)))
      : null,
    bilder.length ? el("div", { class: "thema-bilder" }, bilder.map((d, i) => el("img", { src: dokUrl(d.id), alt: d.titel, title: d.titel,
      onclick: () => bildVollbild(bilder.map(b => ({ id: b.id, titel: b.titel })), i) }))) : null,
    el("h3", {}, t("th_beschluesse", { n: s.gilt.length })),
    s.gilt.map(b => el("div", { class: "karte wissen-eintrag" }, el("div", { class: "kopfzeile" }, el("span", { class: "ref" }, kennung("B", b.id)),
      el("b", {}, b.stichwort), el("span", { class: "sehrleise" }, `${zeit(b.zeit_utc)} · ${b.quelle}`), postKnopf(`B${b.id}`, `B${b.id} ${b.stichwort}`)), el("div", { class: "inhalt" }, b.regel))),
    s.unklar.length ? el("p", { class: "bernstein-text" }, t("th_unklar", { n: s.unklar.length }) + ": " + s.unklar.map(b => kennung("B", b.id)).join(", ")) : null,
    s.ueberholt.length ? el("details", {}, el("summary", {}, t("th_ueberholt", { n: s.ueberholt.length })),
      s.ueberholt.map(b => el("div", { class: "sehrleise" }, `${kennung("B", b.id)} ${b.stichwort}` + (b.ersetzt_durch ? ` → ${kennung("B", b.ersetzt_durch)}` : "")))) : null,
    gespraechZu(`T${s.id}`, `T${s.id} ${s.name}`, s.pfleger)));
}
/* A1896 (D1319, W2429–W2431): Themen – ein Status je Thema, der Text als Ganzes, nur die gerade möglichen Handlungen.
   Was intern zwischen AMW und Agenten läuft (Beschlüsse, Gegenlesen, Fassungen), zeigt diese Ansicht nicht. Handy: erst die Liste. */
const TH_VORRANG = ["markiert", "dich", "ja", "pruefen", "frei", "arbeit"];   /* A2351: „ja“ = wartet auf das Ja des Prüfers */          /* D1326 A16: die Sortierung folgt dem Vorrang */
const thRang = z => TH_VORRANG.indexOf(z.markiert ? "markiert" : z.status);
async function sichtThemen() {
  const m = rahmen(t("n_themen"));
  let liste; try { liste = await holen("/api/themen"); } catch (e) { m.append(el("div", { class: "leer" }, String(e.message || e))); return; }
  const zaehlen = liste.filter(x => !x.zustand.markiert);                       /* D1326 A28: Markierte zählen nicht */
  const neuKnopf = !API && (liste[0]?.neu_erlaubt ?? true) ? el("button", { class: "klein-knopf th-neu", type: "button", onclick: () => thNeu() }, t("th2_neu")) : null;
  /* A1972 (Marcel W2464, TH156): höchstens EINE Zeile, nur wenn du handeln musst. Den Stand zeigt die Schritt-Leiste im Projektweg
     (A2018: die alte Leiste entfällt), Co/Lead-Interna nie hier. */
  const dichFeld = el("div", { class: "th-dich" });
  m.append(...(neuKnopf ? [el("div", { class: "th-stand" }, neuKnopf)] : []), dichFeld);
  const zumThema = () => { const x = zaehlen.find(y => y.zustand.status === "dich"); if (x) { zustand.themaOffen = x.id; zeige("themen", true); } };
  /* A2200: die Zahl der Themen kommt aus derselben Liste, die darunter steht – Zähler und Liste zeigen dieselbe Menge (auch online) */
  const dichThemen = zaehlen.filter(y => y.zustand.status === "dich").length;
  const dichZeile = f => { const z = toreDich({ ...(f || {}), themen: dichThemen }, zumThema); dichFeld.replaceChildren(...(z ? [z] : [])); };
  dichZeile(null);
  holen("/api/tore").then(d => dichZeile(d.fuer_dich)).catch(() => {});
  const neuKasten = el("div", { class: "th-kasten" }); m.append(neuKasten);
  function thNeu() {                                                            /* F5360 A: Titel und Text, danach in Arbeit */
    const name = el("input", { class: "th-feld th-titel", placeholder: t("th2_neu_titel") }), text = el("textarea", { class: "th-feld", placeholder: t("th2_neu_text") });
    neuKasten.replaceChildren(name, text, el("div", { class: "th-knoepfe" },
      el("button", { class: "klein-knopf haupt", type: "button", onclick: async () => { if (!name.value.trim()) { name.focus(); return; }
        try { const r = await schicken("/api/thema/neu", { name: name.value.trim(), text: text.value }); toast(t("th2_ok_neu")); zustand.themaOffen = r.thema; zeige("themen", true); }
        catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("th2_anlegen")),
      el("button", { class: "klein-knopf", type: "button", onclick: () => neuKasten.replaceChildren() }, t("abbrechen"))));
    name.focus();
  }
  if (!liste.length) return;
  liste.sort((a, b) => (thRang(a.zustand) - thRang(b.zustand)) || a.name.localeCompare(b.name, gebiet(), { numeric: true }));   /* A2334: 1, 2, … 10 */
  const schmal = matchMedia("(max-width: 760px)").matches;
  let offen = zustand.themaOffen ?? (schmal ? null : liste[0].id);                     /* Auflage (a): am Handy zuerst die Liste */
  const raster = el("div", { class: "th-raster" + (zustand.themaOffen ? " offen" : "") });
  const links = el("div", { class: "th-liste" }), rechts = el("div", { class: "th-thema" });
  const etikett = z => el("span", { class: "th-status " + (z.markiert ? "loeschen" : z.status) }, z.markiert ? t("th2_markiert") : thStatus(z));
  const zeichneListe = () => links.replaceChildren(...liste.map(x => el("div", {
    class: "th-zeile" + (x.id === offen ? " gewaehlt" : "") + (x.zustand.markiert ? " markiert" : ""), "data-th": x.id,
    onclick: () => { offen = x.id; zustand.themaOffen = x.id; raster.classList.add("offen"); zeichneListe(); zeichneThema(); } },
    el("span", { class: "th-name" }, el("span", { class: "th-nr" }, kennung("TH", x.id)), x.name,                          /* A2200: die Nummer, nach der Marcel sucht */
      x.aenderung ? el("span", { class: "th-aenderung" }, t("th2_aenderung_" + x.aenderung.art, { x: x.aenderung.zeile })
        + (x.aenderung.mehr ? " " + (x.aenderung.mehr === 1 ? t("th2_aenderung_mehr1") : t("th2_aenderung_mehr", { n: x.aenderung.mehr })) : "")) : null,
      ...(x.plan_wartet || []).map(p => el("a", { href: "#", class: "verweis th-plan", "data-m": p.m,                      /* A2200: wartender Plan mit Weg */
        onclick: e => { e.preventDefault(); e.stopPropagation(); zustand.planReiter = "meilensteine"; zeige("planung"); } },
        t(p.was === "grob" ? "th2_plan_grob" : "th2_plan_fein", { m: p.m }))),
      x.zustand.grund ? el("span", { class: "th-grund-zeile" }, t("th2_grund", { x: x.zustand.grund })) : null,   /* P306 (2): Grund auch in der Liste */
      x.zustand.gegenlesen ? el("span", { class: "th-grund-zeile" }, thLiest(x.zustand.gegenlesen)) : null,          /* A1914: nur der Status als Fakt */
      x.zustand.einwaende_offen ? el("span", { class: "th-grund-zeile th-einwaende" }, thEinw(x.zustand.einwaende_offen)) : null),   /* A2305 */
    etikett(x.zustand))));
  async function zeichneThema() {
    if (!offen) { rechts.replaceChildren(el("div", { class: "leer" }, t("th2_waehlen"))); return; }
    let s; try { s = await holen(`/api/thema?id=${offen}`); } catch (e) { rechts.replaceChildren(el("div", { class: "leer" }, String(e.message || e))); return; }
    const z = s.zustand, text = s.zusammenfassung?.text || "", kasten = el("div", { class: "th-kasten" });
    const schliesst = h => (s.tor?.schliesst || []).includes(h);              /* A1913: diese Handlung schlösse den Schritt Konzept ab */
    const tun = async (was, daten, ok) => { if (schliesst(was) && !await rueckfrage(t("th2_tor_frage"), { ja: t("th2_h_" + was) })) return;   /* W2449: Hinweis vorher, kein eigener Knopf; A2146: als Dialog */
      return einmalTun(`thema/${s.id}/${was}`, async () => {                   /* A2146: ein Klick, ein Ja – auch beim Doppelklick */
        const r = await schicken(`/api/thema/${was}`, { thema: s.id, ...daten }) || {}; toast(schliesst(was) ? t("th2_ok_tor") : typeof ok === "function" ? ok(r) : ok); zustand.themaOffen = s.id; zeige("themen", true); }); };
    const eingabe = h => {
      const feld = el("textarea", { class: "th-feld", placeholder: h === "zurueck" ? t("th2_notiz_ph") : "" });
      if (h === "bearbeiten") feld.value = text;
      kasten.replaceChildren(feld, el("div", { class: "th-knoepfe" },
        el("button", { class: "klein-knopf haupt", type: "button", onclick: () => { if (!feld.value.trim()) { feld.focus(); return; }
          if (h === "zurueck") tun("zurueck", { notiz: feld.value }, t("th2_ok_zurueck")); else tun("bearbeiten", { text: feld.value, fassung: z.fassung }, r => t(r.status !== "frei" ? "th2_ok_bearbeiten" : r.planer ? "th2_ok_bearbeiten_planer" : "th2_ok_bearbeiten_frei"));   /* D1326 A40: gegen die erwartete Fassung */ } },
          t(h === "zurueck" ? "th2_zurueckgeben" : "th2_speichern")),
        el("button", { class: "klein-knopf", type: "button", onclick: () => kasten.replaceChildren() }, t("abbrechen"))));
      feld.focus();
    };
    const knoepfe = API ? [el("span", { class: "sehrleise" }, t("th2_nur_pc"))] : s.handlungen.map(h => el("button", {
      class: "klein-knopf" + (h === "freigeben" ? " haupt" : ""), type: "button", "data-h": h,
      onclick: () => h === "freigeben" ? tun("freigeben", {}, t("th2_ok_freigeben")) : (h === "markieren" || h === "entmarkieren")
        ? tun(h, {}, t("th2_ok_" + h)) : eingabe(h) }, t("th2_h_" + h)));
    if (s.freigegeben_text) knoepfe.push(el("button", { class: "klein-knopf", type: "button", "data-h": "unterschied",   /* F5358 (#29401) */
      onclick: () => { if (kasten.firstChild) { kasten.replaceChildren(); return; }
        const absaetze = x => x.split(/\n\s*\n/).map(p => p.trim()).filter(Boolean);
        const alt = absaetze(s.freigegeben_text.text), neu = absaetze(text);
        const weg = alt.filter(p => !neu.includes(p)), dazu = neu.filter(p => !alt.includes(p));
        kasten.replaceChildren(el("div", { class: "sehrleise" }, t("th2_unterschied_kopf", { a: s.freigegeben_text.nr, n: z.fassung })),
          ...weg.map(p => el("p", { class: "th-weg" }, p)), ...dazu.map(p => el("p", { class: "th-dazu" }, p)),
          weg.length || dazu.length ? null : el("p", { class: "leise" }, t("th2_unterschied_keiner"))); } }, t("th2_unterschied")));
    rechts.replaceChildren(...[
      el("div", { class: "th-kopf" }, el("button", { class: "klein-knopf th-zur-liste", type: "button",
        onclick: () => { zustand.themaOffen = null; offen = null; raster.classList.remove("offen"); zeichneListe(); } }, "‹ " + t("n_themen")),
        el("h2", {}, s.name), etikett(z)),
      el("div", { class: "th-knoepfe" }, ...knoepfe), kasten,                                  /* A2351: Knöpfe gleich unter der Statuszeile, am Handy vor allem anderen */
      z.grund ? el("div", { class: "th-grund" }, t("th2_grund", { x: z.grund })) : null,           /* Auflage (c): Grund als Fakt */
      z.nur_mensch ? el("div", { class: "th-grund" }, t("th2_nur_mensch")) : null,
      z.gegenlesen ? el("div", { class: "th-grund" }, thLiest(z.gegenlesen)) : null,                /* A1914: wer, seit wann */
      z.einwaende_offen ? el("div", { class: "th-grund th-einwaende" }, thEinw(z.einwaende_offen)) : null,   /* A2305: kein Knopf, der Pfleger ist dran */
      !z.gegenlesen && s.gegengelesen ? el("details", { class: "th-gegengelesen", "data-th-gegen": s.gegengelesen.fassung,   /* A1914: danach das Ergebnis */
        open: s.gegengelesen.offen ? true : null },                                            /* A2305, A2351: offene Einwände gleich sichtbar, beantwortete zugeklappt */
        el("summary", { class: "sehrleise" }, t("th2_gegengelesen", { n: s.gegengelesen.fassung, m: s.gegengelesen.modell || "–",
          k: typeof s.gegengelesen.usd === "number" ? s.gegengelesen.usd.toFixed(2) + " $" : t("th2_kosten_unbekannt") })),
        s.gegengelesen.fehler ? el("p", { class: "leise" }, t("th2_gegen_fehler", { x: s.gegengelesen.fehler }))
          : el("div", { class: "md" }, markdown(s.gegengelesen.einwaende || "")),
        s.gegengelesen.antwort ? el("div", { class: "th-antwort", "data-th-antwort": "1" },                /* A2305: Antwort des Pflegers */
          el("div", { class: "sehrleise" }, t("th2_antwort", { v: s.gegengelesen.antwort.von })),
          el("div", { class: "md" }, markdown(s.gegengelesen.antwort.text || ""))) : null) : null,
      el("div", { class: "th-text md" }, text ? markdown(text) : null)].filter(Boolean));
  }
  zeichneListe(); zeichneThema();
  raster.append(links, rechts); m.append(raster);
}
/* A2033 (TH164 F2, Kleinprobe D1516 v3, TL #31649/#31722): Projektweg – fünf Schritte als Leiste, darunter die Ansicht des
   gewählten Schritts, rechts der Verlauf (am Handy unter der Leiste). Alles kommt aus /api/projektweg (projektweg_seite.daten);
   der Browser merkt sich nur, welcher Schritt, welcher Meilenstein, welche Fassung und welches Seitenfenster offen ist.
   Läuft ein Planer, öffnet sich die Fortschrittsanzeige (Überlagerung) und schließt sich, sobald sein Ergebnis da ist. */
const PW_SCHRITTE = ["konzept", "grob", "fein", "umsetzung", "abschluss"];
let pwTakt = null, pwHaupt = null, pwStand = null;   /* pwStand: zuletzt gezeichnete Daten + Auswahl (A2060) */                /* pwHaupt: die Handlung des Schritts – steht oben neben der Überschrift (TL #31991) */
const pwDranNr = d => d.dran ? PW_SCHRITTE.indexOf(d.dran) : 4;
/* A2513 (B3014): „wartet auf dich (n)“ je Schritt aus den Startdaten – zusammen genau die Zahl am Menü Projektweg */
const pwDich = (s) => (zustand.start?.pw_dich || {})[s] || 0;
/* A2574 (Lead, P1453 Bild D3286): der Begleiter zeigt und kennt denselben Stand wie die Schrittzeilen – Wert je Schritt (pwWert) und
   „wartet auf dich (n)“ (pw_dich, Summe = Zahl am Menü). Vorher kam er aus den Tor-Texten („noch kein Meilenstein mit Paketen“),
   während die Zeile „M28 · 12 Pakete · wartet auf dich (1)“ zeigte. */
function pwBgStand(d = zustand.pwDaten, zahl = pwDich) {   /* A2654: auch mit den Daten des Begleiters (Seite ohne Projektweg) */
  if (!d?.schritte) return null;
  return d.schritte.map((s, i) => { const n = zahl(s.schritt), w = pwWert(d, i);
    const dich = n ? t("pjw_wartet_dich_n", { n }) : s.bei_dir ? t("pjw_wartet_dich") : "";
    return w === "–" && !dich ? null : `${t("pjw_s_" + s.schritt)}: ${[w, dich].filter(x => x && x !== "–").join(" · ") || "–"}`; }).filter(Boolean);
}
/* A2513 (2): offen ist der Schritt, in dem etwas auf dich wartet – sonst der, der dran ist */
const pwStartNr = d => { const i = d.schritte.findIndex(s => pwDich(s.schritt) > 0), j = d.schritte.findIndex(s => s.bei_dir);
  return i >= 0 ? i : j >= 0 ? j : pwDranNr(d); };                              /* sonst der Schritt, der bei dir ist (z. B. Abnahme), sonst der, der dran ist */
/* A2705 (Nachtrag A2513): was auf dich wartet, je Schritt und Meilenstein – dieselbe Liste wie pw_dich (Summe = Schrittzeile = Menü) */
const pwDichMs = (s, bogen) => ((zustand.start?.pw_dich_ms || {})[s] || {})[String(bogen)] || [];
function pwUmsGewaehlt(d, liste, fragen) {
  if (zustand.pwUms === 0) return null;                                         /* zugeklappt (Klick) */
  if (liste.some(m => m.bogen === zustand.pwUms)) return zustand.pwUms;
  const dich = liste.find(m => pwDichMs("umsetzung", m.bogen).length || fragen.some(f => f.bogen === m.bogen));   /* A2705: der erste mit n > 0 */
  return dich ? dich.bogen : liste.length === 1 ? liste[0].bogen : null;
}
/* A2513 (5): Suche nach A-Nummer – springt zum Meilenstein, klappt ihn auf und hebt das Paket hervor */
function pwSuchen(d, text) {
  const id = Number(String(text || "").trim().replace(/^A/i, ""));
  if (!id) return;
  /* A2731: ein zurückgestelltes Paket steht in der Gruppe seines Schritts – die Suche öffnet Schritt und Gruppe und markiert die Zeile */
  const zs = PW_SCHRITTE.find(s => ((d.zurueck || {})[s] || []).some(z => z.art === "aufgabe" && z.id === id));
  if (zs) {
    zustand.pwGesucht = id; zustand.pwAuf = [PW_SCHRITTE.indexOf(zs)]; pwStand = null;
    return Promise.resolve(zeige("projektweg", true)).then(pwGesuchtZeigen);
  }
  const ums = d.umsetzung.meilensteine.find(m => m.pakete.some(p => p.id === id));
  const fein = ums ? null : d.fein.meilensteine.find(m => m.pakete.some(p => p.id === id));
  if (!ums && !fein) { toast(t("pjw_suche_nicht", { x: kennung("A", id) }), true); return; }
  zustand.pwGesucht = id;
  if (ums) { zustand.pwAuf = [3]; zustand.pwUms = ums.bogen; }
  else { zustand.pwAuf = [2]; zustand.pwMs = fein.bogen; zustand.pwFeinZu = false; }
  pwStand = null;
  Promise.resolve(zeige("projektweg", true)).then(() => document.querySelector(`#inhalt .pjw-paket.gesucht[data-paket="${id}"]`)?.scrollIntoView({ block: "center" }));
}
/* A2519: im Neubau markieren (still: in der unsichtbaren Kopie, sonst ginge die Marke beim Tausch verloren); scrollen nur sichtbar */
function pwGesuchtZeigen() {
  const p = zustand.pwGesucht && $("#inhalt").querySelector(`.pjw-baum .pjw-paket[data-paket="${zustand.pwGesucht}"], .pjw-baum .pjw-zg-zeile[data-ding="${"A" + zustand.pwGesucht}"]`);
  if (!p || p.classList.contains("gesucht")) return;
  p.classList.add("gesucht"); if (!lsTausch) p.scrollIntoView({ block: "center" });
}
const pwM = m => "M" + m.nr;                         /* eine Nummer je Meilenstein: die Projektnummer (TH156, TL #32159 Punkt 7) */
const pwThemaName = (d, id) => (d.konzept.themen.find(x => x.id === id) || {}).name || "";
const pwFeinOffen = d => { const o = d.fein.meilensteine.filter(m => (!m.frei || m.delta_start) && !m.laeuft && (m.pakete.length || m.fehler) && m.status === "geplant");
  return o.find(m => !m.fehler) || o[0]; };                            /* ein Plan, der auf dich wartet, geht vor einem abgelehnten */
/* A2106: Einzahl, wenn es genau eins ist und der Text eine hat (Schlüssel + "1") */
const pwN = (k, n, v = {}) => t(n === 1 && (k + "1") in TEXTE.de ? k + "1" : k, { n, ...v });
const pwPakete = n => n === 1 ? t("pjw_ein_paket") : t("pjw_so_viele_pakete", { n });   /* A2061: laufende sind Umsetzung */
function pwFragenIn(d, i) {                    /* Paket im laufenden Meilenstein → Umsetzung, sonst Feinplan; ohne Paket → wo es gerade steht */
  const aktiv = new Set(d.umsetzung.meilensteine.map(m => m.bogen)), dran = Math.min(pwDranNr(d), 3);
  return d.fragen.filter(f => f.bogen ? (aktiv.has(f.bogen) ? 3 : 2) === i : i === dran);
}
/* A2519: gesendeter Text ist keine offene Eingabe mehr – sonst hielte der stille Tausch das Feld (und seine Karte) fest */
function pwGesendetLeeren(daten) {
  const werte = Object.values(daten || {}).filter(v => typeof v === "string");
  for (const f of document.querySelectorAll("#inhalt textarea"))                       /* gesendet wird nur aus Textfeldern */
    if (f.value.trim() && werte.some(v => v.includes(f.value.trim()))) { f.value = ""; f.defaultValue = ""; }
}
async function pwTun(weg, daten, ok) {
  return einmalTun(weg + JSON.stringify(daten), async () => { const r = await schicken(weg, daten) || {};
    pwGesendetLeeren(daten);
    const fehlt = r.ja_fehlt ? (Array.isArray(r.ja_fehlt) ? r.ja_fehlt.join(", ") : r.ja_fehlt) : null;
    toast(fehlt ? t("pjw_ja_fehlt", { x: fehlt }) : ok); zustand.pwFenster = null; zeige("projektweg", true); return r; });
}
function pwWert(d, i) {
  const k = d.konzept, g = d.grob, f = d.fein, u = d.umsetzung, a = d.abschluss;
  if (i === 0) return t("pjw_w_konzept", { n: k.n, g: k.g });
  if (i === 1) { if (g.laeuft) return t("pjw_in_arbeit");
    if (g.plaene_warten) return pwN("pjw_w_plaene_warten", g.plaene_warten);   /* A2738 (4): wartende Pläne zu freigegebenen Themen */
    if (g.angenommen) return (g.alle || []).length ? t("pjw_w_grob_alle", { n: g.alle.length, f: g.alle.filter(m => m.status === "fertig").length }) : pwN("pjw_w_grob_ok", g.angenommen.n);   /* A2709: alle, nicht nur die der Fassung */
    if (!g.fassungen.length && (g.bestand || []).length) return pwN("pjw_w_grob_bestand", g.bestand.length);
    const l = g.fassungen.at(-1); return l ? t("pjw_fassung", { n: l.fassung }) : "–"; }
  if (i === 2) { const l = f.meilensteine.find(m => m.laeuft); if (l) return t("pjw_in_arbeit");
    const w = pwFeinOffen(d); if (w) return w.fehler ? t("pjw_w_fein_fehler", { m: pwM(w) }) : t("pjw_w_fein", { m: pwM(w), p: pwPakete(w.pakete.length) });
    const od = pwDeltaOffen(f);                                                                        /* A2118 */
    if (f.delta_fehler.length && !od.length) { const n = f.delta_fehler.length, teil = f.delta_fehler.filter(x => x.teilweise).length;   /* A2076; A2086: teilweise umgesetzt */
      const wort = teil === n ? "pjw_w_delta_teil" : teil ? "pjw_w_delta_klaeren" : "pjw_w_delta_fehler";
      return n === 1 ? t(wort + "1", { t: kennung("TH", f.delta_fehler[0].thema) }) : t(wort + "_n", { n }); }
    if (od.length) return od.length === 1 ? t("pjw_w_delta1", { t: kennung("TH", od[0].thema), p: pwPakete(od[0].karten.length) })   /* A2068 */
      : t("pjw_w_delta_n", { n: od.length });
    const fd = pwFeinDich(); if (fd.length) return pwN("pjw_w_entscheidung", fd.length);                        /* A2705 (4): nicht „–“ */
    /* A2709 (TL #43689): statt „–“ die Zahl – „17 Pläne freigegeben · 0 warten“ */
    const frei = f.meilensteine.filter(m => m.pakete.length && (m.frei || m.status !== "geplant")).length, warten = f.meilensteine.filter(m => m.status === "geplant" && m.pakete.length && !m.frei).length;
    return frei || warten ? t(frei === 1 ? "pjw_w_fein_n1" : "pjw_w_fein_n", { n: frei, w: warten }) : f.naechster ? t("pjw_w_naechster", { m: pwM(f.naechster) }) : "–"; }
  if (i === 3) { const ms = u.meilensteine; if (!ms.length) return "–";
    const q = pwFragenIn(d, 3).length, fr = q ? " · " + (q === 1 ? t("pjw_frage1") : t("pjw_fragen", { n: q })) : "";
    if (ms.length > 1) return t("pjw_w_ums_n", { n: ms.length, f: ms.reduce((s, m) => s + m.fertig, 0), g: ms.reduce((s, m) => s + m.pakete.length, 0) }) + fr;   /* A2061 */
    return t("pjw_w_ums", { m: pwM(ms[0]), f: ms[0].fertig, n: ms[0].pakete.length }) + fr; }
  const offen = a.filter(x => x.bereit && !x.frei), w = offen.filter(x => x.bei_dir);            /* A2082: „bereit zur Abnahme“ nur, was der Mensch abnehmen kann */
  if (w.length) return `${w.map(x => pwM(x)).join(", ")} · ${t("pjw_bereit")}`;
  if (offen.length) return offen.map(x => `${pwM(x)} · ${pwLage(x)}${x.auslieferung?.length ? ` (${pwPaketListe(x)})` : ""}`).join(", ");
  const z = a.filter(x => x.frei).at(-1); return z ? `${pwM(z)} · ${t("pjw_abgenommen")}` : "–";
}
/* A2116: die Lage vor der Abnahme in Worten; wartet sie auf die Auslieferung, stehen die Pakete im langen Satz und in der Leiste. */
const pwPaketListe = x => (x.auslieferung || []).slice(0, 4).map(a => kennung("A", a)).join(", ") + ((x.auslieferung || []).length > 4 ? ` +${x.auslieferung.length - 4}` : "");
const pwLage = x => t("pjw_l_" + x.lage);
const pwLageLang = x => t("pjw_ll_" + x.lage, { x: pwPaketListe(x) });
const pwStatus = (text, art) => el("span", { class: "pjw-status" + (art ? " " + art : "") }, text);
const pwKnopf = (text, onclick, haupt) => el("button", { class: "knopf" + (haupt ? " haupt" : ""), type: "button", onclick }, text);
const pwHandlungen = (...k) => el("div", { class: "pjw-handlungen" }, ...k.filter(Boolean));
function pwHinweisFeld(platz, id = "pjw-hw") {
  return el("div", { class: "pjw-hw-feld" }, el("label", { class: "pjw-lbl", for: id }, t("pjw_hinweis")), el("textarea", { id, class: "pjw-hinweis", placeholder: platz }));
}
const pwHinweisText = (id = "pjw-hw") => (document.getElementById(id)?.value || "").trim();
function pwFrage(f) {
  const wer = f.vom_lead ? t("pjw_lead_fragt") : t("pjw_fragt", { x: f.von });          /* ohne Paket: nur wer fragt – die Herkunft steht in der Frage */
  return el("div", { class: "pjw-frage" }, el("span", { class: "pjw-lbl" }, f.paket ? `${wer} · ${t("pjw_aus_paket", { x: f.paket })}` : wer), frageKarte(f));
}
/* A2705 (4, 7; B3017, B3037): eine Aufgabe, die auf dich wartet, steht an ihrem Meilenstein als Entscheidung – Pfad M › TH › A,
   „wartet auf dich“ und der gefüllte Knopf; er öffnet dieselbe Entscheidung wie unter „Für dich“ (mit Empfehlung). */
/* A2725 (3): ohne Thema steht „ohne Thema“ im Pfad statt „–“ (der Leitstand bleibt kurz) */
const pwPfad = b => String(b || "").replace(" › – › ", ` › ${t("pjw_ohne_thema")} › `);
const pwPaketVon = (d, id) => d.fein.meilensteine.flatMap(m => m.pakete).find(p => p.id === id);
function pwEntscheidung(d, ding) {
  const nr = Number(String(ding).replace(/^A/, "")), e = (zustand.start?.fuer_dich?.eintraege || []).find(x => x.id === ding);
  const p = pwPaketVon(d, nr);
  /* A2725 (1): steht eine offene Frage dahinter, öffnet „Entscheiden“ genau diese Frage (Optionen, Empfehlung) */
  const fid = (zustand.start?.pw_frage || {})[ding], f = fid && (d.fragen || []).find(x => x.id === fid);
  const plan = ((d.freigaben || {}).plaene || []).find(x => x.id === nr);   /* A2863: ein vorgelegter Plan – die Freigabe wie vorher auf #planung */
  const oeffnen = () => f ? dialog(t("pjw_wartet_dich"), frageKarte(f)) : plan ? planDialog(plan) : e ? dialog(t("pjw_wartet_dich"), fdMitEmpfehlung(e, zustand.start)) : aufgabeDialog(nr);
  return el("div", { class: "pjw-entscheidung", "data-ding": ding },
    el("div", { class: "pjw-kopf" }, el("span", { class: "pjw-pfad sehrleise" }, p?.bezug ? pwPfad(p.bezug) : kennung("A", nr)), pwStatus(t("pjw_wartet_dich"), "dran")),
    el("div", { class: "pjw-t" }, e?.titel || p?.titel || kennung("A", nr)), e ? fdEmpfehlung(e) : null,
    /* A2725 (TL #43974): online hat ein Freigabe-/Abnahme-Eintrag keine Knöpfe – dort kein gefüllter Knopf, leise „am PC entscheiden“ */
    API && !f && (!e || ["aufgabe", "pruefpunkt"].includes(e.art)) ? el("div", { class: "leise pjw-am-pc" }, t("pjw_am_pc"))   /* Urteil: online „nur am PC“ */
      : pwHandlungen(el("button", { class: "option haupt pjw-entscheiden", type: "button", onclick: oeffnen },   /* TL #43651: .option.haupt */
        el("span", { class: "kenn" }, "›"), el("span", {}, t("pjw_entscheiden")))));
}
function pwStufen(pakete, mitStatus) {
  const stufen = [...new Set(pakete.map(p => p.stufe))].sort((a, b) => a - b);
  return el("div", { class: "pjw-stufen" }, stufen.map(s => el("div", { class: "pjw-stufe" }, el("span", { class: "pjw-snr" }, s),
    el("div", { class: "pjw-pakete" }, pakete.filter(p => p.stufe === s).map(p => el("button", {
      class: "pjw-paket" + (mitStatus && p.status === "blockiert" ? " blockiert" : "") + (p.geparkt ? " geparkt" : ""), type: "button", "data-paket": p.id,
      onclick: () => pwOeffne({ art: "paket", id: p.id }) },
      p.bezug ? el("span", { class: "pjw-pfad sehrleise" }, pwPfad(p.bezug)) : null,      /* A2705 (6, B2992): M › TH › A wie im Leitstand */
      el("span", { class: "pjw-t" }, p.titel),
      el("span", { class: "pjw-u" }, el("span", {}, p.wer), mitStatus
        ? pwStatus(t("pjw_p_" + (["laeuft", "fertig", "blockiert", "wartet"].includes(p.status) ? p.status : "offen")),
                   { laeuft: "laeuft", fertig: "frei", blockiert: "dran" }[p.status] || "")
        : el("span", { class: "pjw-rechts" }, p.groesse || ""))))))));
}
function pwFrageMs(f, q) {
  const ks = f.meilensteine.map(m => m.schluessel);
  if (q.meilenstein && ks.includes(q.meilenstein)) return q.meilenstein;
  const genannt = ((q.frage || "") + " " + (q.grund || "")).match(/\bM\d+\b/g) || [];
  const k = genannt.find(x => ks.includes(x)); if (k) return k;
  const th = new Set(q.themen || []);
  let best = ks[0], n = -1;
  for (const m of f.meilensteine) { const x = (m.themen || []).filter(y => th.has(y)).length; if (x > n) { n = x; best = m.schluessel; } }
  return best;
}
/* A2709 (B3041 Punkt 1, TL #43689): EINE Liste für Konzept, Grob- und Feinplanung – Nummer, Name, rechts der Stand; Klick ins Seitenfenster */
function pwListe(zeilen, klasse) {
  return el("div", { class: "pjw-liste" + (klasse ? " " + klasse : "") }, zeilen.map(z => el("div", { class: "pjw-zeile", ...(z.attr || {}), onclick: z.klick || null },
    el("span", { class: "pjw-nr" }, z.nr), el("span", {}, z.titel), el("span", { class: "pjw-rechts" + (z.rk ? " " + z.rk : "") }, ...(z.rechts || []).filter(Boolean)))));
}
const pwMsZahl = m => m.pakete ? el("span", { class: "sehrleise" }, t("pjw_f_von_n", { f: m.fertig, n: m.pakete })) : null;
const pwMsWort = m => m.status === "fertig" ? pwStatus(t("pjw_p_fertig"), "frei") : m.status === "aktiv" ? pwStatus(t("pjw_laeuft")) : pwStatus(t("pjw_ms_geplant"));
const pwMsAlle = d => pwListe((d.grob.alle || []).map(m => { const ae = pwMsAenderung(d, m);   /* A2861: die Änderung unter dem Titel, darf umbrechen */
  return { nr: pwM(m), titel: ae.length ? [m.titel, ...ae] : m.titel, attr: { "data-bogen": m.bogen },
    rechts: [pwMsWort(m), pwMsZahl(m)], klick: () => pwOeffne({ art: "bogen", id: m.bogen }) }; }), "pjw-ms-alle");
/* A2861 (A1957, #44246 b): die eigene Änderung an einem Meilenstein an seiner Zeile – während der Prüfung nur „wird geprüft“, danach
   „Ja“ (gefüllt, B3037) und „Verwerfen“; nur am PC (die Online-Seite liest nur). Zählt in die Zahl am Menüpunkt. */
function pwMsAenderung(d, m) {
  return (d.grob.aenderungen || []).filter(x => x.bogen === m.bogen).map(x => {
    const felder = Object.keys(x.neu || {}).map(k => `${t("pm_feld_" + k)}: ${x.alt?.[k] ?? "–"} → ${x.neu[k] ?? "–"}`).join(" · ");
    const tun = (weg, ok) => async e => { e.stopPropagation();
      await einmalTun("ae/" + x.aenderung, async () => { await schicken(weg, { aenderung: x.aenderung }); toast(t(ok)); pwStand = null; zeige("projektweg", true); }); };
    return el("div", { class: "pjw-ms-ae", "data-ae": x.aenderung, "data-stand": x.stand, title: [felder, ...(x.folgen || [])].filter(Boolean).join("\n") },
      x.stand === "prueft" ? pwStatus(t("pm_ae_prueft", { z: pmZeit(x.seit_utc) }))
        : [pwStatus(x.stand === "fehler" ? t("pm_ae_fehler") : t("pjw_ae_dich", { x: felder || x.was }), "dran"),
           API ? null : el("button", { class: "knopf haupt pjw-frei-knopf", type: "button", "data-h": "ae-ja", onclick: tun("/api/meilenstein/aenderung-ja", "pm_ae_ok_ja") }, t("pm_ae_ja")),
           API ? null : el("button", { class: "klein-knopf", type: "button", "data-h": "ae-weg", onclick: tun("/api/meilenstein/aenderung-verwerfen", "pm_ae_ok_weg") }, t("pm_ae_verwerfen"))]);
  });
}
function pwKonzept(d) {
  const k = d.konzept; k.themen.sort((a, b) => a.name.localeCompare(b.name, gebiet(), { numeric: true }));   /* A2334: Konzept-Reihenfolge 1, 2, … 10 */
  if (!k.themen.length) return [el("p", { class: "leise", style: "margin:0" }, t("pjw_k_leer_wege")), el("div", { class: "npw-wege pjw-k-wege" },   /* A2315: zwei Wege ins Konzept */
    el("div", { class: "npw-weg", "data-weg": "brainstorm" }, el("b", {}, t("npw_weg_brainstorm")), el("p", { class: "leise" }, t("pjw_k_brainstorm_h")),
      el("a", { class: "verweis", href: "#themen", onclick: e => { e.preventDefault(); zeige("themen"); } }, t("pjw_zu_themen"))),
    el("div", { class: "npw-weg", "data-weg": "uebernahme" }, el("b", {}, t("npw_weg_uebernahme")), el("p", { class: "leise" }, t(API ? "ku_nur_pc" : "pjw_k_uebernahme_h")),
      API ? null : el("div", { class: "aktionen" }, pwKnopf(t("npw_weg_uebernahme"), konzeptUebernahmeDialog))),
    el("div", { class: "npw-weg", "data-weg": "bestand" }, el("b", {}, t("bst_weg")), el("p", { class: "leise" }, t(API ? "bst_nur_pc" : "bst_weg_h")),   /* A2110 */
      API ? null : el("div", { class: "aktionen" }, pwKnopf(t("bst_weg"), bestandDialog))))];
  /* A2408 (Mockup D2844): „Freigeben“ an der Zeile – nur, wenn freigebbar, nicht bei „wird geprüft“, nicht „zum Löschen markiert“ */
  const teile = [pwListe(k.themen.map(x => { const l = pwThemaLage(x);
    return { nr: kennung("TH", x.id), titel: x.name, attr: { "data-th": x.id, "data-status": x.markiert ? "markiert" : x.status || "arbeit" }, rk: "pjw-th-tun",
      rechts: [pwStatus(l.text, l.art), l.knopf], klick: () => pwOeffne({ art: "thema", id: x.id }) }; }))];
  /* A2520 (1, TL #41445): kein Fuß „Erst alle Themen freigeben … Zu den Themen →“ mehr – er sprang auf die alte Themen-Seite. Was fehlt,
     steht an jeder Zeile; die Zahl „n von g freigegeben“ an der Schrittzeile. */
  if (!k.zu) { /* noch nicht alle frei: nichts darunter – kein „Konzept abschließen“ */ }
  else if (k.bestand) teile.push(el("div", { class: "leise" }, pwN("pjw_k_bestand", k.bestand)));   /* A2061: A2030 kennt keine Übernahme */
  else if (!k.abgeschlossen && !k.grob_angenommen && !k.grob_laeuft) {
    teile.push(pwEinrichten());                                         /* A2315: vor dem Abschließen – was einzustellen ist, mit Sprung dorthin */
    if (!API) pwHaupt = pwKnopf(t("pjw_k_abschliessen"), () => pwTun("/api/projektweg/konzept-abschliessen", {}, t("pjw_ok_abgeschlossen")), true);
  }
  return teile;
}
const pwThemaFreigebbar = x => !API && x.freigeben && x.status !== "pruefen" && !x.markiert;
/* A2520 (2, TL #41445/#42040): jede Zeile sagt, wer dran ist und was als Nächstes passiert; ein Knopf nur, wenn der Mensch etwas tun kann.
   wartet auf dich → Freigeben · wartet auf Ja von <Name> (Rolle) → still „Freigeben ohne Ja“ (Rückfrage, A2555) · neu prüfen bzw.
   veraltet seit B… → still „gilt trotzdem weiter“ · in Arbeit → beim Pfleger (bzw. Gegenleser, Einwände). */
const pwJaWer = x => (x.ja_wer || []).map(w => `${w.wer} (${w.rolle === "co" ? t("co_entwickler") : "Lead"})`).join(", ");
const pwVeraltetText = x => x.veraltet ? `${kennung("B", x.veraltet.b)}${x.veraltet.titel ? " " + x.veraltet.titel : ""}` : (x.grund || "").split(" · ")[0];
function pwThemaLage(x) {
  const knopf = (text, haupt, tun) => API ? null : el("button", { class: haupt ? "knopf haupt pjw-frei-knopf" : "klein-knopf pjw-th-knopf", type: "button",
    onclick: e => { e.stopPropagation(); tun(); } }, text);
  if (x.markiert) return { text: t("th2_markiert"), art: "" };
  if (x.status === "dich") return { text: t("th2_dich"), art: "dran", knopf: pwThemaFreigebbar(x) ? knopf(t("th2_h_freigeben"), true, () => pwThemaFreigeben(x)) : null };
  if (x.status === "ja") return { text: t("pjw_th_ja", { x: pwJaWer(x) || thStatus(x) }), art: "",
    knopf: x.freigeben_ohne_ja ? knopf(t("pjw_th_ohne_ja"), false, () => pwThemaFreigeben(x, t("pjw_th_ohne_ja_frage", { t: kennung("TH", x.id), x: pwJaWer(x) }))) : null };
  if (x.status === "pruefen") return { text: t("pjw_th_veraltet", { b: pwVeraltetText(x) }), art: "dran",
    knopf: (x.handlungen || []).includes("freigeben") ? knopf(t("pjw_th_gilt_weiter"), false, () => pwThemaFreigeben(x, t("pjw_th_gilt_frage", { t: kennung("TH", x.id), b: pwVeraltetText(x) }), t("pjw_ok_gilt_weiter"))) : null };
  if (x.status === "frei" && !x.veraltet && x.plan) return { text: x.plan.art === "in" && !(x.plan.ms || []).length ? t("pjw_ohne_ms")   /* A2893 (P1886): Pakete, keins in einem Meilenstein */
    : t("pjw_th_plan_" + x.plan.art, { m: (x.plan.ms || []).map(n => "M" + n).join(", ") }),   /* A2738 (4): der echte Plan-Zustand */
    art: x.plan.art === "wartet" ? "dran" : "frei" };
  if (x.status === "frei") return { text: x.veraltet ? t("pjw_th_veraltet", { b: pwVeraltetText(x) }) + (x.pfleger ? ` · ${x.pfleger}` : "") : t("th2_frei"), art: x.veraltet ? "" : "frei" };
  const bei = x.gegenlesen ? thLiest(x.gegenlesen) : x.einwaende_offen ? thEinw(x.einwaende_offen) : x.pfleger;          /* in Arbeit: wer gerade dran ist */
  return { text: bei ? t("pjw_th_arbeit_bei", { x: bei }) : t("th2_arbeit"), art: "" };
}
async function pwThemaFreigeben(x, frage, ok) {                         /* wie auf der Themen-Seite: Rückfrage, wenn es das Konzept schließt */
  if (frage && !await rueckfrage(frage, { ja: t("th2_h_freigeben") })) return;   /* A2520 (2): ohne Ja / gilt trotzdem weiter – eigens nachfragen */
  const s = await holen(`/api/thema?id=${x.id}`).catch(() => null);
  if ((s?.tor?.schliesst || []).includes("freigeben") && !await rueckfrage(t("th2_tor_frage"), { ja: t("th2_h_freigeben") })) return;
  pwTun("/api/thema/freigeben", { thema: x.id, fassung: x.zur_freigabe?.fassung ?? x.fassung }, ok || t("th2_ok_freigeben"));   /* A2555: nur die gesehene Fassung */
}
/* A2315 (Marcel 29.11.): Prüfliste „Einrichten“ – nur Verweise auf die vorhandenen Stellen, keine eigene Speicherung, keine Sperre */
function pwEinrichten() {
  const zu = (g, text) => el("a", { class: "verweis", href: "#einstellungen-" + g, onclick: e => { e.preventDefault(); zustand.einstGruppe = g; zustand.einstOffen = true; zeige("einstellungen"); } },
    text || t("eg_" + g) + " →");
  const zeilen = [["git", ["auslieferung"]], ["technik", ["projekt"]], ["agenten", ["projekt"]], ["regeln", ["freigaben"]], ["rang", ["pc", "modelle"]]];
  return el("div", { class: "pjw-einrichten" }, el("div", { class: "pjw-lbl" }, t("pjw_e_titel")), el("p", { class: "leise" }, t("pjw_e_h")),
    el("div", { class: "pjw-liste" }, zeilen.map(([k, ziele]) => el("div", { class: "pjw-zeile pjw-zeile-statisch pjw-e-zeile", "data-e": k },
      el("span", { class: "pjw-nr" }, "○"), el("span", {}, el("b", {}, t("pjw_e_" + k)), el("span", { class: "leise pjw-e-satz" }, t("pjw_e_" + k + "_h"))),
      el("span", { class: "pjw-rechts pjw-e-wo" }, ziele.map(g => zu(g)))))));
}
/* A2315: vorhandenes Konzept (Markdown im Projektordner) übernehmen – erst Vorschau, dann Themen anlegen (konzept_uebernahme) */
function konzeptUebernahmeDialog(vorgabe) {        /* vorgabe: Pfad – dann gleich die Vorschau (A2315: nach „Aus vorhandenem Bestand“) */
  const pfad = el("input", { placeholder: t("ku_pfad_ph"), autocomplete: "off", id: "ku-pfad" });
  if (typeof vorgabe === "string") pfad.value = vorgabe;
  const vorschau = el("div", { class: "ku-vorschau" });
  const feld = (b, x, h) => el("div", { class: "feld" }, el("label", {}, b), el("div", {}, x, h ? el("div", { class: "sehrleise", style: "font-size:12px;margin-top:2px" }, h) : null));
  let stand = null;
  const daten = anlegen => ({ pfad: pfad.value.trim(), anlegen });          /* A2334 (W2514): keine Überschriften-Ebene – die AMW erkennt sie selbst */
  const neu = () => { stand = null; vorschau.replaceChildren(); anlegen.hidden = true; };
  pfad.addEventListener("input", neu);
  const zeigen = r => vorschau.replaceChildren(
    el("div", { class: "pjw-lbl" }, t(r.themen.length === 1 ? "ku_kommen1" : "ku_kommen", { n: r.themen.length })),
    el("div", { class: "pjw-liste" }, r.themen.map((x, i) => el("div", { class: "pjw-zeile pjw-zeile-statisch" }, el("span", { class: "pjw-nr" }, x.id ? kennung("TH", x.id) : i + 1),
      el("span", {}, x.name, x.aehnlich.length ? el("span", { class: "sehrleise" }, " · " + t("ku_aehnlich", { x: x.aehnlich.join(", ") })) : null),
      el("span", { class: "pjw-rechts" }, t("ku_zeichen", { n: x.zeichen.toLocaleString(gebiet()) }))))),
    r.rest ? el("div", { class: "sehrleise" }, t("ku_rest", { n: r.rest })) : null);
  const vor = el("button", { class: "knopf", type: "button", onclick: async () => {
    if (!pfad.value.trim()) { pfad.focus(); return; }
    vor.disabled = true;
    try { stand = await schicken("/api/konzept/uebernehmen", daten(false)); zeigen(stand); anlegen.hidden = !stand.themen.length; }
    catch (e) { neu(); vorschau.replaceChildren(el("div", { class: "pjw-fehler" }, e.message)); }
    vor.disabled = false; } }, t("ku_vorschau"));
  const anlegen = el("button", { class: "knopf haupt", type: "button", hidden: true, onclick: async () => {
    if (!stand) return;
    anlegen.disabled = true;
    try { const r = await schicken("/api/konzept/uebernehmen", daten(true)); hg.remove(); toast(t("ku_ok", { n: r.themen.length })); zustand.pwFenster = null; zeige("projektweg", true); }
    catch (e) { vorschau.append(el("div", { class: "pjw-fehler" }, e.message)); anlegen.disabled = false; } } }, t("ku_anlegen"));
  pfad.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); vor.click(); } });
  const hg = dialog(t("npw_weg_uebernahme"), el("div", { class: "einst ku" }, el("p", { class: "leise", style: "margin:0" }, t("ku_h")),
    feld(t("ku_pfad"), pfad, t("ku_pfad_h")), vorschau,
    el("div", { class: "aktionen" }, vor, anlegen, el("button", { class: "knopf", type: "button", onclick: () => hg.remove() }, t("abbrechen")))));
  if (pfad.value) vor.click(); else pfad.focus();
}
/* A2110 (Marcel 29.11.): Neues Projekt aus vorhandenem Bestand – ein Lese-Agent sichtet Projekt- und Arbeitsordner (bestand_lesen).
   Erst Ordner und geschätzte Kosten, dann der Lese-Lauf (nur lesen), dann Bericht und Vorschlag zum Bestätigen oder Ändern. */
async function bestandDialog() {
  const ordner = el("input", { placeholder: t("bst_ordner_ph"), autocomplete: "off", id: "bs-ordner" });
  const arbeit = el("input", { placeholder: t("bst_arbeit_ph"), autocomplete: "off", id: "bs-arbeit" });
  const feld = (b, x, h) => el("div", { class: "feld" }, el("label", {}, b), el("div", {}, x, h ? el("div", { class: "sehrleise", style: "font-size:12px;margin-top:2px" }, h) : null));
  const bereich = el("div", { class: "bs-bereich" });
  const knoepfe = el("div", { class: "aktionen" });
  const zu = el("button", { class: "knopf", type: "button", onclick: () => { clearTimeout(uhr); hg.remove(); } }, t("pjw_schliessen"));
  let vorschau = null, uhr = null;
  const fehler = e => bereich.append(el("div", { class: "pjw-fehler" }, e.message || String(e)));
  const kosten = v => v.usd == null ? t("bst_kosten_unbekannt") : t("bst_kosten", { x: v.usd.toFixed(2), g: v.grundlage });
  const neu = () => { vorschau = null; bereich.replaceChildren(); knoepfe.replaceChildren(ansehen, zu); };
  const ansehen = el("button", { class: "knopf haupt", type: "button", onclick: async () => {
    if (!ordner.value.trim()) { ordner.focus(); return; }
    ansehen.disabled = true;
    try {
      vorschau = await schicken("/api/bestand/vorschau", { ordner: ordner.value.trim(), arbeitsordner: arbeit.value.trim() });
      bereich.replaceChildren(el("div", { class: "pjw-lbl" }, t("bst_vorschau")),
        el("p", {}, t("bst_vorschau_satz", { t: vorschau.texte, a: vorschau.andere, m: vorschau.modell })),
        el("p", { class: "bs-kosten" }, el("b", {}, kosten(vorschau))),
        vorschau.gekuerzt ? el("p", { class: "sehrleise" }, t("bst_gekuerzt")) : null);
      knoepfe.replaceChildren(starten, el("button", { class: "knopf", type: "button", onclick: neu }, t("bst_anders")), zu);
    } catch (e) { neu(); fehler(e); }
    ansehen.disabled = false; } }, t("bst_ansehen"));
  const starten = el("button", { class: "knopf haupt", type: "button", onclick: async () => {
    if (!vorschau) return;
    starten.disabled = true;
    try {
      await schicken("/api/bestand/starten", { ordner: ordner.value.trim(), arbeitsordner: arbeit.value.trim(), usd_gesehen: vorschau.usd, gesehen: true });
      await laden();
    } catch (e) { fehler(e); starten.disabled = false; } } }, t("bst_starten"));
  const vorschlag = st => {
    const b = st.bericht;
    const themen = b.themen.map(x => ({ x, an: el("input", { type: "checkbox", checked: true }), name: el("input", { value: x.name, class: "bs-name" }),
      text: el("textarea", { rows: 3, class: "bs-text" }, x.text) }));
    const bestand = b.bestand.map(x => ({ x, an: el("input", { type: "checkbox", checked: true }) }));
    const quelle = q => q.datei + (q.abschnitt ? " § " + q.abschnitt : "");
    bereich.replaceChildren(
      el("p", { class: "leise" }, t("bst_fertig_satz", { u: st.usd == null ? "–" : st.usd.toFixed(2) })),
      el("div", { class: "pjw-lbl" }, t("bst_gefunden")),
      el("div", { class: "pjw-liste" }, b.gefunden.map(g => el("div", { class: "pjw-zeile pjw-zeile-statisch" },
        el("span", { class: "pjw-nr" }, t("bst_art_" + g.art)), el("span", {}, el("b", {}, g.datei), el("span", { class: "leise" }, " · " + g.kurz))))),
      el("div", { class: "pjw-lbl" }, t("bst_themen")),
      el("div", { class: "bs-themen" }, themen.map(z => el("div", { class: "bs-thema" }, el("label", { class: "bs-kopf" }, z.an, z.name), z.text,
        el("div", { class: "sehrleise" }, t("bst_quellen", { x: z.x.quellen.map(quelle).join("; ") }))))),
      el("div", { class: "pjw-lbl" }, t("bst_bestand")),
      b.bestand.length ? el("div", { class: "pjw-liste" }, bestand.map(z => el("label", { class: "pjw-zeile pjw-zeile-statisch" }, z.an,
        el("span", {}, el("b", {}, z.x.datei), el("span", { class: "leise" }, ` · ${z.x.art} · ${z.x.zweck}`))))) : el("p", { class: "leise" }, "–"),
      b.fragen.length ? el("div", { class: "pjw-lbl" }, t("bst_fragen")) : null,
      b.fragen.length ? el("ul", { class: "bs-fragen" }, b.fragen.map(f => el("li", {}, f))) : null,
      st.verworfen?.length ? el("details", { class: "sehrleise" }, el("summary", {}, t("bst_verworfen", { n: st.verworfen.length })),
        el("ul", {}, st.verworfen.map(v => el("li", {}, v)))) : null,
      el("p", { class: "sehrleise" }, t("bst_bestaetigen_h")));
    const ja = el("button", { class: "knopf haupt", type: "button", onclick: async () => {
      const auswahl = themen.filter(z => z.an.checked).map(z => ({ name: z.name.value.trim(), text: z.text.value.trim(), quellen: z.x.quellen }));
      ja.disabled = true;
      try {
        const r = await schicken("/api/bestand/bestaetigen", { sichtung: st.sichtung, themen: auswahl, bestand: bestand.filter(z => z.an.checked).map(z => z.x) });
        hg.remove(); toast(t(r.themen.length === 1 ? "bst_ok1" : "bst_ok", { n: r.themen.length })); zustand.pwFenster = null; zeige("projektweg", true);
      } catch (e) { fehler(e); ja.disabled = false; } } }, t("bst_bestaetigen"));
    knoepfe.replaceChildren(ja, el("button", { class: "knopf", type: "button", onclick: neu }, t("bst_neu")), zu);
  };
  const laden = async () => {
    clearTimeout(uhr);
    let st; try { st = await holen("/api/bestand"); } catch (e) { fehler(e); return; }
    if (!st || st.zustand === "bestaetigt" || st.zustand === "alt") { neu(); return; }
    ordner.value = st.ordner || ""; arbeit.value = st.arbeitsordner || "";
    if (st.zustand === "laeuft") {
      bereich.replaceChildren(el("div", { class: "leer bs-laeuft" }, t("bst_laeuft", { s: seit(st.seit_utc), m: st.modell })));
      knoepfe.replaceChildren(zu);
      uhr = setTimeout(() => { if (document.body.contains(hg)) laden(); }, 10000);
    } else if (st.zustand === "fehler") {
      neu(); bereich.append(el("div", { class: "pjw-fehler" }, t("bst_fehler", { x: st.fehler })));
    } else vorschlag(st);
  };
  ordner.addEventListener("input", () => { if (vorschau) neu(); }); arbeit.addEventListener("input", () => { if (vorschau) neu(); });
  const hg = dialog(t("bst_weg"), el("div", { class: "einst bs" }, el("p", { class: "leise", style: "margin:0" }, t("bst_h")),
    feld(t("bst_ordner"), ordner, t("bst_ordner_h")), feld(t("bst_arbeit"), arbeit, t("bst_arbeit_h")), bereich, knoepfe));
  neu();
  await laden();
  ordner.focus();
}
/* A2863 (b): „Neuer Meilenstein“ (bogenDialog, vorher Kopf der Seite #planung) im Schritt Grobplanung – nur der Mensch am PC */
function pwGrob(d) {
  const x = [].concat(pwGrobPlan(d));
  return API || !darfFreigeben() ? x : [...x, pwHandlungen(el("button", { class: "knopf pjw-ms-neu", type: "button", "data-h": "ms-neu", onclick: () => bogenDialog(null) }, t("pl_bogen_neu")))];
}
function pwGrobPlan(d) {
  const g = d.grob, teile = [];
  if (g.laeuft) teile.push(el("div", { class: "leer" }, t("pjw_g_laeuft")));
  if (!g.fassungen.length && (g.bestand || []).length) return [el("div", { class: "leise" }, pwN("pjw_g_bestand", g.bestand.length)), pwMsAlle(d)];   /* A2061 */
  if (!g.fassungen.length) return g.laeuft ? teile : [];
  const nrs = g.fassungen.map(f => f.fassung);
  const gew = nrs.includes(zustand.pwFassung) ? zustand.pwFassung : (g.angenommen?.fassung ?? nrs.at(-1));
  const f = g.fassungen.find(x => x.fassung === gew), neueste = gew === nrs.at(-1);
  const ae = f.aenderung, nAe = ae ? ae.neu.length + ae.geaendert.length + ae.entfallen.length : 0;
  const markiert = titel => ae && (ae.neu.includes(titel) ? "neu" : ae.geaendert.some(x => x.titel === titel) ? "geaendert" : null);
  teile.push(el("div", { class: "pjw-kopf" }, nrs.length > 1 ? el("span", { class: "pjw-seg" }, [...nrs].reverse().map(n => el("button", { type: "button", class: n === gew ? "an" : "",
    onclick: () => { zustand.pwFassung = n; zeige("projektweg", true); } }, t("pjw_fassung", { n })))) : el("span", { class: "leise" }, t("pjw_fassung", { n: gew })),
    nAe ? el("span", { class: "pjw-marke" }, nAe === 1 ? t("pjw_aenderung1") : t("pjw_aenderungen", { n: nAe })) : null,
    f.angenommen ? pwStatus(t("pjw_freigegeben"), "frei") : null));
  if (f.fehler) teile.push(el("div", { class: "leer" }, t("pjw_fehler_fassung", { n: f.fassung, x: f.fehler })));
  else {
    /* A2408 (Mockup D2844, B27 b–d): je Meilenstein eine Zeile – „passt“ (Einzelfreigabe) oder „ändern …“ (Hinweis an den Planer mit
       Bezug, dann neue Fassung); die Fragen des Planers stehen an ihrer Zeile. Nur die neueste offene Fassung hat Knöpfe. */
    const offenF = darfFreigeben() && !g.angenommen && !g.laeuft && neueste;
    teile.push(el("div", { class: "pjw-liste pjw-ms-liste" }, f.meilensteine.map(m => {
      const k = m.schluessel, mk = markiert(m.titel), passt = (f.passt || []).includes(k);
      const fragen = f.fragen.map((q, i) => [q, i]).filter(([q]) => pwFrageMs(f, q) === k);
      const tun = !offenF ? (passt ? pwStatus(t("pjw_ms_passt_ist"), "frei") : null)
        : el("span", { class: "pjw-ms-tun" }, passt ? pwStatus(t("pjw_ms_passt_ist"), "frei")
          : el("button", { class: "knopf pjw-ms-passt", type: "button", onclick: e => { e.stopPropagation(); pwTun("/api/projektweg/ms-passt", { fassung: f.fassung, ms: k }, t("pjw_ok_ms_passt", { m: k })); } }, t("pjw_ms_passt")),
          el("button", { class: "knopf still pjw-ms-aendern", type: "button", onclick: e => { e.stopPropagation(); zustand.pwAendern = zustand.pwAendern === k ? null : k; pwStand = null; zeige("projektweg", true); } }, t("pjw_ms_aendern")));
      const unten = [];
      if (offenF && zustand.pwAendern === k) {
        const feld = el("textarea", { rows: 2, class: "pjw-hinweis", placeholder: t("pjw_ms_aendern_ph", { m: k }) });
        unten.push(el("div", { class: "pjw-ms-aendern-feld" }, feld, el("button", { class: "knopf haupt pjw-ms-senden", type: "button", onclick: e => {
          const fd = e.currentTarget.closest(".pjw-ms-aendern-feld").querySelector("textarea");   /* A2519: beim Klick suchen (stiller Tausch) */
          const x = fd.value.trim(); if (!x) { fd.focus(); return; } zustand.pwAendern = null;
          pwTun("/api/projektweg/ueberarbeiten", { plan: "grob", text: x, zu: k }, t("pjw_ok_ueberarbeiten")); } }, t("pjw_ms_an_planer"))));
      }
      const antwortbar = darfFreigeben() && (offenF || f.angenommen);   /* A2513 Punkt 8 (Marcel 14:46): auch nach dem Ja – offene Fragen warten auf dich */
      for (const [q, i] of fragen) {
        /* A2513 Punkt 8 (TL #41683/#41684): offen und beantwortet klar getrennt – beantwortet (an der Zeile oder unter „Fragen“) steht
           abgesetzt mit Antwort und Datum; „ändern“ zeigt die Optionen mit Warnung, was die Änderung trifft, und fragt vor dem Senden. */
        const ant = (f.antworten || {})[String(i)], wann = (f.antwort_zeit || {})[String(i)], schl = `${f.fassung}:${i}`;
        const aendern = ant && zustand.pwFrageAendern === schl;
        const optionen = () => el("div", { class: "pjw-ms-optionen" }, Object.entries(q.optionen).map(([o, txt]) => el("button", { type: "button", "data-option": o,
          class: "pjw-ms-option" + (o === q.empfehlung ? " empfohlen" : "") + (o === ant ? " gewaehlt" : ""), disabled: antwortbar && o !== ant ? null : true,
          onclick: async () => {
            if (ant && !(await rueckfrage(t("pjw_ms_frage_rueckfrage", { a: ant, n: o }), { ja: t("pjw_ms_frage_ersetzen") }))) return;
            zustand.pwFrageAendern = null;
            pwTun("/api/projektweg/frage-antwort", { fassung: f.fassung, frage: i, option: o }, t("pjw_ok_antwort")); } },
          el("b", {}, o), el("span", {}, txt), o === q.empfehlung ? el("span", { class: "pjw-ms-empf" }, t("pjw_ms_empfehlung")) : null,
          o === q.empfehlung && q.grund ? el("span", { class: "sehrleise pjw-ms-grund" }, q.grund) : null)));
        if (!ant) { unten.push(el("div", { class: "pjw-ms-frage", "data-frage": i }, el("b", {}, t("pjw_ms_frage", { x: q.frage })), optionen())); continue; }
        const datum = wann ? new Date(wann).toLocaleString(gebiet(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : null;
        unten.push(el("div", { class: "pjw-ms-frage beantwortet", "data-frage": i },
          el("div", { class: "pjw-ms-frage-kopf" }, el("span", {}, t("pjw_ms_frage", { x: q.frage })),
            antwortbar ? el("button", { type: "button", class: "klein-knopf pjw-ms-frage-aendern", onclick: () => { zustand.pwFrageAendern = aendern ? null : schl; pwStand = null; zeige("projektweg", true); } },
              aendern ? t("abbrechen") : t("pjw_ms_frage_aendern")) : null),
          el("div", { class: "pjw-ms-antwort" }, el("b", {}, t("pjw_ms_antwort", { o: ant, x: q.optionen[ant] || "" })),
            datum ? el("span", { class: "sehrleise" }, " · " + t("pjw_ms_beantwortet_am", { x: datum })) : null),
          aendern ? el("div", { class: "pjw-fehler ruhig pjw-ms-frage-warn" }, t("pjw_ms_frage_warn", { m: k }),
            f.angenommen ? " " + t("pjw_ms_frage_warn_ja") : "") : null,
          aendern ? optionen() : null));
      }
      return el("div", { class: "pjw-ms-zeile" + (passt ? " passt" : "") + (mk ? " geaendert" : ""), "data-ms": k },
        el("span", { class: "pjw-nr" }, k),
        el("span", { class: "pjw-ms-titel", onclick: () => pwOeffne({ art: "ms", id: k, fassung: f.fassung }) }, el("b", {}, m.titel),
          el("span", { class: "pjw-ms-meta sehrleise" }, m.tage ? el("span", {}, m.tage === 1 ? t("pjw_tag1") : t("pjw_tage", { n: m.tage })) : null,
            ...(m.themen || []).map(n => el("button", { type: "button", class: "pjw-ms-th", onclick: e => { e.stopPropagation(); pwOeffne({ art: "thema", id: n }); } }, kennung("TH", n))),
            (m.nach || []).length ? el("span", {}, t("pjw_nach", { x: m.nach.join(", ") })) : null,
            (m.gleichzeitig || []).length ? el("span", {}, t("pjw_gleichzeitig", { x: m.gleichzeitig.join(", ") })) : null),
          mk ? el("span", { class: "pjw-marke" }, t(mk === "neu" ? "pjw_neu" : "pjw_geaendert")) : null),
        tun, unten.length ? el("div", { class: "pjw-ms-unten" }, unten) : null);
    })), ae && ae.entfallen.length ? el("div", { class: "sehrleise" }, t("pjw_entfallen", { x: ae.entfallen.join(", ") })) : null);
    if (f.befunde.length) teile.push(el("div", {}, el("div", { class: "pjw-lbl" }, t("pjw_funde")), f.befunde.map(b => el("div", { class: "pjw-fund" },
      el("span", { class: "pjw-art" }, t("pjw_b_" + b.art)), el("span", {}, [(b.themen || []).map(n => kennung("TH", n)).join(", "), b.text].filter(Boolean).join(": "),
        b.vorschlag ? el("span", { class: "leise" }, " → " + b.vorschlag) : null)))));
    /* A2408: die Fragen des Planers stehen an ihrer Meilenstein-Zeile */
  }
  teile.push(...pwFragenIn(d, 1).map(pwFrage));
  const offen = g.hinweise.filter(h => h.offen);
  /* A2519: fester Platz (leer = unsichtbar) – kommt ein Hinweis dazu, rutscht im stillen Tausch nichts dahinter (Feld, Knöpfe) */
  teile.push(el("div", { class: "pjw-hinweise-platz" }, offen.length ? el("div", { class: "pjw-hinweise" }, el("div", { class: "pjw-lbl" }, t("pjw_hinweise")),
    offen.map(h => el("div", {}, h.bezug ? el("b", {}, h.bezug + ": ") : null, h.text, el("span", { class: "sehrleise" }, ` · ${h.von === "Entwickler" ? t("du") : h.von}`)))) : null));
  if (darfFreigeben() && !g.angenommen && !g.laeuft && neueste) {   /* A2224: online für System-Admins */
    teile.push(pwHinweisFeld(t("pjw_hinweis_ph")));
    if (!f.fehler) {                                                     /* A2408 (B27 c, B28 h): erst nach dem Durchsprechen, mit „danach …“ */
      const n = f.meilensteine.length - (f.passt || []).length, q = f.fragen.filter((x, i) => !(f.antworten || {})[String(i)]).length;
      const knopf = el("button", { class: "knopf haupt pjw-grob-ja", type: "button", disabled: f.durchgesprochen ? null : true,
        onclick: () => pwTun("/api/projektweg/grob-freigeben", { fassung: f.fassung }, t("pjw_ok_grob")) }, t("pjw_g_freigeben"));
      pwHaupt = el("span", { class: "pjw-grob-gesamt" }, knopf, el("span", { class: "leise pjw-grob-danach" },
        f.durchgesprochen ? t("pjw_grob_danach") : t("pjw_grob_offen", { x: [n ? t(n === 1 ? "pjw_grob_offen_ms1" : "pjw_grob_offen_ms", { n }) : null,
          q ? t(q === 1 ? "pjw_grob_offen_fr1" : "pjw_grob_offen_fr", { n: q }) : null].filter(Boolean).join(" · ") }) + " · " + t("pjw_grob_danach")));
    }
    teile.push(pwHandlungen(pwKnopf(t("pjw_ueberarbeiten"), () => { const x = pwHinweisText(); if (!x && !offen.length) { toast(t("pjw_text_fehlt"), true); return; }
        pwTun("/api/projektweg/ueberarbeiten", { plan: "grob", text: x }, t("pjw_ok_ueberarbeiten")); })));
  }
  /* A2709: ist der Grobplan freigegeben, stehen ALLE Meilensteine da (auch die später dazugekommenen); die freigegebene Fassung auf Klick */
  if (g.angenommen) return [pwMsAlle(d), el("details", { class: "pjw-wartet pjw-grob-fassung" }, el("summary", {}, t("pjw_g_fassung_mehr", { n: gew })), ...teile)];
  return teile;
}
const pwFeinDich = () => Object.values((zustand.start?.pw_dich_ms || {}).fein || {}).flat().filter(x => /^A\d+$/.test(x));   /* A2705 (4) */
function pwFein(d) {
  const f = d.fein, teile = pwFeinDich().map(x => pwEntscheidung(d, x));
  const offenerPlan = pwFeinOffen(d), lead = f.lead_klaert;
  const planWartet = darfFreigeben() && !!offenerPlan && !(offenerPlan.fehler && lead);                         /* eine Hauptaktion je Ansicht (TH156, TL #32217): zuerst der Plan */
  const od = pwDeltaOffen(f);                                                                          /* A2118: zurückgestellte zuletzt */
  od.forEach(x => teile.push(pwDeltaKarte(x, od.length === 1 && x === od[0] && !planWartet, !planWartet && x === od[0])));   /* A2065: Karten statt Textwand; A2731: zurückgestellte unter „Zurückgestellt“ */
  f.delta_fehler.forEach((x, i) => teile.push(pwDeltaFehler(x, !lead && !planWartet && !od.length && i === 0, lead)));   /* A2076 */
  if (!f.meilensteine.length) return teile;
  const ohne = (f.ohne_plan || []).map(m => ({ ...m, ohne: true, pakete: [], start_fehlt: [], gruende: [] }));   /* A2408: offen, noch ohne Feinplan */
  const alle = [...f.meilensteine, ...ohne].sort((a, b) => a.nr - b.nr);
  /* A2569 (9, TH179 F5 Projektweg 6): nur, was in der Feinplanung wartet – geplante Meilensteine (Plan wartet auf das Ja, oder der Planer
     zerlegt noch). Laufende und fertige stehen unter Umsetzung bzw. Abschluss (vorher standen M12–M26 „läuft“ auch hier). */
  const offen = alle.filter(m => m.status === "geplant");
  const gew = zustand.pwFeinZu ? null : (offen.find(m => m.bogen === zustand.pwMs) || offen.find(m => m === pwFeinOffen(d)) || offen.find(m => m.laeuft) || offen[0]);
  /* A2408 Teil 4 (B27 b, B28 h): je offenem Meilenstein eine Zeile – kein Chip-Menü darüber; der wartende ist offen, an der Zeile
     „Plan freigeben und starten“ (Einzelfreigabe) und „ändern …“ (Hinweis an den Feinplaner, neue Fassung). */
  if (offen.length) teile.push(el("div", { class: "pjw-liste pjw-fein-liste" }, offen.map(m => pwFeinZeile(d, m, m === gew, lead, od))));
  /* A2709 (TL #43689, Marcel 19:28 „rutschen die da raus?“): darunter alle übrigen Meilensteine mit ihrem Plan-Stand – nichts verschwindet */
  const da = new Set(alle.map(m => m.bogen));                              /* auch Meilensteine ohne Feinplan (Bestand, fertig ohne Pakete) */
  const rest = [...alle.filter(m => !offen.includes(m)), ...(d.grob.alle || []).filter(m => !da.has(m.bogen)).map(m => ({ ...m, ohne: true, pakete: [] }))].sort((a, b) => b.nr - a.nr);
  if (rest.length) teile.push(pwListe(rest.map(m => ({ nr: pwM(m), titel: pwSpecFreigaben(d, m).length ? [m.titel, ...pwSpecFreigaben(d, m)] : m.titel,   /* A2863 */
    attr: { "data-bogen": m.bogen }, klick: () => pwOeffne({ art: "bogen", id: m.bogen }),
    rechts: [m.status === "geplant" ? pwStatus(m.laeuft ? t("pjw_in_arbeit") : m.frei ? t("pjw_plan_frei_am", { x: m.frei_utc ? datumKurz(m.frei_utc.slice(0, 10)) : "–" }) : m.ohne ? t("pjw_f_ohne_plan") : t("pjw_plan_offen"), m.frei ? "frei" : "")
      : pwMsWort(m),                                                         /* laufend oder fertig: der Plan galt, der Meilenstein steht in Umsetzung bzw. Abschluss */
      m.pakete.length ? el("span", { class: "sehrleise" }, `${m.pakete.length} ${t(m.pakete.length === 1 ? "pjw_paket_w" : "pjw_pakete_w")}`) : null] })), "pjw-fein-alle"));
  teile.push(...pwFragenIn(d, 2).map(pwFrage));
  return teile;
}
/* A2569 (7, TL #41367): „Meilenstein verwerfen“ an der Zeile – nur der Mensch am PC, mit Grund. Die offenen Pakete stehen da und gehen
   ohne Meilenstein weiter (Vorgabe) oder werden mit verworfen; vor dem Senden eine Rückfrage. */
/* A2520 (3): der Meilenstein als Ganzes im Seitenfenster – ruhig am Ende der offenen Zeile, neben „verwerfen“ */
const pwMsStand = m => m.status === "aktiv" ? t("pjw_laeuft") : m.laeuft ? t("pjw_in_arbeit") : (m.pakete || []).length ? (m.frei ? t("pjw_freigegeben") : t("pjw_wartet_dich")) : t("pjw_f_ohne_plan");
function pwMsVerwerfen(m) {
  const ansehen = el("button", { type: "button", class: "klein-knopf pjw-ms-ansehen", onclick: () => pwOeffne({ art: "bogen", id: m.bogen }) }, t("pjw_ms_ansehen"));
  if (API || !["geplant", "aktiv"].includes(m.status)) return el("div", { class: "pjw-ms-verwerfen" }, ansehen);
  if (zustand.pwVerwerfen !== m.bogen)
    return el("div", { class: "pjw-ms-verwerfen" }, ansehen, el("button", { type: "button", class: "klein-knopf pjw-ms-verwerfen-auf",
      onclick: () => { zustand.pwVerwerfen = m.bogen; pwStand = null; zeige("projektweg", true); } }, t("pjw_ms_verwerfen", { n: m.nr })));
  const offen = (m.pakete || []).filter(p => !["fertig", "verworfen"].includes(p.status));
  const id = "pjw-vw-" + m.bogen, name = "pjw-vw-wie-" + m.bogen;
  const wahl = (wert, text) => el("label", { class: "pjw-vw-wahl" }, el("input", { type: "radio", name, value: wert, checked: wert === "ohne" ? true : null }), " ", text);
  return el("div", { class: "pjw-ms-verwerfen offen" },
    el("textarea", { id, rows: 2, class: "pjw-hinweis", placeholder: t("pjw_ms_verwerfen_ph", { n: m.nr }) }),
    offen.length ? el("div", { class: "pjw-vw-pakete" }, el("div", { class: "leise" }, t("pjw_ms_verwerfen_offen", { x: offen.map(p => kennung("A", p.id)).join(", ") })),
      wahl("ohne", t("pjw_ms_verwerfen_ohne")), wahl("mit", t("pjw_ms_verwerfen_mit"))) : null,
    pwHandlungen(
      pwKnopf(t("pjw_ms_verwerfen_los"), async () => {
        const grund = pwHinweisText(id); if (!grund) { toast(t("pjw_text_fehlt"), true); document.getElementById(id)?.focus(); return; }
        const wie = document.querySelector(`input[name="${name}"]:checked`)?.value || "ohne";
        if (!await rueckfrage(t("pjw_ms_verwerfen_frage", { n: m.nr }), { ja: t("pjw_ms_verwerfen_los") })) return;
        zustand.pwVerwerfen = null;
        pwTun("/api/projektweg/ms-verwerfen", { bogen: m.bogen, grund, pakete: wie }, t("pjw_ok_ms_verworfen", { n: m.nr }));
      }),
      el("button", { type: "button", class: "knopf still", onclick: () => { zustand.pwVerwerfen = null; pwStand = null; zeige("projektweg", true); } }, t("abbrechen"))));
}
/* A2863 (a): eine vorgelegte Spezifikation steht an der Zeile ihres Meilensteins – „wartet auf dich“ und der gefüllte Knopf (B3037); er
   öffnet die Freigabe wie vorher auf #planung (specDialog). Nur, wenn der Mensch dran ist (d.freigaben); online statt des Knopfs der Satz. */
function pwSpecFreigaben(d, m) {
  return ((d.freigaben || {}).spezifikationen || []).filter(x => x.bogen === m.bogen).map(x => el("div", { class: "pjw-freigabe", "data-spec": x.teil },
    pwStatus(t("pjw_spec_dich", { teil: t("teil_" + x.teil), v: x.version }), "dran"),
    !darfFreigeben() ? nurAdminOnline("span") : el("button", { class: "knopf haupt", type: "button", "data-h": "spec-frei",
      onclick: e => { e.stopPropagation(); pwSpecOeffnen(m.bogen, x.teil); } }, t("pjw_spec_pruefen"))));
}
async function pwSpecOeffnen(bogen, teil) {                    /* der Dialog braucht Text, Stand und Klärungen des Meilensteins */
  let p; try { p = await holen("/api/planung"); } catch (e) { toast(t("fehler", { x: e.message }), true); return; }
  const b = (p.boegen || []).find(x => x.id === bogen);
  if (b) specDialog(b, teil); else toast(t("ck_nicht_gefunden"), true);
}
function pwFeinZeile(d, m, auf, lead, od) {
  const kopf = el("button", { type: "button", class: "pjw-fein-kopf", "aria-expanded": auf ? "true" : "false",
    onclick: () => { if (auf) zustand.pwFeinZu = true; else { zustand.pwFeinZu = false; zustand.pwMs = m.bogen; } zustand.pwAendern = null; pwStand = null; zeige("projektweg", true); } },
    el("span", { class: "pjw-nr" }, pwM(m)), el("b", {}, m.titel),
    m.laeuft ? pwStatus(t("pjw_in_arbeit")) : m.status === "aktiv" ? pwStatus(t("pjw_laeuft")) : m.status === "fertig" ? pwStatus(t("pjw_p_fertig"), "frei")
      : m.fehler && lead ? pwStatus(t("pjw_lead_klaert", { x: lead })) : m.pakete.length && !m.frei ? pwStatus(t("pjw_wartet_dich"), "dran") : pwStatus(t("pjw_f_ohne_plan")),
    el("span", { class: "sehrleise" }, m.pakete.length ? `${m.pakete.length} ${t(m.pakete.length === 1 ? "pjw_paket_w" : "pjw_pakete_w")}` : ""),
    el("span", { class: "pjw-pfeil sehrleise" }, auf ? "▾" : "▸"));
  /* A2861 (#44246 a): der Start eines freigegebenen, noch nicht gestarteten Meilensteins steht auch an der zugeklappten Zeile */
  if (!auf) { const start = darfFreigeben() && m.frei && !m.delta_start && !m.laeuft && m.pakete.length && m.status === "geplant"
      ? pwKnopf(t("pjw_ms_starten", { n: m.nr }), () => pwTun("/api/meilenstein/ms-starten", { bogen: m.bogen }, t("fd_ms_ok", { m: pwM(m) })), true) : null;
    const spec = pwSpecFreigaben(d, m);                                 /* A2863: auch zugeklappt */
    return el("section", { class: "pjw-fein-ms", "data-bogen": m.bogen }, kopf, start || spec.length ? el("div", { class: "pjw-fein-zeilenknopf" }, start, ...spec) : null); }
  const teile = [...pwSpecFreigaben(d, m)];
  if (m.start_fehlt.length) teile.push(el("div", { class: "pjw-fehler ruhig" }, t("pjw_start_fehlt", { x: m.start_fehlt.map(x => `„${x}“`).join(", ") })));   /* A2080 */
  if (m.delta_start?.fehler) teile.push(el("div", { class: "pjw-fehler" }, el("b", {}, t("pjw_delta_nicht_gestartet")), el("div", {}, m.delta_start.fehler)));   /* A2080 (4) */
  if (m.laeuft) teile.push(el("div", { class: "leer" }, t("pjw_f_laeuft", { n: m.nr })));
  if (m.fehler) teile.push(el("div", { class: "pjw-fehler" + (lead ? " ruhig" : "") }, el("b", {}, t("pjw_f_fehler", { n: m.nr, f: m.fassung || 1 })),   /* A2056 */
    el("ul", {}, m.gruende.slice(0, 8).map(g => el("li", {}, t("pjw_fx_" + g.art, g.x))))));
  if (m.pakete.length) {
    teile.push(el("div", { class: "pjw-werte" }, el("span", {}, el("b", {}, m.pakete.length), " ", t(m.pakete.length === 1 ? "pjw_paket_w" : "pjw_pakete_w")),
      el("span", {}, el("b", {}, m.pakete.filter(p => p.art === "p").length), " Headless")));
    teile.push(pwStufen(m.pakete, m.frei));
  }
  const aendern = (ph, haupt) => {                                     /* „ändern …“: Hinweis an den Feinplaner, er legt eine neue Fassung vor */
    if (zustand.pwAendern !== m.bogen) return pwKnopf(t("pjw_ms_aendern"), () => { zustand.pwAendern = m.bogen; pwStand = null; zeige("projektweg", true); }, haupt);
    teile.push(pwHinweisFeld(ph));
    return pwKnopf(t("pjw_ms_an_planer"), () => { const x = pwHinweisText(); if (!x) { toast(t("pjw_text_fehlt"), true); return; } zustand.pwAendern = null;
      pwTun("/api/meilenstein/fein-neu", { bogen: m.bogen, hinweis: x }, t("pjw_ok_ueberarbeiten")); }, haupt);
  };
  if (darfFreigeben() && m.fehler) teile.push(pwHandlungen(aendern(t("pjw_f_fehler_ph"), !lead && !od.length)));   /* A2056: abgelehnter Feinplan → mit Hinweis neu */
  else if (darfFreigeben() && (!m.frei || m.delta_start) && !m.laeuft && m.pakete.length && m.status === "geplant") {
    const ja = m.delta_start                                            /* A2080 (5): aus einer freigegebenen Änderung – grob und fein frei, starten */
      ? pwKnopf(t("pjw_delta_nachholen", { n: m.nr, t: kennung("TH", m.delta_start.thema) }), () => pwTun("/api/projektweg/delta-starten", { bogen: m.bogen }, t("pjw_ok_plan")), true)
      : m.ms_frei ? pwKnopf(t("pjw_plan_starten", { n: m.nr }), () => pwTun("/api/meilenstein/plan-starten", { bogen: m.bogen }, t("pjw_ok_plan")), true)
      /* A2569 (6, TL #41374): der Meilenstein selbst ist noch nicht frei – ein Klick gibt Meilenstein und Plan frei und startet (A2353) */
      : pwKnopf(t("pjw_ms_plan_starten", { n: m.nr }), () => pwTun("/api/meilenstein/ms-starten", { bogen: m.bogen }, t("fd_ms_ok", { m: pwM(m) })), true);
    teile.push(pwHandlungen(ja, m.delta_start ? null : aendern(t("pjw_f_hinweis_ph"), false)));
  } else if (darfFreigeben() && m.frei && !m.laeuft && m.pakete.length && m.status === "geplant")   /* A2389: Plan frei, noch nicht gestartet – der Start (A2353) */
    teile.push(pwHandlungen(pwKnopf(t("pjw_ms_starten", { n: m.nr }), () => pwTun("/api/meilenstein/ms-starten", { bogen: m.bogen }, t("fd_ms_ok", { m: pwM(m) })), true)));
  else if (!darfFreigeben() && !m.laeuft && m.pakete.length && m.status === "geplant") teile.push(nurAdminOnline("div"));   /* A2224: statt des Knopfs */
  teile.push(pwMsVerwerfen(m));                                                                         /* A2569 (7) */
  return el("section", { class: "pjw-fein-ms auf", "data-bogen": m.bogen }, kopf, el("div", { class: "pjw-fein-inhalt" }, ...teile.filter(Boolean)));
}
const pwZielText = z => z.neu ? t("pjw_neuer_ms", { x: z.titel }) : `M${z.nr}`;
function pwDeltaFehler(x, haupt, lead) {
  /* A2076: eine gescheiterte Konzeptänderung – Grund in Menschensprache, Hinweis und „Überarbeiten lassen“ (wie beim Feinplan, A2056). */
  const karte = el("div", { class: "pjw-karte pjw-delta pjw-delta-fehler", "data-thema": x.thema },
    el("div", { class: "pjw-kopf" }, el("h3", {}, t("pjw_delta", { x: `${kennung("TH", x.thema)} ${x.name}` })), lead ? pwStatus(t("pjw_lead_klaert", { x: lead })) : pwStatus(t("pjw_wartet_dich"), "dran")),
    el("div", { class: "pjw-fehler" + (lead ? " ruhig" : "") }, el("b", {}, t(x.teilweise ? "pjw_delta_teilweise" : "pjw_delta_fehler")), el("ul", {}, x.gruende.slice(0, 8).map(g => el("li", {}, t("pjw_fx_" + g.art, g.x))))));
  if (x.hinweise.length) karte.append(el("div", { class: "pjw-hinweise" }, el("div", { class: "pjw-lbl" }, t("pjw_hinweise")), x.hinweise.map(h => el("div", {}, h.text))));
  if (!darfFreigeben()) return karte;                                              /* A2224: online für System-Admins */
  const id = "pjw-hwd-" + x.thema;
  karte.append(pwHinweisFeld(t("pjw_delta_fehler_ph"), id),
    pwHandlungen(pwKnopf(t("pjw_ueberarbeiten"), () => { const h = pwHinweisText(id); if (!h && !x.hinweise.length) { toast(t("pjw_text_fehlt"), true); return; }
      pwTun("/api/projektweg/ueberarbeiten", { plan: `TH${x.thema}`, text: h }, t("pjw_ok_ueberarbeiten")); }, haupt)));
  return karte;
}
/* A2112 (Marcel 25.11.): das Ja zu einer Änderung heißt im Projektweg und in Planung › Meilensteine gleich; ja kommt vom Server (planansicht.aenderung_ja). */
function pwDeltaKnopfText(thema, ja) {
  const ziele = ja.ziele.map(pwZielText).join(", ");
  const wohin = ja.neuer_ms ? t("pjw_delta_neu") : ziele ? t("pjw_delta_in", { m: ziele }) : "";     /* A2080: kurz – der Titel steht in der Karte */
  return t(ja.startet ? "pjw_delta_start_n" : "pjw_delta_ja_n", { t: kennung("TH", thema), p: pwPakete(ja.pakete), m: wohin })
    + (ja.aendern ? " · " + t("pjw_n_geaendert", { n: ja.aendern }) : "") + (ja.verwerfen ? " · " + t("pjw_n_verworfen", { n: ja.verwerfen }) : "");
}
const pwDeltaOk = ja => t(ja.startet ? "pjw_ok_delta_start" : "pjw_ok_delta");
/* A2118: ein zurückgestellter Entwurf zeigt den Grund statt des Knopfs; der Mensch darf ihn hinter einem Klick, mit Rückfrage, doch freigeben. */
const pwZurueckgestellt = (w, tun) => el("details", { class: "pjw-wartet" }, el("summary", {}, t("pjw_wartet_grund", { x: w.grund })),
  !darfFreigeben() ? nurAdminOnline("div") : el("button", { class: "klein-knopf", type: "button", "data-h": "trotzdem",
    onclick: async () => { if (await rueckfrage(t("pjw_wartet_frage", { x: w.grund }), { ja: t("pjw_trotzdem_frei") })) tun(); } }, t("pjw_trotzdem_frei")));   /* A2146 */
const pwDeltaOffen = f => f.delta.filter(x => !x.wartet);
function pwDeltaKarte(x, einzig, haupt) {
  /* A2065 (Marcel 24.11.): die Änderung als Karten in Stufen wie der Feinplan; was der Knopf freigibt, steht auf dem Knopf. */
  const karte = el("div", { class: "pjw-karte pjw-delta", "data-thema": x.thema },
    el("div", { class: "pjw-kopf" }, el("h3", {}, t("pjw_delta", { x: `${kennung("TH", x.thema)} ${x.name}` })), x.wartet ? pwStatus(t("pjw_wartet")) : pwStatus(t("pjw_wartet_dich"), "dran")),
    el("div", { class: "pjw-werte" }, el("span", {}, el("b", {}, x.karten.length), " ", t(x.karten.length === 1 ? "pjw_paket_w" : "pjw_pakete_w")),
      el("span", {}, el("b", {}, x.karten.filter(k => k.wer.startsWith("Headless")).length), " Headless"), x.ziele.length ? el("span", {}, t("pjw_in_x", { x: x.ziele.map(z => z.neu ? t("pjw_neuem_ms", { x: z.titel }) : `M${z.nr}`).join(", ") })) : null));
  if (x.karten.length) {
    const stufen = [...new Set(x.karten.map(k => k.stufe))].sort((a, b) => a - b);
    karte.append(el("div", { class: "pjw-stufen" }, stufen.map(s => el("div", { class: "pjw-stufe" }, el("span", { class: "pjw-snr" }, s),
      el("div", { class: "pjw-pakete" }, x.karten.filter(k => k.stufe === s).map(k => el("button", { class: "pjw-paket", type: "button",
        onclick: () => pwOeffne({ art: "dpaket", thema: x.thema, id: k.schluessel }) },
        el("span", { class: "pjw-t" }, k.titel), el("span", { class: "pjw-u" }, el("span", {}, k.wer), el("span", { class: "pjw-rechts" }, k.groesse || "")))))))));
  }
  if (x.aendern.length) karte.append(el("div", { class: "pjw-hinweise" }, el("div", { class: "pjw-lbl" }, t("pjw_geaendert_lbl")),
    x.aendern.map(y => el("div", {}, `${kennung("A", y.aufgabe)} ${y.alt || ""}`, y.titel ? el("span", { class: "leise" }, ` → ${y.titel}`) : null))));
  if (x.verwerfen.length) karte.append(el("div", { class: "pjw-hinweise" }, el("div", { class: "pjw-lbl" }, t("pjw_verworfen_lbl")),
    x.verwerfen.map(y => el("div", {}, `${kennung("A", y.aufgabe)} ${y.alt || ""}`, y.grund ? el("span", { class: "leise" }, ` – ${y.grund}`) : null))));
  if ((x.nacharbeit || []).length) karte.append(el("div", { class: "pjw-hinweise" }, el("div", { class: "pjw-lbl" }, t("pjw_nacharbeit_lbl")),   /* A2059 */
    x.nacharbeit.map(y => el("div", {}, `${kennung("A", y.aufgabe)} ${y.alt || ""}`, y.grund ? el("span", { class: "leise" }, ` – ${y.grund}`) : null))));
  if (x.wer && x.wer.length) karte.append(el("div", { class: "leise" }, t("pjw_delta_wer", { x: x.wer.join(", ") })));   /* A2080 (2) */
  const frei = () => pwTun("/api/meilenstein/plan-ja", { thema: x.thema, eid: x.eid }, pwDeltaOk(x.ja));
  if (x.wartet) { karte.append(pwZurueckgestellt(x.wartet, frei)); return karte; }                     /* A2118 */
  if (!darfFreigeben()) { karte.append(nurAdminOnline("div")); return karte; }                  /* A2224 */
  const ja = pwKnopf(pwDeltaKnopfText(x.thema, x.ja), frei, true);   /* A2683: jede Entscheidung gefüllt (Marcel 08.12.)  */
  if (einzig) pwHaupt = ja;
  else karte.append(pwHandlungen(ja));
  return karte;
}
function pwUmsetzung(d) {
  /* A2066 (Marcel 24.11.): die laufenden Meilensteine, der jüngste oben – je Meilenstein Fortschritt, was gerade läuft, Fragen;
     fertige Pakete eingeklappt (vorher ~50 fertige Karten in einer Stufe). */
  /* A2513 (B3014, TL #41360): ein Akkordeon – je laufendem Meilenstein eine Zeile mit offen/fertig, nur einer offen; offen ist, was auf
     dich wartet (eine Frage dazu), sonst der gesuchte bzw. gewählte; läuft nur einer, ist er offen. */
  const u = d.umsetzung;
  if (!u.meilensteine.length) return [el("div", { class: "leer" }, t("pjw_u_leer"))];
  const teile = [], fragen = pwFragenIn(d, 3);
  teile.push(...fragen.filter(f => !f.bogen || !u.meilensteine.some(m => m.bogen === f.bogen)).map(pwFrage));
  const ums = (zustand.start?.pw_dich_ms || {}).umsetzung || {};                  /* A2705: Wartendes ohne eigene Zeile steht oben */
  teile.push(...Object.keys(ums).filter(b => !u.meilensteine.some(m => String(m.bogen) === b)).flatMap(b => ums[b]).map(x => pwEntscheidung(d, x)));
  const liste = [...u.meilensteine].sort((a, b) => b.nr - a.nr || b.bogen - a.bogen);
  const gew = pwUmsGewaehlt(d, liste, fragen);
  const zeilen = liste.map(m => {
    const auf = m.bogen === gew, mFragen = fragen.filter(f => f.bogen === m.bogen), dich = pwDichMs("umsetzung", m.bogen);
    const offen = m.pakete.filter(p => p.status !== "fertig" && !p.geparkt), fertig = m.pakete.filter(p => p.status === "fertig");   /* A2731: Geparkte stehen unter „Zurückgestellt“ */
    const jetzt = offen.filter(p => p.status === "laeuft").length;
    const kopf = el("button", { type: "button", class: "pjw-ums-kopf", "aria-expanded": auf ? "true" : "false",
      onclick: () => { zustand.pwUms = auf ? 0 : m.bogen; zustand.pwGesucht = null; pwStand = null; zeige("projektweg", true); } },
      el("span", { class: "pjw-nr" }, pwM(m)), el("b", {}, m.titel),
      (d.laufende || []).some(x => x.bogen === m.bogen) ? el("span", { class: "pjw-laufend sehrleise" }, t("pjw_laufend")) : null,
      dich.length ? pwStatus(t("pjw_wartet_dich_n", { n: dich.length }), "dran") : null,   /* A2705: aus pw_dich_ms – Summe = Schrittzeile */
      mFragen.length ? pwStatus(mFragen.length === 1 ? t("pjw_frage1") : t("pjw_fragen", { n: mFragen.length }), "dran") : null,
      el("span", { class: "sehrleise pjw-ums-zahl" }, t("pjw_u_offen_fertig", { o: m.offen ?? offen.length, f: m.fertig })),
      el("span", { class: "pjw-pfeil sehrleise" }, auf ? "▾" : "▸"));
    if (!auf) return el("section", { class: "pjw-ums", "data-bogen": m.bogen }, kopf);
    return el("section", { class: "pjw-ums auf", "data-bogen": m.bogen }, kopf, el("div", { class: "pjw-ums-inhalt" },
      m.pakete.length ? el("div", { class: "pjw-balken" }, el("span", { style: `width:${Math.round(m.fertig / m.pakete.length * 100)}%` })) : null,   /* TH156 F12 Regel 4: Leeres bleibt leer */
      offen.length ? el("div", { class: "pjw-werte" }, el("span", {}, el("b", {}, jetzt), " ", pwN("pjw_laeuft_jetzt", jetzt)),
        el("span", {}, el("b", {}, offen.length - jetzt), " ", t("pjw_noch_offen"))) : null,
      ...dich.map(x => pwEntscheidung(d, x)),
      ...mFragen.map(pwFrage),
      offen.length ? pwThemenBaum(d, offen) : null,                                                    /* A2733: M › TH › A aufklappbar */
      fertig.length ? el("details", { class: "pjw-fertig", open: fertig.some(p => p.id === zustand.pwGesucht) ? true : null },
        el("summary", {}, pwN("pjw_fertige_pakete", fertig.length)), pwStufen(fertig, true)) : null,
      pwMsVerwerfen(m)));                                                                               /* A2569 (7) */
  });
  /* A2731: Eingang ohne Meilenstein als eigene Zeile – zugeklappt mit Zahl, aufgeklappt die Pakete */
  if ((u.ohne_ms || []).length) zeilen.push(el("details", { class: "pjw-ums pjw-ohne-ms" },
    el("summary", { class: "pjw-ums-kopf" }, el("span", { class: "pjw-nr" }, "–"), el("b", {}, t("pjw_ohne_ms")),
      el("span", { class: "sehrleise pjw-ums-zahl" }, pwPakete(u.ohne_ms.length))), el("div", { class: "pjw-ums-inhalt" }, pwStufen(u.ohne_ms, true))));
  teile.push(el("div", { class: "pjw-liste pjw-ums-liste" }, zeilen));
  teile.push(el("div", { class: "pjw-werte" }, el("a", { href: "#start", onclick: e => { e.preventDefault(); zeige("start"); } }, t("pjw_lagebild"))));
  return teile.filter(Boolean);
}
/* A2731 (Marcel F5568): „Zurückgestellt“ als leise Gruppe im Schritt – je Eintrag M › TH › A, Grund, wer und wann, „Fortsetzen“ (der
   vorhandene Weg: Paket wieder aufnehmen); die Zahl steht auch in der Schrittzeile. */
const pwZurueckFein = d => d.fein.delta.filter(x => x.wartet);            /* A2118: zurückgestellte Plan-Entwürfe */
const pwZurueckN = (d, s) => ((d.zurueck || {})[s] || []).length + (s === "fein" ? pwZurueckFein(d).length : 0);
const pwZurueckZahl = (d, s) => pwZurueckN(d, s) ? " · " + t("pjw_zurueck_n", { n: pwZurueckN(d, s) }) : "";   /* bei 0 nichts */
function pwZurueck(d, s) {
  const liste = (d.zurueck || {})[s] || [], karten = s === "fein" ? pwZurueckFein(d).map(x => pwDeltaKarte(x, false, false)) : [];
  if (!liste.length && !karten.length) return null;
  const offenFenster = z => d.fein.meilensteine.some(m => m.pakete.some(p => p.id === z.id)) ? pwOeffne({ art: "paket", id: z.id }) : aufgabeDialog(z.id);
  const zeile = z => el("div", { class: "pjw-zg-zeile" + (z.art === "aufgabe" && z.id === zustand.pwGesucht ? " gesucht" : ""), "data-ding": (z.art === "aufgabe" ? "A" : "") + z.id },
    el("div", {}, el("span", { class: "pjw-pfad sehrleise" }, z.bezug || kennung("A", z.id)), " ",
      z.art === "aufgabe" ? el("a", { class: "verweis", onclick: () => offenFenster(z) }, z.titel) : el("span", {}, z.titel)),   /* Klick: Paket-Fenster (dort auch „Fortsetzen“) */
    el("div", { class: "leise" }, [z.grund || t("pjw_zurueck_ohne_grund"), [z.von, z.zeit_utc ? datumKurz(z.zeit_utc.slice(0, 10)) : null].filter(Boolean).join(", ")].filter(Boolean).join(" · ")),
    API ? null : el("button", { class: "klein-knopf", type: "button", onclick: () => z.art === "bogen"
      ? pwTun("/api/plan/parken", { bogen: z.id, an: false }, t("pjw_zurueck_ok_ms", { m: z.bezug }))
      : pwTun("/api/plan/parken", { aufgabe: z.id, an: false }, t("egr_fortsetzen_ok", { a: z.id })) }, t("egr_fortsetzen")));
  const auf = liste.some(z => z.art === "aufgabe" && z.id === zustand.pwGesucht);       /* gesucht: Gruppe offen */
  return el("details", { class: "pjw-wartet pjw-zurueckgestellt", "data-schritt": s, open: auf ? true : null }, el("summary", {}, t("pjw_zurueck_titel", { n: liste.length + karten.length })),
    ...liste.map(zeile), ...karten);
}
/* A2733 (Mockup D3675): im laufenden Meilenstein je Thema eine aufklappbare Zeile mit seinen offenen Paketen; Pakete ohne Thema unter
   „ohne Thema“. Offen ist das Thema mit dem gesuchten Paket, sonst – gibt es nur eines – dieses. */
function pwThemenBaum(d, offen) {
  const je = new Map();
  for (const p of offen) { const th = (p.themen || [])[0] ?? null; if (!je.has(th)) je.set(th, []); je.get(th).push(p); }
  const gruppen = [...je.entries()].sort((a, b) => (a[0] == null) - (b[0] == null) || (a[0] ?? 0) - (b[0] ?? 0));
  return el("div", { class: "pjw-th-baum" }, gruppen.map(([th, liste]) => {
    const laeuft = liste.filter(p => p.status === "laeuft").length;
    const auf = gruppen.length === 1 || liste.some(p => p.id === zustand.pwGesucht);
    return el("details", { class: "pjw-th-gruppe", "data-thema": th ?? "", open: auf ? true : null },
      el("summary", {}, th != null ? el("span", { class: "pjw-nr" }, kennung("TH", th)) : null, el("b", {}, th != null ? pwThemaName(d, th) : t("pjw_ohne_thema")),
        el("span", { class: "sehrleise pjw-ums-zahl" }, laeuft ? pwN("pjw_laeuft_jetzt", laeuft) + " · " + pwPakete(liste.length) : pwPakete(liste.length))),
      pwStufen(liste, true));
  }));
}
/* A2088: Vorbehalte und Gründe {art, n} bzw. {art: "pruefer", text} in Worten – auch für Planung › Meilensteine */
const pwVorbehalt = v => v.art === "pruefer" ? v.text : t("pjw_vb_" + v.art + (v.n === 1 ? "1" : ""), { n: v.n, z: v.zweig || "main" });
/* A2894 (Marcel 12.12.: M27 per Fehlklick abgenommen): vor dem Abnehmen eine Rückfrage – Titel, was danach geschieht, Abnehmen / Abbrechen */
const pwAbnahmeDanach = x => t(x.veroeffentlichen ? "pjw_abnehmen_danach_ver" : "pjw_abnehmen_danach");
const pwAbnehmenFrage = (x, tun) => async () => { if (await rueckfrage(t("pjw_abnehmen_frage", { m: pwM(x), x: x.titel }) + "\n" + pwAbnahmeDanach(x), { ja: t("pjw_abnehmen") })) tun(); };
const pwTrotzdem = (x, liste, tun) => async () => { if (await rueckfrage(t("pjw_trotzdem_frage_m", { m: pwM(x), x: x.titel }) + "\n" + pwAbnahmeDanach(x) + "\n\n" + liste.map(v => "– " + v).join("\n"), { ja: t("pjw_abnehmen") })) tun(); };   /* A2146 */
/* A2088 (Lead #32824): was beim Abnehmen dagegen spricht – auf Projektweg und Planung gleich. null: gerade geht es nicht. */
const pwDagegen = (lage, zaehlt, vorbehalte, alt) => ["laeuft", "bericht", "auslieferung"].includes(lage) ? null
  : [...(zaehlt ? [t("pjw_l_" + lage)] : []), ...(alt ? [t("pjw_a_alt_" + alt)] : []), ...(vorbehalte || []).map(pwVorbehalt)];
function pwUrteil(x, name, p, text) {
  /* A2721 (TH179 F6 Punkt 8, TH156 Regel 1): an der Karte nur das Wort – „TH… erfüllt“ – und beim nicht prüfbaren der Grund in Klartext;
     Beleg-Satz des Prüfers, Commits und Dateien stehen im Abschlussbericht. Nur der Text zu „Fertig, wenn“ bleibt auf Klick. */
  const z = x.zustand || (x.erfuellt ? "erfuellt" : "nicht_erfuellt");
  const grund = z === "nicht_pruefbar" ? (x.gruende || []).map(pwVorbehalt).join(" · ") : "";
  const kopf = [el("b", {}, t("pjw_z_" + z, { x: name })), grund ? " – " + grund : null];
  if (!text) return el("span", {}, kopf);
  return el("details", { class: "pjw-beleg" }, el("summary", {}, kopf), el("div", { class: "pjw-beleg-paket pjw-zielsatz" }, text));
}
function pwAbschlussKarte(x, einzig, haupt) {
  /* A2082 (B2938): x.lage kommt vom Server (abschlusslage.lage). Dran ist der Mensch nur, wenn x.bei_dir – sonst steht neutral da,
     was fehlt und dass der Lead es klärt; die Knöpfe bleiben, als normale Knöpfe. */
  /* A2064: Abnehmen nur mit Prüfliste – Gesamttest ✓ (oder keiner eingestellt), jedes Thema erfüllt, Prüfer ohne Fehler,
     Abschlussbericht da. Sonst steht da, was noch fehlt; Nacharbeit geht immer. */
  const p = x.pruefung, test = (p && p.test) || {};
  const zeile = (ok, text) => el("div", {}, el("span", { class: ok === null ? "leise" : ok ? "pjw-ok" : x.bei_dir ? "pjw-nein" : "leise" }, ok === null ? "–" : ok ? "✓" : "○"), el("span", {}, text));   /* A2082: Farbe nur, wenn der Mensch dran ist (TH156 Regel 4) */
  const testOk = !!p && (!test.befehl || test.rc === 0), abnehmbar = x.lage === "abnehmbar";
  const karte = el("div", { class: "pjw-karte pjw-ab-karte", "data-bogen": x.bogen, "data-lage": x.lage },
    el("div", { class: "pjw-kopf" }, el("h3", {}, `${pwM(x)} ${x.titel}`), x.bei_dir ? pwStatus(t("pjw_wartet_dich"), "dran") : pwStatus(pwLage(x), "umbruch")));
  const ja = x.bei_dir ? zeile(false, t("pjw_dein_ja")) : null;
  if (!p) karte.append(el("div", { class: "pjw-pruefung" }, zeile(false, x.pruefung_laeuft ? t("pjw_a_laeuft") : t("pjw_a_ohne")), ja));
  else {
    karte.append(el("div", { class: "pjw-pruefung" },
      p.vorbehalte.some(v => v.art === "kein_gesamttest") ? null : zeile(test.befehl ? testOk : null, !test.befehl ? t("pjw_test_kein") : test.rc === 0 ? pwN("pjw_test_gruen", x.pakete, { l: test.lauf }) : t("pjw_test_rot", { l: test.lauf })),
      ...p.themen.map(th => zeile(th.erfuellt, pwUrteil(th, th.thema, p))),
      p.ziel ? zeile(p.ziel.erfuellt, pwUrteil(p.ziel, t(p.zielsatz?.[0] === "ziel" ? "pjw_ziel" : "pjw_ziel_fertig"), p, p.zielsatz?.[1])) : null,   /* A2098: „fertig, wenn“ wie ein Thema, sein Text auf Klick */
      p.fehler ? zeile(false, t("pjw_a_pruefer_fehler_z", { x: p.gruende.map(g => t("pjw_ax_" + g.art, g.x)).join(" · ") })) : null, ja));
  }
  /* A2709 (B3041 Punkt 2): ist der Mensch nicht dran, steht nur eine Zeile Klartext „wartet auf … – für dich nichts zu tun“; Vorführung,
     Vorbehalte, Hinweis und Knöpfe liegen hinter „Trotzdem selbst entscheiden ›“ – verboten wird nichts, aber nichts sieht nach Handeln aus */
  const mehr = [];
  if (p && p.vorfuehrung.length) mehr.push(el("div", { class: "pjw-wie" }, el("span", { class: "pjw-lbl" }, t("pjw_vorfuehrung")), el("ol", {}, p.vorfuehrung.map(s => el("li", {}, s)))));
  if (x.bericht) karte.append(el("div", { class: "pjw-werte" }, el("a", { href: "#", onclick: e => { e.preventDefault(); dokumentDialog(x.bericht); } }, t("pjw_bericht"))));
  /* A2088: Vorbehalte über dem Knopf; gibt es welche, heißt er „Trotz Vorbehalt abnehmen“ und fragt nach. Verboten wird es nicht. */
  const vorbehalte = p ? p.vorbehalte.map(pwVorbehalt) : [], unpruefbar = x.lage === "nicht_pruefbar";
  if (p && p.alt) mehr.push(el("div", { class: "leise pjw-a-alt" }, t("pjw_a_alt_" + p.alt)));
  if (vorbehalte.length) mehr.push(el("div", { class: "pjw-vorbehalte" + (x.bei_dir ? "" : " ruhig") }, el("div", { class: "pjw-lbl" }, t("pjw_vorbehalte")), el("ul", {}, vorbehalte.map(v => el("li", {}, v)))));
  const fertig = () => { if (x.bei_dir || abnehmbar) karte.append(...mehr);
    else { karte.append(el("div", { class: "pjw-a-lage pjw-a-wartet" }, t("pjw_lw_" + x.lage, { x: pwPaketListe(x) })));
      if (mehr.length) karte.append(el("details", { class: "pjw-wartet pjw-selbst" }, el("summary", {}, t("pjw_selbst")), ...mehr)); }
    return karte; };
  if (!darfFreigeben()) { if (x.bei_dir && x.bereit && !x.frei) mehr.push(nurAdminOnline("div")); return fertig(); }   /* A2224: statt des Knopfs */
  const abnehmen = () => pwTun("/api/meilenstein/freigeben", { bogen: x.bogen, art: "abschluss" }, t("pjw_ok_abgenommen"));
  const fragen = pwDagegen(x.lage, x.lage_zaehlt, p?.vorbehalte, p?.alt) || [];
  /* Die Handlung dieser Karte: abnehmen (Prüfliste vollständig) – oder die Prüfung nachholen (A2064, TL #32217: Meilensteine,
     die vor A2029 bereit wurden, bekommen sie nie von selbst). Hauptknopf nur auf der ersten Karte (eine Hauptaktion je Ansicht). */
  const handlung = abnehmbar && !fragen.length ? pwKnopf(t("pjw_abnehmen_m"), pwAbnehmenFrage(x, abnehmen), true)   /* A2683, A2894 */
    : abnehmbar ? pwKnopf(t("pjw_trotzdem"), pwTrotzdem(x, fragen, abnehmen), true)   /* abnehmbar heißt: du bist dran (abschlusslage.bei_mensch) */
    : !API && (!p || p.fehler) && !x.pruefung_laeuft && x.lage !== "auslieferung" ? pwKnopf(   /* A2224: die Prüfung nachholen bleibt am PC */t(p ? "pjw_a_erneut" : "pjw_a_starten"),       // A2072: nach einem Fehler erneut
        () => pwTun("/api/projektweg/pruefung-starten", { bogen: x.bogen }, t("pjw_ok_pruefung")), haupt && x.bei_dir) : null;
  const lage = abnehmbar || !x.bei_dir ? "" : (!p ? (API && !x.pruefung_laeuft ? t("pjw_a_ohne_lang_online") : "")   /* A2224: die Prüfung startet nur am PC; A2573: am PC sagt es der Knopf */
    : x.lage === "grenze" ? t("pjw_ll_grenze")                                                      /* A2681: vorgemerkt, die AMW startet sie selbst neu */
    : p.fehler ? "" : x.lage === "nicht_erfuellt" ? t("pjw_a_nicht_erfuellt") : unpruefbar ? t("pjw_ll_nicht_pruefbar_du") : t("pjw_bericht_kommt"));
  if (lage) mehr.unshift(el("div", { class: "leise pjw-a-lage" }, lage));   /* A2573: bei einem Prüfungsfehler kein Satz – Zeile und Knöpfe sagen es */
  const trotzdem = !abnehmbar && x.lage_zaehlt && fragen.length && x.bericht ? pwKnopf(t("pjw_trotzdem"), pwTrotzdem(x, fragen, abnehmen), true) : null;   /* verboten ist es nicht; A2709: ohne dich hinter „Trotzdem selbst entscheiden ›“ (B3037: Entscheidung gefüllt) */
  einzig = einzig && x.bei_dir && !(abnehmbar && (fragen.length || !test.befehl));   /* A2088: Vorbehalt und „kein Gesamttest“ stehen über dem Knopf */                                       /* oben steht nur, was der Mensch tun soll */
  if (handlung && einzig) pwHaupt = handlung;
  const id = "pjw-hw-" + x.bogen;
  mehr.push(pwHinweisFeld(t("pjw_nacharbeit_ph"), id),
    pwHandlungen(handlung && !einzig ? handlung : null, pwKnopf(t("pjw_nacharbeit"), () => { const h = pwHinweisText(id); if (!h) { toast(t("pjw_text_fehlt"), true); return; }
      pwTun("/api/meilenstein/nacharbeit", { bogen: x.bogen, hinweis: h }, t("pjw_ok_nacharbeit")); }), trotzdem));
  return fertig();
}
function pwAbschluss(d) {
  return pwAbschlussListe(d);                     /* A2679: das Abschluss-Ja ist die Freigabe – kein zweiter Knopf „Abnehmen“ mehr */
}
/* A2679: nach dem Abschluss-Ja eine Zeile als Wert – „veröffentlicht 1.2xx“ (oder dass es gleich geschieht bzw. nicht ging) */
function pwVeroeffentlicht(x) {
  const v = x && x.veroeffentlicht;
  if (!v || v.ohne_ziel) return null;
  return el("div", { class: "leise pjw-a-veroeffentlicht", "data-bogen": x.bogen },
    v.version ? t("pjw_veroeffentlicht", { v: v.version }) : v.fehler ? t("pjw_veroeffentlicht_fehler") : t("pjw_veroeffentlicht_gleich"));
}
function pwAbschlussListe(d) {
  /* A2064 (Marcel 24.11.): alle Meilensteine, die auf die Abnahme warten, als Liste – nicht nur einer. */
  const a = d.abschluss;
  const warten = a.filter(x => x.bereit && !x.frei).sort((x, y) => (y.bei_dir - x.bei_dir) || (y.bogen - x.bogen));   /* A2082: zuerst, was der Mensch tun kann */
  const laufend = (d.laufende || []).filter(x => x.ruht).map(x => el("div", { class: "leise pjw-a-laufend", "data-bogen": x.bogen }, t("pjw_a_laufend_z", { m: pwM(x), x: x.titel })));
  const ab = pwAbgenommen(d);                                                /* A2894 */
  if (!warten.length) {
    const z = a.filter(x => x.frei).at(-1);
    if (z) return [el("div", { class: "leise pjw-a-zuletzt" }, t("pjw_a_keiner_z", { m: pwM(z), x: z.titel })), pwVeroeffentlicht(z), ...laufend, ab].filter(Boolean);   /* Inhalt, nicht „leer“: sonst zeigte der offene Schritt nur „So läuft …“ */
    return [...laufend, ab].filter(Boolean);                                 /* A2573: Leeres bleibt leer */
  }
  return [...warten.map((x, i) => pwAbschlussKarte(x, warten.length === 1, i === 0)), ...laufend, ab].filter(Boolean);
}
/* A2894: die abgenommenen (fertigen) Meilensteine, zugeklappt; je Zeile „Abnahme zurücknehmen“ – nur der Mensch am PC, mit Grund.
   Der Meilenstein läuft danach wieder; eine schon erfolgte Veröffentlichung bleibt (steht in der Rückfrage). */
function pwAbgenommen(d) {
  const fertig = (d.grob?.alle || []).filter(m => m.status === "fertig");
  if (!fertig.length) return null;
  const zurueck = m => API ? null : el("button", { type: "button", class: "klein-knopf pjw-zuruecknehmen", onclick: async e => { e.stopPropagation();
    const grund = await rueckfrage(t("pjw_zuruecknehmen_frage", { m: pwM(m), x: m.titel }), { ja: t("pjw_zuruecknehmen"), eingabe: t("pjw_zuruecknehmen_ph") });
    if (grund) pwTun("/api/projektweg/abnahme-zuruecknehmen", { bogen: m.bogen, grund }, t("pjw_ok_zurueckgenommen")); } }, t("pjw_zuruecknehmen"));
  return el("details", { class: "pjw-abgenommen" }, el("summary", {}, pwN("pjw_abgenommen_liste", fertig.length)),
    pwListe(fertig.map(m => ({ nr: pwM(m), titel: API ? m.titel : [m.titel, el("div", { class: "pjw-ab-zurueck" }, zurueck(m))],   /* unter dem Titel: am Handy kein abgeschnittener Knopf */
      attr: { "data-bogen": m.bogen } }))));
}
function pwAuftragMehr(p) {
  /* A2075: der Anfang steht da, „mehr“ holt den ganzen Auftrag (wie der Aufgaben-Dialog, auch online für offene Pakete). */
  const text = el("span", { class: "pjw-auftrag" }, p.auftrag + " … ");
  text.append(el("button", { class: "klein-knopf pjw-mehr", type: "button", onclick: async () => {
    try { const a = await holen(`/api/aufgabe?id=${p.id}`); text.replaceChildren(a.auftrag ?? a.aufgabe?.auftrag ?? p.auftrag); }
    catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("pjw_mehr")));
  return text;
}
function pwOeffne(was) { zustand.pwFenster = was; pwFensterZeichnen(); }
/* Grund ohne Freigeben-Knopf in einem Satz – Themen-Seite und Projektweg (A2345) zeigen dieselben Texte */
/* A2351 (W2527): Status eines Themas als Wort – „wartet auf Ja: Lead“ nennt, wessen Ja vor dem Menschen fehlt (kein Knopf bis dahin) */
function thStatus(z) {
  return z.status === "ja" ? t("th2_ja", { x: (z.ja_warten || []).map(r => r === "co" ? t("co_entwickler") : "Lead").join(", ") }) : t("th2_" + z.status);
}
function thLiest(g) { return t("th2_gegenlesen", { z: new Date(g.seit_utc).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit" }) }); }
function thEinw(e) {
  return e.an_dich ? t("th2_einwaende_an_dich", { n: e.anzahl })                                           /* TH163 F4 (c) */
    : e.anzahl === 1 ? t("th2_einwand_offen1") : t("th2_einwaende_offen", { n: e.anzahl });                 /* A2305 */
}
/* A2519 (TH156 Regel 12): im stillen Neubau bleibt das sichtbare Fenster stehen (lsAbgleich lässt es aus) – getauscht wird es nur,
   wenn es sich geändert hat und niemand darin tippt; „hinten“ (Verlauf, Zeitplan …) lädt nicht im Takt neu. */
function pwFensterZeichnen() {
  const alt = document.getElementById("pjw-fenster"), w = zustand.pwFenster;
  if (lsTausch && alt && w?.art === "hinten" && alt.querySelector(`.pjw-hinten-inhalt[data-was="${w.was}"]`)) return;
  const neu = pwFensterBauen();
  if (lsTausch && alt && neu && (alt.isEqualNode(neu) || lsBearbeitet(alt))) return;
  alt?.remove();
  if (neu) (lsTausch ? lsTausch.echt : $("#inhalt")).append(neu);
}
function pwFensterBauen() {
  const w = zustand.pwFenster, d = zustand.pwDaten; if (!w || !d || zustand.sicht !== "projektweg") return null;
  let titel = "", felder = [], hinweis = null, parkKnopf = null, pfad = null;
  const grobOffen = darfFreigeben() && d.grob.fassungen.length && !d.grob.angenommen && !d.grob.laeuft;
  if (w.art === "thema") {
    const x = d.konzept.themen.find(y => y.id === w.id) || { id: w.id, name: "" };
    const f = d.grob.fassungen.find(y => y.fassung === (zustand.pwFassung ?? d.grob.angenommen?.fassung)) || d.grob.fassungen.at(-1);
    titel = `${kennung("TH", x.id)} ${x.name}`;
    felder = [[t("pjw_text"), x.text ? el("div", { class: "pjw-thementext" }, x.text) : "–"], ...(x.fassung ? [[t("pjw_fassung_k"), t("pjw_fassung", { n: x.fassung })]] : []), [t("pjw_status"), x.status ? pwThemaLage(x).text : "–"], [t("pjw_meilensteine"), f ? f.meilensteine.filter(m => (m.themen || []).includes(x.id)).map(m => `${m.schluessel} ${m.titel}`).join(" · ") || "–" : "–"]];
    if (grobOffen) hinweis = { plan: "grob", zu: `TH${x.id}` };
  } else if (w.art === "ms") {
    const f = d.grob.fassungen.find(y => y.fassung === w.fassung) || d.grob.fassungen.at(-1), m = f.meilensteine.find(y => y.schluessel === w.id);
    if (!m) return;
    titel = `${m.schluessel} ${m.titel}`;
    felder = [[t("pjw_ziel"), m.ziel || "–"], [t("pjw_fertig_wenn_k"), m.fertig_wenn || "–"], [t("pjw_themen"), (m.themen || []).map(n => `${kennung("TH", n)} ${pwThemaName(d, n)}`).join(" · ") || "–"],
      [t("pjw_reihenfolge"), [(m.nach || []).length ? t("pjw_nach", { x: m.nach.join(", ") }) : t("pjw_ohne_vorgaenger"), (m.gleichzeitig || []).length ? t("pjw_gleichzeitig", { x: m.gleichzeitig.join(", ") }) : null].filter(Boolean).join(" · ")],
      [t("pjw_aufwand"), [m.aufwand, m.tage ? (m.tage === 1 ? t("pjw_tag1") : t("pjw_tage", { n: m.tage })) : null].filter(Boolean).join(" · ") || "–"],
      [t("pjw_kosten"), typeof m.usd === "number" ? `≈ ${m.usd.toFixed(2)} $` : "–"]];
    if (grobOffen && w.fassung === d.grob.fassungen.at(-1).fassung) hinweis = { plan: "grob", zu: m.schluessel };
  } else if (w.art === "paket") {
    const ms = d.fein.meilensteine.find(y => y.pakete.some(p => p.id === w.id)), p = ms?.pakete.find(y => y.id === w.id);
    if (!p) return;
    const titelVon = id => { const q = ms.pakete.find(y => y.id === id); return q ? q.titel : kennung("A", id); };
    titel = p.titel; pfad = p.bezug;                                     /* A2705 (6): M › TH › A im Kopf */
    felder = [[t("pjw_status"), t("pjw_p_" + (["laeuft", "fertig", "blockiert", "wartet"].includes(p.status) ? p.status : "offen"))], [t("pjw_wer"), p.wer],
      [t("pjw_modell"), [p.modell, p.effort].filter(Boolean).join(" · ") || "–"], [t("pjw_groesse"), p.groesse || "–"], [t("pjw_dateien"), p.dateibereich || "–"],
      [t("pjw_abnahme"), p.pruefbefehl || "–"], [t("pjw_nach_k"), p.nach.length ? p.nach.map(titelVon).join(" · ") : "–"], [t("pjw_auftrag"), p.auftrag_mehr ? pwAuftragMehr(p) : p.auftrag || "–"]];
    if (darfFreigeben() && !ms.frei && !ms.laeuft) hinweis = { bogen: ms.bogen, zu: `A${p.id}` };
    if (!["fertig", "verworfen"].includes(p.status)) parkKnopf = egParkKnopf(p, p.geparkt);          /* A2436 */
  }
  else if (w.art === "bogen") {                                          /* A2520 (3, TL #41445): der Meilenstein als Ganzes – Ziel, Themen, Pakete, Stand */
    const alle = [...d.umsetzung.meilensteine, ...d.fein.meilensteine, ...(d.fein.ohne_plan || []), ...(d.grob.alle || []).map(y => ({ ...y, pakete: [] }))], m = alle.find(y => y.bogen === w.id);
    if (!m) return;
    const g = d.grob.fassungen.find(y => y.fassung === d.grob.angenommen?.fassung)?.meilensteine.find(y => y.schluessel === `M${m.nr}`);
    const pakete = m.pakete || [], fertig = pakete.filter(p => p.status === "fertig").length, offen = pakete.filter(p => !["fertig", "verworfen"].includes(p.status)).length;
    titel = `${pwM(m)} ${m.titel}`;
    felder = [[t("pjw_ziel"), m.ziel || g?.ziel || "–"], [t("pjw_fertig_wenn_k"), m.abnahme || g?.fertig_wenn || "–"],
      [t("pjw_themen"), (d.ms_themen?.[m.bogen] || g?.themen || []).map(n =>`${kennung("TH", n)} ${pwThemaName(d, n)}`).join(" · ") || "–"],
      [t("pjw_pakete_k"), pakete.length ? t("pjw_u_offen_fertig", { o: offen, f: fertig }) : "–"], [t("pjw_status"), pwMsStand(m)]];
  }
  else if (w.art === "lauf") {                                           /* A2078: Modell, Dauer, Kosten nur hier */
    const l = d.laeufe.find(y => y.lauf === w.id); if (!l) return;
    const min = s => `${Math.max(0, Math.round((s || 0) / 60))} min`;
    titel = pwLaufTitel(l);
    felder = [[t("pjw_wer"), pwLaufWer(l) || "–"], [t("pjw_lauf_was"), l.was || "–"], [t("pjw_modell"), l.modell || "–"],
      [t("pjw_lauf_dauer"), l.dauer_s ? `${min(l.seit_s)} / ≈ ${min(l.dauer_s)}` : min(l.seit_s)], [t("pjw_kosten"), typeof l.usd === "number" ? `${l.usd.toFixed(2)} $` : "–"]];
  }
  else if (w.art === "hinten") {                                         /* A2408: was früher Reiter oder Menü war, öffnet hier */
    titel = t("pjw_h_" + w.was);
    const platz = el("div", { class: "pjw-hinten-inhalt", "data-was": w.was }, el("div", { class: "sehrleise" }, t("pjw_laedt")));
    felder = null; hinweis = null; zustand.pwHintenPlatz = platz;
    pwHintenLaden(w.was, d).then(x => { platz.replaceChildren(...[].concat(x).filter(Boolean)); })
      .catch(e => platz.replaceChildren(el("div", { class: "leer" }, t("fehler", { x: e.message || e }))));
    felder = [[null, platz]];
  }
  else if (w.art === "dpaket") {                                         /* A2065: Paket eines Entwurfs – das Technische nur hier */
    const x = d.fein.delta.find(y => y.thema === w.thema), k = x?.karten.find(y => y.schluessel === w.id);
    if (!k) return;
    titel = k.titel;
    felder = [[t("pjw_wer"), k.wer], [t("pjw_groesse"), k.groesse || "–"], [t("pjw_ziel_ms"), pwZielText(k.ziel)],
      [t("pjw_nach_k"), k.nach.length ? k.nach.join(", ") : "–"], [t("pjw_auftrag"), k.auftrag || "–"], [t("pjw_abnahme"), k.abnahme || "–"],
      [t("pjw_dateien"), k.bereiche || "–"], [t("pjw_warum_fenster"), k.grund || "–"]];
  }
  const zu = () => { zustand.pwFenster = null; document.getElementById("pjw-fenster")?.remove(); };
  const teile = [el("div", { class: "pjw-kopf" }, el("h3", {}, titel), el("button", { class: "knopf still pjw-zu", type: "button", onclick: zu, "aria-label": t("pjw_schliessen") }, "✕")),
    pfad ? el("div", { class: "pjw-pfad sehrleise" }, pwPfad(pfad)) : null,
    w.art === "hinten" ? felder[0][1] : el("div", { class: "pjw-felder" }, felder.flatMap(([k, v]) => [el("span", {}, k), el("span", {}, v)]))];
  if (w.art === "thema") {
    const x = d.konzept.themen.find(y => y.id === w.id) || {};
    const l = pwThemaLage(x);                                                                   /* A2520 (2): wie an der Zeile – wer dran ist */
    if (x.gegenlesen && x.status !== "arbeit") teile.push(el("div", { class: "th-grund" }, thLiest(x.gegenlesen)));   /* A2345: warum (noch) kein Knopf */
    if (x.einwaende_offen) teile.push(el("div", { class: "th-grund th-einwaende" }, thEinw(x.einwaende_offen)));
    /* A2520 (1, TL #41445): Inhalt, Bearbeiten und Zurück hier im Seitenfenster – kein Sprung auf die alte Themen-Seite */
    const h = API ? [] : x.handlungen || [], offen = zustand.pwThemaTun?.id === x.id ? zustand.pwThemaTun.was : null;
    const umschalten = was => () => { zustand.pwThemaTun = offen === was ? null : { id: x.id, was }; pwFensterZeichnen(); };
    if (offen === "bearbeiten" || offen === "zurueck") {
      const feld = el("textarea", { id: "pjw-th-feld", class: "pjw-hinweis th-feld", rows: offen === "bearbeiten" ? 10 : 3, placeholder: offen === "zurueck" ? t("th2_notiz_ph") : "" });
      if (offen === "bearbeiten") feld.value = x.zur_freigabe?.text ?? x.text ?? "";
      teile.push(feld, pwHandlungen(
        pwKnopf(t(offen === "zurueck" ? "th2_zurueckgeben" : "th2_speichern"), () => { zustand.pwThemaTun = null;
          if (offen === "zurueck") pwTun("/api/thema/zurueck", { thema: x.id, notiz: feld.value }, t("th2_ok_zurueck"));
          else pwTun("/api/thema/bearbeiten", { thema: x.id, text: feld.value, fassung: x.zur_freigabe?.fassung ?? x.fassung }, t("th2_ok_bearbeiten")); }, true),
        el("button", { type: "button", class: "knopf still", onclick: umschalten(offen) }, t("abbrechen"))));
    } else teile.push(pwHandlungen(
      pwThemaFreigebbar(x) ? pwKnopf(t("th2_h_freigeben"), () => pwThemaFreigeben(x), true) : l.knopf ? pwKnopf(l.knopf.textContent, () => l.knopf.click()) : null,   /* A2331; A2408 */
      h.includes("bearbeiten") ? pwKnopf(t("th2_h_bearbeiten"), umschalten("bearbeiten")) : null,
      h.includes("zurueck") ? pwKnopf(t("th2_h_zurueck"), umschalten("zurueck")) : null));
  }
  if (parkKnopf) teile.push(pwHandlungen(parkKnopf));
  if (hinweis) {
    teile.push(el("div", {}, el("label", { class: "pjw-lbl", for: "pjw-erg" }, t("pjw_ergaenzen")), el("textarea", { id: "pjw-erg", class: "pjw-hinweis", placeholder: t("pjw_ergaenzen_ph") })));
    teile.push(pwHandlungen(hinweis.bogen
      ? pwKnopf(t("pjw_mit_hinweis"), () => { const x = pwHinweisText("pjw-erg"); if (!x) return; pwTun("/api/meilenstein/fein-neu", { bogen: hinweis.bogen, hinweis: `${hinweis.zu}: ${x}` }, t("pjw_ok_ueberarbeiten")); }, true)
      : pwKnopf(t("pjw_als_hinweis"), () => { const x = pwHinweisText("pjw-erg"); if (!x) return; pwTun("/api/projektweg/hinweis", { plan: hinweis.plan, zu: hinweis.zu, text: x }, t("pjw_ok_hinweis")); }, true)));
  }
  return el("div", { id: "pjw-fenster" }, el("div", { class: "pjw-schleier", onclick: zu }), el("div", { class: "pjw-fenster" + (w.art === "hinten" ? " pjw-fenster-breit" : ""), role: "dialog" }, ...teile));
}
/* A2078: was läuft, in Worten; wer es ausgelöst hat, mit Rolle. Modell, Dauer und Kosten nur im Seitenfenster. */
const pwLaufTitel = l => t("pjw_lt_" + (["gegenlesen", "grobplaner", "feinplaner", "planer", "abschluss"].includes(l.art) ? l.art : "sonst"),
  { th: l.thema ? kennung("TH", l.thema) : "", f: l.fassung ?? "", z: l.ziel || "" }).trim();
const pwLaufWer = l => l.rolle === "mensch" ? t("du") : l.rolle === "amw" ? "AMW" : l.rolle === "lead" || l.rolle === "co" ? `${l.ausloeser} (${t("pjw_rolle_" + l.rolle)})` : l.ausloeser || "";
function pwLaufZeilen(d, schritt) {
  return d.laeufe.filter(l => l.schritt === schritt).map(l => el("button", { class: "pjw-laeuft", type: "button", onclick: () => pwOeffne({ art: "lauf", id: l.lauf }) },
    el("span", { class: "pjw-puls" }), t("pjw_laeuft_gerade", { x: pwLaufTitel(l) }), pwLaufWer(l) ? el("span", { class: "leise" }, " · " + pwLaufWer(l)) : null));
}
function pwUeberZeichnen(d) {                                            /* A2519: wie das Seitenfenster – still nur bei Änderung tauschen */
  const alt = document.getElementById("pjw-ueber"), neu = pwUeberBauen(d);
  if (lsTausch && alt && neu && alt.isEqualNode(neu)) return;
  alt?.remove();
  if (neu) (lsTausch ? lsTausch.echt : $("#inhalt")).append(neu);
}
function pwUeberBauen(d) {
  const l = d.laeufe.find(x => x.mein && x.lauf !== zustand.pwLaufZu); if (!l) return null;
  const anteil = l.gesamt ? Math.min(1, (l.nr || 0) / l.gesamt) : null, min = s => Math.max(0, Math.round((s || 0) / 60));
  return el("div", { id: "pjw-ueber" }, el("div", { class: "pjw-schleier" }), el("div", { class: "pjw-lauf pjw-lauf-ueber", role: "status" },
    el("div", { class: "pjw-was" }, el("span", { class: "pjw-puls" }), pwLaufTitel(l)),
    l.was ? el("div", {}, l.was) : null,
    anteil !== null ? el("div", { class: "pjw-balken" }, el("span", { style: `width:${Math.round(anteil * 100)}%` })) : null,
    el("div", { class: "pjw-werte" }, pwLaufWer(l) ? el("span", {}, el("b", {}, pwLaufWer(l))) : null,
      el("span", {}, el("b", {}, l.dauer_s ? `${min(l.seit_s)} / ≈ ${min(l.dauer_s)} min` : `${min(l.seit_s)} min`)),
      typeof l.usd === "number" ? el("span", {}, el("b", {}, `${l.usd.toFixed(2)} $`)) : null),
    el("div", { class: "pjw-handlungen" }, pwKnopf(t("pjw_l_hintergrund"), () => { zustand.pwLaufZu = l.lauf; document.getElementById("pjw-ueber")?.remove(); }))));
}
function pwNachsehen(d) {
  clearTimeout(pwTakt);                                   /* solange ein Planer läuft: alle 3 s nachsehen (Fortschritt, Ende) */
  if (d.laeufe.length) pwTakt = setTimeout(() => { if (zustand.sicht === "projektweg") frischZeichnen(); }, 3000);
}
/* A2408 (Marcel 05.12. 08:44/08:47, Mockup D2844; A2383/A2384 aufgegangen): der Projektweg ist EIN Baum – die fünf Schritte
   untereinander, aufklappbar, der wartende offen, mehrere zugleich; keine Leiste, keine Reiter darüber oder in den Schritten.
   Was früher Reiter oder Menü war (Verlauf, Leitbild, Risiken, Versionshinweise, Zeitplan, Reihenfolge, Gesamtplan, Meilensteine),
   steht ganz hinten und öffnet im Seitenfenster. */
const PW_HINTEN = ["verlauf", "leitbild", "risiken", "check", "protokoll", "releases", "zeitplan", "reihenfolge", "gesamtplan"];   /* A2731: Plan-Check und Protokoll */   /* B30: „Meilensteine“ war doppelt zum Grobplan */
function pwEintrag(e) {
  const heute = new Date().toDateString();
  const wann = z => { const x = new Date(z); return x.toLocaleString(gebiet(), x.toDateString() === heute ? { hour: "2-digit", minute: "2-digit" } : { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); };
  const wer = el("span", { class: "pjw-wer" + (e.rolle === "mensch" ? " du" : "") }, e.rolle === "agent" ? e.von : t("pjw_r_" + e.rolle));
  return el("div", { class: "pjw-eintrag" + (e.art === "rueckgabe" ? " rueckgabe" : "") }, el("span", { class: "pjw-z" }, wann(e.zeit)),
    e.lang ? el("details", { class: "pjw-lang" }, el("summary", {}, wer, " ", e.zeile), el("div", { class: "leise" }, e.lang)) : el("span", {}, wer, " ", e.zeile || e.text));
}
async function pwHintenLaden(was, d) {
  if (was === "verlauf") { const x = d.verlauf.slice(-200).reverse(); return x.length ? el("div", { class: "pjw-liste pjw-verlauf-liste" }, x.map(pwEintrag)) : null; }
  if (was === "releases") { const v = await abrufen("/api/versionshinweise"); return vhInhalt(v, !!zustand.vhAufgaben); }
  if (["leitbild", "risiken", "check", "protokoll"].includes(was)) { const p = await abrufen("/api/planung");   /* A2731: Plan-Check und Protokoll wie Leitbild/Risiken */
    return was === "leitbild" ? leitbildAnsicht(p.leitbild) : was === "risiken" ? risikoAnsicht(p) : was === "check" ? checkAnsicht(p) : protokollAnsicht(p); }
  if (was === "gesamtplan") return pwGesamtplan(d);
  const z = await pwZeitplanDaten();
  return was === "reihenfolge" ? pwReihenfolge(d, z) : pwZeitplan(d, z);
}
/* A2596: der Begleiter (A2408 Teil 3, A2520) steht nicht mehr im Projektweg, sondern auf jeder Seite – 21-begleiter.js */
async function sichtProjektweg() {
  /* A2060: erst laden, dann vergleichen – gleiche Daten und gleiche Auswahl zeichnen nicht neu (Scroll und Seitenfenster bleiben) */
  let d; try { d = await holen("/api/projektweg"); } catch (e) { rahmen(t("n_projektweg")).append(el("div", { class: "leer" }, String(e.message || e))); return; }
  if (!zustand.start) await kopfAktualisieren().catch(() => {});                 /* A2389: Abschluss zeigt die Abnahme aus den Startdaten */
  const startNr = pwStartNr(d);
  if (!Array.isArray(zustand.pwAuf) || zustand.pwAufFuer !== projekt) {                /* B28 (e), A2513 (2): offen ist, was auf dich wartet */
    zustand.pwAuf = [startNr]; zustand.pwAufFuer = projekt; zustand.pwUms = null; zustand.pwGesucht = null; }
  if (zustand.pwSicht != null && zustand.pwSicht !== zustand.pwSichtAlt) zustand.pwAuf = [zustand.pwSicht];   /* Sprung (Fragen, Zahl am Menü, alte Adresse): genau dieser Schritt ist offen */
  zustand.pwSichtAlt = zustand.pwSicht;
  const stand = JSON.stringify([d, zustand.start?.pw_dich || {}, zustand.pwAuf, zustand.pwMs, zustand.pwUms, zustand.pwGesucht,
    zustand.pwFassung, zustand.pwLaufZu, zustand.pwVerlaufAlle, sprache, darfFreigeben()]);   /* A2224: andere Rolle online → neu zeichnen */
  if (stand === pwStand && document.querySelector("#inhalt .pjw-seite")) { pwNachsehen(d); return; }
  pwStand = stand;
  const m = rahmen(t("n_projektweg"));
  zustand.pwDaten = d;
  const aeste = d.schritte.map((s, i) => {
    const auf = zustand.pwAuf.includes(i), z = s.zustand === "erledigt" ? "ok" : s.zustand === "dran" ? "jetzt" : "offen";
    const kopf = el("button", { class: `pjw-schritt ${z}-z${auf ? " gewaehlt" : ""}`, type: "button", "data-schritt": s.schritt, "aria-expanded": auf ? "true" : "false",
      onclick: () => { zustand.pwAuf = auf ? [] : [i]; zustand.pwGesucht = null; zeige("projektweg", true); } },   /* A2513 (1): nur ein Schritt offen */
      el("span", { class: "pjw-name" }, el("span", { class: "pjw-zeichen" }, s.zeichen), `${i + 1} · ${t("pjw_s_" + s.schritt)}`),
      el("span", { class: "pjw-wert" }, pwWert(d, i) + pwZurueckZahl(d, s.schritt)),   /* A2731: „· n zurückgestellt“, auch zugeklappt */
      pwDich(s.schritt) ? el("span", { class: "pjw-dich" }, t("pjw_wartet_dich_n", { n: pwDich(s.schritt) }))     /* A2513 (3): Marker – Summe = Zahl am Menü */
        : s.bei_dir ? el("span", { class: "pjw-dich" }, t("pjw_wartet_dich")) : null,
      el("span", { class: "pjw-pfeil sehrleise" }, auf ? "▾" : "▸"));
    if (!auf) return el("section", { class: "pjw-ast", "data-schritt": s.schritt }, kopf);
    pwHaupt = null;
    const inhalt = [].concat([pwKonzept, pwGrob, pwFein, pwUmsetzung, pwAbschluss][i](d)).flat().filter(Boolean);
    const haupt = pwHaupt;                                                   /* der Hauptknopf steht an seiner Stelle – im Schritt */
    /* A2573 (TH156 Regel 4): kein „So läuft dieser Schritt“, kein „noch nicht dran“, kein „Nichts für dich.“ – Leeres bleibt leer */
    const leiste = haupt ? el("div", { class: "pjw-kopf pjw-ast-leiste" }, haupt) : null;
    const alles = [leiste, ...pwLaufZeilen(d, s.schritt), ...inhalt, pwZurueck(d, s.schritt)].filter(Boolean);   /* A2731: leise Gruppe am Ende */
    return el("section", { class: "pjw-ast auf", "data-schritt": s.schritt }, kopf,               /* ohne Inhalt keine leere Fläche (Regel 8) */
      alles.length ? el("div", { class: "pjw-ast-inhalt pjw-ansicht" }, ...alles) : null);
  });
  const hinten = el("div", { class: "pjw-hinten" }, PW_HINTEN.map(w => el("button", { class: "pjw-chip", type: "button", "data-was": w,
    onclick: () => pwOeffne({ art: "hinten", was: w }) }, t("pjw_h_" + w))));
  const suche = el("form", { class: "pjw-suche", onsubmit: e => { e.preventDefault(); pwSuchen(d, e.target.elements.a.value); } },   /* A2513 (5) */
    el("input", { name: "a", type: "search", inputmode: "numeric", placeholder: t("pjw_suche_ph"), "aria-label": t("pjw_suche_ph"),
      value: zustand.pwGesucht ? kennung("A", zustand.pwGesucht) : "" }),
    el("button", { class: "knopf still", type: "submit" }, t("pjw_suche_los")));
  m.append(el("div", { class: "pjw-seite pjw-baum-seite" }, el("div", { class: "pjw-baum" }, suche, ...aeste, hinten)));
  pwUeberZeichnen(d);
  pwFensterZeichnen();
  pwNachsehen(d);
  pwGesuchtZeigen();
}
document.addEventListener("keydown", e => { if (e.key === "Escape" && zustand.pwFenster && zustand.sicht === "projektweg") { zustand.pwFenster = null; document.getElementById("pjw-fenster")?.remove(); } });
/* A2012 (Kleinprobe A2008 D1900 v2, TL #33784): Reiter „Beschlüsse“ des Wissens – Filter Beschlüsse · Regeln · Deine Worte · Notizen,
   links die Liste, rechts der Eintrag (wie Nachrichten: geteilt am PC, am Handy Liste → Eintrag mit „‹ zurück“). Themen stehen im
   Projektweg (#themen bleibt gültig). Nur lesen – außer dem Abgleich mit dem Grund-Regelwerk (wie bisher, je Regel einzeln). */
async function sichtWissen() {
  if (zustand.wissenReiter === "themen") return zeige("themen");             /* alte Adresse: Themen gehören zum Projektweg */
  if (!WISSEN_FILTER.includes(zustand.wissenReiter)) zustand.wissenReiter = "beschluesse";
  const m = rahmen(t("wissen"));
  m.append(wissenReiter("beschluesse"));
  const such = el("input", { placeholder: t("wissen_ph"), value: zustand.wissenQ, style: "width:300px;max-width:100%",
    onkeydown: e => { if (e.key === "Enter") { zustand.wissenQ = e.target.value; zustand.wissenWahl = null; sichtWissen(); } } });
  let d; try { d = await holen("/api/wissen?q=" + encodeURIComponent(refEin(zustand.wissenQ))); } catch (e) { m.append(el("div", { class: "leer" }, String(e))); return; }
  const r = zustand.wissenReiter;
  const anzahl = { beschluesse: d.anzahl?.beschluesse ?? d.beschluesse.length, regeln: d.regeln.length, wortlaut: d.anzahl?.wortlaut ?? d.wortlaut.length,
    notizen: (d.notizen || []).length };
  m.append(el("div", { class: "ws-filter" },
    el("div", { class: "segment ws-seg" }, WISSEN_FILTER.map(k => el("button", { type: "button", class: k === r ? "an" : "", "data-f": k,
      onclick: () => { zustand.wissenReiter = k; zustand.wissenWahl = null; sichtWissen(); } }, t(k, { n: anzahl[k] })))),
    el("div", { class: "rechts" }, such)));
  const gezeigt = { beschluesse: d.beschluesse.length, wortlaut: d.wortlaut.length }[r];
  if (gezeigt && anzahl[r] > gezeigt) m.append(el("p", { class: "sehrleise", style: "font-size:13px;margin:-4px 0 10px" }, t("w_neueste", { n: gezeigt, g: anzahl[r] })));
  const eintraege = wsEintraege(d, r);
  if (!eintraege.length) { if (zustand.wissenQ) m.append(el("div", { class: "leer ws-leer" }, t("nichts_gefunden"))); return; }
  const liste = el("div", { class: "nr-liste ws-liste" }), rechts = el("div", { class: "nr-gespraech ws-eintrag" }),
    raster = el("div", { class: "nr-raster ws-raster" }, liste, rechts);
  /* A2355: Liste, rechte Seite und Raster beim Klick suchen, nicht aus diesem Neubau merken – nach einem stillen Tausch stehen
     alte und neue Zeilen nebeneinander, und beide sollen in die sichtbare Seite zeigen (Regel 10). */
  const zeigen = (x, geklickt) => {
    const ra = $("#inhalt .ws-raster"), li = ra.querySelector(".ws-liste"), re = ra.querySelector(".ws-eintrag");
    zustand.wissenWahl = x.schluessel;
    for (const z of li.children) z.classList.toggle("an", z.dataset.s === x.schluessel);
    re.replaceChildren(el("button", { class: "nr-zurueck", type: "button", onclick: e => {
      zustand.wissenDetail = false; e.currentTarget.closest(".ws-raster")?.classList.remove("detail"); } }, "‹ " + t(r, { n: anzahl[r] })), ...x.inhalt());
    if (geklickt) { zustand.wissenDetail = true; ra.classList.add("detail"); re.scrollTop = 0; }
  };
  liste.append(...eintraege.map(x => el("div", { class: "nr-eintrag ws-zeile", "data-s": x.schluessel, role: "button", tabindex: "0",
    onclick: () => zeigen(x, true), onkeydown: e => { if (e.key === "Enter") zeigen(x, true); } },
    el("div", { class: "nr-kurz ws-titel" }, x.titel), el("div", { class: "sehrleise ws-unter" }, [x.ref, ...x.unter].filter(Boolean).join(" · ")))));
  m.append(raster);
  geteilt(raster)();
  /* Handy: offener Eintrag bleibt offen – „detail“ nach „geteilt“, in derselben Reihenfolge wie beim Klick; sonst wäre die Hülle beim
     stillen Tausch eine andere und das ganze Raster würde ersetzt (A2355; der Abgleich aus A2217 bleibt unverändert) */
  if (ruhig && zustand.wissenDetail) raster.classList.add("detail");
  zeigen(eintraege.find(x => x.schluessel === zustand.wissenWahl) || eintraege[0], false);
}
/* Die Einträge eines Filters: {schluessel, ref, titel, unter: [...], inhalt: () => [Elemente]} – die Liste zeigt Titel und eine Zeile,
   rechts steht alles. Regeln behalten ihre Gruppen (Grund-Regelwerk oben) und den Abgleich als eigenen Eintrag. */
function wsEintraege(d, r) {
  const erste = (x, n = 90) => { const z = String(x || "").split("\n")[0].trim(); return z.length > n ? z.slice(0, n - 1) + "…" : z; };
  const werte = (...w) => el("div", { class: "sehrleise ws-werte" }, w.filter(Boolean).join(" · "));
  if (r === "beschluesse") return d.beschluesse.map(b => ({ schluessel: "B" + b.id, ref: kennung("B", b.id), titel: b.stichwort,
    unter: [zeit(b.zeit_utc), b.status !== "gilt" ? b.status : null],
    inhalt: () => [el("h3", {}, b.stichwort), el("div", { class: "kopfzeile" }, el("span", { class: "ref" }, kennung("B", b.id)),
      el("span", { class: "etikett " + (b.status === "gilt" ? "" : b.status === "unklar" ? "bernstein" : "") }, b.status),
      el("span", { class: "sehrleise" }, `${zeit(b.zeit_utc)} · ${b.quelle}`), postKnopf(`B${b.id}`, `B${b.id} ${b.stichwort}`)),
      el("div", { class: "inhalt ws-text" }, b.regel)] }));
  if (r === "regeln") {
    const karte = x => { const g = x.grund ? (x.grund[sprache] || x.grund.de) : null;
      return [el("h3", {}, (x.ebene === "arbeit" ? "KR" : "PR") + x.nr), el("div", { class: "kopfzeile" },
          g ? el("span", { class: "etikett gr-marke", title: t("gr_marke_h", { n: g.fassung }) }, g.nr) : null,
          el("span", { class: "etikett" }, g ? g.gruppe : x.ebene === "arbeit" ? t("arbeitsregel") : t("projektregel") + (x.teil ? " · " + x.teil : "")),
          g?.angepasst ? el("span", { class: "etikett bernstein", title: t("gr_angepasst_h") }, t("gr_angepasst")) : null,
          el("span", { class: "sehrleise" }, t("stand", { t: zeit(x.stand_utc) }))),
        el("div", { class: "inhalt ws-text" }, x.text),
        g ? el("div", { class: "gr-warum" }, el("b", {}, t(g.erfahrung ? "gr_erfahrung" : "gr_warum") + " "), g.erfahrung || g.warum) : null]; };
    const grund = d.regeln.filter(x => x.grund), eigene = d.regeln.filter(x => !x.grund);
    const aus = [...grund, ...eigene].map(x => { const g = x.grund ? (x.grund[sprache] || x.grund.de) : null;
      return { schluessel: (x.ebene === "arbeit" ? "KR" : "PR") + x.nr, ref: (x.ebene === "arbeit" ? "KR" : "PR") + x.nr, titel: erste(x.text),
        unter: [g ? g.nr : x.ebene === "arbeit" ? t("arbeitsregel") : t("projektregel")], inhalt: () => karte(x) }; });
    const gw = d.grundregeln;
    if (gw && (gw.zahl.fehlt || gw.zahl.aehnlich || gw.zahl.neue_fassung)) aus.push({ schluessel: "abgleich", ref: null, titel: t("gra_titel", { v: gw.vorlage }),
      unter: [t("gra_zahl", { f: gw.zahl.fehlt, a: gw.zahl.aehnlich, d: gw.zahl.drin })], inhalt: () => [el("h3", {}, t("gra_titel", { v: gw.vorlage })),
        el("p", { class: "sehrleise", style: "margin:0" }, t("gra_h")), ...gw.regeln.map(wsAbgleichZeile)] });
    return aus;
  }
  if (r === "wortlaut") return d.wortlaut.map(w => ({ schluessel: "W" + w.id, ref: `W${w.id}`, titel: erste(w.text), unter: [zeit(w.zeit_utc), w.kanal],
    inhalt: () => [el("h3", {}, `W${w.id}`), werte(zeit(w.zeit_utc), w.kanal), el("div", { class: "inhalt ws-text", style: "color:var(--tinte)" }, w.text)] }));
  return (d.notizen || []).map(n => ({ schluessel: "N:" + n.schluessel, ref: null, titel: n.schluessel, unter: [t("stand", { t: zeit(n.geaendert_utc) })],
    inhalt: () => [el("h3", { class: "mono" }, n.schluessel), werte(t("stand", { t: zeit(n.geaendert_utc) })),
      el("div", { class: "inhalt ws-text", style: "white-space:pre-wrap" }, n.wert)] }));
}
/* Abgleich mit dem Grund-Regelwerk: je Regel drin / ähnlich / fehlt / neue Fassung, übernehmen einzeln (wie bisher) */
function wsAbgleichZeile(x) {
  return el("div", { class: "gr-abgleich-zeile " + x.status },
    el("span", { class: "gr-zeichen", title: t("gra_" + (x.status === "neue_fassung" ? "neu_uebernehmen" : x.status)), style: `color:var(${{ drin: "--gruen", aehnlich: "--leise", fehlt: "--bernstein", neue_fassung: "--bernstein" }[x.status]})` },
      { drin: "✓", aehnlich: "≈", fehlt: "–", neue_fassung: "↻" }[x.status]),
    el("span", { class: "etikett gr-nr" }, x.nr), el("span", { class: "gr-titel-text", title: x.text[sprache] || x.text.de }, x.titel[sprache] || x.titel.de),
    x.status === "aehnlich" ? el("span", { class: "sehrleise", title: x.gemeinsam.join(", ") }, t("gra_wie", { r: refZeigen(x.ref) }))
      : x.status === "neue_fassung" ? el("span", { class: "bernstein-text" }, t("gra_neue_fassung", { r: refZeigen(x.ref), f: x.fassung })) : x.ref ? el("span", { class: "sehrleise" }, refZeigen(x.ref)) : null,
    x.status !== "drin" ? el("button", { class: "klein-knopf", type: "button", style: "margin-left:auto", title: x.text[sprache] || x.text.de,
      onclick: async () => { if (!confirm(t("gra_frage", { x: `${x.nr} ${x.titel[sprache] || x.titel.de}` }))) return;
        try { const r = await schicken("/api/regelwerk/uebernehmen", { nr: x.nr }); if (!r.unterwegs) toast(t("gra_ok", { x: x.nr, r: r.regel })); zeige("wissen", true); }
        catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t(x.status === "neue_fassung" ? "gra_neu_uebernehmen" : "gra_uebernehmen")) : null);
}
