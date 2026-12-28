#!/usr/bin/env python3
"""Extract all 30 rural district Gram Panchayat tables from the 2018-08-01
Telangana Gazette Extraordinary (Part VII) notifications.

Each PDF embeds Calibri/Arial subsets as Type 1C fonts with custom CID-to-GID
encodings that share a deterministic glyph ID map (/g4-/g29 = A-Z,
/g131-/g156 = a-z, /g882-/g891 = 0-9). Inverting each font's /Differences array
allows digital extraction with zero OCR.
"""

import csv
import os
import re
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import pdfplumber
import pypdf

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "data" / "raw" / "gazette_2018"
OUT_DIR = REPO_ROOT / "data" / "release"
OUT_CSV = OUT_DIR / "telangana_2018_gram_panchayats.csv"
OUT_PARQUET = OUT_DIR / "telangana_2018_gram_panchayats.parquet"

FIELDNAMES = [
    "source_pdf",
    "page",
    "district",
    "sl_no",
    "assembly_constituency",
    "mandal",
    "gram_panchayat",
    "population_2011",
]

GID_MAP = {
    "/g3": " ",
    **{f"/g{4 + i}": chr(ord("A") + i) for i in range(26)},
    **{f"/g{131 + i}": chr(ord("a") + i) for i in range(26)},
    **{f"/g{882 + i}": str(i) for i in range(10)},
    "/g428": "&",
    "/g481": ",",
    "/g484": ".",
    "/g485": ",",
    "/g486": "-",
    "/g512": "/",
    "/g523": "(",
    "/g524": ")",
    "/g527": "(",
    "/g528": ")",
    "/g535": "",
    "/g825": "-",
}

SPECIAL_CHAR_TO_BYTE = {
    "\u2019": 0x27,
    "\u2018": 0x60,
}

DIST_PATTERNS = (
    re.compile(r"GRAM PANCHAYATS IN\s+([A-Z][A-Z\s.&()-]+?)\s+DISTRICT", re.I),
    re.compile(r"Collector,\s*([A-Z][A-Za-z\s.&()-]+?)\s+District", re.I),
)


def extract_district(pdf_path: Path) -> str:
    txt = subprocess.check_output(
        ["pdftotext", "-f", "1", "-l", "1", str(pdf_path), "-"], text=True
    )
    flat = " ".join(txt.split())
    for pat in DIST_PATTERNS:
        m = pat.search(flat)
        if m:
            name = re.sub(r"^THE\s+", "", m.group(1).strip(), flags=re.I)
            name = re.sub(r"\s*-\s*", "-", name)
            return " ".join(name.split()).upper()
    return ""


def char_to_cid(txt: str) -> int:
    if txt.startswith("(cid:") and txt.endswith(")"):
        return int(txt[5:-1])
    if len(txt) == 1:
        if txt in SPECIAL_CHAR_TO_BYTE:
            return SPECIAL_CHAR_TO_BYTE[txt]
        o = ord(txt)
        if o < 128:
            return o
        try:
            return txt.encode("cp1252")[0]
        except UnicodeEncodeError:
            return o
    return -1


def build_font_maps(pdf_path: Path) -> dict[str, dict[int, str]]:
    reader = pypdf.PdfReader(pdf_path)
    fmaps: dict[str, dict[int, str]] = {}
    for pg in reader.pages[1:]:
        fonts = pg.get("/Resources", {}).get("/Font", {})
        for _, v in fonts.items():
            f = v.get_object()
            base = str(f.get("/BaseFont", "")).lstrip("/")
            if base in fmaps:
                continue
            enc = f.get("/Encoding")
            if isinstance(enc, pypdf.generic.IndirectObject):
                enc = enc.get_object()
            if isinstance(enc, dict) and "/Differences" in enc:
                cid_to_gid: dict[int, str] = {}
                code = 0
                for item in enc["/Differences"]:
                    if isinstance(item, int):
                        code = item
                    else:
                        cid_to_gid[code] = str(item)
                        code += 1
                fmaps[base] = cid_to_gid
    return fmaps


