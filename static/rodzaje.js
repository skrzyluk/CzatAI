"use strict";
/* CzatAI - Ustawienia → Rodzaje rozmowy (D53): imię, płeć i głos rozmówcy, poziom emocji, opis relacji.
   Zwykła rozmowa ma tylko głos i emocje (D56: wszędzie głos z emocjami).
   Korzysta z app.js (api, stan, NAZWY_RODZAJOW, NAGLOWEK_CZATAI, opisBledu), glos.js (przygotujGlos)
   i ustawienia.js (zapiszUstawienie, zapiszZOpoznieniem, statusUstawien, zaznacz). */

const PROBKI_RODZAJOW = {
  "": "Dzień dobry. Tak brzmi mój głos, kiedy czytam odpowiedzi w zwykłej rozmowie.",
  wlasna: "Cześć! Tak brzmi mój głos. Opowiesz mi, co u ciebie słychać?",
  przyjacielska: "Siema! No weź, opowiadaj, co tam u ciebie, bo umieram z ciekawości! Hahaha, serio!",
  milosna: "Kochanie, tak się cieszę, że jesteś. Brakowało mi ciebie przez cały dzień.",
  profesjonalna: "Dzień dobry. Mam kilka uwag do materiałów. Omówimy je jutro na spotkaniu?",
};
const formy = {}; // klucz rodzaju ('' = zwykła rozmowa) -> pola formularza

const jestWlasna = (klucz) => klucz.startsWith("wlasna-");  // D69: tylko własne postacie można usunąć
const domyslnyRodzaj = (klucz) => stan.ustawienia.domyslne_rodzaje[klucz] || stan.ustawienia.nowa_postac;

function rodzajZFormularza(klucz) {
  const f = formy[klucz], d = domyslnyRodzaj(klucz);
  return { imie: f.imie.value.trim() || d.imie, plec: f.plec.value, glos: f.glos.value, emocje: Number(f.emocje.value),
    opis: f.opis.value.trim() || d.opis, ...(jestWlasna(klucz) ? { nazwa: f.nazwa.value.trim() || d.nazwa } : {}) };
}

// wszystko naraz: zapis z opóźnieniem ma jeden licznik, więc szybka zmiana dwóch kart zgubiłaby pierwszą
function zmianyFormularza() {
  const rodzaje = Object.fromEntries(Object.keys(formy).filter(Boolean).map((k) => [k, rodzajZFormularza(k)]));
  return { rodzaje, glos_zwykly: formy[""].glos.value, glos_emocje: Number(formy[""].emocje.value) };
}
const zapiszRodzaj = () => zapiszZOpoznieniem(zmianyFormularza());
const opisEmocji = (v) => `${Number(v).toFixed(2).replace(".", ",")}`;

function budujRodzaj(klucz, u) {
  const nazwa = klucz || "zwykla";
  const id = (pole) => `rodzaj-${nazwa}-${pole}`;
  const karta = document.createElement("div");
  karta.className = "karta-rodzaju";
  const wlasna = jestWlasna(klucz);
  karta.innerHTML = `
    <div class="naglowek-rodzaju"><h3 class="podtytul-ustawien">${klucz ? (NAZWY_RODZAJOW[klucz] || "") : "Zwykła rozmowa"}</h3>
      ${wlasna ? `<button class="btn btn-male btn-odinstaluj" type="button" data-usun>Usuń</button>` : ""}</div>
    ${wlasna ? `<div class="wiersz-ustawien">
      <label class="etykieta-ustawien" for="${id("nazwa")}">Nazwa rodzaju</label>
      <input id="${id("nazwa")}" class="pole-tekstu pole-imienia" maxlength="40" autocomplete="off">
    </div>` : ""}
    ${klucz ? `<div class="wiersz-ustawien">
      <label class="etykieta-ustawien" for="${id("imie")}">Imię rozmówcy</label>
      <input id="${id("imie")}" class="pole-tekstu pole-imienia" maxlength="40" autocomplete="off">
      <label class="sr" for="${id("plec")}">Płeć rozmówcy</label>
      <select id="${id("plec")}" class="pole-wyboru" title="Płeć rozmówcy - jak mówi o sobie (zrobiłem / zrobiłam)">
        <option value="m">mężczyzna</option><option value="k">kobieta</option></select>
    </div>` : ""}
    <div class="wiersz-ustawien">
      <label class="etykieta-ustawien" for="${id("glos")}">Głos</label>
      <select id="${id("glos")}" class="pole-wyboru"></select>
      <button class="btn btn-male" type="button" data-odsluch>Odsłuchaj</button>
    </div>
    <div class="wiersz-ustawien">
      <label class="etykieta-ustawien" for="${id("emocje")}">Emocje głosu</label>
      <input id="${id("emocje")}" type="range" min="0.25" max="2" step="0.05" class="suwak-tempa"
        title="Mniej - spokojnie i równo, więcej - żywo i ekspresyjnie (za dużo może zniekształcać słowa)">
      <output for="${id("emocje")}"></output>
    </div>
    ${klucz ? `<div class="pole-panelu">
      <label class="tekst-etykiety" for="${id("opis")}">Opis relacji i słownictwa</label>
      <textarea id="${id("opis")}" rows="5" maxlength="5000"></textarea>
    </div>
    ${wlasna ? "" : `<div class="wiersz-ustawien"><button class="btn btn-male" type="button" data-domyslny>Przywróć domyślny opis</button></div>`}` : ""}`;
  const pole = (n) => karta.querySelector(`#${id(n)}`);
  const f = { imie: pole("imie"), plec: pole("plec"), glos: pole("glos"), emocje: pole("emocje"),
    wartosc: karta.querySelector("output"), opis: pole("opis"), nazwa: pole("nazwa"), tytul: karta.querySelector("h3") };
  formy[klucz] = f;
  for (const p of [f.imie, f.opis]) p?.addEventListener("input", zapiszRodzaj);
  f.nazwa?.addEventListener("input", () => { f.tytul.textContent = f.nazwa.value.trim() || "Własna postać"; zapiszRodzaj(); });
  karta.querySelector("[data-usun]")?.addEventListener("click", async () => {
    const nazwa = f.nazwa.value.trim() || "tę postać";
    if (!await potwierdz({ tytul: `Usunąć postać „${nazwa}”?`, tak: "Usuń", niebezpieczne: true,
      tekst: "Zapisane z nią rozmowy zostaną, ale staną się zwykłymi rozmowami." })) return;
    try {
      const u = await api(`/api/rodzaje/${klucz}`, { method: "DELETE" });
      poZmianieUstawien(u);
      wypelnijUstawienia(u);
      statusUstawien("Usunięto postać");
    } catch (e) { statusUstawien(e.message, true); }
  });
  for (const p of [f.plec, f.glos]) p?.addEventListener("change", zapiszRodzaj);
  f.emocje.addEventListener("input", () => { f.wartosc.textContent = opisEmocji(f.emocje.value); zapiszRodzaj(); });
  karta.querySelector("[data-domyslny]")?.addEventListener("click", () => {
    f.opis.value = domyslnyRodzaj(klucz).opis;
    zapiszUstawienie(zmianyFormularza(), "Przywrócono domyślny opis");
  });
  const odsluch = karta.querySelector("[data-odsluch]");
  odsluch.addEventListener("click", async () => {
    odsluch.disabled = true;
    statusUstawien("Przygotowuję głos… pierwsze uruchomienie trwa do pół minuty");
    try {
      await zapiszUstawienie(zmianyFormularza()); // odsłuch z bieżącymi ustawieniami
      await przygotujGlos(); // glos.js: karta dla głosu
      const odp = await fetch("/api/glos/mow", { method: "POST", headers: { "Content-Type": "application/json", ...NAGLOWEK_CZATAI },
        body: JSON.stringify({ tekst: PROBKI_RODZAJOW[wlasna ? "wlasna" : klucz], rodzaj: klucz }) });
      if (!odp.ok) throw new Error(opisBledu(await odp.json().catch(() => null), odp.status));
      statusUstawien("Odtwarzam próbkę");
      const audio = new Audio(URL.createObjectURL(await odp.blob()));
      audio.playbackRate = Number(stan.ustawienia?.glos_tempo) || 1;
      await audio.play();
    } catch (e) {
      statusUstawien(e.message, true);
    } finally {
      odsluch.disabled = false;
    }
  });
  return karta;
}

