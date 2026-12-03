"use strict";
/* CzatAI - obrazy w wiadomościach (6.5.3, D76): spinacz, wklejanie i przeciąganie, miniatury, podgląd.
   Obraz jest pomniejszany w przeglądarce do 1568 px dłuższego boku (JPEG) i zapisywany z rozmową w meta.obrazy.
   Korzysta z app.js (stan, el, nowy, pokazBaner, modelGotowy). */

const MAKS_BOK = 1568;
const MAKS_OBRAZOW_WIAD = 8;
const TYPY_OBRAZOW = ["image/png", "image/jpeg", "image/webp", "image/gif"];
const eo = { zalaczniki: $("zalaczniki"), dodaj: $("dodaj-obraz"), plik: $("plik-obrazu"), ramka: el.pole.closest(".ramka-pola"),
  podglad: $("podglad-obrazu"), podgladObraz: nowy("img") };
// obraz podglądu tworzony tutaj: w HTML byłby pustym <img> bez src, dopóki ktoś nie kliknie miniatury
Object.assign(eo.podgladObraz, { id: "podglad-obrazu-img", alt: "Obraz z wiadomości" });
eo.podglad.prepend(eo.podgladObraz);
stan.zalaczniki = [];  // data URL obrazów czekających na wysłanie

/** Plik -> data URL JPEG po pomniejszeniu (zrzuty 4K mają kilka MB, a model i tak widzi najwyżej ok. 2,5 Mpx). */
async function przygotujObraz(plik) {
  const bitmapa = await createImageBitmap(plik);  // GIF: pierwsza klatka
  const skala = Math.min(1, MAKS_BOK / Math.max(bitmapa.width, bitmapa.height));
  const plotno = document.createElement("canvas");
  plotno.width = Math.round(bitmapa.width * skala);
  plotno.height = Math.round(bitmapa.height * skala);
  const kontekst = plotno.getContext("2d");
  kontekst.fillStyle = "#fff";  // przezroczystość PNG -> białe tło (JPEG nie ma kanału alfa)
  kontekst.fillRect(0, 0, plotno.width, plotno.height);
  kontekst.drawImage(bitmapa, 0, 0, plotno.width, plotno.height);
  bitmapa.close?.();
  return plotno.toDataURL("image/jpeg", 0.88);
}

async function dodajObrazy(pliki) {
  const nagrania = typeof jestNagraniem === "function" ? [...pliki].filter(jestNagraniem) : [];  // D94: nagrania.js
  if (nagrania.length) await dodajNagrania(nagrania);
  const obrazy = [...pliki].filter((p) => TYPY_OBRAZOW.includes(p.type));
  if (!obrazy.length) {
    if (pliki.length && !nagrania.length) pokazBaner("Można dodać tylko obrazy PNG, JPEG, WebP albo GIF"
      + (stan.silnik.dzwiek ? " oraz nagrania (WAV, MP3, M4A, OGG, FLAC, WEBM)." : "."));
    return;
  }
  if (!stan.silnik.obrazy) {
    pokazBaner("Załadowany model nie widzi obrazów. Wybierz model z obsługą obrazów (Modele → plakietka „obrazy”).");
    return;
  }
  for (const p of obrazy) {
    if (stan.zalaczniki.length >= MAKS_OBRAZOW_WIAD) {
      pokazBaner(`Najwyżej ${MAKS_OBRAZOW_WIAD} obrazów w jednej wiadomości.`);
      break;
    }
    try {
      stan.zalaczniki.push(await przygotujObraz(p));
    } catch {
      pokazBaner(`Nie udało się odczytać obrazu ${p.name || ""}.`.replace(" .", "."));
    }
  }
  renderujZalaczniki();
  el.pole.focus();
}

