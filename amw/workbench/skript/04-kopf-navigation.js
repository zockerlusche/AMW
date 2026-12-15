/* --- Kopf, Navigation ---------------------------------------------------------------------- */
async function kopfAktualisieren() {                    /* A1907: Kopfzeile immer; wer darauf wartet (Startseite, Takt), nur ohne Wechsel */
  const nr = wechselNr;
  await kopfLaden();
  if (nr !== wechselNr) return veraltet();
}
function kopfUngeplant(agenten) {
  /* A2389 (TL #39446): wer läuft, ohne zu sollen – Chat-Agenten nie (im Chat, keine Sitzung erwartet, wie A2385); mit Namen, Klick öffnet den Agenten */
  const x = (agenten || []).filter(a => a.soll !== "an" && a.zustand === "aktiv" && !a.chat && a.arbeitsweise !== "chat");
  const zeichen = (text, titel, tun) => el("span", { class: "signal knopflich", title: titel, onclick: tun }, el("span", { class: "punkt bernstein" }), text);
  if (x.length > 2) return [zeichen(t("s_ungeplant_n", { n: x.length }), x.map(a => a.kennung).join(", "), zurSteuerung)];
  return x.map(a => zeichen(t("s_ungeplant", { name: a.kennung }), t("s_ungeplant_tip"), () => agentDialog(a.kennung)));
}
async function kopfLaden() {
  try {
    const d = await abrufen("/api/start"); zustand.start = d; zustand.startFehler = null;
    versionPruefen(d.version);
    if (!spracheGewaehlt && ["de", "en"].includes(d.sprache_vorgabe) && d.sprache_vorgabe !== sprache) {   /* Vorgabe der Installation */
      spracheGewaehlt = true; sprache = d.sprache_vorgabe; feste_texte(); if (zustand.sicht) zeige(zustand.sicht, true); }   /* A1907: neu zeichnen, kein Wechsel */
    const wv = d.online?.web_version;
    $("#version").textContent = d.version ? `v${d.version}` + (wv && wv !== d.version ? ` · Web v${wv}` : "") : "";
    const sp = d.speicher.frei;
    /* A2433 Punkt 4 (B2991): was rechnerweit wirkt, steht in der Kopfleiste neben der Projektauswahl, auf allen Seiten – Pausieren (Pause
       für alles) und Bildschirm; die Notbremse (je Projekt) bleibt im Leitstand-Kopf. Online steuert man nicht. */
    /* A2989 (Marcel 13.12. 19:27: „es gibt kein Button/Schalter wo ich Pause deaktivieren kann“): „Pausieren“ ist der Schalter der Pause
       dieses Projekts – steht sie, heißt er „Pause aus“ (/api/pause aus, auch mit ihrem Halt); bei Ausfall oder Fehlserie (gelten für den PC)
       „Weiter“ (waechter.weiter, Grund im Tooltip; TL #48773). Ein Knopf, je nach Lage beschriftet. */
    const pa = d.pause;
    $("#kopf-knoepfe").replaceChildren(...(API ? [] : [
      el("button", { type: "button", class: "kopf-k" + (pa ? " an" : ""), "data-kopf": "pause", title: pa?.lage === "pc" ? pa.grund || "" : t("lst_pause_h"),
        onclick: () => !pa ? pauseDialog() : egTun("/api/pause", pa.lage === "hand" ? { an: false } : { weiter: true }, () => t("egr_pa_aus_ok"), kopfAktualisieren) },
        t(!pa ? "lst_k_pausieren" : pa.lage === "hand" ? "lst_pause_aus" : "lst_pause_weiter")),
      el("button", { type: "button", class: "kopf-k", "data-kopf": "schirm", onclick: () => schirmDialog() }, t(d.schirm?.frei ? "lst_k_schirm_zu" : "lst_k_schirm_frei"))]));
    $("#signale").replaceChildren(...[
      d.online ? (d.online.pc_frisch && !d.online.briefkasten ? null : el("span", { class: "signal" }, el("span", { class: "punkt " + (d.online.pc_frisch ? "gruen" : "bernstein") }),
        t(d.online.pc_frisch ? "s_pc" : "s_pc_weg", { x: seit(d.online.pc_gesehen_utc) }) + (d.online.briefkasten ? " · " + t("s_briefkasten", { n: d.online.briefkasten }) : "")))
        : (() => { const [f, x] = dienstLage(d); return f === "gruen" ? null : el("span", { class: "signal", title: pcHinweis() },
            el("span", { class: "punkt " + f }), t({ gruen: "s_dienst", bernstein: "s_dienst", rot: "s_dienst_stoerung", "": "s_dienst_aus" }[f])); })(),
      /* A2014 (Kleinprobe A2010, D1429): keine zweite Statusleiste – Agenten und Speicher stehen im Leitstand (Ressourcen); hier nur,
         was vom Normalfall abweicht */
      ...kopfUngeplant(d.agenten),
      sp != null && sp < 8 ? el("span", { class: "signal", title: pcHinweis() }, el("span", { class: "punkt bernstein" }), t("s_speicher", { n: Math.round(sp) })) : null,
      /* Steuern geschieht in der Steuerung (Leitstand, unter den Agenten); hier steht nur, was vom Normalfall abweicht – Klick führt hin */
      d.halt.length ? el("span", { class: "signal knopflich", title: t("ls_hin"), onclick: zurSteuerung }, el("span", { class: "punkt rot" }), t("halt_an")) : null,
      d.schirm?.frei ? el("span", { class: "signal knopflich", title: [d.schirm.grund, t("ls_hin")].filter(Boolean).join(" · "), onclick: zurSteuerung },
        el("span", { class: "punkt bernstein" }), t("s_schirm_frei")) : null,
      (d.ende || []).length ? el("span", { class: "signal knopflich", title: t("ls_hin"), onclick: zurSteuerung }, el("span", { class: "punkt bernstein" }),
        t("s_ende", { n: d.ende.length, x: zeit(d.ende[0].bis_utc) })) : null,
    ].filter(Boolean));
    for (const z of document.querySelectorAll("[data-zahl]")) {
      const n = z.dataset.zahl === "fuer_dich" ? (d.fragen_anzahl ?? "") : (d.zaehler[z.dataset.zahl] ?? "");   /* A2389: Menü „Fragen“ – offene Fragen im Kreis, bei 0 nichts */
      z.textContent = n || ""; z.classList.toggle("heiss", ["fuer_dich", "fragen", "projektweg"].includes(z.dataset.zahl) && n > 0);
    }
  } catch (e) {
    zustand.startFehler = String(e.message || e);      /* A1998: die Startseite zeigt den Grund (z. B. „Noch kein Abgleich …“) */
    if (e.leer) { $("#signale").replaceChildren(); return; }   /* P552: kein Abgleich ist kein Ausfall – ein Status, im Inhalt */
    $("#signale").replaceChildren(el("span", { class: "signal" }, el("span", { class: "punkt rot" }), t("s_dienst_weg")));
  }
}
/* ruhig = Selbst-Aktualisierung: keine Einblend-Animation, Scrollposition bleibt (sonst „springen“ die Kacheln) */
let ruhig = false;
/* Menü nach TH156 (A2018): Leitstand · Projektweg · Fragen (bis „Für dich“) · Wissen · Betrieb · Einstellungen. Was früher ein eigener
   Punkt war, gehört jetzt zu einem dieser Bereiche; jede alte Adresse (#planung, #themen, #nachrichten, #arbeit …) bleibt gültig. */