function wypelnijRodzaje(u) {
  const lista = $("rodzaje-lista");
  const klucze = ["", ...Object.keys(NAZWY_RODZAJOW), ...Object.keys(u.rodzaje).filter(jestWlasna)];
  if (klucze.join("|") !== Object.keys(formy).join("|")) {  // pierwszy raz albo dodana / usunięta postać (D69)
    for (const k of Object.keys(formy)) delete formy[k];
    lista.replaceChildren(...klucze.map((k) => budujRodzaj(k, u)));
  }
  zaznacz("rozmowa_forma", u.rozmowa_forma);
  const glosy = Object.entries(u.glosy_modelu || u.glosy_chatterbox);  // D103: głosy wybranego modelu czytania
  for (const [klucz, f] of Object.entries(formy)) {
    const r = klucz ? { ...domyslnyRodzaj(klucz), ...u.rodzaje[klucz] } : { glos: u.glos_zwykly, emocje: u.glos_emocje };
    if ([...f.glos.options].map((o) => o.value).join() !== glosy.map(([n]) => n).join()) {
      f.glos.replaceChildren(...glosy.map(([n, o]) => new Option(n.startsWith("wlasny-") ? `${o} (własny)` : `${n} – ${o}`, n)));  // D117
    }
    f.emocje.closest(".wiersz-ustawien").hidden = u.emocje_modelu === false;  // suwak tylko w modelu z emocjami
    if (f.nazwa && document.activeElement !== f.nazwa) { f.nazwa.value = r.nazwa; f.tytul.textContent = r.nazwa; }
    // nie nadpisuj pola w trakcie pisania (odpowiedź na wcześniejszy zapis cofnęłaby tekst)
    if (f.imie && document.activeElement !== f.imie) f.imie.value = r.imie;
    if (f.opis && document.activeElement !== f.opis) f.opis.value = r.opis;
    if (document.activeElement !== f.emocje) { f.emocje.value = r.emocje; f.wartosc.textContent = opisEmocji(r.emocje); }
    if (f.plec) f.plec.value = r.plec;
    // głos spoza modelu (np. „baryton” w Supertonicu) - lista pokazuje ten, którym model faktycznie czyta
    f.glos.value = glosy.some(([n]) => n === r.glos) ? r.glos : (u.glosy_domyslne?.[r.plec || "m"] || glosy[0]?.[0]);
  }
}

// D69: nowa własna postać - od razu zapisana z domyślnymi wartościami, gotowa do edycji
$("dodaj-postac").addEventListener("click", async () => {
  const klucz = `wlasna-${Math.random().toString(36).slice(2, 10).padEnd(4, "0")}`;
  const u = await zapiszUstawienie({ rodzaje: { [klucz]: { ...stan.ustawienia.nowa_postac } } }, "Dodano postać");
  if (u) formy[klucz]?.nazwa.focus();
});