function renderujZalaczniki() {
  const nagrania = typeof kafelkiNagran === "function" ? kafelkiNagran() : [];  // D94
  eo.zalaczniki.hidden = !stan.zalaczniki.length && !nagrania.length;
  eo.zalaczniki.replaceChildren(...stan.zalaczniki.map((url, i) => {
    const kafel = nowy("div", "zalacznik");
    const img = nowy("img");
    img.src = url;
    img.alt = `Obraz ${i + 1}`;
    const usun = nowy("button", "usun-zalacznik", "×");
    usun.type = "button";
    usun.setAttribute("aria-label", `Usuń obraz ${i + 1}`);
    usun.addEventListener("click", () => { stan.zalaczniki.splice(i, 1); renderujZalaczniki(); el.pole.focus(); });
    kafel.append(img, usun);
    return kafel;
  }), ...nagrania);
}

/** Obrazy do nowej wiadomości (i wyczyszczenie pola załączników). */
function pobierzZalaczniki() {
  const obrazy = stan.zalaczniki;
  stan.zalaczniki = [];
  renderujZalaczniki();
  return obrazy;
}

/** Miniatury w dymku wiadomości; kliknięcie - podgląd w pełnym rozmiarze. */
function widokObrazow(obrazy) {
  const ramka = nowy("div", "obrazy-wiadomosci");
  obrazy.forEach((url, i) => {
    const b = nowy("button", "miniatura");
    b.type = "button";
    b.setAttribute("aria-label", `Pokaż obraz ${i + 1}`);
    const img = nowy("img");
    img.src = url;
    img.alt = "";
    b.append(img);
    b.addEventListener("click", () => { eo.podgladObraz.src = url; eo.podglad.showModal(); });
    ramka.append(b);
  });
  return ramka;
}

function odswiezSpinacz() {
  const widzi = Boolean(stan.silnik.obrazy) && modelGotowy();
  const slyszy = Boolean(stan.silnik.dzwiek) && modelGotowy();  // D94: także pliki dźwiękowe
  eo.dodaj.disabled = !(widzi || slyszy) || stan.generuje;
  eo.plik.accept = [widzi && TYPY_OBRAZOW.join(","), slyszy && "audio/*,.wav,.mp3,.m4a,.ogg,.opus,.flac,.webm"].filter(Boolean).join(",");
  const co = widzi && slyszy ? "obraz lub nagranie" : slyszy ? "nagranie" : "obraz";
  eo.dodaj.setAttribute("aria-label", `Dodaj ${co}`);
  eo.dodaj.title = widzi || slyszy ? `Dodaj ${co} (albo przeciągnij na pole${widzi ? ", obraz także wklej Ctrl+V" : ""})`
    : modelGotowy() ? "Załadowany model nie widzi obrazów" : "Najpierw załaduj model z obsługą obrazów";
  if (typeof odswiezNagrywanie === "function") odswiezNagrywanie();
}

eo.dodaj.addEventListener("click", () => eo.plik.click());
eo.plik.addEventListener("change", async () => { await dodajObrazy(eo.plik.files); eo.plik.value = ""; });
el.pole.addEventListener("paste", (e) => {
  const pliki = [...(e.clipboardData?.files || [])];
  if (pliki.some((p) => TYPY_OBRAZOW.includes(p.type))) {
    e.preventDefault();  // wklejony zrzut ekranu jako obraz, nie jako nazwa pliku w tekście
    dodajObrazy(pliki);
  }
});
for (const typ of ["dragenter", "dragover"]) {
  eo.ramka.addEventListener(typ, (e) => {
    if (![...(e.dataTransfer?.types || [])].includes("Files")) return;
    e.preventDefault();
    eo.ramka.classList.add("upusc");
  });
}
eo.ramka.addEventListener("dragleave", (e) => { if (!eo.ramka.contains(e.relatedTarget)) eo.ramka.classList.remove("upusc"); });
eo.ramka.addEventListener("drop", (e) => {
  eo.ramka.classList.remove("upusc");
  if (!e.dataTransfer?.files?.length) return;
  e.preventDefault();
  dodajObrazy(e.dataTransfer.files);
});
eo.podglad.addEventListener("click", (e) => { if (e.target === eo.podglad || e.target.closest("[data-zamknij]")) eo.podglad.close(); });
odswiezSpinacz();