const BEREICH = { planung: "projektweg", themen: "projektweg", arbeit: "projektweg", verlauf: "projektweg", nachrichten: "wissen", teamchat: "wissen",
  runde: "wissen", dokumente: "wissen", ergebnisse: "wissen", releases: "projektweg", termine: "betrieb", fragen: "start" };   /* #ergebnisse: alte Adresse (A2012) */   /* A2012: Versionshinweise beim Projektweg (TH156) */   /* A2113: Fragen stehen in „Für dich“ */
/* Die Reihe eines Bereichs steht im Seitenkopf jeder seiner Seiten (rahmen): so ist alles erreichbar, was im Menü keinen Punkt mehr hat.
   Wissen hat seine Reiter schon auf der Seite – nur die Nachrichten bekommen sie hier. */
const REIHEN = {   /* A2408: über dem Projektweg keine Reihe mehr – Themen, Planung und Versionshinweise stehen im Baum bzw. im Seitenfenster */
  betrieb: [["betrieb:auslieferungen", "bt2_auslieferungen"], ["betrieb:verbrauch", "bt2_verbrauch"], ["betrieb:rechner", "bt2_rechner"],
    ["betrieb:gesundheit", "bt2_gesundheit"], ["termine", "pr_termine"]] };   /* A2013: Reiter des Betriebs */
