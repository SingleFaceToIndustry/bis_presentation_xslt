# Exempelfiler

Exempelinstanser för att testa och demonstrera stylesheetsen. Grundfilerna hänger ihop i ett och samma fiktiva affärsflöde:
Byggbolaget Norrland AB köper byggmaterial från Bygghandel Mälardalen AB till arbetsplatsen Kv. Linden i Sundsvall
(katalog → order → ordersvar → leveransavisering → faktura → kreditnota).

| Fil | Dokumenttyp | Stylesheet |
|---|---|---|
| Catalogue.xml | Peppol Catalogue (T19) | Stylesheet_BIS-Catalogue.xsl |
| Order.xml | Peppol Order (T01) | Stylesheet_BIS-Order.xsl |
| OrderResponse.xml | Peppol Order Response (T76), accepterad med ändring | Stylesheet_BIS-OrderResponse.xsl |
| DespatchAdvice.xml | Peppol Despatch Advice (T16), med delleverans och farligt gods | Stylesheet_BIS-DespatchAdvice.xsl |
| Invoice.xml | Peppol BIS Billing 3 Invoice (SEK, bankgiro) | Stylesheet_BIS-BILLING-3_Invoice+CreditNote.xsl |
| CreditNote.xml | Peppol BIS Billing 3 Credit Note (SEK, bankgiro) | Stylesheet_BIS-BILLING-3_Invoice+CreditNote.xsl |
| Invoice_EUR.xml | Faktura i EUR: utländsk säljare, skatterepresentant, momsvaluta SEK, momspunktsdatum, momsbefriad rad, betalningsmottagare, SEPA-autogiro | Stylesheet_BIS-BILLING-3_Invoice+CreditNote.xsl |
| CreditNote_EUR.xml | Delkreditering av Invoice_EUR.xml | Stylesheet_BIS-BILLING-3_Invoice+CreditNote.xsl |
| Invoice_Kort.xml | Kvittofaktura betald med kort | Stylesheet_BIS-BILLING-3_Invoice+CreditNote.xsl |
| CreditNote_Kort.xml | Kreditering till kort av Invoice_Kort.xml | Stylesheet_BIS-BILLING-3_Invoice+CreditNote.xsl |

Alla filer kan också köras genom Stylesheet_BIS-Combined.xsl.

## Täckning

Filerna täcker tillsammans samtliga element och attribut i Peppols syntax för novemberreleasen 2026
(docs.peppol.eu/poacc/upgrade-3/upcoming och docs.peppol.eu/poacc/billing/3.0/upcoming):
Order, Order Response, Despatch Advice och Catalogue i var sin fil; Invoice respektive Credit Note
i kombinationen av SEK-, EUR- och kortvarianten. Varianterna behövs eftersom vissa fält inte får förekomma
tillsammans (t.ex. momspunktsdatum och periodkod, olika betalsättskoder i samma dokument, momsvaluta
som måste skilja sig från fakturavalutan).

Filerna är validerade mot UBL 2.1-schemat och Peppols schematron
(CEN-EN16931-UBL + PEPPOL-EN16931-UBL för faktura/kreditnota, PEPPOLBIS-T01/T76/T16/T19 för övriga),
utan fel eller varningar.

Alla organisationer, personer, organisationsnummer, GLN, GTIN, SSCC, IBAN och bankgironummer är påhittade
(men har giltiga kontrollsiffror där sådana kontrolleras).

Mappen ligger utanför release-zippen eftersom workflowen bara packar `*.xml`/`*.xsl` i rotkatalogen.
