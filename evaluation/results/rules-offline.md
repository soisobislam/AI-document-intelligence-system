# Evaluation results: rules-offline

- Extractor: **none (rule-based)**
- Files: 51 (66 labelled invoices)
- Document success rate: **100.0%** (failure rate 0.0%)
- Corrupted files rejected cleanly: 3/3
- Overall field accuracy: **98.5%**
- Line items exact match: 100.0%
- Injected total errors detected: 3/3
- Clean invoices wrongly flagged with errors: 1/63

| Field | Accuracy |
|---|---|
| invoice_number | 93.9% |
| invoice_date | 100.0% |
| supplier_name | 98.5% |
| customer_name | 97.0% |
| subtotal | 100.0% |
| tax | 100.0% |
| total | 98.5% |
| currency | 100.0% |

| Category | Files | Field accuracy | Line items exact | Mean seconds |
|---|---|---|---|---|
| digital_pdf | 15 | 100.0% | 100.0% | 0.002 |
| digital_pdf_multi | 1 | 100.0% | 100.0% | 0.004 |
| scanned_png | 9 | 94.4% | 100.0% | 0.364 |
| scanned_jpg | 6 | 93.8% | 100.0% | 0.32 |
| scanned_tiff | 3 | 100.0% | 100.0% | 0.334 |
| scanned_pdf | 4 | 96.9% | 100.0% | 0.478 |
| xlsx_single | 4 | 100.0% | 100.0% | 0.017 |
| xlsx_register | 1 | 100.0% | 100.0% | 0.005 |
| xls_register | 1 | 100.0% | 100.0% | 0.01 |
| csv_single | 3 | 100.0% | 100.0% | 0.001 |
| csv_register | 1 | 100.0% | 100.0% | 0.001 |
| corrupted | 3 | n/a | n/a | 0.005 |

Processing time per file: mean 0.162s, median 0.005s, p95 0.458s, max 0.511s, total 8.25s

## Field errors

| File | Invoice | Field | Expected | Got |
|---|---|---|---|---|
| scan_medium_02.png | INV01147 | invoice_number | INV01147 | INVO1147 |
| scan_medium_04.png | INV01161 | invoice_number | INV01161 | INVO1161 |
| scan_light_07.jpg | INV01182 | invoice_number | INV01182 | INVO1182 |
| scan_heavy_13.png | BL/2026/1224 | customer_name | Contoso Pharmaceuticals | contoso pharmaceuticais |
| scan_heavy_15.png | BL/2026/1238 | customer_name | Initech Holdings | tinitech holdings |
| scan_heavy_16.jpg | BL/2026/1245 | supplier_name | Meghna Steel Works | meghna steet works |
| scan_heavy_17.jpg | BL/2026/1252 | total | 5782.04 | None |
| scanned_pdf_heavy_03.pdf | INV01280 | invoice_number | INV01280 | INVO1280 |