const REIHE_AN = { verlauf: "planung" };
function bereichReihe(sicht) {
  if (["nachrichten", "teamchat", "runde"].includes(sicht)) { const r = wissenReiter(sicht === "teamchat" ? "teamchat" : "nachrichten"); r.className = "bereich-reihe"; return r; }
  const teile = REIHEN[BEREICH[sicht] || sicht];
  const an = s => s.includes(":") ? sicht === s.split(":")[0] && s.split(":")[1] === btReiter() : s === (REIHE_AN[sicht] || sicht);   /* A2013: „betrieb:verbrauch“ */
  return teile ? el("div", { class: "bereich-reihe" }, teile.map(([s, n]) => el("button", { type: "button", class: an(s) ? "an" : "",
    "data-s": s, onclick: () => s.includes(":") ? zumBetrieb(s.split(":")[1]) : zeige(s) }, t(n)))) : null;
}
function bereichReiter(teile, aktiv, ...rechts) {
  return el("div", { class: "reiter bereich-reiter" }, teile.map(([k, text, tun]) => el("button", { type: "button", class: k === aktiv ? "an" : "", onclick: tun }, text)), ...rechts);
}
/* A2012 (Kleinprobe A2008, TL #33784): Wissen hat vier Reiter – Beschlüsse (mit Regeln, Wortlaut, Notizen als Filter), Dokumente,
   Nachrichten, Mitlesen (nur lesen). Themen gehören zum Projektweg, die Versionshinweise auch. */
const WISSEN_FILTER = ["beschluesse", "regeln", "wortlaut", "notizen"];
/* A2084: die früheren Reiter „Meilensteine“ und „Pakete“ der Planung stehen im Projektweg (Schritt 2 bzw. 3, gleichnamiger Reiter);
   true = umgeleitet */
function planUmleiten(r) {
  if (r === "leitbild") { zustand.planReiter = "zeitleiste"; zeige("einstellungen-projekt"); return true; }   /* A2942 (TH200 D6): Einstellungen › Projekt */
  if (["risiken", "check", "protokoll"].includes(r)) {                   /* A2862 (F5609/F5610): die Reiterleiste der Planung ist weg – diese drei */
    zustand.planReiter = "zeitleiste";                                   /* öffnen im Projektweg das Seitenfenster (pwHintenLaden, A2408/A2731) */
    zustand.pwFenster = { art: "hinten", was: r }; pwStand = null;
    zeige("projektweg");
    return true;
  }
  if (r !== "meilensteine" && r !== "pakete") return false;
  zustand.planReiter = "zeitleiste";
  pwAdresse(r);                                                          /* #meilensteine, #pakete (PW_ADRESSEN) */
  return true;
}
function wissenReiter(aktiv) {
  const an = WISSEN_FILTER.includes(aktiv) ? "beschluesse" : aktiv;
  return bereichReiter([["beschluesse", t("rb_beschluesse"), () => { if (!WISSEN_FILTER.includes(zustand.wissenReiter)) zustand.wissenReiter = "beschluesse"; zeige("wissen"); }],
    ["dokumente", t("n_dokumente"), () => zeige("dokumente")], ["nachrichten", t("n_nachrichten"), () => zeige("nachrichten")],
    ["teamchat", t("n_teamchat"), () => zeige("teamchat")]], an);
}
/* A2113: „Für dich“ im Leitstand statt einer eigenen Fragen-Seite – zum Leitstand und zur Karte scrollen */
async function zuFuerDich() {                                          /* A2371: eigene Seite (TH179 F3) */
  await zeige("fuerdich");
}
/* A2355 (TH156 Regel 10): Seiten, die beim stillen Neuzeichnen nur Geändertes tauschen (Verfahren aus A2217, 17-leitstand.js).
   Leitstand, Für dich, Wissen und Betrieb (Einstellungen zeichnen im Takt nie neu). Bedingung je Seite: Knöpfe und Zeilen finden ihre Behälter beim Klick (nicht aus dem Neubau
   gemerkt) – sonst zeigte ein neu getauschter Eintrag in eine verworfene Kopie. */
