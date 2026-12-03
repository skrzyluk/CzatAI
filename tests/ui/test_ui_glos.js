// Test interfejsu głosu w jsdom na prawdziwym serwerze (port 8001). Synteza (Chatterbox na karcie) i miejsce
// na karcie są atrapami - sprawdzamy logikę: kolejkę czytania, zdania w trakcie pisania, rozmowę głosową, ustawienia.
const { JSDOM, VirtualConsole } = require("jsdom");
const BAZA = process.env.CZATAI_ADRES || "http://127.0.0.1:8001/";
const bledy = [];
const wynik = (ok, opis) => console.log(`${ok ? "OK  " : "BŁĄD"} ${opis}`) || (!ok && bledy.push(opis));
const czekaj = (ms) => new Promise((r) => setTimeout(r, ms));
const NAGLOWKI = { "Content-Type": "application/json", "X-CzatAI": "1" };

(async () => {
  await fetch(BAZA + "api/ustawienia", { method: "PUT", headers: NAGLOWKI, body: JSON.stringify({ glos_zapas: "turbo_cpu",
    glos_czytaj_auto: false, glos_na_biezaco: true, glos_ukryj_tekst: false, glos_pauza: 1.2, glos_tempo: 1.0, glos_jezyk: "pl",
    motyw: "ciemny", akcent: "niebieski" }) });
  const vc = new VirtualConsole();
  vc.on("jsdomError", (e) => { bledy.push(`jsdom: ${e.message}`); console.log("JS-ERROR", e.message); });
  const odtworzone = [], syntezowane = [], miejsce = [];
  const dom = await JSDOM.fromURL(BAZA, {
    runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.fetch = async (u, o) => {
        const adres = String(u);
        if (adres.includes("api/glos/mow")) { // atrapa Chatterboxa
          syntezowane.push(JSON.parse(o.body));
          return new Response(new Uint8Array([82, 73, 70, 70]), { status: 200, headers: { "Content-Type": "audio/wav" } });
        }
        if (adres.includes("api/glos/miejsce")) {
          miejsce.push(JSON.parse(o.body).potrzebne);
          return new Response(JSON.stringify({ przenosi: false, stan: "brak", na_procesorze: false }), { status: 200 });
        }
        return fetch(new URL(u, BAZA), o);
      };
      w.matchMedia = () => ({ matches: false, addEventListener() {} });
      w.EventSource = class { addEventListener() {} };
      w.TextDecoderStream = TextDecoderStream;
      w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
      w.HTMLDialogElement.prototype.close = function (v) { this.open = false; this.returnValue = v || ""; this.dispatchEvent(new w.Event("close")); };
      w.URL.createObjectURL = () => "blob:atrapa"; w.URL.revokeObjectURL = () => {};
      w.Audio = class { constructor(src) { this.src = src; this.l = {}; }
        addEventListener(t, f) { this.l[t] = f; }
        play() { odtworzone.push(this.playbackRate); this.l.playing?.(); setTimeout(() => this.l.ended && this.l.ended(), 50); return Promise.resolve(); }
        pause() { this.l.pause && this.l.pause(); } };
    },
  });
  const w = dom.window, d = w.document, $ = (id) => d.getElementById(id);
  await new Promise((r) => w.addEventListener("load", r));
  await czekaj(1500);

  wynik(!!$("mikrofon") && $("mikrofon").getAttribute("aria-label").includes("Ctrl+M"), "przycisk mikrofonu z opisem skrótu");
  wynik($("rozmowa-glosowa")?.getAttribute("aria-pressed") === "false", "przycisk rozmowy głosowej");

  // „Przeczytaj”: fragmenty czytane po kolei, bez kodu
  await w.eval(`(async () => { stan.rozmowa = [{role:"user", content:"Pytanie"},
     {role:"assistant", content:"**Pierwsze zdanie.** Drugie zdanie.\\n\`\`\`py\\nx=1\\n\`\`\`\\nTrzecie zdanie.", meta:{}}]; renderuj(); })()`);
  await czekaj(200);
  const przeczytaj = [...d.querySelectorAll(".wiad-model .akcje button")].find((b) => b.textContent.includes("Przeczytaj"));
  wynik(!!przeczytaj, "przycisk „Przeczytaj” przy odpowiedzi");
  przeczytaj.click(); await czekaj(30);
  wynik([...d.querySelectorAll(".wiad-model .akcje button")].some((b) => b.textContent.includes("Zatrzymaj")), "w trakcie czytania przycisk zmienia się na „Zatrzymaj”");
  await czekaj(1500);
  const przeczytane = syntezowane.map((s) => s.tekst).join(" | ");
  wynik(odtworzone.length >= 1 && !przeczytane.includes("x=1") && przeczytane.includes("Trzecie"), `czytanie bez kodu (${przeczytane})`);
  wynik(miejsce[0] === true, "przed czytaniem: karta dla głosu (D56)");
  wynik([...d.querySelectorAll(".wiad-model .akcje button")].some((b) => b.textContent.includes("Przeczytaj")), "po zakończeniu znów „Przeczytaj”");

  // zdania w trakcie pisania: pierwsze na granicy zdania, bloki kodu pominięte, reszta po końcu
  const zdania = w.eval(`(() => { const z = []; const p = new Zdania((t) => z.push(t));
    for (const t of ["Cześć, miło cię widzieć. Jak", " się masz?\\n\`\`", "\`py\\nx", "=1\\n\`\`\`\\nKoniec"]) p.dodaj(t);
    p.zakoncz(); return z; })()`);
  wynik(JSON.stringify(zdania) === JSON.stringify(["Cześć, miło cię widzieć.", "Jak się masz?", "Fragment kodu pominięty.", "Koniec"]),
    `zdania ze strumienia (${JSON.stringify(zdania)})`);
  const pierwsze = w.eval(`(() => { const z = []; const p = new Zdania((t) => z.push(t));
    p.dodaj("Wiesz co, to naprawdę dobre pytanie, bo dotyczy wielu rzeczy naraz"); return z; })()`);
  wynik(pierwsze[0] === "Wiesz co, to naprawdę dobre pytanie,", "pierwsze zdanie tnie już na przecinku (szybszy pierwszy dźwięk)");

  // czytanie w trakcie pisania: czytanie zaczyna się przed końcem odpowiedzi
  syntezowane.length = 0; odtworzone.length = 0;
  await w.eval(`(async () => { stan.ustawienia.glos_czytaj_auto = true; stan.ustawienia.glos_na_biezaco = true;
    const odp = {role:"assistant", content:"", trwa:true}; stan.rozmowa.push(odp);
    naPoczatekOdpowiedzi(odp); for (const t of ["Raz dwa trzy. ", "Cztery pięć"]) { odp.content += t; naTokenie(t); }
    window._odp = odp; })()`);
  await czekaj(300);
  wynik(syntezowane.length === 1 && syntezowane[0].tekst === "Raz dwa trzy.", "czytanie w trakcie pisania: pierwsze zdanie przed końcem odpowiedzi");
  await w.eval(`(() => { _odp.trwa = false; poOdpowiedzi(_odp); })()`);
  await czekaj(600);
  wynik(syntezowane.map((s) => s.tekst).join("|") === "Raz dwa trzy.|Cztery pięć" && odtworzone.length === 2, "po odpowiedzi: dokończenie czytania");
  await w.eval("stan.ustawienia.glos_czytaj_auto = false; stan.rozmowa.pop(); renderuj();");

  // rozmowa głosowa: bez modelu - komunikat; ukrywanie tekstu w trakcie
  $("rozmowa-glosowa").click(); await czekaj(200);
  wynik(!$("baner").hidden && $("baner").textContent.includes("załaduj model"), "rozmowa głosowa bez modelu: komunikat");
  w.eval("rozmowa.aktywna = true; stan.ustawienia.glos_ukryj_tekst = true; ustawRozmowe('mowi');");
  wynik(d.body.classList.contains("ukryj-odpowiedzi") && $("nagrywanie-tekst").textContent.startsWith("Mówię")
    && $("rozmowa-glosowa").getAttribute("aria-pressed") === "true" && $("mikrofon").disabled, "rozmowa głosowa: stan, przycisk, ukryty tekst");
  w.eval("rozmowa.aktywna = false; stan.ustawienia.glos_ukryj_tekst = false; ustawRozmowe('');");
  wynik(!d.body.classList.contains("ukryj-odpowiedzi") && !$("mikrofon").disabled, "po rozmowie tekst znów widoczny");

  // Ustawienia -> Głos
  w.location.hash = "#ustawienia"; await czekaj(1200);
  wynik($("rozpoznawanie-stan").textContent === "zainstalowany", "stan instalacji Parakeeta (D84)");
  wynik($("rozpoznawanie-instaluj").hidden && !$("rozpoznawanie-usun").hidden, "przyciski Zainstaluj/Odinstaluj zależne od stanu");
  wynik(/^(zintegrowana karta \(.+\)|procesor)/.test($("rozpoznawanie-urzadzenie").textContent)
    && $("rozpoznawanie-urzadzenie").textContent.includes("zostaje dla modelu czatu"), "gdzie liczy: karta zintegrowana albo procesor (D84)");
  wynik(!$("glos-whisper") && !$("glos-zapas") && !d.querySelector('[data-ustawienie="glos_urzadzenie"]'), "bez ustawień Whispera");
  wynik($("glos-na-biezaco").checked && !$("glos-ukryj-tekst").checked && $("glos-pauza-wartosc").textContent === "1,2 s", "domyślne: czytanie w trakcie pisania, pauza 1,2 s");
  $("glos-jezyk").value = "auto"; $("glos-jezyk").dispatchEvent(new w.Event("change"));
  $("glos-ukryj-tekst").checked = true; $("glos-ukryj-tekst").dispatchEvent(new w.Event("change"));
  const tempo = $("glos-tempo"); tempo.value = "1.25"; tempo.dispatchEvent(new w.Event("input")); await czekaj(800);
  const pauza = $("glos-pauza"); pauza.value = "1.8"; pauza.dispatchEvent(new w.Event("input")); await czekaj(1200);
  const u = await (await fetch(BAZA + "api/ustawienia")).json();
  wynik(u.glos_jezyk === "auto" && u.glos_ukryj_tekst === true && u.glos_tempo === 1.25 && u.glos_pauza === 1.8, "ustawienia głosu zapisane w bazie");
  wynik($("glos-tempo-wartosc").textContent === "1,25×" && $("glos-pauza-wartosc").textContent === "1,8 s", "wartości suwaków po polsku");

  // Rodzaje rozmowy: zwykła rozmowa z własnym głosem i odsłuchem
  wynik($("rodzaj-zwykla-glos")?.value === "baryton" && !$("rodzaj-zwykla-imie"), "zwykła rozmowa: tylko głos i emocje");
  syntezowane.length = 0; odtworzone.length = 0;
  d.querySelector("#rodzaje-lista .karta-rodzaju [data-odsluch]").click(); await czekaj(1500);
  wynik(syntezowane.length === 1 && syntezowane[0].rodzaj === "" && odtworzone[0] === 1.25, "odsłuch zwykłej rozmowy z tempem z ustawień");

  await fetch(BAZA + "api/ustawienia", { method: "PUT", headers: NAGLOWKI, body: JSON.stringify({ glos_zapas: "turbo_cpu", glos_ukryj_tekst: false,
    glos_tempo: 1.0, glos_pauza: 1.2 }) });
  console.log(bledy.length ? `\nBŁĘDY (${bledy.length}):\n - ${bledy.join("\n - ")}` : "\nWSZYSTKO OK");
  w.close();
  process.exit(bledy.length ? 1 : 0);
})().catch((e) => { console.log("WYJĄTEK", e); process.exit(2); });
