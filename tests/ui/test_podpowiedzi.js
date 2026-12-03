// Test podpowiedzi (dymków) przy parametrach wyszukiwarki i Ustawień - jsdom na prawdziwym serwerze.
const { JSDOM, VirtualConsole } = require("jsdom");
const BAZA = process.env.CZATAI_ADRES || "http://127.0.0.1:8001/";
const bledy = [];
const wynik = (ok, opis) => console.log(`${ok ? "OK  " : "BŁĄD"} ${opis}`) || (!ok && bledy.push(opis));
const czekaj = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const vc = new VirtualConsole();
  vc.on("jsdomError", (e) => { bledy.push(`jsdom: ${e.message}`); console.log("JS-ERROR", e.message); });
  const dom = await JSDOM.fromURL(BAZA, {
    runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.fetch = (u, o) => fetch(new URL(u, BAZA), o);
      w.matchMedia = () => ({ matches: false, addEventListener() {} });
      w.EventSource = class { addEventListener() {} };
      w.TextDecoderStream = TextDecoderStream;
    },
  });
  const w = dom.window, d = w.document, $ = (id) => d.getElementById(id);
  await new Promise((r) => w.addEventListener("load", r));
  await czekaj(1500);

  const wszystkie = [...d.querySelectorAll("[data-podpowiedz]")];
  wynik(wszystkie.length >= 42, `elementy z podpowiedzią: ${wszystkie.length} (HTML + suwaki)`);
  wynik(wszystkie.every((e) => e.querySelector(".znak-podpowiedzi")), "każdy ma znak „?”");
  wynik(wszystkie.every((e) => e.dataset.podpowiedz.length > 40), "każda podpowiedź to pełne wyjaśnienie (> 40 znaków)");
  const bezOpisu = wszystkie.filter((e) => [...e.querySelectorAll("input, select, textarea")]
    .some((p) => !(p.getAttribute("aria-describedby") || "").includes("podpowiedz-")));
  wynik(bezOpisu.length === 0, `pola mają opis dla czytników ekranu (aria-describedby)${bezOpisu.length ? ": brak w " + bezOpisu.length : ""}`);

  const grupy = {
    wyszukiwarka: ["fraza", "sortuj", "rozmiar", "f-bez-cenzury", "f-polski", "f-wolne", "f-ukryj-bazowe", "f-gated",
      "f-bez-safetensors", "f-skwantowane", "f-dopasowanie", "f-rodzina", "f-kontekst"],
    ustawienia: ["folder-modeli", "nowy-token", "max-kontekst", "domyslny-prompt", "glos-jezyk",
      "glos-tempo", "glos-czytaj-auto", "glos-na-biezaco", "glos-pauza", "glos-ukryj-tekst", "domyslne-temperature", "domyslne-top_p", "domyslne-top_k",
      "domyslne-max_new_tokens", "domyslne-repetition_penalty"],
  };
  for (const [nazwa, idy] of Object.entries(grupy)) {
    const brak = idy.filter((id) => !$(id)?.closest("[data-podpowiedz]"));
    wynik(brak.length === 0, `${nazwa}: każdy parametr ma podpowiedź${brak.length ? " - brak: " + brak.join(", ") : ""}`);
  }
  for (const grupa of ["kwantyzacja", "motyw", "akcent"]) {
    wynik(!!d.querySelector(`[data-ustawienie="${grupa}"]`).closest("[data-podpowiedz]"), `przełącznik „${grupa}” ma podpowiedź`);
  }

  // decyzja użytkownika: dymek tylko po najechaniu na znak „?”, znika od razu po odsunięciu wskaźnika
  const dymek = $("dymek-podpowiedzi");
  const rodzina = $("f-rodzina").closest("[data-podpowiedz]");
  rodzina.dispatchEvent(new w.MouseEvent("mouseover", { bubbles: true }));
  $("f-rodzina").dispatchEvent(new w.MouseEvent("mouseover", { bubbles: true }));
  wynik(dymek.hidden, "najechanie na wiersz i pole (bez znaku „?”) nie pokazuje dymka");
  const znak = rodzina.querySelector(".znak-podpowiedzi");
  znak.dispatchEvent(new w.MouseEvent("mouseover", { bubbles: true }));
  wynik(!dymek.hidden && dymek.textContent.includes("Bielik i PLLuM"), "najechanie na znak „?” pokazuje dymek z wyjaśnieniem");
  wynik(dymek.getAttribute("role") === "tooltip", "dymek ma rolę tooltip");
  znak.dispatchEvent(new w.MouseEvent("mouseout", { bubbles: true }));
  wynik(dymek.hidden, "odsunięcie wskaźnika od „?” chowa dymek natychmiast (bez opóźnienia)");
  $("glos-tempo").dispatchEvent(new w.FocusEvent("focusin", { bubbles: true }));
  wynik(dymek.hidden, "fokus z klawiatury nie pokazuje dymka (opis dla czytnika ekranu zostaje)");
  znak.dispatchEvent(new w.MouseEvent("mouseover", { bubbles: true }));
  d.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  wynik(dymek.hidden, "Esc chowa dymek");

  console.log(bledy.length ? `\nBŁĘDY (${bledy.length}):\n - ${bledy.join("\n - ")}` : "\nWSZYSTKO OK");
  w.close();
  process.exit(bledy.length ? 1 : 0);
})().catch((e) => { console.log("WYJĄTEK", e); process.exit(2); });
