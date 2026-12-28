from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
PARQUET_PATH = REPO_ROOT / "data" / "release" / "telangana_2018_gram_panchayats.parquet"
CSV_PATH = REPO_ROOT / "data" / "release" / "telangana_2018_gram_panchayats.csv"
MANIFEST_PATH = REPO_ROOT / "data" / "raw" / "gazette_2018" / "acquisition_manifest.csv"


def test_telangana_2018_release_invariants() -> None:
    assert PARQUET_PATH.exists()
    assert CSV_PATH.exists()
    assert MANIFEST_PATH.exists()

    df = pd.read_parquet(PARQUET_PATH)
    assert len(df) == 12733
    assert df["district"].nunique() == 30
    assert df["sl_no"].isna().sum() == 0
    assert (df["district"].fillna("").str.strip() == "").sum() == 0
    assert (df["assembly_constituency"].fillna("").str.strip() == "").sum() == 0

    # No undecoded PDF CID strings anywhere.
    for col in df.columns:
        assert not df[col].astype(str).str.contains("cid:", regex=False).any()

    # Exact sequential sl_no = 1..N on all 30 rural districts.
    for dist, grp in df.groupby("district"):
        assert int(grp["sl_no"].max()) == len(grp), f"sl_no gap in {dist}"

    # 2011 rural population sanity checks.
    pop = df["population_2011"].dropna()
    assert len(pop) == 12732
    assert int(pop.min()) == 106
    assert int(pop.max()) == 15735
    assert int(pop.sum()) == 20224606

    # Spot-check Mahabubnagar (Cambria Type 1C subset).
    mbnr = df[(df["district"] == "MAHABUBNAGAR") & (df["sl_no"] == 1)].iloc[0]
    assert mbnr["assembly_constituency"] == "Devarakadra"
    assert mbnr["mandal"] == "Addakal"
    assert mbnr["gram_panchayat"] == "Addakkal"
    assert int(mbnr["population_2011"]) == 4036


def test_constituency_boundaries():
    rows = pd.read_parquet(PARQUET_PATH).set_index(["district", "sl_no"])
    for district, serial, expected in [
        ("JANGAON", 99, "Jangaon"),
        ("NALGONDA", 451, "Miryalaguda"),
        ("MAHABUBNAGAR", 336, "Pargi"),
    ]:
        assert rows.at[(district, serial), "assembly_constituency"] == expected


def test_release_twins():
    csv = pd.read_csv(CSV_PATH, dtype=str, keep_default_na=False)
    parquet = pd.read_parquet(PARQUET_PATH).astype("string").fillna("")
    pd.testing.assert_frame_equal(csv, parquet, check_dtype=False)
    assert not csv.duplicated(["district", "sl_no"]).any()


def test_constituency_continues_on_next_page():
    rows = pd.read_parquet(PARQUET_PATH).set_index(["district", "sl_no"])
    assert rows.at[("RANGA REDDY", 152), "assembly_constituency"] == "Ibrahimpatanam"
