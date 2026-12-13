# Evaluation results: gemini

- Extractor: **gemini**
- Files: 51 (66 labelled invoices)
- Document success rate: **100.0%** (failure rate 0.0%)
- Corrupted files rejected cleanly: 3/3
- Overall field accuracy: **98.7%**
- Line items exact match: 100.0%
- Injected total errors detected: 3/3
- Clean invoices wrongly flagged with errors: 0/63

| Field | Accuracy |
|---|---|
| invoice_number | 93.9% |
| invoice_date | 100.0% |
| supplier_name | 98.5% |
| customer_name | 97.0% |
| subtotal | 100.0% |
| tax | 100.0% |
| total | 100.0% |
| currency | 100.0% |

| Category | Files | Field accuracy | Line items exact | Mean seconds |
|---|---|---|---|---|
| digital_pdf | 15 | 100.0% | 100.0% | 1.112 |
| digital_pdf_multi | 1 | 100.0% | 100.0% | 5.991 |
| scanned_png | 9 | 94.4% | 100.0% | 8.749 |
| scanned_jpg | 6 | 95.8% | 100.0% | 1.436 |
| scanned_tiff | 3 | 100.0% | 100.0% | 1.589 |
| scanned_pdf | 4 | 96.9% | 100.0% | 3.24 |
| xlsx_single | 4 | 100.0% | 100.0% | 0.062 |
| xlsx_register | 1 | 100.0% | 100.0% | 0.754 |
| xls_register | 1 | 100.0% | 100.0% | 0.033 |
| csv_single | 3 | 100.0% | 100.0% | 0.005 |
| csv_register | 1 | 100.0% | 100.0% | 0.004 |
| corrupted | 3 | n/a | n/a | 0.018 |

Processing time per file: mean 2.527s, median 1.209s, p95 4.257s, max 65.239s, total 128.87s

## Field errors

| File | Invoice | Field | Expected | Got |
|---|---|---|---|---|
| scan_medium_02.png | INV01147 | invoice_number | INV01147 | INVO1147 |
| scan_medium_04.png | INV01161 | invoice_number | INV01161 | INVO1161 |
| scan_light_07.jpg | INV01182 | invoice_number | INV01182 | INVO1182 |
| scan_heavy_13.png | BL/2026/1224 | customer_name | Contoso Pharmaceuticals | contoso pharmaceuticais |
| scan_heavy_15.png | BL/2026/1238 | customer_name | Initech Holdings | tinitech holdings |
| scan_heavy_16.jpg | BL/2026/1245 | supplier_name | Meghna Steel Works | meghna steet works |
| scanned_pdf_heavy_03.pdf | INV01280 | invoice_number | INV01280 | INVO1280 |
