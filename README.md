# Telangana Gram Panchayat Delimitation (2018)

Official 2018-08-01 Telangana Gazette Extraordinary (Part VII) Gram Panchayat
roster covering all **30 rural districts** created under the Telangana Panchayat
Raj Act, 2018 (**12,733 Gram Panchayats**, 2011 population subtotal
20,224,606 across 12,732 reported cells).

## Release Data

| File | Description |
| --- | --- |
| [`data/release/telangana_2018_gram_panchayats.parquet`](data/release/telangana_2018_gram_panchayats.parquet) | Typed Parquet table (12,733 rows, 8 columns) |
| [`data/release/telangana_2018_gram_panchayats.csv`](data/release/telangana_2018_gram_panchayats.csv) | UTF-8 CSV twin |
| [`data/raw/gazette_2018/acquisition_manifest.csv`](data/raw/gazette_2018/acquisition_manifest.csv) | Source archive URLs, dates, and filenames for all 58 downloaded Part VII PDFs (30 district rosters dated 2018-08-01) |

### Columns

- `source_pdf`: Gazette PDF filename from `archive.org` (`in.gazette.telangana.2018-08-01.*.pdf`)
- `page`: 1-indexed page number in the source PDF
- `district`: District name (uppercase, 30 rural districts)
- `sl_no`: District-level sequential serial number (`1..N` with zero gaps on all 30 districts)
- `assembly_constituency`: Assembly constituency name
- `mandal`: Mandal (block) name
- `gram_panchayat`: Gram Panchayat name
- `population_2011`: 2011 Census population listed in the Gazette (1 missing cell in Wanaparthy)

## Usage

```python
import pandas as pd

df = pd.read_parquet("data/release/telangana_2018_gram_panchayats.parquet")
print(df.shape)
print(df.head())
```

## Extraction & Verification

Each Gazette PDF embeds Calibri/Cambria Type 1C font subsets with custom
CID-to-GID `/Differences` arrays sharing a deterministic glyph-ID table
(`/g4`–`/g29` = `A`–`Z`, `/g131`–`/g156` = `a`–`z`, `/g882`–`/g891` = `0`–`9`).
[`scripts/extract_2018_gazette.py`](scripts/extract_2018_gazette.py) inverts
each font's `/Differences` table directly, without OCR. Each character belongs to the
cell containing its center. Cropping by any overlap previously joined text
across row boundaries in 696 rows. One further name continues across
pages 8 and 9 in Ranga Reddy (serial 152). For example, Jangaon
page 6 lists Jangaon at serial 99 and starts Ghanapur (Stn) at 100.

The roster has 132 distinct Assembly constituency strings and 532 nonempty
mandal strings (537 district–mandal pairs). Spelling and case vary. Use dated
geographic identifiers before counting jurisdictions. The Gazette leaves
the mandal blank at Karimnagar 169 and the council blank at Mahabubnagar 383.
Preserve those blanks when reading the CSV.

```bash
python3 scripts/extract_2018_gazette.py
pytest -q
```