const STILL_TAUSCHEN = new Set(["start", "fuerdich", "wissen", "betrieb", "ablauf", "projektweg"]);   /* A2371: auch „Für dich“; A2564: Ablauf; A2519: Projektweg */
function zeige(sicht, still = false) {
  if (sicht === "steuerung") return zurSteuerung();                     /* A2018: Adresse #steuerung */
  if (PW_ADRESSEN[sicht]) return pwAdresse(sicht);                      /* A2011: #reihenfolge, #zeitplan, #gesamtplan → Reiter im Projektweg */
  if (sicht === "fragen") return zuFuerDich();                          /* A2113: der EINE Ort – alte Adressen (Nachrichten, Push, online) führen hin */
  if (sicht.startsWith("einstellungen-")) { zustand.einstGruppe = sicht.slice(14); zustand.einstOffen = true; return zeige("einstellungen", still); }   /* A2166: #einstellungen-pc … */
  if (sicht === "arbeit") return zeige("projektweg", still);              /* A2862: die Seite #arbeit ist aufgelöst (F5570=A) – alte Wege → Projektweg */
  if (sicht === "verlauf") { zustand.pwVerlaufAlle = true; zustand.pwOffen = true; zustand.pwFenster = { art: "hinten", was: "verlauf" };   /* A2084: der Verlauf steht */
    return zeige("projektweg", still); }                                /* im Projektweg (alle Schritte); A2942: ohne Chips öffnet die Adresse das Seitenfenster */
  lsTauschAbbrechen();                                                  /* A2217: ein laufender stiller Neubau zählt nicht mehr */
  if (!still) { wechselNr++; seitenNr++; }                              /* A1907: was die vorige Seite noch lädt, zeichnet nicht mehr */
  else if (zustand.sicht !== sicht) wechselNr++;                        /* A2411: still auf eine andere Seite ist auch ein Wechsel – sonst zeichnete der
                                                                           noch ladende Leitstand darüber und der Abruf der neuen Seite galt als veraltet */
  ruhig = still;
  const pos = [$("#inhalt").scrollTop, window.scrollY];
  /* A2217: still – nur Geändertes tauschen (A2355: je Seite in STILL_TAUSCHEN). A2366: nur, wenn die Seite sichtbar schon steht – beim
     ersten Laden (z. B. die Sprach-Vorgabe der Installation zeichnet gleich neu) bliebe sie sonst leer, bis alle Abrufe fertig sind */
  const tauschen = (still || sicht === "start") && zustand.sicht === sicht && STILL_TAUSCHEN.has(sicht) && !!$("#inhalt > .seitenkopf");   /* A2385: Leitstand im Leitstand – nie wieder Platzhalter */
  const offen = still && zustand.sicht === sicht        /* still neu gezeichnet: aufgeklappte Abschnitte bleiben offen */
    ? new Set([...$("#inhalt").querySelectorAll("details[open] > summary")].map(s => s.textContent)) : null;
  const bgNeu = zustand.sicht !== sicht;                                /* A2596: der Begleiter folgt der Seite (Ort, Vorschläge, Stand) */
  zustand.sicht = sicht;
  gezeichnet.sicht = sicht; gezeichnet.stempel = stempel(sicht); gezeichnet.um = Date.now();
  $("#neuer-stand")?.remove();
  const bereich = BEREICH[sicht] || sicht;               /* A1657: Unterseiten gehören zu einem Menüpunkt */
  for (const a of document.querySelectorAll("nav a[data-sicht]")) a.classList.toggle("an", a.dataset.sicht === bereich);
  $("#mehr")?.classList.toggle("an", !!document.querySelector(`nav a.im-mehr[data-sicht="${bereich}"]`));
  try { localStorage.setItem(ablage("amw-sicht"), sicht); } catch (e) {}
  if (location.hash !== "#" + sicht) history[still ? "replaceState" : "pushState"](null, "", "#" + sicht);   /* Zurück-Knopf */
  if (bgNeu) bgSeite();
  kzKnopf();                                                            /* A2014: „Alle Projekte“ im Kopf nur in der Gesamtsicht */
  const sichten = ({ projekte: sichtProjekte, start: sichtStart, fuerdich: sichtFuerDich, nachrichten: sichtNachrichten, fragen: sichtFragen, planung: sichtPlanung, projektweg: sichtProjektweg, verlauf: sichtVerlauf, teamchat: sichtTeamchat, runde: sichtRunde, wissen: sichtWissen, themen: sichtThemen, termine: sichtTermine, dokumente: sichtDokumente, ergebnisse: sichtDokumente, betrieb: sichtBetrieb, ablauf: sichtAblauf, releases: sichtReleases, einstellungen: sichtEinstellungen, neu: sichtNeuesProjekt });   /* A2407: #neu = Seite „Neues Projekt“ */
  const sichtFn = sichten[sicht] || sichtStart;
  const fertig = tauschen ? lsStillTauschen(sichtFn) : sichtFn();
  if (!still) { $("#inhalt").scrollTop = 0; return fertig; }
  return Promise.resolve(fertig).then(() => {
    if (offen?.size) for (const s of $("#inhalt").querySelectorAll("details > summary")) if (offen.has(s.textContent)) s.parentElement.open = true;
    $("#inhalt").scrollTop = pos[0]; window.scrollTo(0, pos[1]); });
}
/* Seiten aktualisieren sich selbst – am PC, online und am Handy:
   - nach einer eigenen Aktion (jedes schicken) gleich danach,
   - bei Änderungen von außen (Agenten, Brücke, Handy): /api/start bringt je Sicht einen Stempel (jüngste Änderung und Anzahl
     ihrer Tabellen); ändert er sich, wird die offene Sicht still neu gezeichnet. Start und Betrieb laden ohnehin im Takt.
   Nie, wenn dabei etwas verloren ginge (Tippen, ungespeicherte Eingabe, markierter Text, offener Dialog) – dann steht unten
   „Neuer Stand“ mit Knopf. Online kommt die Ansicht der Sicht evtl. erst eine Runde nach dem Stempel: einmal nachladen. */
