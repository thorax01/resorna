# resorna

Fråga om familjens resor med AI som körs **helt på den egna datorn**
(grafikkortet, via [Ollama](https://ollama.com)). Inga resedokument skickas någonstans,
och resemappen (`C:/Tho/Resor`) läses bara – ingenting där ändras.

- **Fråga om resorna** – t.ex. "Vart åkte vi i augusti 2018?" eller "Hur länge var vi i Vietnam?".
  Svaret bygger på reselistan (vart, när, hur länge) och på de dokument som passar frågan bäst,
  med hänvisningar som går att klicka på för att läsa dokumentet.
- **Resorna** – alla resor år för år, med datum, antal dagar, platser och dokument.
- **Tidslinje** – varje resa som en stapel över årets månader.

Bara resmapparna tas med: lösa filer i resemappens rot hoppas över, liksom mappar med
"xx" i namnet (idéer och planer utan år, t.ex. `Paris20xx`). Det styrs av
`hoppa_over_resmappar_med` i `config.json` (`[]` tar med xx-mapparna igen).

### Resemejl

Mejlen i Thunderbirds resemapp (`mejlmapp` i `config.json`, t.ex. Gmail-mappen `Alla_Resor`)
läses också – bara läsning, ingenting i Thunderbird ändras, och inga andra mejlmappar rörs.
Bokningsbekräftelser ger exakta datum för flyg, hotell och färjor, och text ur bifogade
PDF:er tas med. Varje mejlmapp kopplas till resmappen med samma namn ("Costa Rica 2023" ->
`CostaRica2023`); avvikande namn kopplas i `mejl_koppling`, och `""` betyder att mapparna bara
blir sökbar text (t.ex. flygbolag). Mejlmappar utan resmapp (t.ex. `Visby2020`) blir egna resor.

Reselistan tas fram av språkmodellen ur mappnamn, filnamn, schemafiler (Excel), bokningar
och dagböcker. Den kan innehålla fel – kontrollera, och rätta i `config.json` (se nedan).
Bilder och filmer läses inte, men datum i deras filnamn (t.ex. `20181118_123456.jpg`) används.

## Kräver

- Python 3.10+ med `numpy`, `pypdf` och `openpyxl` (`pip install numpy pypdf openpyxl`),
  och `pillow` om ikonen ska ritas om
- Ollama med en chattmodell och en embeddingmodell:
  ```
  ollama pull gemma4:12b
  ollama pull bge-m3
  ```

## Kom igång

1. Kopiera `config.exempel.json` till `config.json` och ange resemappen (`rotmapp`).
2. Kör stegen i tur och ordning:
   ```
   python las_in.py      # dokumenten -> text (ca 1,5 min)
   python indexera.py    # sökindex på grafikkortet (ca 10 min)
   python reselista.py   # reselistan (ca 40 min första gången)
   python server.py      # öppnar http://localhost:8766
   ```
   Har det kommit nya resor eller dokument: kör om alla tre stegen. `reselista.py` minns
   det den redan har gjort och tar bara om de mappar som ändrats. En enstaka mapp:
   `python reselista.py Vietnam2017`.

### Ikon på skrivbordet

Genvägen `Resorna` på skrivbordet har målet `pythonw.exe "<projektmapp>\server.py"`, startplats
i projektmappen och ikonen `resorna.ico`. Den startar Resorna utan fönster (och Ollama om det
inte redan körs) och öppnar sidan i webbläsaren. Knappen **Avsluta** uppe till höger stänger.
Klickar man på ikonen när programmet redan körs öppnas bara sidan. Utskrifter hamnar i
`data/server.log`. Ikonen ritas med `python scripts/ikoner.py`.

Det går också att fråga direkt i terminalen: `python sok.py "Vart åkte vi i augusti 2018?"`

## Rätta reselistan

Har språkmodellen fått fel datum eller resmål, lägg en rättelse i `config.json` och kör
`python reselista.py` igen (går fort – inget görs om):

```json
"rattelser": {
  "Island2015": {"start": "2015-06-10", "slut": "2015-06-17"},
  "Indien20xx": {"status": "idé"}
}
```

Nyckeln är mappens namn (som det står under "Mapp" på sidan). Fälten som kan rättas är
`resmal`, `land`, `platser`, `start`, `slut`, `status` (`genomförd`, `planerad`, `idé`,
`ingen resa`) och `sammanfattning`. `"status": "ingen resa"` tar bort mappen ur listan.

## Filer

- `resor.py` – inställningar, sökvägar och anrop till Ollama
- `las_in.py`, `indexera.py`, `reselista.py` – stegen ovan
- `sok.py` – frågorna (instruktionen till språkmodellen står överst)
- `server.py` + `web/index.html` – webbsidan (bara standardbiblioteket, inga externa skript)
- `data/` – allt som räknas fram ur resedokumenten. Checkas **inte** in, liksom `config.json`.
