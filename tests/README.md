# Tester

## check_examples.py

Kör exempelfilerna i `examples/` genom `Stylesheet_BIS-Combined.xsl` och rapporterar:

1. **Element och attribut**: hur många av exempelfilens element/attribut som syns i den genererade HTML:en
   (*visas*), som påverkar utdata utan att synas ordagrant (*indirekt*, t.ex. koder som översätts eller belopp
   som formateras), som får saknas enligt `expected_hidden.txt` (*väntat*) och som inte syns alls (*saknas*),
   med en lista över de saknade sökvägarna per fil.
2. **Business terms**: BT-id som stylesheetsen anropar via `LabelName` men som saknas (eller saknar text) i
   `Headlines-BT_<språk>.xml` för varje språk. Ett saknat id ger tom ledtext.
3. Valfritt: BT-/tir-id för varje saknat element, om Peppols strukturfiler anges med `--peppol-structure`.

Med `--output KATALOG` skrivs även visualiseringarna:

- `index.html` – rapporten med varje exempels visualisering inbäddad under dess resultat. Filen är fristående
  (visualiseringarna ligger i själva filen), så den kan öppnas direkt ur artefaktens zip-fil.
- `html/<exempel>.html` – visualiseringen av varje exempelfil, som den genereras av stylesheetet
- `rapport.md` – samma rapport som markdown

Krav: Python 3.8+ och lxml (`pip install lxml`).

```
python tests/check_examples.py                          # rapport till skärmen, språk enligt user_config.xsl
python tests/check_examples.py --lang en                # rendera med engelska ledtexter
python tests/check_examples.py --report rapport.md      # skriv rapporten till fil
python tests/check_examples.py --output testresultat    # rapport + visualiseringar, öppna testresultat/index.html
python tests/check_examples.py examples/Order.xml       # bara vissa filer
python tests/check_examples.py --peppol-structure ../peppol-bis-invoice-3/structure ../poacc-upgrade-3/structure
python tests/check_examples.py --strict                 # exit 1 om något saknas (för CI)
```

Utan `--strict` blir exitkoden 1 bara vid transformationsfel.

### Hur klassningen görs

- Alla värden ersätts med unika markörer i en kopia som transformeras. De markörer som syns räknas som *visas*.
- Distinkta originalvärden (minst 4 tecken och unika i filen) som syns i vanlig utdata räknas också som
  *visas*, inklusive belopp med tusentalsavgränsare.
- För resten tas elementet eller attributet bort ett i taget. Om utdata då ändras räknas det som *indirekt*,
  annars som *saknas*.

### expected_hidden.txt

Glob-mönster mot sökvägarna i rapporten för sådant som medvetet inte visas, t.ex. fasta värden.
Text efter `#` är en förklaring. Ta bort en rad när stylesheetet ska börja visa elementet.

### GitHub Actions

`.github/workflows/test-examples.yml` kör testet vid varje push och pull request, en gång per språk
(`se`, `en`, `pl`). Rapporten visas som sammanfattning på körningen. Rapporten och visualiseringarna laddas
upp som artefakten `testresultat-<språk>`. Sammanfattningen på körningen har en länk till artefakten;
ladda ner den och öppna `index.html`.
Jobbet fallerar bara vid transformationsfel. Lägg till `--strict` i steget *Run check_examples.py*
om det även ska fallera när element eller business terms saknas.