const gezeichnet = { sicht: null, stempel: null, um: 0, nachlauf: false };
const stempel = s => s === "start" || s === "betrieb" || s === "einstellungen" ? null
  : (zustand.start?.stand?.[s] ?? null) === null ? null : zustand.start.stand[s] + "|" + (zustand.start.online?.briefkasten ?? "");
function ungespeichert() {
  if (zustand.sicht === "ablauf" && alfGeaendert()) return true;   /* A2565: ein ungespeicherter Entwurf im Ablauf – nicht neu laden */
  for (const x of $("#inhalt").querySelectorAll("textarea, input, select")) {
    if (x.disabled || x.dataset.filter) continue;     /* gesperrt = schon abgeschickt; Filter sind keine Eingabe (A1844, nur Nachrichten) */
    if (feldGeaendert(x)) return true;
  }
  return false;
}
/* A2355 (Hinweis aus P1135): hat der Mensch das Feld geändert? Eine Auswahl ohne selected-Attribut steht auf ihrer ersten Option –
   die ist dann selected, aber nicht defaultSelected; das ist keine Änderung (sonst hielte jede solche Auswahl die Seite fest). */
function feldGeaendert(x) {
  if (x.tagName === "SELECT") {
    if (x.multiple) return [...x.options].some(o => o.selected !== o.defaultSelected);
    const start = Math.max(0, [...x.options].findIndex(o => o.defaultSelected));
    return x.options.length > 0 && x.selectedIndex !== start;
  }
  if (x.type === "checkbox" || x.type === "radio") return x.checked !== x.defaultChecked;
  return !["button", "submit", "file", "hidden"].includes(x.type) && x.value !== x.defaultValue;
}
/* A2355: im Takt (tausch = true) halten Eingabe und Fokus Seiten nicht an, die still tauschen – der Tausch lässt bearbeitete Teile und
   das Feld mit dem Cursor stehen (lsBearbeitet). Der Leitstand bleibt wie er ist (Marcel 07:38); stilles Neuladen der Seite prüft streng. */