def decode_cell(
    page: pdfplumber.page.Page, bbox, fmaps: dict[str, dict[int, str]]
) -> tuple[str, list[str]]:
    if bbox is None:
        return ("", [])
    # Cropping clips overlapping glyphs into both adjacent cells.
    left, top, right, bottom = bbox
    chars = (
        c
        for c in page.chars
        if left <= (c["x0"] + c["x1"]) / 2 < right
        and top <= (c["top"] + c["bottom"]) / 2 < bottom
    )
    out: list[str] = []
    unmapped: list[str] = []
    for ch in chars:
        fn = ch.get("fontname", "")
        if fn in fmaps:
            cid = char_to_cid(ch["text"])
            gid = fmaps[fn].get(cid)
            if gid is None:
                unmapped.append(f"?{cid}")
                continue
            mapped = GID_MAP.get(gid)
            if mapped is None:
                unmapped.append(gid)
                out.append(" ")
            else:
                out.append(mapped)
        else:
            out.append(ch["text"])
    return (" ".join("".join(out).split()), unmapped)


def is_header_or_number_row(vals: list[str]) -> bool:
    c0, c1, c2, c3, c4 = vals
    if c0 == "1" and c1 == "2" and c2 == "3" and c3 == "4":
        return True
    joined = f"{c0} {c1} {c2} {c3} {c4}".lower()
    if (
        "sl" in c0.lower()
        or "constituency" in joined
        or "name of" in joined
        or "population" in joined
    ):
        return True
    return False


def process_one_pdf(pdf_path_str: str) -> tuple[str, str, list[dict], int]:
    pdf_path = Path(pdf_path_str)
    district = extract_district(pdf_path)
    fmaps = build_font_maps(pdf_path)
    rows_out: list[dict] = []
    unmapped_count = 0

    with pdfplumber.open(pdf_path) as pdf:
        for p_idx in range(1, len(pdf.pages)):
            page = pdf.pages[p_idx]
            for tbl in page.find_tables():
                for row in tbl.rows:
                    if len(row.cells) < 5:
                        continue
                    vals = []
                    for bbox in row.cells[:5]:
                        txt, unm = decode_cell(page, bbox, fmaps)
                        vals.append(txt)
                        unmapped_count += len(unm)
                    if not any(vals) or is_header_or_number_row(vals):
                        continue
                    sl_raw, ac, mandal, gp, pop_raw = vals
                    sl_digits = re.sub(r"[^0-9]", "", sl_raw)
                    pop_digits = re.sub(r"[^0-9]", "", pop_raw)
                    # Ranga Reddy serial 152 ends on page 8, with its
                    # final constituency letter alone at the top of page 9.
                    if not sl_raw and ac and not (mandal or gp or pop_raw):
                        if not rows_out or rows_out[-1]["page"] != p_idx:
                            raise ValueError(f"Unexpected continuation in {pdf_path}")
                        rows_out[-1]["assembly_constituency"] += ac
                        continue
                    if not sl_digits and not ac and not mandal and gp and rows_out:
                        rows_out[-1][
                            "gram_panchayat"
                        ] = f"{rows_out[-1]['gram_panchayat']} {gp}".strip()
                        continue
                    if not gp and not sl_digits:
                        continue
                    rows_out.append(
                        {
                            "source_pdf": pdf_path.name,
                            "page": p_idx + 1,
                            "district": district,
                            "sl_no": sl_digits,
                            "assembly_constituency": ac,
                            "mandal": mandal,
                            "gram_panchayat": gp,
                            "population_2011": pop_digits,
                        }
                    )

    return (pdf_path.name, district, rows_out, unmapped_count)


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(SRC_DIR.glob("*2018-08-01*.pdf"))
    if len(pdfs) != 30:
        raise ValueError("Expected all 30 district rosters")
    print(f"Found {len(pdfs)} Telangana 2018-08-01 district Gazette PDFs", flush=True)

    results: dict[str, tuple[str, list[dict], int]] = {}
    workers = min(8, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(process_one_pdf, str(p)): p.name for p in pdfs}
        for fut in as_completed(futs):
            name, dist, rows, unm = fut.result()
            results[name] = (dist, rows, unm)
            print(
                f"  {name} | {dist:26s} | rows={len(rows):4d} | unmapped={unm}",
                flush=True,
            )

    all_rows: list[dict] = []
    for p in pdfs:
        all_rows.extend(results[p.name][1])

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        w.writeheader()
        w.writerows(all_rows)

    df = pd.DataFrame(all_rows)
    for col in ("page", "sl_no", "population_2011"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df.to_parquet(OUT_PARQUET, index=False)

    print(
        f"\nDone in {time.time() - t0:.1f}s: wrote {len(all_rows):,} rows across "
        f"{df['district'].nunique()} districts to {OUT_PARQUET}",
        flush=True,
    )


if __name__ == "__main__":
    main()
