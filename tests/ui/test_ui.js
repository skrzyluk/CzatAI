// Uruchamia interfejs CzatAI w jsdom podłączonym do prawdziwego serwera i sprawdza podstawowe przepływy.
const { JSDOM, VirtualConsole } = require("jsdom");
const BAZA = process.env.CZATAI_ADRES || "http://127.0.0.1:8001/";
const bledy = [];
const wynik = (ok, opis) => console.log(`${ok ? "OK  " : "BŁĄD"} ${opis}`) || (!ok && bledy.push(opis));
const czekaj = (ms) => new Promise((r) => setTimeout(r, ms));
// czeka, aż warunek będzie prawdziwy (najwyżej `ms`) - dla timerów aplikacji, które nie tykają w stałym rytmie testu
const czekajNa = async (warunek, ms = 10000) => { for (const koniec = Date.now() + ms; !warunek() && Date.now() < koniec;) await czekaj(100); };

(async () => {
  const vc = new VirtualConsole();
  vc.on("jsdomError", (e) => bledy.push(`jsdom: ${e.message}`) && console.log("JS-ERROR", e.message));
  vc.on("error", (e) => console.log("console.error", e));
  const dom = await JSDOM.fromURL(BAZA, {
    runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.fetch = (u, o) => fetch(new URL(u, BAZA), o);
      w.matchMedia = () => ({ matches: false, addEventListener() {} });
      w.EventSource = class { constructor() {} addEventListener() {} };
      w.TextDecoderStream = TextDecoderStream;
      w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
      w.HTMLDialogElement.prototype.close = function (v) { this.open = false; this.returnValue = v || ""; this.dispatchEvent(new w.Event("close")); };
      w.scrollTo = () => {};
      w.Element.prototype.scrollIntoView = () => {};  // brak w jsdom
    },
  });
  const w = dom.window, d = w.document, $ = (id) => d.getElementById(id);
  await new Promise((r) => w.addEventListener("load", r));
  await czekaj(1500);
  w.eval("inicjatywaWlaczona = false");  // D81: postać nie zagaduje w scenariuszach z udawanym modelem

  const odswiezStatusTestowy = () => w.eval("wczytajModele().then(odswiezStatus)");  // powrót do prawdziwej listy modeli i stanu
  wynik(d.documentElement.dataset.motyw === "ciemny", "motyw domyślny: ciemny");
  wynik($("tekst-promptu").textContent === "Odpowiadaj zawsze w języku polskim.", "prompt domyślny z ustawień w pasku");
  wynik($("lista-rozmow").textContent.includes("Tu pojawią się"), "pusta historia rozmów");
  // 6.1.1: błąd ładowania - silnik nie zna modelu, a pierścień ma ikonę tego, który próbowano załadować
  w.eval(`el.wyborModelu.replaceChildren(new Option("a/Proba", "a/Proba")); el.wyborModelu.value = "a/Proba";
    zastosujStatus({ ...stan.silnik, stan: "blad", model_id: null, blad: "Plik modelu jest uszkodzony", cuda: true,
      ram: { uzyte: 1, calkowite: 2 }, vram: { uzyte: 1, calkowite: 2 } })`);
  wynik(d.querySelector(".ikona-modelu").dataset.model === "a/Proba" && $("stan").dataset.stan === "blad",
    "pierścień stanu: przy błędzie ładowania ikona próbowanego modelu");
  w.eval(`zastosujStatus({ ...stan.silnik, stan: "generuje", cykliczne: { trwa: "Poranne", wykonano: 0 } })`);  // D114
  wynik(!$("stop").hidden && $("wyslij").hidden, "zadanie cykliczne w toku: zamiast „Wyślij” przycisk Stop");
  w.eval(`zastosujStatus({ ...stan.silnik, stan: "gotowy", cykliczne: { trwa: null, wykonano: 1 } })`);
  wynik($("stop").hidden && !$("wyslij").hidden, "po zadaniu cyklicznym znów „Wyślij”");
  await odswiezStatusTestowy();
  wynik($("wybor-szablonu").options.length >= 5, `szablony w panelu (${$("wybor-szablonu").options.length - 1})`);
  wynik($("suwaki-rozmowy").querySelectorAll("input[type=range]").length === 5, "5 suwaków parametrów");
  wynik($("suwaki-rozmowy").querySelector("output").textContent === "0,70", "temperatura 0,70 w panelu");

  // kontrolki modelu między nagłówkiem a panelem parametrów (progi 1320 i 600 px)
  const wPanelu = (id) => !!$(id).closest("#panel-model-kontrolki");
  w.eval("sredniEkran.matches = true; rozmiescKontrolki()");
  wynik(wPanelu("kwantyzacja") && !wPanelu("przycisk-ladowania"), "do 1320 px: kwantyzacja w panelu, Załaduj w nagłówku");
  w.eval("waskiEkran.matches = true; rozmiescKontrolki()");
  wynik(wPanelu("przycisk-ladowania") && !!d.querySelector("#panel-model-kontrolki .dane-modelu"), "do 600 px: wszystkie kontrolki modelu w panelu");
  w.eval("waskiEkran.matches = false; sredniEkran.matches = false; rozmiescKontrolki()");
  wynik(!wPanelu("kwantyzacja") && $("kwantyzacja").nextElementSibling === $("przycisk-ladowania"), "szeroki ekran: kontrolki wracają na miejsce");

  // panel parametrów
  $("przycisk-parametrow").click();
  wynik(!$("panel-parametrow").hidden, "panel parametrów otwiera się");
  const szablon = [...$("wybor-szablonu").options].find((o) => o.text === "Tester QA");
  $("wybor-szablonu").value = szablon.value; $("wybor-szablonu").dispatchEvent(new w.Event("change"));
  wynik($("tekst-promptu").textContent.startsWith("Jesteś doświadczonym testerem"), "wybór szablonu zmienia prompt rozmowy");
  const temp = $("rozmowa-temperature"); temp.value = "1.2"; temp.dispatchEvent(new w.Event("input"));
  wynik(w.eval("stan.parametry.temperature") === 1.2, "suwak zmienia parametr rozmowy");
  $("zamknij-parametry").click();

  // zapis rozmowy przez API (jak po wysłaniu wiadomości) i otwarcie z historii
  await w.eval(`(async () => { stan.rozmowa = [{role:"user", content:"Czym jest test dymny w Łodzi?"}]; await utworzRozmowe();
     stan.rozmowa.push({role:"assistant", content:"**Test dymny** to szybki test.", meta:{tokeny:7, tok_s:21.5, przerwano:false, model:"x/y"}});
     await zapiszRozmowe(); })()`);
  await czekaj(300);
  const pozycje = d.querySelectorAll(".pozycja-rozmowy");
  wynik(pozycje.length === 1 && pozycje[0].textContent.includes("Czym jest test dymny"), "rozmowa w historii z tytułem z pierwszej wiadomości");
  wynik(d.querySelector(".grupa").textContent === "Dziś", "grupowanie: Dziś");
  const formaty = [...d.querySelectorAll(".akcje-rozmowy details a[download]")].map((a) => a.getAttribute("href").split("format=")[1]);
  wynik(formaty.join() === "md,html,json", "eksport: menu z trzema formatami przy rozmowie");
  // 6.5a.5: przypinanie, folder, archiwum
  const naglowki = () => [...d.querySelectorAll("#lista-rozmow .grupa")].map((g) => g.textContent);
  d.querySelector('.akcje-rozmowy button[aria-label^="Przypnij"]').click(); await czekaj(400);
  wynik(naglowki().join() === "Przypięte" && d.querySelector('.akcje-rozmowy button[aria-label^="Odepnij"]'), "przypięcie: grupa „Przypięte” na górze");
  d.querySelector('.akcje-rozmowy button[aria-label^="Odepnij"]').click(); await czekaj(400);
  const pozycjaMenu = (tekst) => [...d.querySelectorAll(".akcje-rozmowy .pozycja-porownania")].find((p) => p.textContent === tekst);
  pozycjaMenu("Przenieś do folderu…").click();
  const poleFolderu = d.querySelector('.akcje-rozmowy input[aria-label="Nazwa nowego folderu"]');
  poleFolderu.value = "Praca";
  poleFolderu.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await czekaj(400);
  wynik(naglowki().join() === "Praca (1)" && d.querySelectorAll(".pozycja-rozmowy").length === 1, "folder: rozmowa w zwijanej grupie „Praca (1)”");
  d.querySelector(".grupa-zwijana").click(); await czekaj(100);
  wynik(d.querySelectorAll(".pozycja-rozmowy").length === 0 && d.querySelector(".grupa-zwijana").getAttribute("aria-expanded") === "false", "folder: zwijanie");
  d.querySelector(".grupa-zwijana").click(); await czekaj(100);
  pozycjaMenu("Archiwizuj").click(); await czekaj(400);
  wynik(naglowki().join() === "Archiwum (1)" && d.querySelectorAll(".pozycja-rozmowy").length === 0, "archiwum: rozmowa znika z listy, grupa zwinięta");
  d.querySelector(".grupa-zwijana").click(); await czekaj(100);
  pozycjaMenu("Przywróć z archiwum").click(); await czekaj(400);
  pozycjaMenu("Przenieś do folderu…").click(); pozycjaMenu("Bez folderu").click(); await czekaj(400);
  wynik(naglowki().join() === "Dziś", "powrót z archiwum i folderu: znów pod datą");
  const jsonRozmowy = await (await w.fetch(d.querySelector('a[href$="format=json"]').getAttribute("href"))).text();
  await w.eval(`(async () => { await api("/api/rozmowy/import", { method: "POST", body: ${JSON.stringify(jsonRozmowy)} }); await odswiezListeRozmow(); })()`);
  wynik(d.querySelectorAll(".pozycja-rozmowy").length === 2 && $("importuj-rozmowy"), "import: rozmowa z pliku JSON dochodzi do historii");
  await w.eval(`(async () => { const l = await api("/api/rozmowy"); await api("/api/rozmowy/" + Math.max(...l.map((r) => r.id)), { method: "DELETE" }); await odswiezListeRozmow(); })()`);
  await w.eval("nowaRozmowa()"); await czekaj(200);
  wynik(w.eval("stan.rozmowaId") === null && $("tekst-promptu").textContent === "Odpowiadaj zawsze w języku polskim.", "nowa rozmowa wraca do domyślnych");
  d.querySelector(".pozycja-rozmowy a").click(); await czekaj(500);
  wynik(w.eval("stan.rozmowa.length") === 2 && $("lista").textContent.includes("Test dymny"), "otwarcie rozmowy z historii");
  wynik($("lista").querySelector(".meta").textContent.includes("7 tok."), "metadane odpowiedzi zachowane");
  wynik(w.eval("stan.parametry.temperature") === 1.2 && $("tekst-promptu").textContent.startsWith("Jesteś"), "prompt i parametry rozmowy zachowane");
  const otwarta = w.eval("stan.rozmowaId");
  $("prompt-rozmowy").value = "Zmieniony tuż przed przełączeniem"; $("prompt-rozmowy").dispatchEvent(new w.Event("input"));
  await w.eval("nowaRozmowa()"); await czekaj(900);  // przełączenie przed upływem 600 ms opóźnienia zapisu
  const zapisana = await (await w.fetch(`/api/rozmowy/${otwarta}`)).json();
  wynik(zapisana.prompt === "Zmieniony tuż przed przełączeniem", "zmiana promptu zapisana mimo szybkiego przełączenia rozmowy");

  // wyszukiwanie w historii bez polskich znaków
  $("szukaj-rozmow").value = "lodzi"; $("szukaj-rozmow").dispatchEvent(new w.Event("input")); await czekaj(700);
  wynik(d.querySelector(".fragment mark")?.textContent.toLowerCase().includes("lodzi"), "wyszukiwanie w historii z zaznaczeniem trafienia");
  $("szukaj-rozmow").value = ""; $("szukaj-rozmow").dispatchEvent(new w.Event("input")); await czekaj(500);

  // ekran Ustawień
  w.location.hash = "#ustawienia"; await czekaj(800);
  wynik(!$("widok-ustawienia").hidden && $("widok-czat").hidden, "przejście do Ustawień");
  wynik($("folder-modeli").value.endsWith("modele"), "folder modeli w Ustawieniach");
  wynik($("maska-tokenu").textContent === "nie zapisano", "token: nie zapisano");
  wynik($("utworz-kopie").getAttribute("href") === "/api/kopia" && $("ostatnia-kopia").textContent === "jeszcze nie utworzono",
    "kopia zapasowa: karta w Ustawieniach, kopii jeszcze nie było");
  // D103: model czytania do wyboru, głosy i suwak emocji postaci zależą od modelu
  await czekajNa(() => $("glos-model").options.length === 3, 5000);
  wynik([...$("glos-model").options].map((o) => o.value).join() === "chatterbox,supertonic,audio8" && $("glos-model").value === "chatterbox"
    && $("glos-model-opis").textContent.includes("emocjami"), "głos: lista modeli czytania, wybrany Chatterbox z opisem");
  const glosyOli = () => [...$("rodzaj-milosna-glos").options].map((o) => o.value);
  wynik(glosyOli().includes("zenski") && !$("rodzaj-milosna-emocje").closest(".wiersz-ustawien").hidden, "głos: Chatterbox - próbki i suwak emocji");
  w.eval(`wypelnijRodzaje({ ...stan.ustawienia, glosy_modelu: { M1: "męski 1", F1: "kobiecy 1" }, glosy_domyslne: { m: "M1", k: "F1" }, emocje_modelu: false })`);
  wynik(glosyOli().join() === "M1,F1" && $("rodzaj-milosna-glos").value === "F1" && $("rodzaj-milosna-emocje").closest(".wiersz-ustawien").hidden,
    "głos: inny model - jego głosy, głos postaci zastępczy według płci, bez suwaka emocji");
  w.eval("wypelnijRodzaje(stan.ustawienia)");
  const jasny = d.querySelector('[data-ustawienie="motyw"] input[value="jasny"]'); jasny.checked = true;
  jasny.dispatchEvent(new w.Event("change", { bubbles: true })); await czekaj(600);
  wynik(d.documentElement.dataset.motyw === "jasny" && $("hljs-motyw").href.includes("light"), "motyw jasny + podświetlanie kodu");
  const czerwony = d.querySelector('[data-ustawienie="akcent"] input[value="czerwony"]'); czerwony.checked = true;
  czerwony.dispatchEvent(new w.Event("change", { bubbles: true })); await czekaj(600);
  wynik(d.documentElement.dataset.akcent === "czerwony", "kolor akcentu: czerwony");
  $("nowy-token").value = "hf_testowytoken1234567890abcd"; $("zapisz-token").click(); await czekaj(600);
  wynik($("maska-tokenu").textContent.endsWith("abcd") && !$("maska-tokenu").textContent.includes("testowy"), "token zapisany i zamaskowany");
  $("max-kontekst").value = "4096"; $("max-kontekst").dispatchEvent(new w.Event("change")); await czekaj(500);
  const u = await (await fetch(BAZA + "api/ustawienia")).json();
  wynik(u.motyw === "jasny" && u.akcent === "czerwony" && u.max_kontekst === 4096 && u.hf_token_ustawiony, "ustawienia zapisane w bazie");
  wynik(!$("internet").checked, "internet domyślnie wyłączony");
  $("internet").checked = true; $("internet").dispatchEvent(new w.Event("change")); await czekaj(500);
  wynik((await (await fetch(BAZA + "api/ustawienia")).json()).internet === true, "przełącznik internetu zapisany");
  $("internet").checked = false; $("internet").dispatchEvent(new w.Event("change")); await czekaj(500);
  // D114: zadania cykliczne - formularz, zapis, kolejka „Uruchom teraz”, usunięcie; kropka przy nowym wyniku
  wynik(!$("cykliczne-bez-internetu").hidden && $("formularz-cyklicznego").hidden, "zadania cykliczne: uwaga o wyłączonym internecie, formularz zamknięty");
  $("dodaj-cykliczne").click();
  $("cykliczne-nazwa").value = "Wiadomości"; $("cykliczne-polecenie").value = "Streść wiadomości dnia."; $("cykliczne-godzina").value = "08:30";
  for (const p of d.querySelectorAll("#cykliczne-dni input")) p.checked = Number(p.value) < 5;
  $("zapisz-cykliczne").click(); await czekajNa(() => $("lista-cyklicznych").children.length === 1);
  const zadanie = $("lista-cyklicznych").firstElementChild;
  wynik(zadanie?.textContent.includes("Pn–Pt, 8:30") && $("formularz-cyklicznego").hidden
    && (await (await fetch(BAZA + "api/ustawienia")).json()).cykliczne[0]?.dni.join() === "0,1,2,3,4", "zadania cykliczne: zapis z dniami Pn–Pt");
  [...zadanie.querySelectorAll("button")].find((b) => b.textContent === "Uruchom teraz").click();
  await czekajNa(() => $("lista-cyklicznych").textContent.includes("czeka na załadowanie modelu"));
  wynik($("lista-cyklicznych").textContent.includes("czeka na załadowanie modelu"), "zadania cykliczne: „Uruchom teraz” bez modelu czeka w kolejce");
  [...$("lista-cyklicznych").querySelectorAll("button")].find((b) => b.textContent === "Usuń").click(); await czekaj(100);
  $("potwierdz-tak").click(); await czekajNa(() => !$("lista-cyklicznych").children.length);
  wynik(!$("lista-cyklicznych").children.length, "zadania cykliczne: usunięcie po potwierdzeniu");
  wynik(!!w.eval(`pozycjaRozmowy({ id: -7, tytul: "Wiadomości · 18.11 08:30", nowa: 1 })`).querySelector(".kropka-nowa"), "lista rozmów: kropka przy nowym wyniku zadania");
  // D116: API zgodne z OpenAI - szczegóły po włączeniu, klucz zamaskowany, nowy klucz po potwierdzeniu
  wynik($("api-szczegoly").hidden && !$("api-wlaczone").checked, "API: domyślnie wyłączone, szczegóły ukryte");
  $("api-wlaczone").click(); await czekajNa(() => !$("api-szczegoly").hidden);
  const kluczApi = (await (await fetch(BAZA + "api/ustawienia")).json()).api_klucz;
  wynik(!$("api-szczegoly").hidden && $("api-adres").textContent === BAZA + "v1" && kluczApi.startsWith("czatai-")
    && $("api-maska").textContent.endsWith(kluczApi.slice(-4)) && !$("api-maska").textContent.includes(kluczApi.slice(7, -4)),
  "API: włączenie tworzy klucz, adres /v1, klucz zamaskowany");
  $("api-nowy-klucz").click(); await czekaj(100); $("potwierdz-tak").click();
  await czekajNa(() => w.eval("stan.ustawienia.api_klucz") !== kluczApi);
  wynik(w.eval("stan.ustawienia.api_klucz") !== kluczApi, "API: „Nowy klucz” po potwierdzeniu");
  $("api-wlaczone").click(); await czekajNa(() => $("api-szczegoly").hidden);
  wynik($("api-szczegoly").hidden, "API: wyłączenie ukrywa szczegóły");
  // D117: własne głosy - formularz, walidacja, zapis próbki (plik z glosy/), lista w Rodzajach, usunięcie
  $("dodaj-glos").click();
  wynik(!$("formularz-glosu").hidden && $("glos-tekst").value === $("glos-do-przeczytania").textContent && $("glos-zrodlo-plik").hidden,
    "własne głosy: formularz z tekstem do przeczytania");
  $("glos-nazwa").value = "Mój głos"; $("zapisz-glos").click(); await czekaj(100);
  wynik($("status-ustawien").textContent === "Najpierw nagraj próbkę.", "własne głosy: bez próbki - komunikat");
  d.querySelector('input[name="zrodlo-glosu"][value="plik"]').click();
  wynik(!$("glos-zrodlo-plik").hidden && $("glos-zrodlo-nagranie").hidden, "własne głosy: wybór pliku zamiast nagrania");
  w.eval("nowyGlos").probka = new Blob([require("fs").readFileSync(require("path").join(__dirname, "..", "..", "glosy", "zenski.wav"))], { type: "audio/wav" });
  $("zapisz-glos").click(); await czekaj(100);
  wynik($("status-ustawien").textContent.startsWith("Potwierdź"), "własne głosy: zgoda obowiązkowa");
  $("glos-zgoda").checked = true; $("zapisz-glos").click();
  await czekajNa(() => $("lista-wlasnych-glosow").children.length === 1);
  wynik($("lista-wlasnych-glosow").textContent.includes("Mój głos") && $("formularz-glosu").hidden
    && [...d.querySelectorAll("#rodzaje-lista select option")].some((o) => o.textContent === "Mój głos (własny)"), "własne głosy: zapis i głos w Rodzajach rozmowy");
  [...$("lista-wlasnych-glosow").querySelectorAll("button")].find((b) => b.textContent === "Usuń").click(); await czekaj(100);
  $("potwierdz-tak").click(); await czekajNa(() => !$("lista-wlasnych-glosow").children.length);
  wynik(!$("lista-wlasnych-glosow").children.length, "własne głosy: usunięcie po potwierdzeniu");
  const dp = $("domyslny-prompt"); dp.value = "Pisz krótko po polsku."; dp.dispatchEvent(new w.Event("input")); await czekaj(1000);
  await w.eval("nowaRozmowa()"); await czekaj(200);
  wynik($("tekst-promptu").textContent === "Pisz krótko po polsku.", "nowy domyślny prompt działa w nowej rozmowie");

  // ekran Modele nadal działa
  w.location.hash = "#modele"; await czekaj(800);
  wynik(!$("widok-modele").hidden && $("liczba-modeli").textContent !== "", "ekran Modele");

  // kroki w internecie nad odpowiedzią
  w.location.hash = "#czat"; await czekaj(300);
  w.eval(`stan.rozmowa.push({ role: "assistant", content: "Kurs: 4,36 zł", meta: { tokeny: 5, tok_s: 10, czas: 2,
    kroki: [{ opis: "Szukam: kurs euro", ok: true }, { opis: "GET https://nbp.pl/x", ok: false, url: "https://nbp.pl/x" }] } }); renderuj();`);
  const kroki = [...d.querySelectorAll(".kroki li")];
  wynik(kroki.length === 2 && kroki[1].classList.contains("nieudany") && kroki[1].title === "https://nbp.pl/x", "kroki w internecie nad odpowiedzią");
  wynik(!$("przycisk-dziennika").hidden && [...d.querySelectorAll("#lista-dziennika .wpis .plakietka")].map((p) => p.textContent).join() === "OK,BŁĄD"
    && $("licznik-dziennika").textContent.startsWith("2 żądania"), "dziennik internetu: wpisy z plakietkami");
  wynik([...d.querySelectorAll(".meta")].some((m) => m.textContent.startsWith("Lokalnie, z internetem")), "metadane: z internetem");
  w.eval("stan.rozmowa.pop(); renderuj();");

  // obraz i muzyka w rozmowie (M5, D92): karta z opisem do poprawienia, wynik w odpowiedzi
  const zwyklyFetchM5 = w.fetch, zgodyM5 = [];
  w.fetch = (u, o = {}) => {
    if (String(u).includes("/api/czat/zgoda")) {
      zgodyM5.push(JSON.parse(o.body));
      return Promise.resolve(new Response('{"ok":true}', { headers: { "Content-Type": "application/json" } }));
    }
    return zwyklyFetchM5(u, o);
  };
  w.eval(`stan.rozmowa.push({ role: "assistant", content: "Tworzę utwór.", trwa: true, zgoda: { id: "${"b".repeat(32)}", rodzaj: "media",
    typ: "muzyka", opis: "spokojne pianino", tekst: "[Verse] la", dlugosc: 30, dlugosci: [10, 20, 30, 60, 120], wokal: true,
    model: "ACE-Step", gdzie: "procesor", czas_30s: 126 } }); renderuj();`);
  const kartaM = d.querySelector(".zgoda-mediow");
  const polaM = kartaM ? [...kartaM.querySelectorAll("textarea")] : [];
  wynik(kartaM && kartaM.querySelector("h3").textContent === "Utworzyć utwór?" && polaM.length === 2 && polaM[0].value === "spokojne pianino"
    && kartaM.textContent.includes("procesor") && kartaM.textContent.includes("2 min"), "M5: karta utworu z opisem, tekstem, procesorem i czasem");
  polaM[0].value = "spokojne pianino i smyczki"; polaM[0].dispatchEvent(new w.Event("input"));
  const wybor = kartaM.querySelector("select"); wybor.value = "10"; wybor.dispatchEvent(new w.Event("change"));
  [...kartaM.querySelectorAll("button")].find((b) => b.textContent === "Utwórz").click(); await czekaj(100);
  wynik(zgodyM5[0]?.zezwol === true && zgodyM5[0].edycja.opis === "spokojne pianino i smyczki" && zgodyM5[0].edycja.dlugosc === 10
    && zgodyM5[0].edycja.tekst === "[Verse] la" && !d.querySelector(".zgoda-mediow") && d.querySelector(".media-postep"),
    "M5: „Utwórz” wysyła poprawki z karty, w odpowiedzi postęp");
  w.eval(`const ost = stan.rozmowa[stan.rozmowa.length - 1]; ost.trwa = false; ost.mediaPostep = null;
    ost.meta = { media: [{ rodzaj: "obraz", id: "20261107-120000-aaaaaa", repo: "a/sdxl", opis: "a fox" },
      { rodzaj: "muzyka", id: "20261107-120000-bbbbbb", opis: "piano", tekst: "", dlugosc: 10 }] }; renderuj();`);
  const media = d.querySelectorAll(".media-wynik");
  wynik(media.length === 2 && media[0].querySelector("img")?.getAttribute("src") === "/api/studio/obraz/20261107-120000-aaaaaa"
    && media[1].querySelector("audio")?.getAttribute("src") === "/api/studio/dzwiek/20261107-120000-bbbbbb"
    && media[0].textContent.includes("Otwórz w Studio"), "M5: obraz i utwór w odpowiedzi z linkiem do Studio");
  wynik(w.eval("historia()").at(-1).content.includes("[Utworzono obraz: a fox]"), "M5: model dostaje w historii notatkę o utworzonym obrazie");
  w.eval("stan.rozmowa.pop(); renderuj();");
  w.fetch = zwyklyFetchM5;

  // tok myślenia (6.5a.6): zwinięty blok nad odpowiedzią, przełącznik w parametrach rozmowy
  w.eval(`stan.rozmowa.push({ role: "assistant", content: "", trwa: true, myslStart: Date.now(), myslCzas: null, myslenie: "Liczę nogi <b>stonogi</b>." }); renderuj();`);
  const blokMysli = () => d.querySelector(".tok-myslenia");
  wynik(blokMysli() && !blokMysli().open && blokMysli().querySelector("summary").textContent === "Myśli…"
    && blokMysli().querySelector(".tresc-myslenia").textContent === "Liczę nogi <b>stonogi</b>." && !blokMysli().querySelector("b"),
    "myślenie: w trakcie zwinięty blok „Myśli…”, treść jako zwykły tekst");
  w.eval(`const m = stan.rozmowa[stan.rozmowa.length - 1]; Object.assign(m, { trwa: false, myslStart: null, myslenie: undefined, content: "Zwykle mniej niż sto.",
    meta: { tokeny: 9, tok_s: 5, myslenie: "Liczę nogi stonogi.", mysl_czas: 12 } }); renderuj();`);
  wynik(blokMysli()?.querySelector("summary").textContent === "Tok myślenia · 12 s" && d.querySelector(".tok-myslenia + .tresc").textContent.includes("mniej niż sto"),
    "myślenie: po odpowiedzi nagłówek z czasem, blok nad treścią");
  wynik(!JSON.stringify(w.eval("historia()")).includes("Liczę nogi"), "myślenie: model nie dostaje toku myślenia z powrotem");
  w.eval(`stan.rozmowa[stan.rozmowa.length - 1].meta.zmyslone_linki = ["https://www.example.com/r"]; renderuj();`);  // D104
  wynik([...d.querySelectorAll(".wiad-model .uwaga")].some((u) => u.textContent.includes("https://www.example.com/r")
    && u.textContent.includes("zmyślić")), "zmyślone linki: ostrzeżenie pod odpowiedzią z adresem");
  // szybkie akcje na zaznaczeniu (6.5a.8, D107): pasek nad fragmentem, akcja jako nowa wiadomość, szkic w polu zostaje
  const zaznacz = (wezel, od, do_) => { const r = d.createRange(); r.setStart(wezel, od); r.setEnd(wezel, do_);
    w.getSelection().removeAllRanges(); w.getSelection().addRange(r); $("wiadomosci").dispatchEvent(new w.MouseEvent("mouseup", { bubbles: true })); };
  const tekstOdp = [...d.querySelectorAll(".wiad-model .tresc")].at(-1).querySelector("p").firstChild;
  w.eval(`window.prawdziweGenerujZ = generujOdpowiedz; window.generujOdpowiedz = async () => {}; window.prawdziwyStatusZ = zastosujStatus; window.zastosujStatus = () => {}; stan.silnik = { ...stan.silnik, stan: "gotowy" }; window.idRozmowyZ = stan.rozmowaId; stan.rozmowaId ??= -1`);  // status co 1,5 s cofnąłby „gotowy”
  $("pole").value = "mój szkic";
  zaznacz(tekstOdp, 0, 6); await czekaj(50);
  const pasek = d.querySelector(".pasek-zaznaczenia");
  wynik(!pasek.hidden && [...pasek.querySelectorAll("button")].map((b) => b.textContent).join() === "Wyjaśnij,Skróć,Popraw,Kopiuj",
    "zaznaczenie: pasek z akcjami nad fragmentem odpowiedzi");
  [...pasek.querySelectorAll("button")][0].click(); await czekaj(50);
  const zFragmentem = w.eval("stan.rozmowa.at(-1)");
  wynik(zFragmentem.role === "user" && zFragmentem.content.startsWith("Wyjaśnij prostym językiem") && zFragmentem.content.endsWith("> Zwykle")
    && $("pole").value === "mój szkic" && pasek.hidden, "zaznaczenie: „Wyjaśnij” wysyła cytat jako nową wiadomość, szkic zostaje");
  w.eval("stan.rozmowa.pop(); window.generujOdpowiedz = prawdziweGenerujZ; window.zastosujStatus = prawdziwyStatusZ; stan.rozmowaId = idRozmowyZ; renderuj();");  // bez zapisu rozmowy w bazie
  $("pole").value = "";
  zaznacz([...d.querySelectorAll(".wiad-model .tresc")].at(-1).querySelector("p").firstChild, 2, 2); await czekaj(50);
  wynik(pasek.hidden, "zaznaczenie: puste zaznaczenie nie pokazuje paska");
  w.eval("stan.rozmowa.pop(); renderuj();");
  $("rozmowa-myslenie").click();
  wynik(w.eval("stan.parametry.myslenie") === true && $("rozmowa-myslenie").closest("[data-podpowiedz]"), "myślenie: przełącznik w parametrach rozmowy z podpowiedzią");
  $("rozmowa-myslenie").click();

  // zgoda na wysłanie danych i dziennik żądań
  w.eval(`stan.rozmowa.push({ role: "assistant", content: "", kroki: [{ opis: "POST https://x.pl/f", ok: true, zatwierdzono: true,
      zadanie: { metoda: "POST", url: "https://x.pl/f", naglowki: { "User-Agent": "UA" }, tresc: "a=1" }, odpowiedz: "Status: 200",
      odczyty: [{ metoda: "GET", url: "https://pogoda.pl/w", naglowki: { "User-Agent": "UA" }, blad: "status 404" }] }],
    zgoda: { id: "${"a".repeat(32)}", opis: "POST https://x.pl/f", wysyla: true, metoda: "POST", url: "https://x.pl/f?t=%2B48%20601",
      naglowki: { "User-Agent": "UA" }, tresc: "mail: jan@poczta.pl", zapytanie: null,
      wykryte: [{ rodzaj: "adres e-mail", fragment: "jan@poczta.pl" }] } }); renderuj();`);
  const karta = d.querySelector(".zgoda");
  const [, zezwolBtn] = karta.querySelectorAll(".akcje-zgody button");
  wynik(karta.classList.contains("prywatne") && [...karta.querySelectorAll("mark")].some((m) => m.textContent === "jan@poczta.pl"), "zgoda: dane prywatne podświetlone");
  wynik(zezwolBtn.disabled, "zgoda: wysłanie wymaga dodatkowego potwierdzenia");
  karta.querySelector(".przelacznik input").click();
  wynik(!d.querySelector(".zgoda .akcje-zgody button:last-child").disabled, "zgoda: po potwierdzeniu można wysłać");
  wynik(d.querySelector("#lista-dziennika .wpis summary").textContent.includes("zatwierdzone przez Ciebie")
    && d.querySelector("#lista-dziennika .dziennik pre").textContent.startsWith("POST https://x.pl/f\nUser-Agent: UA\n\na=1"), "dziennik: dokładnie wysłane żądanie");
  wynik([...d.querySelectorAll("#lista-dziennika .dziennik pre")].some((p) => p.textContent.startsWith("GET https://pogoda.pl/w") && p.textContent.includes("status 404")),
    "dziennik: automatyczny odczyt wyniku");
  d.querySelector(".kroki .opis-kroku").click();
  wynik(!$("panel-dziennika").hidden && $("panel-parametrow").hidden && d.querySelector("#lista-dziennika .wpis").open
    && d.querySelector(".kroki li").classList.contains("zaznaczony"), "dziennik: kliknięcie kroku otwiera jego wpis");
  $("zamknij-dziennik").click();
  wynik($("panel-dziennika").hidden && !d.querySelector(".kroki li.zaznaczony"), "dziennik: zamknięcie panelu");
  $("przycisk-parametrow").click(); $("przycisk-dziennika").click();
  wynik($("panel-parametrow").hidden && d.activeElement === $("zamknij-dziennik"), "dziennik: fokus w panelu, parametry zamknięte");
  $("zamknij-dziennik").click();
  d.querySelector(".akcje-zgody button").click(); await czekaj(400);  // Odrzuć: żądanie nie czeka na serwerze -> komunikat
  wynik(!d.querySelector(".zgoda") && !$("baner").hidden, "zgoda: odrzucenie zamyka kartę");
  w.eval("stan.rozmowa.pop(); renderuj(); pokazBaner('');");

  // odpowiedź nie może sama pobrać niczego z sieci (obejście zgody na wysłanie danych)
  const oczyszczone = w.eval(`DOMPurify.sanitize(marked.parse('<svg><image href="http://x.pl/a"/></svg>'
    + '<table background="http://x.pl/b"><tr><td>t</td></tr></table><math><mi>m</mi></math> ![o](http://x.pl/c.png)'), PURIFY)`);
  wynik(!oczyszczone.includes("x.pl") && oczyszczone.includes("<table>"), "markdown: bez SVG, tła i obrazków z zewnątrz");

  // rodzaj rozmowy (D53): lista w nagłówku, zapis z rozmową, imiona z Ustawień
  const rodzaj = $("rodzaj-rozmowy");
  wynik([...rodzaj.options].map((o) => o.text).join("|") === "Zwykła rozmowa|Przyjacielska · Kuba|Miłosna · Ola|Profesjonalna · Marek",
    "rodzaje rozmowy w nagłówku z imionami rozmówców");
  d.querySelector(".pozycja-rozmowy a").click(); await czekaj(500);  // zapisana rozmowa z historii
  rodzaj.value = "milosna"; rodzaj.dispatchEvent(new w.Event("change")); await czekaj(900);
  const zRodzajem = await (await w.fetch(`/api/rozmowy/${w.eval("stan.rozmowaId")}`)).json();
  wynik(zRodzajem.rodzaj === "milosna", "rodzaj zapisany z rozmową");
  w.location.hash = "#ustawienia"; await czekaj(600);
  wynik(d.querySelectorAll("#rodzaje-lista .karta-rodzaju").length === 4 && $("rodzaj-milosna-imie").value === "Ola"
    && $("rodzaj-przyjacielska-glos").value === "baryton", "Ustawienia: zwykła rozmowa i trzy rodzaje z domyślnymi wartościami");
  $("rodzaj-milosna-imie").value = "Tomek"; $("rodzaj-milosna-imie").dispatchEvent(new w.Event("input")); await czekaj(1200);
  wynik(w.eval("stan.ustawienia.rodzaje.milosna.imie") === "Tomek" && [...rodzaj.options].some((o) => o.text === "Miłosna · Tomek"),
    "zmiana imienia zapisuje się i odświeża listę w nagłówku");
  w.location.hash = "#czat"; await czekaj(300);

  // usunięcie rozmowy
  const usun = d.querySelector('.akcje-rozmowy button[aria-label^="Usuń"]'); usun.click(); await czekaj(100);
  $("potwierdz-tak").click(); await czekaj(700);
  wynik(d.querySelectorAll(".pozycja-rozmowy").length === 0, "usunięcie rozmowy po potwierdzeniu");

  // streszczenie wcześniejszej części (D66): granica w rozmowie, pole w panelu, zapis, unieważnienie po edycji
  wynik($("pole-streszczenia").hidden, "bez streszczenia pole w panelu ukryte");
  await w.eval(`(async () => {
    stan.rozmowa = [];
    for (let i = 0; i < 6; i++) stan.rozmowa.push({ role: i % 2 ? "assistant" : "user", content: "wiadomość " + i });
    await utworzRozmowe();
    ustawStreszczenie("Tomasz ma psa Burka.", 4);
    renderuj();
    await zapiszRozmowe();
  })()`);
  const elementy = [...$("lista").children];
  const granica = elementy.findIndex((e) => e.classList.contains("granica-streszczenia"));
  wynik(granica === 4, "streszczenie: linia granicy po 4 wiadomościach");
  elementy[granica].querySelector("button").click();
  wynik(!$("panel-parametrow").hidden && $("streszczenie-rozmowy").value === "Tomasz ma psa Burka."
    && $("opis-streszczenia").textContent.includes("4 najstarszych"), "streszczenie: „Pokaż” otwiera panel z polem i opisem");
  $("zamknij-parametry").click();
  const zeStreszczeniem = w.eval("stan.rozmowaId");
  await w.eval("nowaRozmowa()"); await czekaj(200);
  await w.eval(`otworzRozmowe(${zeStreszczeniem})`); await czekaj(500);
  wynik(w.eval("stan.streszczono") === 4 && !!d.querySelector(".granica-streszczenia"), "streszczenie: zapisane i wczytane z rozmową");
  await w.eval("zapiszEdycje(2, 'poprawione')"); await czekaj(300);
  wynik(w.eval("stan.streszczono") === 0 && !d.querySelector(".granica-streszczenia"), "streszczenie: edycja sprzed granicy je usuwa");

  // warianty odpowiedzi po „Ponów” (D68): do 5 wersji, przełącznik tylko przy ostatniej odpowiedzi
  await w.eval(`(async () => {
    stan.rozmowa = [{ role: "user", content: "pytanie" }, { role: "assistant", content: "A", meta: { tokeny: 1 } }];
    for (const tekst of ["B", "C", "D", "E", "F"]) {
      const poprzednia = stan.rozmowa.pop();
      const odp = { role: "assistant", content: tekst, meta: { tokeny: 2 } };
      stan.rozmowa.push(odp);
      dolaczWarianty(odp, poprzednia);
    }
    renderuj();
    await zapiszRozmowe();
  })()`);
  const ostatnia = () => w.eval("stan.rozmowa[stan.rozmowa.length - 1]");
  wynik(ostatnia().meta.warianty.map((x) => x.content).join("") === "BCDEF" && ostatnia().meta.wybrany === 4,
    "warianty: najwyżej 5, najstarszy odpada, wybrany najnowszy");
  wynik(d.querySelector(".licznik-wariantow")?.textContent === "5/5", "warianty: licznik 5/5 przy ostatniej odpowiedzi");
  d.querySelector('[aria-label="Poprzedni wariant odpowiedzi"]').click(); await czekaj(400);
  const zWariantami = await (await w.fetch(`/api/rozmowy/${w.eval("stan.rozmowaId")}`)).json();
  wynik(ostatnia().content === "E" && d.querySelector(".licznik-wariantow").textContent === "4/5"
    && zWariantami.wiadomosci[1].content === "E" && zWariantami.wiadomosci[1].meta.warianty.length === 5,
    "warianty: strzałka przełącza i zapisuje wybraną wersję");
  await w.eval(`(() => { const poprzednia = stan.rozmowa.pop(); const odp = { role: "assistant", content: "", blad: "x" };
    stan.rozmowa.push(odp); dolaczWarianty(odp, poprzednia); })()`);
  wynik(ostatnia().content === "E" && ostatnia().meta.warianty.length === 5, "warianty: nieudane „Ponów” przywraca poprzednią odpowiedź");
  await w.eval("stan.rozmowa.push({ role: 'user', content: 'dalej' }); renderuj();");
  wynik(d.querySelector("#lista .licznik-wariantow")?.textContent === "4/5", "warianty: po kolejnej wiadomości przełącznik zostaje (D78)");
  d.querySelector('[aria-label="Następny wariant odpowiedzi"]').click(); await czekaj(400);
  wynik(w.eval("stan.rozmowa.length") === 2 && ostatnia().content === "F", "rozgałęzienia: inny wariant w środku - bez dalszego ciągu");
  d.querySelector('[aria-label="Poprzedni wariant odpowiedzi"]').click(); await czekaj(400);
  wynik(w.eval("stan.rozmowa.length") === 3 && ostatnia().content === "dalej", "rozgałęzienia: powrót przywraca dalszy ciąg wariantu");

  // rozgałęzienia przy edycji (D78): poprzednia wersja wiadomości zostaje ze swoim dalszym ciągiem
  await w.eval(`(async () => { stan.silnik = { ...stan.silnik, stan: "brak" };
    stan.rozmowa = [{ role: "user", content: "pytanie o koty" }, { role: "assistant", content: "odpowiedź o kotach" },
      { role: "user", content: "a psy?" }, { role: "assistant", content: "kangurzy wątek" }];
    renderuj(); await zapiszRozmowe(); await zapiszEdycje(0, "pytanie o sowy"); })()`);
  wynik(w.eval("stan.rozmowa.length") === 1 && d.querySelector("#lista .wiad-user .licznik-wariantow")?.textContent === "2/2",
    "rozgałęzienia: edycja tworzy wersję 2/2 bez dalszego ciągu");
  d.querySelector('[aria-label="Poprzednia wersja wiadomości"]').click(); await czekaj(400);
  wynik(w.eval("stan.rozmowa.map((x) => x.content).join('|')") === "pytanie o koty|odpowiedź o kotach|a psy?|kangurzy wątek",
    "rozgałęzienia: poprzednia wersja wraca z całym dalszym ciągiem");
  d.querySelector('[aria-label="Następna wersja wiadomości"]').click(); await czekaj(400);
  const znalezione = await (await w.fetch("/api/rozmowy?szukaj=kangurzy")).json();
  wynik(w.eval("stan.rozmowa.length") === 1 && znalezione.some((r) => r.id === w.eval("stan.rozmowaId")),
    "rozgałęzienia: wyszukiwarka znajduje tekst z niewybranej wersji");
  const eksport = await (await w.fetch(`/api/rozmowy/${w.eval("stan.rozmowaId")}/eksport`)).text();
  wynik(eksport.includes("pytanie o sowy") && !eksport.includes("kangurzy"), "rozgałęzienia: eksport tylko bieżącej ścieżki");

  // „Kontynuuj” (D70) i przyciski tuż po odpowiedzi: status silnika z ostatniego odczytu bywa jeszcze „generuje”
  await w.eval(`(() => {
    stan.silnik = { ...stan.silnik, stan: "generuje" };
    stan.rozmowa = [{ role: "user", content: "pytanie" }, { role: "assistant", content: "ucięta", meta: { ucieto: true } }];
    renderuj();
  })()`);
  const przyciskWiadomosci = (tekst) => [...$("lista").querySelectorAll("button")].find((b) => b.textContent.trim() === tekst);
  wynik(przyciskWiadomosci("Kontynuuj") && !przyciskWiadomosci("Kontynuuj").disabled && !przyciskWiadomosci("Ponów").disabled,
    "„Kontynuuj” i „Ponów” aktywne zaraz po odpowiedzi");
  await w.eval(`(() => { stan.rozmowa[1].meta = {}; renderuj(); })()`);
  wynik(!przyciskWiadomosci("Kontynuuj"), "„Kontynuuj” tylko przy odpowiedzi uciętej na limicie");

  // zalecane parametry autora modelu (D71): nowa rozmowa startuje z nimi, zapisana zachowuje swoje
  await w.eval(`(async () => {
    stan.modele = [{ id: "x/qwen", zalecane: { temperature: 0.6, top_p: 0.95, top_k: 20 }, zalecane_z: "Qwen/Qwen3-4B" }, ...stan.modele];
    stan.silnik = { ...stan.silnik, model_id: "x/qwen", stan: "gotowy" };
    await nowaRozmowa();
  })()`);
  const p = w.eval("stan.parametry");
  wynik(p.temperature === 0.6 && p.top_p === 0.95 && p.top_k === 20 && p.max_new_tokens === w.eval("stan.ustawienia.parametry.max_new_tokens"),
    "zalecane: nowa rozmowa z parametrami autora, reszta domyślna");
  wynik(!$("zrodlo-parametrow").hidden && $("zrodlo-parametrow").textContent.includes("Qwen/Qwen3-4B")
    && $("zrodlo-parametrow").textContent.includes("temperatura 0,6"), "zalecane: dopisek o źródle w panelu parametrów");
  await w.eval("stan.silnik = { ...stan.silnik, model_id: null, stan: 'brak' }; nowaRozmowa()"); await czekaj(200);
  wynik($("zrodlo-parametrow").hidden && w.eval("stan.parametry.temperature") === 0.7, "zalecane: bez modelu - parametry domyślne");

  // „Zapamiętaj” przy wiadomości (D72): poprawiony fakt dopisuje się do „O mnie”
  await w.eval(`(async () => { await api("/api/ustawienia", { method: "PUT", body: JSON.stringify({ o_mnie: "Mam na imię Kasia." }) })
    .then(poZmianieUstawien); stan.rozmowa = [{ role: "user", content: "Mam uczulenie na orzechy, więc uważaj z przepisami." }]; renderuj(); })()`);
  const zapamietajBtn = () => [...$("lista").querySelectorAll("button")].find((b) => b.textContent.trim() === "Zapamiętaj");
  zapamietajBtn().click(); await czekaj(100);
  const poleFaktu = d.querySelector("#potwierdz-szczegoly .pole-zapamietaj");
  wynik(poleFaktu?.value.startsWith("Mam uczulenie"), "zapamiętaj: okno z treścią wiadomości do poprawienia");
  poleFaktu.value = "Mam uczulenie na orzechy."; $("potwierdz-tak").click(); await czekaj(600);
  wynik(w.eval("stan.ustawienia.o_mnie") === "Mam na imię Kasia.\nMam uczulenie na orzechy." && $("o-mnie").value.endsWith("orzechy."),
    "zapamiętaj: fakt dopisany do „O mnie”");
  zapamietajBtn().click(); await czekaj(100);
  d.querySelector("#okno-potwierdz [data-zamknij]")?.click() || w.eval("em.potwierdz.close()"); await czekaj(300);
  wynik(w.eval("stan.ustawienia.o_mnie").split("\n").length === 2, "zapamiętaj: anulowanie niczego nie zmienia");

  // własne postacie (D69): dodanie, nazwa w nagłówku czatu, usunięcie z potwierdzeniem
  w.location.hash = "#ustawienia"; await czekaj(400);
  const karty = () => d.querySelectorAll("#rodzaje-lista .karta-rodzaju").length;
  const przed = karty();
  $("dodaj-postac").click(); await czekaj(800);
  const klucz = Object.keys(w.eval("stan.ustawienia.rodzaje")).find((k) => k.startsWith("wlasna-"));
  wynik(karty() === przed + 1 && !!klucz && !!d.querySelector(`#rodzaj-${klucz}-nazwa`), "postacie: „Dodaj” tworzy kartę nowej postaci");
  $(`rodzaj-${klucz}-nazwa`).value = "Mentor"; $(`rodzaj-${klucz}-nazwa`).dispatchEvent(new w.Event("input"));
  $(`rodzaj-${klucz}-imie`).value = "Adam"; $(`rodzaj-${klucz}-imie`).dispatchEvent(new w.Event("input")); await czekaj(1200);
  wynik([...$("rodzaj-rozmowy").options].some((o) => o.value === klucz && o.text === "Mentor · Adam"),
    "postacie: „Mentor · Adam” w nagłówku czatu");
  wynik(!d.querySelector('#rodzaje-lista [data-usun]')?.closest(".karta-rodzaju").querySelector("[data-domyslny]")
    && d.querySelectorAll("#rodzaje-lista [data-usun]").length === 1, "postacie: „Usuń” tylko przy własnej postaci");
  d.querySelector("#rodzaje-lista [data-usun]").click(); await czekaj(100);
  $("potwierdz-tak").click(); await czekaj(800);
  wynik(karty() === przed && ![...$("rodzaj-rozmowy").options].some((o) => o.value === klucz), "postacie: usunięcie po potwierdzeniu");
  w.location.hash = "#czat"; await czekaj(300);

  // pliki rozmowy (D73): folder w panelu, źródła pod odpowiedzią, „Zapisz w folderze” z potwierdzeniem zastąpienia
  const fs = require("fs"), os = require("os"), path = require("path");
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "czatai-pliki-"));
  fs.writeFileSync(path.join(folder, "umowa.md"), "Czynsz wynosi 2500 zł.");
  fs.writeFileSync(path.join(folder, "zdjecie.png"), "x");
  await w.eval("nowaRozmowa()"); await czekaj(200);
  wynik($("przycisk-plikow") && !$("przycisk-plikow").classList.contains("uzywa") && $("korzystaj-z-plikow").disabled,
    "pliki: nowa rozmowa bez folderu");
  $("przycisk-plikow").click(); await czekaj(100);
  w.eval(`zmienPliki({ folder: ${JSON.stringify(folder)}, pliki: true })`); await czekaj(600);
  const wierszePlikow = [...d.querySelectorAll("#lista-plikow li")].map((li) => li.textContent);
  wynik(!$("panel-plikow").hidden && $("korzystaj-z-plikow").checked && $("przycisk-plikow").classList.contains("uzywa")
    && wierszePlikow.some((t) => t.startsWith("umowa.md") && t.includes("przeczytany"))
    && wierszePlikow.some((t) => t.startsWith("zdjecie.png") && t.includes("nieobsługiwany")), "pliki: panel z folderem i stanem plików");
  wynik(w.eval("folderCzatu()") === folder, "pliki: folder idzie do czatu przy włączonym przełączniku");
  $("korzystaj-z-plikow").click(); await czekaj(100);
  wynik(w.eval("folderCzatu()") === "" && !$("przycisk-plikow").classList.contains("uzywa"), "pliki: wyłączony przełącznik - bez plików");
  $("zamknij-pliki").click();
  await w.eval(`(() => { stan.rozmowa = [{ role: "user", content: "Ile czynszu?" }, { role: "assistant", content: "2500 zł",
    meta: { zrodla: [{ plik: "umowa.md", miejsce: "akapit 1" }, { plik: "a.pdf", miejsce: "s. 2" }, { plik: "a.pdf", miejsce: "s. 5" }] } }];
    renderuj(); })()`);
  wynik(d.querySelector("#lista .zrodla")?.textContent === "Źródła: umowa.md · a.pdf s. 2, 5", "pliki: źródła pod odpowiedzią");
  const zapiszBtn = () => [...$("lista").querySelectorAll("button")].find((b) => b.textContent.trim() === "Zapisz w folderze");
  zapiszBtn().click(); await czekaj(100);
  d.querySelector("#potwierdz-szczegoly .pole-nazwy-pliku").value = "wynik.md"; $("potwierdz-tak").click(); await czekaj(600);
  wynik(fs.readFileSync(path.join(folder, "wynik.md"), "utf8") === "2500 zł", "pliki: „Zapisz w folderze” tworzy plik");
  w.eval("stan.rozmowa[1].content = 'nowa treść'");
  zapiszBtn().click(); await czekaj(100);
  d.querySelector("#potwierdz-szczegoly .pole-nazwy-pliku").value = "wynik.md"; $("potwierdz-tak").click(); await czekaj(600);
  wynik($("potwierdz-tytul").textContent.includes("Zastąpić"), "pliki: istniejący plik - pytanie o zastąpienie");
  $("potwierdz-tak").click(); await czekaj(600);
  wynik(fs.readFileSync(path.join(folder, "wynik.md"), "utf8") === "nowa treść", "pliki: zastąpienie po potwierdzeniu");

  // narzędzia plików (D74): kroki plików bez dziennika, karta zgody na zapis z poprawianą nazwą
  await w.eval(`(() => { stan.rozmowa = [{ role: "user", content: "zrób listę" }, { role: "assistant", content: "Gotowe",
    meta: { tokeny: 3, tok_s: 1, kroki: [{ opis: "Czytam plik: notatki.md", ok: true, plik: "notatki.md" },
      { opis: "Zapis pliku: zadania.md", ok: true, plik: "zadania.md", zatwierdzono: true }] } }]; renderuj(); })()`);
  const krokiPlikow = [...d.querySelectorAll("#lista .kroki li")];
  wynik(krokiPlikow.length === 2 && !d.querySelector("#lista .kroki button") && krokiPlikow[1].textContent.includes("zatwierdzone")
    && d.querySelector("#lista .meta").textContent.startsWith("Lokalnie ·") && !d.querySelector("#lista-dziennika .grupa-dziennika"),
    "pliki: kroki plików nieklikalne, poza dziennikiem internetu");
  await w.eval(`(() => { const odp = { role: "assistant", content: "", trwa: true,
    zgoda: { id: "c".repeat(32), rodzaj: "zapis", opis: "Zapis pliku: wynik.md", plik: "wynik.md", tresc: "# Lista", istnieje: true } };
    stan.rozmowa.push({ role: "user", content: "zapisz" }, odp); renderuj(); })()`);
  const kartaZapisu = () => d.querySelector("#lista .zgoda");
  const przyciskKarty = () => [...kartaZapisu().querySelectorAll(".akcje-zgody button")].pop();
  wynik(kartaZapisu()?.querySelector("h3").textContent === "Model chce zapisać plik" && kartaZapisu().querySelector("pre").textContent === "# Lista"
    && przyciskKarty().textContent === "Zastąp plik" && kartaZapisu().classList.contains("prywatne"),
    "pliki: karta zapisu istniejącego pliku - „Zastąp plik”");
  const poleNazwy = kartaZapisu().querySelector(".pole-nazwy-zapisu");
  poleNazwy.value = "../zly.md"; poleNazwy.dispatchEvent(new w.Event("input"));
  wynik(przyciskKarty().textContent === "Zapisz" && !kartaZapisu().classList.contains("prywatne"), "pliki: inna nazwa - zwykły zapis");
  przyciskKarty().click(); await czekaj(500);
  wynik(kartaZapisu()?.querySelector(".blad-zgody")?.textContent.includes(".md albo .txt")
    && kartaZapisu().querySelector(".pole-nazwy-zapisu").value === "../zly.md", "pliki: zła nazwa - karta zostaje z błędem");
  w.eval("stan.rozmowa = []; renderuj();");
  await w.eval("nowaRozmowa()"); await czekaj(200);
  wynik(!zapiszBtn() && w.eval("stan.folder") === "", "pliki: nowa rozmowa zaczyna bez folderu");
  fs.rmSync(folder, { recursive: true, force: true });

  // obrazy w wiadomościach (D76): spinacz zależny od modelu, miniatury, obraz w historii, podgląd, edycja
  const PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC";
  await w.eval("nowaRozmowa()"); await czekaj(200);
  w.eval("stan.silnik = { ...stan.silnik, stan: 'gotowy', model_id: 'x/m', obrazy: false }; aktualizujKontrolki();");
  wynik($("dodaj-obraz").disabled && $("dodaj-obraz").title.includes("nie widzi obrazów"), "obrazy: spinacz wyłączony dla modelu bez obrazów");
  w.eval("stan.silnik = { ...stan.silnik, obrazy: true }; aktualizujKontrolki();");
  wynik(!$("dodaj-obraz").disabled, "obrazy: spinacz włączony dla modelu z obrazami");
  w.eval(`stan.zalaczniki.push(${JSON.stringify(PNG)}, ${JSON.stringify(PNG)}); renderujZalaczniki();`);
  wynik(!$("zalaczniki").hidden && d.querySelectorAll("#zalaczniki .zalacznik img").length === 2, "obrazy: miniatury nad polem");
  d.querySelector("#zalaczniki .usun-zalacznik").click();
  wynik(w.eval("stan.zalaczniki.length") === 1, "obrazy: „×” usuwa obraz z wiadomości");
  await w.eval(`(() => { const obrazy = pobierzZalaczniki(); stan.rozmowa.push({ role: "user", content: "co to?", meta: { obrazy } }); renderuj(); })()`);
  const hist = w.eval("historia()");
  wynik($("zalaczniki").hidden && hist[hist.length - 1].obrazy?.length === 1 && d.querySelectorAll("#lista .dymek .miniatura").length === 1
    && d.querySelector("#lista .dymek").textContent === "co to?", "obrazy: wiadomość z obrazem w historii i w dymku");
  d.querySelector("#lista .dymek .miniatura").click(); await czekaj(50);
  wynik($("podglad-obrazu").open && $("podglad-obrazu-img").src === PNG, "obrazy: kliknięcie miniatury otwiera podgląd");
  w.eval("$('podglad-obrazu').close()");
  w.eval("stan.silnik = { ...stan.silnik, stan: 'brak' };");
  await w.eval("zapiszEdycje(0, 'a teraz?')"); await czekaj(100);
  wynik(w.eval("stan.rozmowa[0].meta?.obrazy?.length") === 1 && w.eval("stan.rozmowa[0].content") === "a teraz?",
    "obrazy: edycja tekstu zostawia obrazy");
  await w.eval("nowaRozmowa()"); await czekaj(200);

  // nagrania w wiadomościach (D94): przycisk i spinacz zależne od modelu, WAV 16 kHz mono, kafelki, limit, dymek, historia
  w.eval("stan.silnik = { ...stan.silnik, stan: 'gotowy', model_id: 'x/m', obrazy: false, dzwiek: false }; aktualizujKontrolki();");
  wynik($("nagraj-wiadomosc").hidden && $("dodaj-obraz").disabled, "nagrania: bez dźwięku w modelu - bez przycisku nagrywania");
  w.eval("stan.silnik = { ...stan.silnik, dzwiek: true }; aktualizujKontrolki();");
  wynik(!$("nagraj-wiadomosc").hidden && !$("dodaj-obraz").disabled && $("plik-obrazu").accept.includes("audio/*")
    && !$("plik-obrazu").accept.includes("image/png") && $("dodaj-obraz").getAttribute("aria-label") === "Dodaj nagranie",
    "nagrania: model słyszy - przycisk nagrywania i spinacz na pliki dźwiękowe");
  w.OfflineAudioContext = class { decodeAudioData() { return Promise.resolve({ numberOfChannels: 2, length: 16000,
    getChannelData: (k) => new w.Float32Array(16000).fill(k ? 0.5 : -0.25) }); } };
  const wavJs = await w.eval("naWav({ arrayBuffer: async () => new ArrayBuffer(4) })");
  const bajty = Buffer.from(wavJs.dane.split(",")[1], "base64");
  wynik(wavJs.dane.startsWith("data:audio/wav;base64,") && wavJs.czas_s === 1 && bajty.toString("latin1", 0, 4) === "RIFF"
    && bajty.readUInt16LE(22) === 1 && bajty.readUInt32LE(24) === 16000 && bajty.readUInt16LE(34) === 16 && bajty.length === 44 + 32000
    && bajty.readInt16LE(44) === Math.trunc(0.125 * 0x7fff), "nagrania: WAV 16 kHz mono 16 bit, kanały uśrednione");
  w.eval(`dodajNagranie({ ...${JSON.stringify(wavJs)}, nazwa: "nagranie" }); dodajNagranie({ ...${JSON.stringify(wavJs)}, nazwa: "rozmowa.mp3" }); renderujZalaczniki();`);
  wynik(!$("zalaczniki").hidden && d.querySelectorAll("#zalaczniki .zalacznik-nagranie").length === 2
    && $("zalaczniki").textContent.includes("♪ rozmowa.mp3 0:01"), "nagrania: kafelki nad polem z nazwą i długością");
  wynik(w.eval("dodajNagranie({ dane: 'x', nazwa: 'długie', czas_s: 300 })") === false && $("baner").textContent.includes("5 minut"),
    "nagrania: limit 5 minut razem w wiadomości");
  d.querySelector("#zalaczniki .zalacznik-nagranie .usun-zalacznik").click();
  wynik(w.eval("stan.nagrania.length") === 1, "nagrania: „×” usuwa nagranie");
  await w.eval(`(() => { const nagrania = pobierzNagrania(); stan.rozmowa.push({ role: "user", content: "posłuchaj", meta: { nagrania } }); renderuj(); })()`);
  const histN = w.eval("historia()").at(-1);
  wynik($("zalaczniki").hidden && histN.nagrania?.length === 1 && histN.nagrania[0] === wavJs.dane && histN.obrazy?.length === 0
    && d.querySelectorAll("#lista .dymek audio").length === 1 && d.querySelector("#lista .dymek").textContent.includes("♪ rozmowa.mp3 0:01"),
    "nagrania: odtwarzacz w dymku, model dostaje WAV w historii");
  w.eval("stan.silnik = { ...stan.silnik, stan: 'brak' };");
  await w.eval("zapiszEdycje(0, 'i co?')"); await czekaj(100);
  wynik(w.eval("stan.rozmowa[0].meta?.nagrania?.length") === 1, "nagrania: edycja tekstu zostawia nagrania");
  delete w.OfflineAudioContext;
  await w.eval("nowaRozmowa()"); await czekaj(200);

  // bez opisów emocji w nawiasach (D79): znikają z widoku i z historii dla modelu, zwykłe nawiasy zostają
  await w.eval(`(() => { stan.rozmowa = [{ role: "user", content: "hej" },
    { role: "assistant", content: "Siema (śmieje się)! Mam 2 kg (np. jabłek). *zastanawia się* Co dalej?" }]; renderuj(); })()`);
  wynik(d.querySelector("#lista .wiad-model .tresc").textContent.trim() === "Siema! Mam 2 kg (np. jabłek). Co dalej?",
    "didaskalia: odpowiedź bez „(śmieje się)” i „*zastanawia się*”");
  wynik(w.eval("historia()").pop().content === "Siema! Mam 2 kg (np. jabłek). Co dalej?", "didaskalia: model nie dostaje ich w historii");

  // inicjatywa postaci (D81): powitanie w pustej rozmowie, zagadnięcie po 5 minutach ciszy, bez zwykłej rozmowy
  await w.eval(`(async () => {
    await nowaRozmowa();
    window.prawdziweGeneruj = generujOdpowiedz;
    window.prawdziwyStatus = zastosujStatus;
    window.zastosujStatus = () => {};  // odczyt statusu co 1,5 s nadpisałby udawany załadowany model
    window.generujOdpowiedz = async () => { stan.rozmowa.push({ role: "assistant", content: "Siema! Co tam?", meta: { tokeny: 3, tok_s: 9 } }); };
    stan.rodzaj = ""; stan.silnik = { ...stan.silnik, stan: "gotowy", model_id: "x/m" }; inicjatywaWlaczona = true;
  })()`);
  await czekaj(3500);
  wynik(w.eval("stan.rozmowa.length") === 0, "inicjatywa: zwykła rozmowa - bez zagadywania");
  w.eval("stan.rodzaj = 'przyjacielska'"); await czekajNa(() => w.eval("stan.rozmowa.length") === 2); await czekaj(300);
  wynik(w.eval("stan.rozmowa.length") === 2 && w.eval("stan.rozmowa[0].meta.ukryta") && w.eval("stan.rozmowa[1].meta.sam")
    && !d.querySelector("#lista .wiad-user") && d.querySelector("#lista .meta")?.textContent.includes("sam zagadał"),
    "inicjatywa: postać wita się w pustej rozmowie, notatka dla modelu ukryta");
  wynik(w.eval("stan.tytul") !== w.eval("stan.rozmowa[0].content") && !w.eval("stan.tytul").startsWith("("), "inicjatywa: tytuł rozmowy nie z ukrytej notatki");
  w.eval("ostatniaAktywnosc = Date.now() - CISZA_MS - 1000"); await czekajNa(() => w.eval("stan.rozmowa.length") === 4); await czekaj(300);
  wynik(w.eval("stan.rozmowa.length") === 4 && w.eval("stan.rozmowa[2].meta.cisza") === 5
    && d.querySelector("#lista .granica-streszczenia")?.textContent === "5 minut ciszy", "inicjatywa: po 5 minutach ciszy zagaduje, w widoku linia");
  w.eval("ostatniaAktywnosc = Date.now() - CISZA_MS - 1000"); await czekajNa(() => w.eval("stan.rozmowa.length") === 6); await czekaj(300);
  wynik(w.eval("stan.rozmowa[4]?.content || ''").includes("od 10 minut"), "inicjatywa: kolejna cisza liczy minuty od ostatniej odpowiedzi rozmówcy");
  w.eval("el.pole.value = 'piszę…'; ostatniaAktywnosc = Date.now() - CISZA_MS - 1000"); await czekaj(3500);
  wynik(w.eval("stan.rozmowa.length") === 6, "inicjatywa: nie przerywa, gdy piszesz wiadomość");
  w.eval("inicjatywaWlaczona = false; window.generujOdpowiedz = prawdziweGeneruj; window.zastosujStatus = prawdziwyStatus; el.pole.value = ''; stan.rodzaj = ''; stan.silnik = { ...stan.silnik, stan: 'brak' }");
  await w.eval("nowaRozmowa()"); await czekaj(200);

  // fałszywe potwierdzenie zapisu (D80): odpowiedź mówi „zapisałem plik”, a zapisu nie było
  const ostrz = (odp) => w.eval(`ostrzezenieOZapisie(${JSON.stringify(odp)})`);
  wynik(ostrz({ content: "Stworzyłem plik notatka.md i zapisałem go w folderze." })?.includes("nic nie zostało zapisane")
    && ostrz({ content: "Zapisałam obrazek jako kot.jpg." })?.includes("Obrazów (JPEG, PNG) model nie tworzy"),
    "zapis: ostrzeżenie, gdy model tylko twierdzi, że zapisał plik");
  wynik(ostrz({ content: "Zapisałem plik notatka.md.", meta: { kroki: [{ opis: "Zapis pliku: notatka.md", ok: true, plik: "notatka.md", zatwierdzono: true }] } }) === null
    && ostrz({ content: "Koty to zwierzęta. Możesz zapisać notatkę przyciskiem." }) === null, "zapis: bez ostrzeżenia po prawdziwym zapisie");
  wynik(ostrz({ content: "Niestety nie zapisałem pliku kot.jpg." }) === null && ostrz({ content: "Plik nie został zapisany." }) === null
    && ostrz({ content: "Nie jestem w stanie wygenerować pliku JPEG." }) === null
    && ostrz({ content: "Plik powitanie.txt został zapisany." })?.includes("nic nie zostało"), "zapis: zaprzeczenie to nie deklaracja zapisu");

  // porównanie modeli (D77): menu z innymi modelami, dwie kolumny, wybór lepszej odpowiedzi
  await w.eval(`(() => {
    stan.modele = [{ id: "a/Model-A" }, { id: "b/Model-B" }];
    stan.silnik = { ...stan.silnik, stan: "gotowy", model_id: "a/Model-A" };
    stan.rozmowa = [{ role: "user", content: "wiersz?" }, { role: "assistant", content: "Odpowiedź A", meta: { model: "a/Model-A", tokeny: 5, tok_s: 10 } }];
    renderuj(); })()`);
  const modeleDoPorownania = [...d.querySelectorAll("#lista .menu-porownania .pozycja-porownania")].map((b) => b.textContent);
  wynik(modeleDoPorownania.length === 1 && modeleDoPorownania[0] === "Model-B", "porównanie: menu z pozostałymi modelami");
  await w.eval(`(() => { const o = stan.rozmowa[1]; o.content = "Odpowiedź B"; o.meta = { model: "b/Model-B", tokeny: 7, tok_s: 30,
    warianty: [{ content: "Odpowiedź A", meta: { model: "a/Model-A", tokeny: 5, tok_s: 10 } }, { content: "Odpowiedź B", meta: { model: "b/Model-B", tokeny: 7, tok_s: 30 } }],
    wybrany: 1, porownanie: [0, 1] }; renderuj(); })()`);
  const kolumny = [...d.querySelectorAll("#lista .porownanie .kolumna-porownania")];
  wynik(kolumny.length === 2 && kolumny[0].querySelector(".model-porownania").textContent === "Model-A"
    && kolumny[1].textContent.includes("Odpowiedź B") && kolumny[1].querySelector(".meta").textContent.startsWith("7 tok."),
    "porównanie: dwie kolumny z nazwą modelu i statystykami");
  kolumny[0].querySelector(".wybierz-porownanie").click(); await czekaj(300);
  wynik(!d.querySelector("#lista .porownanie") && w.eval("stan.rozmowa[1].content") === "Odpowiedź A"
    && w.eval("stan.rozmowa[1].meta.wybrany") === 0 && d.querySelector("#lista .licznik-wariantow")?.textContent === "1/2",
    "porównanie: „Wybieram tę” zostawia odpowiedź, druga jako wariant");
  await w.eval("porownaj(stan.rozmowa[1], 'nie/istnieje')"); await czekaj(300);
  wynik($("baner").textContent.startsWith("Porównanie przerwane") && !w.eval("stan.generuje") && w.eval("stan.rozmowa.length") === 2,
    "porównanie: błąd ładowania drugiego modelu nie psuje rozmowy");
  await w.eval("nowaRozmowa()"); await czekaj(200);

  // sortowanie po parametrach i rozmiarze (D82): ↓, ↑, zwykła kolejność; „–” na końcu
  w.location.hash = "#modele"; await czekaj(400);
  await w.eval(`(() => { const m = (id, parametry, rozmiar) => ({ id, parametry, rozmiar, kompletny: true, format: "gguf",
    licencja: { kod: "mit", ocena: "ok" }, zainstalowano: "2026-10-21T12:00:00" });
    stanModeli.grafika = []; stanModeli.lista = [m("a/Sredni", 4e9, 2e9), m("a/Duzy", 8e9, 1e9), m("a/Bez", null, 3e9)]; renderujTabele(); })()`);
  const kolejnosc = () => [...d.querySelectorAll("#tabela-modeli tr .nazwa-modelu")].map((e) => e.textContent).join(",");
  const naglowek = (pole) => d.querySelector(`#panel-zainstalowane .sort-naglowek[data-pole="${pole}"]`);
  naglowek("parametry").click(); await czekaj(50);
  wynik(kolejnosc() === "Duzy,Sredni,Bez" && naglowek("parametry").closest("th").getAttribute("aria-sort") === "descending",
    "sortowanie: parametry malejąco, nieznane na końcu");
  naglowek("parametry").click(); await czekaj(50);
  wynik(kolejnosc() === "Sredni,Duzy,Bez", "sortowanie: drugie kliknięcie - rosnąco");
  naglowek("parametry").click(); await czekaj(50);
  wynik(kolejnosc() === "Sredni,Duzy,Bez" && naglowek("parametry").closest("th").getAttribute("aria-sort") === "none",
    "sortowanie: trzecie kliknięcie - zwykła kolejność");
  naglowek("rozmiar").click(); await czekaj(50);
  wynik(kolejnosc() === "Bez,Sredni,Duzy" && d.querySelector('#tabela-modeli td[data-etykieta="Rozmiar"]'), "sortowanie: rozmiar malejąco, etykiety komórek bez strzałki");
  naglowek("rozmiar").click(); naglowek("rozmiar").click(); await czekaj(50);
  // 6.5a.17: szybkość z zapisanych odpowiedzi - kolumna, dymek, sortowanie (bez danych na końcu)
  await w.eval(`(() => { stanModeli.lista[0].szybkosc = { srednia: 12.5, mediana: 12, min: 9, max: 15, liczba: 4 };
    stanModeli.lista[1].szybkosc = { srednia: 30, mediana: 30, min: 30, max: 30, liczba: 1 }; renderujTabele(); })()`);
  const komorkaSzybkosci = (nazwa) => [...d.querySelectorAll("#tabela-modeli tr")].find((tr) => tr.querySelector(".nazwa-modelu")?.textContent === nazwa)
    ?.querySelector('td[data-etykieta="Szybkość"]');
  naglowek("szybkosc").click(); await czekaj(50);
  wynik(kolejnosc() === "Duzy,Sredni,Bez" && komorkaSzybkosci("Sredni")?.textContent === "12,5 tok/s · 4 odp."
    && komorkaSzybkosci("Sredni").title.includes("Mediana 12 tok/s") && komorkaSzybkosci("Bez")?.textContent === "–"
    && [...d.querySelectorAll("#tabela-modeli tr")].every((tr) => tr.children.length === d.querySelectorAll("#panel-zainstalowane thead th").length),
  "Zainstalowane: szybkość z dymkiem, sortowanie, bez danych na końcu, kolumny wyrównane");
  naglowek("szybkosc").click(); naglowek("szybkosc").click(); await czekaj(50);
  // D120: model powiększania w Zainstalowanych - plakietka, bez „Studio”, z „Odinstaluj”
  await w.eval(`(() => { stanModeli.grafika = [{ repo: "Comfy-Org/Real-ESRGAN", nazwa: "Real-ESRGAN ×4", nazwa_rodziny: "ESRGAN ×4",
    rozmiar: 66857836, kompletny: true, sprawdzone: true, powiekszanie: true, licencja: { nazwa: "BSD-3", wolna: true } }]; renderujTabele(); })()`);
  const wierszEsrgan = [...d.querySelectorAll("#tabela-modeli tr")].find((tr) => tr.textContent.includes("Real-ESRGAN"));
  const przyciskiEsrgan = [...(wierszEsrgan?.querySelectorAll("button") || [])].map((b) => b.textContent);
  wynik(wierszEsrgan?.textContent.includes("Powiększanie") && wierszEsrgan.textContent.includes("Zainstalowany")
    && !przyciskiEsrgan.includes("Studio") && przyciskiEsrgan.includes("Odinstaluj"), "Zainstalowane: model powiększania bez „Studio”, z „Odinstaluj”");
  await w.eval("stanModeli.grafika = []; renderujTabele()");
  // wyniki wyszukiwania: sortowanie także po pobraniach i dacie (kolumna zależy od „Sortuj”)
  await w.eval(`(() => { const m = (nazwa, pobrania, zaktualizowano, utworzono) => ({ id: "x/" + nazwa, nazwa, autor: "x",
    parametry: 1e9, rozmiar: 1e9, pobrania, zaktualizowano, utworzono, format: "gguf", czatowy: true, dopasowanie: "ok",
    licencja: { kod: "mit", ocena: "ok", wolna: true } });
    stanModeli.wyniki = [m("A", 10, "2026-03-01T00:00:00", "2025-01-01T00:00:00"), m("B", 500, "2026-01-01T00:00:00", "2026-02-01T00:00:00"),
      m("C", 70, "2026-05-01T00:00:00", "2024-06-01T00:00:00")]; renderujWyniki(); })()`);
  const wyniki = () => [...d.querySelectorAll("#wyniki tr .nazwa-modelu")].map((e) => e.textContent).join(",");
  const sortWynikow = (pole) => d.querySelector(`#wyniki .sort-naglowek[data-pole="${pole}"]`);
  sortWynikow("pobrania").click(); await czekaj(50);
  wynik(wyniki() === "B,C,A" && sortWynikow("pobrania").closest("th").getAttribute("aria-sort") === "descending", "wyniki: sortowanie po pobraniach");
  sortWynikow("data").click(); await czekaj(50);
  wynik(wyniki() === "C,A,B", "wyniki: sortowanie po dacie aktualizacji");
  $("sortuj").value = "najnowsze"; w.eval("renderujWyniki()");
  wynik(wyniki() === "B,A,C" && sortWynikow("data").textContent === "Wydano", "wyniki: przy „Najnowsze” sortowanie po dacie wydania");
  sortWynikow("data").click(); sortWynikow("data").click(); $("sortuj").value = "pobrania"; await czekaj(50);
  w.location.hash = "#czat"; await czekaj(300);

  // M0: wyszukiwanie według zadania - filtry czatu znikają, „Polecane” nad wynikami (odpowiedzi HF udawane)
  const zwyklyFetch = w.fetch, zapytaniaHf = [];
  w.fetch = (u, o) => {
    if (!String(u).includes("/api/hf/szukaj")) return zwyklyFetch(u, o);
    const p = new URL(u, BAZA).searchParams, z = p.get("zadanie");
    zapytaniaHf.push(p);
    if (p.get("zrodlo") === "civitai") {  // D93
      return Promise.resolve(new Response(JSON.stringify({ wiecej: false, polecane: [], wyniki: [{ id: "civitai.com/7", zrodlo: "civitai", autor: "a",
        nazwa: "DreamShaper", zadanie: "grafika", rodzina: "Stable Diffusion 1.x", rozmiar: 2e9, licencja: { nazwa: "licencja Civitai", wolna: true },
        pobrania: 9, nieobslugiwany: null, dopasowanie: "ok", miniatura: "https://image.civitai.com/x/width=112/",
        strona: "https://civitai.com/models/7", zaktualizowano: "2026-01-01" }] }), { headers: { "Content-Type": "application/json" } }));
    }
    const dane = z === "czat" ? { wyniki: [], wiecej: false } : { wiecej: false,
      wyniki: [{ id: "a/sd15", autor: "a", nazwa: "sd15", zadanie: z, biblioteka: "diffusers", parametry: 1e9, rozmiar: 2e9,
        licencja: { nazwa: "MIT", wolna: true }, pobrania: 5, nieobslugiwany: "jeszcze nieobsługiwane", dopasowanie: "ok", zaktualizowano: "2026-01-01" },
      ...(z === "grafika" ? [{ id: "b/flux-gguf", autor: "b", nazwa: "flux-gguf", zadanie: z, rodzina: "FLUX.1", sprawdzone: false, rozmiar: 9e9,
        licencja: { nazwa: "Apache 2.0", wolna: true }, pobrania: 4, nieobslugiwany: null, dopasowanie: "czesciowo", zaktualizowano: "2026-01-01" }] : [])],
      polecane: z === "mowa" ? [{ nazwa: "Chatterbox Q8", opis: "Głos z emocjami.", dopasowanie: "ok", instalacja: "glos" }] : [] };
    return Promise.resolve(new Response(JSON.stringify(dane), { headers: { "Content-Type": "application/json" } }));
  };
  const wybierzZadanie = async (v) => {
    const r = d.querySelector(`input[name="zadanie"][value="${v}"]`);
    r.checked = true; r.dispatchEvent(new w.Event("change"));
    await czekajNa(() => zapytaniaHf.at(-1)?.get("zadanie") === v && !$("wyniki").hasAttribute("aria-busy"));
  };
  w.location.hash = "#modele/szukaj"; await czekaj(300);
  await wybierzZadanie("grafika");
  const ukryty = (id) => $(id).closest("label").hidden;
  await czekajNa(() => [...$("f-rodzina").options].some((o) => o.value === "FLUX.1"), 3000);
  wynik(["f-bez-cenzury", "f-polski", "f-ukryj-bazowe", "f-gguf", "f-skwantowane", "rozmiar", "f-rodzina", "f-kontekst", "f-wolne", "f-dopasowanie"]
    .every((id) => !ukryty(id)) && $("f-kontekst").disabled && $("f-ukryj-bazowe").disabled && !$("f-rodzina").disabled,
    "zadanie Grafika: te same filtry co w czacie; kontekst i „ukryj bazowe” wyszarzone, rodziny grafiki");
  wynik(zapytaniaHf.at(-1).has("bez_cenzury") && zapytaniaHf.at(-1).has("max_param") && zapytaniaHf.at(-1).get("zadanie") === "grafika",
    "Grafika: filtry czatu idą w zapytaniu");
  $("rozmiar").value = ""; $("form-szukaj").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await czekajNa(() => zapytaniaHf.at(-1)?.get("max_param") === "" && !$("wyniki").hasAttribute("aria-busy"));
  wynik(zapytaniaHf.at(-1).get("max_param") === "", "rozmiar „dowolny” idzie jako pusty max_param (bez niego serwer przyjmował „do 8 B”)");
  $("rozmiar").value = "8";
  wynik(d.querySelector('input[name="zrodlo"][value="modelscope"]').disabled && $("fraza").placeholder.includes("flux"), "Grafika: tylko Hugging Face, przykłady fraz");
  const wierszZad = d.querySelector("#wyniki tbody tr");
  wynik(wierszZad.textContent.includes("jeszcze nieobsługiwane") && wierszZad.textContent.includes("diffusers")
    && wierszZad.querySelector("button[disabled]")?.textContent.includes("Nieobsługiwany") && $("polecane").hidden
    && $("status-szukania").textContent.includes("szacowane z rozmiaru plików"), "Grafika: plakietki, bez instalacji, bez polecanych");
  const wierszFlux = d.querySelectorAll("#wyniki tbody tr")[1];
  const instFlux = [...wierszFlux.querySelectorAll("button")].find((b) => b.textContent.includes("Zainstaluj"));
  wynik(instFlux && !instFlux.disabled && wierszFlux.textContent.includes("FLUX.1") && wierszFlux.textContent.includes("niesprawdzone"),
    "Grafika (D86): rozpoznany model z rodziną, plakietką „niesprawdzone” i przyciskiem Zainstaluj");
  // Civitai (D93): segment tylko przy Grafice, miniatura i „Strona”, filtry bez znaczenia dla Civitai wyszarzone
  const civ = d.querySelector('input[name="zrodlo"][value="civitai"]');
  wynik(!civ.disabled && $("maska-civitai").textContent === "nie zapisano" && $("sprawdz-civitai").disabled,
    "Civitai: segment dostępny przy Grafice; w Ustawieniach klucz niezapisany");
  civ.checked = true; civ.dispatchEvent(new w.Event("change"));
  await czekajNa(() => zapytaniaHf.at(-1)?.get("zrodlo") === "civitai" && !$("wyniki").hasAttribute("aria-busy"));
  const wierszCiv = d.querySelector("#wyniki tbody tr");
  wynik(wierszCiv?.querySelector("img.miniatura-modelu")?.getAttribute("src") === "https://image.civitai.com/x/width=112/"
    && wierszCiv.querySelector('a[href="https://civitai.com/models/7"]') && wierszCiv.textContent.includes("Civitai")
    && [...wierszCiv.querySelectorAll("button")].some((b) => b.textContent.includes("Zainstaluj")), "Civitai: wiersz z miniaturą, plakietką, „Strona” i Zainstaluj");
  wynik($("f-bez-cenzury").disabled && $("f-polski").disabled && $("rozmiar").disabled && !$("f-wolne").disabled && !$("f-rodzina").disabled
    && !$("opis-civitai").hidden && $("rozmiar").closest("label").title === "Nie dotyczy Civitai", "Civitai: filtry bez znaczenia wyszarzone, opis źródła");
  await wybierzZadanie("mowa");
  wynik(civ.disabled && zapytaniaHf.at(-1).get("zrodlo") === "hf" && !$("f-bez-cenzury").disabled && $("opis-civitai").hidden,
    "Civitai: inne zadanie wraca do Hugging Face i odblokowuje filtry");
  wynik($("f-rodzina").disabled && !$("f-bez-cenzury").disabled, "Mowa: bez podziału na rodziny - filtr wyszarzony");
  wynik(!$("polecane").hidden && $("polecane-lista").textContent.includes("Chatterbox Q8")
    && [...$("polecane-lista").querySelectorAll("button")].some((b) => b.textContent.includes("Ustawienia → Głos")), "Mowa: polecane nad wynikami z przejściem do ustawień");
  await wybierzZadanie("czat");
  wynik(!$("f-kontekst").disabled && !$("f-ukryj-bazowe").disabled && [...$("f-rodzina").options].some((o) => o.value === "Qwen")
    && !d.querySelector('input[name="zrodlo"][value="modelscope"]').disabled && $("polecane").hidden, "powrót do Czat: filtry czatu i ModelScope wracają");
  w.fetch = zwyklyFetch;
  w.location.hash = "#czat"; await czekaj(300);

  // więcej modeli muzyki (D96): wynik z oryginałem -> „Zainstaluj”, okno z wyborem wariantu (katalog z prawdziwego serwera)
  const instalacjeMuzyki = [];
  w.fetch = (u, o = {}) => {
    const s = String(u);
    if (s.includes("/api/muzyka/instaluj")) {
      instalacjeMuzyki.push(JSON.parse(o.body));
      return Promise.resolve(new Response('{"trwa": true}', { headers: { "Content-Type": "application/json" } }));
    }
    if (s.includes("/api/muzyka/instalacja")) return Promise.resolve(new Response('{"trwa": true}', { headers: { "Content-Type": "application/json" } }));
    if (!s.includes("/api/hf/szukaj")) return zwyklyFetch(u, o);
    zapytaniaHf.push(new URL(u, BAZA).searchParams);
    return Promise.resolve(new Response(JSON.stringify({ wiecej: false, polecane: [], wyniki: [{ id: "google/magenta-realtime-2", autor: "google",
      nazwa: "magenta-realtime-2", zadanie: "muzyka", biblioteka: "audio.cpp", rozmiar: 1.3e9, licencja: { nazwa: "CC-BY-4.0", wolna: true },
      pobrania: 5, nieobslugiwany: null, muzyka: ["magenta-realtime-2-small", "magenta-realtime-2-base"], sprawdzone: false,
      dopasowanie: "ok", zaktualizowano: "2026-01-01" }] }), { headers: { "Content-Type": "application/json" } }));
  };
  w.location.hash = "#modele/szukaj"; await czekaj(300);
  await wybierzZadanie("muzyka");
  const wierszMuz = d.querySelector("#wyniki tbody tr");
  const instMuz = wierszMuz && [...wierszMuz.querySelectorAll("button")].find((b) => b.textContent.includes("Zainstaluj"));
  wynik(instMuz && !instMuz.disabled && wierszMuz.textContent.includes("niesprawdzone") && !wierszMuz.textContent.includes("jeszcze nieobsługiwane"),
    "Muzyka (D96): model z katalogu audio.cpp z „Zainstaluj” i plakietką „niesprawdzone”");
  instMuz.click();
  await czekajNa(() => $("okno-potwierdz").open, 3000);
  const wariant = $("potwierdz-szczegoly").querySelector("select");
  wynik(wariant?.options.length === 2 && $("potwierdz-tytul").textContent === "Zainstalować magenta-realtime-2?"
    && $("potwierdz-szczegoly").textContent.includes("niesprawdzony"), "Muzyka (D96): okno instalacji z wyborem wariantu");
  wariant.value = "magenta-realtime-2-base"; wariant.dispatchEvent(new w.Event("change"));
  $("potwierdz-tak").click(); await czekajNa(() => instalacjeMuzyki.length, 3000);
  wynik(instalacjeMuzyki[0]?.id === "magenta-realtime-2-base", "Muzyka (D96): instaluje się wybrany wariant");
  await wybierzZadanie("czat");
  w.fetch = zwyklyFetch;
  w.location.hash = "#czat"; await czekaj(300);

  // Studio (D86): formularz, postęp z podglądem, galeria, okno obrazu, zwolnienie karty po wyjściu (API udawane)
  const PNG1 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==";
  const wywolaniaStudia = [];
  let postepy = [];
  const opisObrazu = { id: "20261106-120000-abcdef", repo: "a/sd15-gguf", rodzina: "Stable Diffusion 1.x", czas_s: 6.5,
    parametry: { opis: "lis w śniegu", negatyw: "", szerokosc: 512, wysokosc: 512, kroki: 20, cfg: 7, ziarno: 42 } };
  let galeriaStudia = [opisObrazu];
  let utworyStudia = [], postepyMuzyki = [];
  w.fetch = (u, o = {}) => {
    const s = String(u);
    if (!s.includes("/api/grafika/") && !s.includes("/api/studio/") && !s.includes("/api/muzyka/")) return zwyklyFetch(u, o);
    wywolaniaStudia.push([o.method || "GET", s.replace(/^.*\/api\//, ""), o.body ? JSON.parse(o.body) : null]);
    let dane = {};
    if (s.includes("muzyka/modele")) dane = { na_karcie: null, modele: [
      { id: "ace", nazwa: "ACE-Step 1.5 turbo Q8", wokal: true, zainstalowany: true, urzadzenie: "procesor", czas_30s: 126 },
      { id: "sa", nazwa: "Stable Audio 3 Small Music Q8", wokal: false, zainstalowany: true, urzadzenie: "karta", czas_30s: 9 },
      { id: "inny", nazwa: "Niezainstalowany", wokal: false, zainstalowany: false, urzadzenie: "karta", czas_30s: 9 }] };
    else if (s.includes("studio/dzwieki")) dane = { dzwieki: utworyStudia };
    else if (s.includes("studio/muzyka/postep")) dane = postepyMuzyki.shift() || { status: "brak" };
    else if (s.includes("studio/muzyka")) dane = { status: "generating", uplynelo_s: 0, szacunek_s: 63, gdzie: "procesor", model: "ace" };
    else if (s.includes("grafika/lora/szukaj") && s.includes("zrodlo=civitai")) dane = { rodzina: "sd1", wyniki: [{ id: "civitai.com/9", zrodlo: "civitai",
      autor: "c", nazwa: "Pixel z Civitai", pobrania: 3, slowa: "pixel", licencja: { nazwa: "licencja Civitai", wolna: true }, zainstalowana: false,
      miniatura: "https://image.civitai.com/l/width=112/", strona: "https://civitai.com/models/9" }] };
    else if (s.includes("grafika/lora/szukaj")) dane = { rodzina: "sd1", wyniki: [{ id: "y/akwarela", autor: "y", nazwa: "akwarela", pobrania: 10,
      slowa: null, licencja: { nazwa: "MIT", wolna: true }, zainstalowana: false }] };
    else if (s.includes("grafika/lora")) dane = { rodzina: "sd1", lory: [{ repo: "x/pixel-lora", rodzina: "sd1", zgodna: true, kompletny: true,
      slowa: "pixel art", rozmiar: 3e7 }, { repo: "z/flux-lora", rodzina: "flux", zgodna: false, kompletny: true, rozmiar: 1e8 }] };
    else if (s.includes("grafika/modele")) dane = { zaladowany: null, silnik: { zainstalowany: true }, modele: [{ repo: "a/sd15-gguf", kompletny: true,
      nazwa_rodziny: "Stable Diffusion 1.x", sprawdzone: true, rozmiar_calkowity: 1.6e9, ustawienia: { kroki: 20, cfg: 7, sampler: "euler_a", rozmiar: 512 } }] };
    else if (s.includes("studio/galeria")) dane = { obrazy: galeriaStudia, powiekszanie: true };
    else if (s.includes("studio/powieksz")) {  // D120
      const nowy = { ...opisObrazu, id: "20261106-120200-fedcba", powiekszono: 4, parametry: { ...opisObrazu.parametry, szerokosc: 2048, wysokosc: 2048 } };
      galeriaStudia = [nowy, ...galeriaStudia];
      dane = { obrazy: galeriaStudia, nowy: nowy.id };
    }
    else if (s.includes("studio/postep")) dane = postepy.shift() || { status: "brak" };
    else if (s.includes("studio/generuj")) dane = { status: "generating", krok: 3, krokow: 20, podglad: PNG1, liczba: 1, repo: "a/sd15-gguf" };
    else if (s.includes("studio/zwolnij")) dane = { wraca: null, trwa: false };
    if (s.includes("/obraz/") && !o.method) return zwyklyFetch(u, o);
    return Promise.resolve(new Response(JSON.stringify(dane), { headers: { "Content-Type": "application/json" } }));
  };
  w.location.hash = "#studio"; await czekajNa(() => $("studio-model").options.length === 1);
  wynik(!$("widok-studio").hidden && $("studio-kroki").value === "20" && $("studio-cfg").value === "7" && $("studio-rozmiar").value === "512x512",
    "Studio: model z ustawieniami rodziny (kroki, CFG, rozmiar)");
  wynik($("studio-siatka").querySelectorAll(".studio-kafelek img").length === 1, "Studio: galeria z miniaturą");
  // LoRA (M1b, D89): tylko zgodne z rodziną, siła, słowo wyzwalające do opisu na kliknięcie, okno „Dodaj LoRA”
  await czekajNa(() => $("studio-lory-lista").children.length === 1, 3000);
  wynik($("studio-lory-lista").children.length === 1 && $("studio-lory-lista").textContent.includes("pixel-lora"), "LoRA: tylko zgodne z rodziną modelu");
  $("studio-lory-lista").querySelector("input[type=checkbox]").click(); await czekaj(50);
  const suwakLory = $("studio-lory-lista").querySelector("input[type=range]");
  wynik(suwakLory?.value === "0.8" && $("studio-lory-lista").textContent.includes("słowo: pixel art"), "LoRA: zaznaczenie pokazuje siłę 0,8 i słowo wyzwalające");
  $("studio-opis").value = "zamek";
  [...$("studio-lory-lista").querySelectorAll("button")].find((b) => b.textContent === "Dodaj do opisu").click();
  wynik($("studio-opis").value === "pixel art, zamek", "LoRA: „Dodaj do opisu” dopisuje słowo wyzwalające");
  $("studio-dodaj-lora").click(); await czekajNa(() => $("lora-wyniki").children.length === 1, 3000);
  wynik($("okno-lora").open && $("lora-wyniki").textContent.includes("akwarela") && $("lora-podtytul").textContent.includes("Stable Diffusion 1.x"),
    "LoRA: okno „Dodaj LoRA” z wynikami dla rodziny modelu");
  const civLora = d.querySelector('input[name="lora-zrodlo"][value="civitai"]');
  civLora.checked = true; civLora.dispatchEvent(new w.Event("change"));
  await czekajNa(() => $("lora-wyniki").textContent.includes("Pixel z Civitai"), 3000);
  wynik($("lora-wyniki").querySelector("img.miniatura-modelu") && $("lora-wyniki").querySelector('a[href="https://civitai.com/models/9"]')
    && wywolaniaStudia.some(([, s]) => s.includes("lora/szukaj") && s.includes("zrodlo=civitai")), "LoRA (D93): źródło Civitai w oknie, miniatura i strona");
  d.querySelector('input[name="lora-zrodlo"][value="hf"]').checked = true;
  $("okno-lora").close();
  $("studio-opis").value = "kot na dachu";
  postepy = [{ status: "generating", krok: 12, krokow: 20, podglad: PNG1, liczba: 1, repo: "a/sd15-gguf" },
    { status: "completed", zapisane: ["20261106-120100-123456"], czas_s: 6.4, liczba: 1, repo: "a/sd15-gguf" }];
  $("studio-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await czekajNa(() => $("studio-trwa"), 3000);
  const zlecenie = wywolaniaStudia.find(([m, s]) => m === "POST" && s === "studio/generuj")?.[2];
  wynik(JSON.stringify(zlecenie?.lora) === JSON.stringify([{ repo: "x/pixel-lora", sila: 0.8 }]), "LoRA: włączona LoRA w zleceniu");
  wynik(zlecenie?.opis === "kot na dachu" && zlecenie.szerokosc === 512 && zlecenie.kroki === 20 && zlecenie.ziarno === null,
    "Studio: zlecenie z formularza (puste ziarno = losowe)");
  wynik($("studio-trwa")?.textContent.includes("Krok") && $("studio-trwa").querySelector(".studio-podglad-trwa img"), "Studio: postęp kroków i podgląd w trakcie");
  galeriaStudia = [{ ...opisObrazu, id: "20261106-120100-123456" }, opisObrazu];
  await czekajNa(() => !$("studio-trwa") && $("studio-siatka").querySelectorAll(".studio-kafelek").length === 2, 5000);
  wynik(!$("studio-trwa") && $("studio-karta").textContent.includes("6,4 s") && $("studio-siatka").querySelectorAll("img").length === 2,
    "Studio: po zakończeniu obraz w galerii i czas");
  $("studio-siatka").querySelector(".studio-kafelek").click(); await czekaj(50);
  wynik($("okno-obrazu").open && $("obraz-podtytul").textContent.includes("ziarno 42") && $("obraz-zapisz").href.includes("pobierz=1"),
    "Studio: okno obrazu z parametrami i zapisem");
  // D120: powiększanie ×4 - nowy obraz w galerii, okno pokazuje wynik; za duży obraz - przycisk wyłączony
  const kafelkiPrzed = $("studio-siatka").querySelectorAll(".studio-kafelek").length;
  $("obraz-powieksz").click(); await czekajNa(() => $("obraz-podtytul").textContent.includes("powiększony ×4"), 3000);
  wynik($("obraz-podtytul").textContent.includes("2048×2048 · ") && $("obraz-powieksz").textContent === "Powiększ ×4"
    && $("studio-siatka").querySelectorAll(".studio-kafelek").length === kafelkiPrzed + 1, "Studio: „Powiększ ×4” - nowy obraz w galerii i w oknie");
  wynik($("obraz-powieksz").disabled === false && $("obraz-powieksz").title.includes("oryginał zostaje"), "Studio: powiększanie 2048 px dozwolone");
  w.eval(`otworzObraz({ ...stanStudia.obrazy[0], parametry: { ...stanStudia.obrazy[0].parametry, szerokosc: 4096 } })`);
  wynik($("obraz-powieksz").disabled && $("obraz-powieksz").title.includes("8192"), "Studio: powiększanie za dużego obrazu wyłączone");
  w.eval("otworzObraz(stanStudia.obrazy[stanStudia.obrazy.length - 1])");
  $("obraz-wejscie").click(); await czekaj(50);
  wynik(!$("okno-obrazu").open && !$("studio-wejscie").hidden && $("studio-opis").value === "lis w śniegu", "Studio: „Użyj jako wejście” (image-to-image)");
  $("studio-wejscie-usun").click();
  // Dźwięk (M3, D90): przełącznik, tekst tylko dla modelu z wokalem, urządzenie z profilu, postęp z szacunku, lista z odtwarzaczem
  const rodzajStudia = (v) => { const r = d.querySelector(`input[name="studio-rodzaj"][value="${v}"]`); r.checked = true; r.dispatchEvent(new w.Event("change")); };
  rodzajStudia("dzwiek"); await czekajNa(() => $("muzyka-model").options.length === 2, 3000);
  wynik(!$("studio-dzwiek").hidden && $("studio-obraz").hidden && $("muzyka-model").options.length === 2, "Dźwięk: przełącznik i tylko zainstalowane modele");
  $("muzyka-model").value = "ace"; $("muzyka-model").dispatchEvent(new w.Event("change"));
  wynik(!$("muzyka-tekst-etykieta").hidden && $("muzyka-stan").textContent.includes("Na procesorze") && $("muzyka-stan").textContent.includes("2 min"),
    "Dźwięk: model z wokalem - pole tekstu, praca na procesorze z szacunkiem czasu");
  $("muzyka-model").value = "sa"; $("muzyka-model").dispatchEvent(new w.Event("change"));
  wynik($("muzyka-tekst-etykieta").hidden && $("muzyka-stan").textContent.startsWith("Na karcie"), "Dźwięk: model instrumentalny bez pola tekstu, na karcie");
  // D96: MiniMax z wymaganym tekstem, modele niesprawdzone bez szacunku czasu
  w.eval(`stanMuzyki.modele.push({ id: "yue", nazwa: "YuE2", wokal: true, sprawdzone: false, urzadzenie: "karta" },
    { id: "mm", nazwa: "MiniMax", wokal: true, tekst_wymagany: true, sprawdzone: false, urzadzenie: "procesor" });
    emz.model.append(new Option("YuE2", "yue"), new Option("MiniMax", "mm"));`);
  $("muzyka-model").value = "yue"; $("muzyka-model").dispatchEvent(new w.Event("change"));
  wynik($("muzyka-stan").textContent.includes("niesprawdzony") && !$("muzyka-stan").textContent.includes("ok."),
    "Dźwięk (D96): model niesprawdzony bez szacunku czasu");
  $("muzyka-model").value = "mm"; $("muzyka-model").dispatchEvent(new w.Event("change"));
  wynik($("muzyka-tekst-etykieta").textContent.includes("(wymagany)"), "Dźwięk (D96): MiniMax z wymaganym tekstem");
  w.eval("stanMuzyki.modele.splice(-2); emz.model.options[3].remove(); emz.model.options[2].remove();");
  $("muzyka-model").value = "ace"; $("muzyka-model").dispatchEvent(new w.Event("change"));
  $("muzyka-opis").value = "polski pop"; $("muzyka-tekst").value = "[Verse] Światło poranka";
  postepyMuzyki = [{ status: "generating", uplynelo_s: 10, szacunek_s: 63, gdzie: "procesor", model: "ace" },
    { status: "completed", zapisane: "20261107-120000-aaaaaa", czas_s: 61, gdzie: "procesor", model: "ace" }];
  utworyStudia = [{ id: "20261107-120000-aaaaaa", model: "ace", nazwa_modelu: "ACE-Step 1.5 turbo Q8", czas_s: 61,
    parametry: { opis: "polski pop", tekst: "[Verse] Światło poranka", dlugosc: 30, ziarno: 7 } }];
  $("muzyka-form").dispatchEvent(new w.Event("submit", { cancelable: true }));
  await czekajNa(() => $("muzyka-trwa")?.textContent.includes("z ok."), 3000);
  const zlecenieMuzyki = wywolaniaStudia.find(([m, s]) => m === "POST" && s === "studio/muzyka")?.[2];
  wynik(zlecenieMuzyki?.model === "ace" && zlecenieMuzyki.tekst === "[Verse] Światło poranka" && zlecenieMuzyki.dlugosc === 30 && zlecenieMuzyki.ziarno === null,
    "Dźwięk: zlecenie z opisem, tekstem, długością i losowym ziarnem");
  wynik($("muzyka-trwa")?.textContent.includes("(procesor)"), "Dźwięk: postęp z szacunku czasu na procesorze");
  await czekajNa(() => !$("muzyka-trwa") && $("muzyka-lista").querySelector("audio"), 5000);
  const utworLi = $("muzyka-lista").querySelector("li");
  wynik(utworLi?.querySelector("audio")?.getAttribute("src")?.includes("/api/studio/dzwiek/") && utworLi.textContent.includes("z wokalem")
    && [...utworLi.querySelectorAll("a, button")].some((b) => b.textContent === "Zapisz"), "Dźwięk: utwór na liście z odtwarzaczem i „Zapisz”");
  rodzajStudia("obraz");
  w.location.hash = "#czat"; await czekajNa(() => wywolaniaStudia.some(([m, s]) => m === "POST" && s === "studio/zwolnij"), 3000);
  wynik(wywolaniaStudia.some(([m, s]) => m === "POST" && s === "studio/zwolnij"), "Studio: wyjście oddaje kartę modelowi czatu (D49)");
  $("grafika-silnik-stan").textContent = "";
  w.location.hash = "#ustawienia"; await czekajNa(() => $("grafika-silnik-stan").textContent, 3000);
  wynik($("grafika-silnik-stan").textContent.startsWith("Zainstalowany") && !$("grafika-silnik-usun").hidden, "Ustawienia → Grafika: stan silnika z „Odinstaluj”");
  // modele graficzne w Modele → Zainstalowane (lista z serwera z dodanym udawanym modelem graficznym - test nie zależy
  // od tego, co jest zainstalowane na komputerze; odinstalowanie tylko otwarte i anulowane)
  const fetchStudia = w.fetch;
  w.fetch = async (u, o = {}) => {
    const odp = await fetchStudia(u, o);
    if (!/\/api\/modele$/.test(String(u)) || o.method) return odp;
    const dane = await odp.json();
    dane.grafika = [{ repo: "a/sd15-gguf", kompletny: true, nazwa_rodziny: "Stable Diffusion 1.x", sprawdzone: true,
      rozmiar_calkowity: 1.6e9, zainstalowano: "2026-11-06T12:00:00" }];
    return new Response(JSON.stringify(dane), { headers: { "Content-Type": "application/json" } });
  };
  w.location.hash = "#modele"; await czekajNa(() => [...d.querySelectorAll("#tabela-modeli tr")].some((tr) => /Grafika|Muzyka/.test(tr.textContent)), 5000);
  const wierszeGrafiki = [...d.querySelectorAll("#tabela-modeli tr")].filter((tr) => /Grafika|Muzyka/.test(tr.textContent));
  const przyciski = wierszeGrafiki[0] ? [...wierszeGrafiki[0].querySelectorAll("button")].map((b) => b.textContent.trim()) : [];
  wynik(wierszeGrafiki.length >= 1 && przyciski.includes("Studio") && przyciski.includes("Odinstaluj")
    && Number($("liczba-modeli").textContent) >= wierszeGrafiki.length, "Zainstalowane: modele graficzne z plakietką, „Studio” i „Odinstaluj”");
  [...wierszeGrafiki[0].querySelectorAll("button")].find((b) => b.textContent.trim() === "Odinstaluj").click(); await czekaj(100);
  wynik($("okno-potwierdz").open && /zostają./.test($("potwierdz-tekst").textContent), "Zainstalowane: odinstalowanie grafiki z potwierdzeniem");
  w.eval("em.potwierdz.close()"); await czekaj(100);
  w.location.hash = "#czat"; await czekaj(200);
  w.fetch = zwyklyFetch;

  // aktualizacje modeli (D75): plakietka, opis zmian, nowsza wersja, okno z listą plików
  const ids = [...d.querySelectorAll("[id]")].map((e) => e.id);
  wynik(ids.length === new Set(ids).size, "HTML: każde id tylko raz");
  w.location.hash = "#modele"; await czekaj(400);
  await w.eval(`(() => { stanModeli.grafika = []; stanModeli.lista = [{ id: "autor/Model-v1.0-GGUF", kompletny: true, format: "gguf", kwantyzacja_pliku: "Q4_K_M",
    parametry: 7e9, rozmiar: 4.5 * 1024 ** 3, licencja: { kod: "apache-2.0", ocena: "ok" }, zainstalowano: "2026-10-21T12:00:00",
    aktualizacja: { stan: "aktualizacja", do_pobrania: 4.5 * 1024 ** 3, plik_gguf_usuniety: false, nowsze: ["autor/Model-v1.1-GGUF"],
      zmiany: [{ plik: "tokenizer_config.json", rodzaj: "szablon", rozmiar: 12000 }, { plik: "Model.Q4_K_M.gguf", rodzaj: "wagi", rozmiar: 4.5 * 1024 ** 3 },
        { plik: "README.md", rodzaj: "opis", rozmiar: 100 }] } }]; renderujTabele(); })()`);
  const wiersz = d.querySelector("#tabela-modeli tr");
  const opisy = [...wiersz.querySelectorAll(".opis-aktualizacji")].map((e) => e.textContent);
  wynik(wiersz.querySelector(".plakietka.p-uwaga")?.textContent === "aktualizacja"
    && opisy[0] === "Zmieniono: szablon czatu i tokenizer, plik wag (pobierze 4,5 GB)"
    && opisy[1] === "Nowsza wersja u autora: Model-v1.1-GGUF ›", "aktualizacje: plakietka, opis zmian bez README, nowsza wersja");
  const aktualizujBtn = [...wiersz.querySelectorAll("button")].find((b) => b.textContent.trim() === "Aktualizuj");
  aktualizujBtn.click(); await czekaj(100);
  wynik($("potwierdz-tytul").textContent === "Zaktualizować Model-v1.0-GGUF?"
    && d.querySelectorAll("#potwierdz-szczegoly tr").length === 3 && $("potwierdz-tekst").textContent.includes("Stara wersja zostanie usunięta"),
    "aktualizacje: okno z listą zmienionych plików");
  w.eval("em.potwierdz.close()"); await czekaj(200);
  w.location.hash = "#czat"; await czekaj(300);

  // D123: karta zajęta przez Studio - „Załaduj” czeka (409 karta_zajeta), ponawia co 1 s, „Anuluj czekanie” przerywa
  const fetchKarty = w.fetch;
  let zajeta = 1, zaladowania = 0;
  w.fetch = async (u, o = {}) => {
    if (!/\/api\/silnik\/zaladuj$/.test(String(u))) return fetchKarty(u, o);
    zaladowania++;
    const odp = zaladowania > zajeta ? [{ stan: "laduje" }, 202]
      : [{ detail: "Studio tworzy teraz obraz. Model czatu załaduje się sam, gdy skończy.", kod: "karta_zajeta", czeka_na: "grafika" }, 409];
    return new Response(JSON.stringify(odp[0]), { status: odp[1], headers: { "Content-Type": "application/json" } });
  };
  const przygotujZaladuj = () => w.eval(`el.wyborModelu.replaceChildren(new Option("a/Czeka", "a/Czeka")); el.wyborModelu.value = "a/Czeka";
    stan.silnik = { ...stan.silnik, stan: "brak", model_id: null }; aktualizujKontrolki();`);
  przygotujZaladuj();
  $("przycisk-ladowania").click(); await czekaj(300);
  wynik($("przycisk-ladowania").textContent === "Anuluj czekanie" && $("baner").textContent.startsWith("Studio tworzy teraz obraz"),
    "karta zajęta: „Załaduj” zmienia się w „Anuluj czekanie”, baner podaje powód");
  await czekajNa(() => zaladowania >= 2, 3000); await czekaj(200);
  wynik(zaladowania === 2 && $("przycisk-ladowania").textContent !== "Anuluj czekanie", "karta zajęta: ponowienie po 1 s ładuje model");
  zajeta = Infinity; zaladowania = 0;
  przygotujZaladuj();
  $("przycisk-ladowania").click(); await czekaj(300);
  $("przycisk-ladowania").click(); await czekaj(2500);
  wynik(zaladowania === 1 && $("przycisk-ladowania").textContent !== "Anuluj czekanie", "karta zajęta: „Anuluj czekanie” zatrzymuje zapytania");
  w.fetch = fetchKarty;
  // czat wyładowany przez Studio: zamiast „Najpierw załaduj model” powód, a pole i „Wyślij” czynne
  w.eval(`zastosujStatus({ ...stan.silnik, stan: "brak", model_id: null, blad: null,
    karta: { wlasciciel: "grafika", pracuje: true, powod: "Karta graficzna jest zajęta przez Studio.", czat: {}, blad: null } })`);
  wynik($("pole").placeholder === "Model czatu wróci, gdy Studio skończy obraz." && !$("pole").disabled,
    "czat wyładowany przez Studio: pole czynne, powód zamiast „Najpierw załaduj model”");
  w.eval(`zastosujStatus({ ...stan.silnik, karta: { ...stan.silnik.karta, pracuje: false } })`);
  wynik($("pole").placeholder === "Napisz wiadomość – model czatu wróci po wysłaniu." && !$("wyslij").disabled,
    "karencja po obrazie: „Napisz wiadomość – model czatu wróci po wysłaniu.”");
  await odswiezStatusTestowy(); await czekaj(300);

  console.log(bledy.length ? `\nBŁĘDY (${bledy.length}):\n - ${bledy.join("\n - ")}` : "\nWSZYSTKO OK");
  w.close();
  process.exit(bledy.length ? 1 : 0);
})().catch((e) => { console.log("WYJĄTEK", e); process.exit(2); });