const eingabeBleibt = () => STILL_TAUSCHEN.has(zustand.sicht) && !["start", "fuerdich"].includes(zustand.sicht) && !!$("#inhalt > .seitenkopf");
function stoerfrei(dialogErlaubt = false, tausch = false) {
  const tippt = ["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement?.tagName);
  const markiert = String(window.getSelection?.() || "").trim() !== "";
  const eingabe = tausch && eingabeBleibt() ? false : tippt || ungespeichert();
  return !document.hidden && !markiert && (dialogErlaubt || !document.querySelector(".dialog-hg")) && !eingabe;
}
function neuerStandLeiste() {
  if (document.getElementById("neuer-stand")) return;
  const k = el("button", { class: "knopf haupt", type: "button", onclick: () => zeige(zustand.sicht, true) }, t("neuer_stand_knopf"));
  document.body.append(el("div", { class: "karte neuer-stand", id: "neuer-stand", role: "status" }, el("span", { class: "leise", style: "flex:1;min-width:0" }, t("neuer_stand")), k));
}
/* A2366 (Marcel 18:30, D2624): ein Tab von vor dem Release lief mit dem alten Skript weiter – „v1.211.1“ kam vom Dienst, die Seite
   zeichnete aber noch nach dem alten Weg. Weicht die Version des Dienstes von der dieser Seite ab: still neu laden, wenn nichts stört
   (kein Fokus in einem Feld, nichts bearbeitet, kein Dialog, nichts markiert); sonst die Leiste „Neu laden“ (dieselbe wie A2146).
   Steht diese Leiste schon, hat der Nutzer die Wahl – dann kein stilles Neuladen.
   Nur am PC – die Online-Seite wird eigens ausgeliefert und hat ihre eigene Version (Web v…). */
function versionPruefen(v) {
  if (API || !v || SEITE_VERSION === "__AMW_" + "VERSION__" || v === SEITE_VERSION) return;
  if (document.getElementById("neu-laden")) return;
  let schonEinmal = false;                               /* höchstens einmal je Version still neu laden – nie eine Schleife */
  try { schonEinmal = sessionStorage.getItem("amw-neu-geladen") === v; } catch (e) {}
  if (!schonEinmal && stoerfrei() && !imAblauf() && !haeltGedrueckt()) {
    try { sessionStorage.setItem("amw-neu-geladen", v); } catch (e) {}
    location.reload(); return;
  }
  neuLadenLeiste(t("neue_version", { x: v }));
}
function frischZeichnen(dialogErlaubt = false) {
  if (haeltGedrueckt()) { setTimeout(() => frischZeichnen(dialogErlaubt), 200); return; }
  if (zustand.sicht === "einstellungen" || imAblauf()) return;      /* A2334: im Ablauf „Neues Projekt“ nichts neu zeichnen */
  if (stoerfrei(dialogErlaubt, true)) zeige(zustand.sicht, true); else neuerStandLeiste();
}
function nachAktion() {             /* mehrere schicken hintereinander (z. B. Hochladen in Teilen): nur das letzte zählt */
  const z = gezeichnet.aktion = Date.now();
  setTimeout(async () => {
    if (gezeichnet.aktion !== z) return;
    await kopfAktualisieren();
    if (gezeichnet.aktion !== z || gezeichnet.um >= z) return;           /* die Aktion hat schon selbst neu gezeichnet (auch in derselben Millisekunde) */
    frischZeichnen(true);
  }, 900);
}
function standPruefen() {
  const s = zustand.sicht, neu = stempel(s);
  if (neu === null || gezeichnet.sicht !== s) return;
  if (neu === gezeichnet.stempel && !gezeichnet.nachlauf) return;
  gezeichnet.nachlauf = !!API && neu !== gezeichnet.stempel;
  frischZeichnen();
}
/* Klasse „still“ erst hier setzen, im selben Schritt wie das Ersetzen – sonst liefe die Animation am alten Inhalt */
function rahmen(titel, ...rest) {
  wechselNr++;                                           /* A1907: neu gezeichnet (auch ein Reiter derselben Seite) – Altes zeichnet nicht dazu */
  const m = $("#inhalt"); m.classList.toggle("still", ruhig); m.classList.remove("geteilt-seite");
  const gleich = kopfStand.sicht === zustand.sicht;            /* dieselbe Seite neu gezeichnet: Untermenüs bleiben waagrecht, wo sie waren */
  kopfStand.lage = gleich ? Object.fromEntries([...m.querySelectorAll(":scope > .seitenkopf > *")].map(e => [e.classList[0], (e.querySelector(".reiter-zeile") || e).scrollLeft])) : {};
  kopfStand.sicht = zustand.sicht; kopfStand.weg = 0;
  const k = el("div", { class: "seitenkopf" }, el("div", { class: "kopf" }, el("h1", {}, titel), ...rest)), reihe = bereichReihe(zustand.sicht);
  if (reihe) k.append(reihe);                            /* läuft mit dem Titel hinaus – fest bleiben nur die Reiter der Seite */
  m.replaceChildren(k); if (reihe) reihe.querySelector(".an")?.scrollIntoView({ block: "nearest", inline: "nearest" }); kopfStand.groesse.disconnect(); kopfStand.groesse.observe(k); return m;
}
/* Liste links, Inhalt rechts (A1628) – wie im Mail-Programm: am PC füllen beide Spalten das Fenster unter dem Kopf und
   scrollen je für sich; die Seite selbst scrollt dann nicht, die Liste bleibt stehen, wenn man rechts liest. Am Handy
   (eine Spalte: Liste → Inhalt mit Zurück) bleibt alles, wie es war. Rückgabe: passen() – nach dem Neuzeichnen aufrufen. */
const BREIT = matchMedia("(min-width: 761px)");
function geteilt(raster) {
  const m = $("#inhalt");
  raster.classList.add("geteilt");
  const ro = new ResizeObserver(() => passen());
  const passen = () => {
    if (!raster.isConnected) { ro.disconnect(); BREIT.removeEventListener("change", passen); return; }
    m.classList.toggle("geteilt-seite", BREIT.matches);
    if (!BREIT.matches) { raster.style.height = ""; return; }
    const oben = raster.getBoundingClientRect().top - m.getBoundingClientRect().top + m.scrollTop;
    /* Untergrenze 240 px: seit der Bereichs-Reihe (A2018) steht die Liste tiefer – bei 640 px Fensterhöhe passt sie so noch ganz (L3944) */
    raster.style.height = Math.max(240, m.clientHeight - oben - parseFloat(getComputedStyle(m).paddingBottom || 0)) + "px";
  };
  ro.observe(m);
  for (let x = raster.previousElementSibling; x; x = x.previousElementSibling) ro.observe(x);   /* Kopf, Filter: ändern die Höhe darüber */
  BREIT.addEventListener("change", passen);
  requestAnimationFrame(passen);
  return passen;
}
/* Fester Seitenkopf: rahmen() legt ihn an; jedes Untermenü, das eine Seite direkt darunter hängt (Reiter, Filter, Sprungmarken),
   wandert von selbst hinein – keine Seite braucht dafür eigenen Code. Beim Scrollen läuft die Titelzeile hinaus (top negativ),
   die Untermenüs bleiben stehen; Sprungziele landen darunter (scroll-padding). */
const UNTERMENUE = ".reiter, .vl-filter, .dk-arten, .dk-filter, .sprung";
/* Am Handy wischbare Untermenüs: ein Verlauf an der Kante zeigt, dass es dort weitergeht (sonst endet ein Reiter mitten im Wort) */
function kante(w) {
  const rest = w.scrollWidth - w.clientWidth - w.scrollLeft;
  w.classList.toggle("weiter-r", rest > 2);
  w.classList.toggle("weiter-l", w.scrollLeft > 2);
}
/* A2355 (L5196): im nächsten Bild, nicht im Rückruf selbst – seitenkopf() setzt Lage und Maße; mitten im Rückruf (nach dem stillen
   Tausch beobachtet er den Kopf neu) meldete der Browser „ResizeObserver loop completed with undelivered notifications“ */
const kopfStand = { sicht: null, lage: {}, weg: 0, groesse: new ResizeObserver(() => requestAnimationFrame(seitenkopf)) };
function seitenkopf() {
  const m = $("#inhalt"), k = m.firstElementChild;
  if (!k?.classList.contains("seitenkopf")) return;
  for (let n; (n = k.nextElementSibling) && n.matches(UNTERMENUE);) {
    k.append(n);
    let w = n;                                   /* w = was sich am Handy waagrecht wischen lässt */
    if (n.classList.contains("reiter")) { w = el("div", { class: "reiter-zeile" }); w.append(...n.querySelectorAll(":scope > button")); n.prepend(w); }
    const an = w.querySelector("button.an");
    if (kopfStand.lage[n.classList[0]]) w.scrollLeft = kopfStand.lage[n.classList[0]];
    else if (an && w.scrollWidth > w.clientWidth) w.scrollLeft += an.getBoundingClientRect().left - w.getBoundingClientRect().left - (w.clientWidth - an.offsetWidth) / 2;
    w.addEventListener("scroll", () => kante(w), { passive: true });
  }
  for (const w of k.querySelectorAll(":scope > .bereich-reihe:not([data-kante])")) {   /* A2012 (F5401 A): auch die Reihe des Bereichs wischt am Handy mit Verlauf */
    w.dataset.kante = "1"; w.addEventListener("scroll", () => kante(w), { passive: true });
  }
  for (const w of k.querySelectorAll(":scope > .reiter > .reiter-zeile, :scope > :is(.vl-filter, .dk-arten, .dk-filter, .sprung, .bereich-reihe)")) kante(w);
  const erstes = k.querySelector(`:scope > :is(${UNTERMENUE})`);
  k.classList.toggle("mit-menue", !!erstes);
  kopfStand.weg = erstes ? Math.max(0, erstes.offsetTop - 8) : 0;        /* so viel läuft oben hinaus: Titelzeile samt Abstand */
  k.style.top = erstes ? -(kopfStand.weg + parseFloat(getComputedStyle(m).paddingTop)) + "px" : "";   /* top zählt ab dem Innenabstand von main */
  m.style.scrollPaddingTop = erstes ? k.offsetHeight - kopfStand.weg + 10 + "px" : "";
  m.style.setProperty("--kopf", (erstes ? k.offsetHeight - kopfStand.weg : 0) + "px");      /* was oben stehen bleibt (A1628) */
  k.classList.toggle("fest", !!erstes && m.scrollTop > kopfStand.weg);
}
new MutationObserver(seitenkopf).observe($("#inhalt"), { childList: true });
$("#inhalt").addEventListener("scroll", () => { const k = $("#inhalt").firstElementChild;
  if (k?.classList.contains("mit-menue")) k.classList.toggle("fest", $("#inhalt").scrollTop > kopfStand.weg); }, { passive: true });
/* Sprungmarken aus den Abschnitten (h2) einer langen Seite – sie landen wie jedes Untermenü im festen Seitenkopf */
function sprungmarken(m) {
  const marken = [...m.querySelectorAll(":scope > h2")].map(h => el("a", { onclick: () => h.scrollIntoView({ behavior: "smooth", block: "start" }) },
    [...h.childNodes].filter(n => n.nodeType === Node.TEXT_NODE).map(n => n.textContent).join("").trim() || h.textContent));
  if (marken.length > 2) m.querySelector(":scope > .seitenkopf")?.after(el("div", { class: "sprung" }, marken));
}

