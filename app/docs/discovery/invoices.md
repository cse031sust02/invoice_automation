# Sample Invoices

12 real-world samples from the last two months. Each one shows a different case the system must handle. They are also the test set for the accuracy evaluation.

| # | Kind | Supplier | Invoice no. | Total | Special case | Expected |
|---|---|---|---|---|---|---|
| 01 | PDF (text) | 株式会社山田製作所 | YM-2026-0107 | ¥334,400 | No units printed | Ready |
| 02 | PDF (text), 2 pages | 大阪機械工業株式会社 | OSK-26-0112 | ¥1,560,988 | 26 lines over 2 pages | Ready |
| 03 | PDF (text) | 東京フーズ株式会社 | TF-2026-0115 | ¥125,357 | 8% and 10% tax; no units | Ready |
| 04 | Scan | 有限会社佐藤商店 | SATO-260118 | ¥240,900 | Handwritten receipt stamp | Ready |
| 05 | Scan | みらいITソリューションズ株式会社 | MIT-2026-011 | ¥436,700 | Lines without quantity / price | Ready |
| 06 | Scan | ヤマダ製作所 (alias) | YM-2026-0122 | ¥102,300 | Supplier printed as an alias | Ready |
| 07 | Scan | 株式会社山田製作所 | YM-2026-0107 | ¥334,400 | Scanned copy of 01 | Can't register (duplicate) |
| 08 | Scan | 東京フーズ株式会社 | TF-2026-0125 | ¥118,936 | Due date changed by hand (2/25 → 3/15) | Needs review |
| 09 | PDF (image only) | 大阪機械工業株式会社 | OSK-26-0128 | ¥147,497 | Printed total ¥1 more than the lines | Needs review |
| 10 | Scan | 新星ロジスティクス株式会社 | SSL-2026-0203 | ¥214,280 | Supplier not in the partner master | Can't register |
| 11 | Scan | 有限会社佐藤商店 | SATO-260205 | ¥125,070 | Japanese era dates (令和8年) | Ready |
| 12 | Scan | みらいITソリューションズ株式会社 | MIT-2026-014 | ¥594,000 | Discount printed as △30,000 | Ready |

**Expected result:** 8 registered (¥3,519,715), 2 need review, 2 can't register.

## What this means for the design

- Layouts differ by supplier, so we use an LLM that reads images rather than templates per supplier.
- Scans and image-only PDFs are common, so we cannot rely on a PDF text layer.
- Handwriting can change data (08) or be harmless (04). The LLM reports it; the rules decide.
- The LLM can attach handwriting to the wrong field (08: every Gemini Flash model tried put the due-date change on the bank account). Rules must not rely on where the LLM says a mark is.
- A printed total can be wrong (09). We must compare printed and calculated totals ourselves.
- Duplicates happen even within one upload (07). Check the batch, our records and the accounting system.
