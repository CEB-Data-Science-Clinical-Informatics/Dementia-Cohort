"""ICD-10/medication input for the MRI subtype harmonization (Approach 1).

Reads the v2 wide file of one period and writes one extra file beside it:
    <OUT_ROOT>/<PERIOD>/strict/dementia_mri_harmonization_input.parquet

One row per patient. Every type has a "<type> Date" column, so the harmonization
script can build the clinical events without renaming. No age or date of birth:
Approach 1 does not use them, and the file is shared with the MRI group.

Medication time: the cohort files keep the medication date at day level. The Approach 1
notebooks used the medication date WITH the order time (dpp008), and the time changes the
order of events and the MRI comparison. So `Unspecified (med) Date` here is the earliest order
date-time on the cohort `Medication Date` of a QUALIFIED drug class (AChEI and/or memantine whose
qualified date is that day, from exact_med_evaluated.parquet; an AChEI excluded by MCI does not count). The script reads the
medication/order files of the delivery for this (same file rules as cohort_identification.py).
The cohort files themselves do not change.

cohort_identification.py calls write_harmonization_input() at the end.
Standalone (for example the baseline):
    PERIOD=2010-202512 STRICT_ROOT=<delivery> python src/identification/harmonization_input.py
"""
from __future__ import annotations

import os
import re
from glob import glob
from pathlib import Path

import pandas as pd
import polars as pl

from update_config import MAP_DIR, STRICT_DIR, STRICT_ROOT

SPECIFIC_TYPES = ["AD", "VaD", "FTD", "PDD", "PSP", "MSA", "Other"]
TYPE_DATE_COLS = [f"{t} Date" for t in SPECIFIC_TYPES] + ["Unspecified (ICD) Date", "Unspecified (med) Date"]
OUTPUT_COLS = (
    ["ENC_HN", "Index Date"]
    + TYPE_DATE_COLS
    + ["Mixed Date", "dx_icd_codes", "medication_codes", "Initial Label", "Final Label"]
)
OUTPUT_NAME = "dementia_mri_harmonization_input.parquet"
DATE_CANDIDATES = ["REC_DATE", "D001KEY", "PerformDate", "BillDate"]          # as _standardize_med_file
CODE_CANDIDATES = [("Comment", "DSPCode"), ("PROP_HELP", "CODE"), ("freetext", "Drugcode"),
                   (None, "CODE"), (None, "Drugcode"), (None, "D403KEY")]


def _medication_files(root: Path) -> list[str]:
    """Same rule as cohort_identification._list_medication_files: validated medication files
    replace the order files of the years they cover."""
    med_files = sorted(glob(os.path.join(root / "medication", "*.parquet.gzip")))
    years = {m.group(1) for f in med_files if (m := re.search(r"_(\d{4})\d{4}_\d{8}", os.path.basename(f)))}
    order_files = [f for f in sorted(glob(os.path.join(root / "order", "*.parquet.gzip")))
                   if not any(y in os.path.basename(f) for y in years)]
    return order_files + med_files


def _dementia_drug_classes(map_dir: Path = MAP_DIR) -> pl.DataFrame:
    """code -> drug_class (AChEI / Memantine) of the cohort medication map."""
    m = pl.read_csv(str(map_dir / "medication_map.csv"))
    m = m.filter(pl.col("include_in_cohort").cast(pl.Int64, strict=False).fill_null(0) == 1)
    return m.select(pl.col("drug_code").cast(pl.Utf8).str.to_uppercase().str.replace_all(r"[^A-Z0-9]", "").alias("code"),
                    pl.col("drug_class").cast(pl.Utf8)).unique(subset="code")


def medication_order_times(med_dates: pd.DataFrame, root: Path = STRICT_ROOT) -> pd.Series:
    """Earliest order date-time per patient on its (day-level) Medication Date, among the drug classes
    that qualify on that day. med_dates: ENC_HN, Medication Date, achei_ok, memantine_ok."""
    classes = _dementia_drug_classes()
    codes = classes["code"].to_list()
    targets = pl.from_pandas(med_dates.rename(columns={"Medication Date": "day"})[["ENC_HN", "day", "achei_ok", "memantine_ok"]]) \
        .with_columns(pl.col("day").cast(pl.Datetime("us")))
    ids = targets["ENC_HN"].to_list()
    parts = []
    files = _medication_files(Path(root))
    print(f"  reading {len(files)} medication/order files from {root} for the order time")
    for f in files:
        lf = pl.scan_parquet(f)
        names = set(lf.collect_schema().names())
        date_col = next((c for c in DATE_CANDIDATES if c in names), None)
        code_col = next((c for need, c in CODE_CANDIDATES if c in names and (need is None or need in names)), None)
        if "ENC_HN" not in names or date_col is None or code_col is None:
            continue
        dt = pl.coalesce([
            pl.col(date_col).cast(pl.Datetime("us"), strict=False),
            pl.col(date_col).cast(pl.Utf8).str.strptime(pl.Datetime("us"), "%Y%m%d", strict=False),
            pl.col(date_col).cast(pl.Utf8).str.strptime(pl.Datetime("us"), "%Y-%m-%d", strict=False),
            pl.col(date_col).cast(pl.Utf8).str.strptime(pl.Datetime("us"), "%Y-%m-%d %H:%M:%S", strict=False),
        ])
        part = (lf.select(["ENC_HN", date_col, code_col])
                .filter(pl.col("ENC_HN").is_in(ids))
                .with_columns(dt.alias("order_dt"),
                              pl.col(code_col).cast(pl.Utf8).str.to_uppercase().str.replace_all(r"[^A-Z0-9]", "").alias("code"))
                .filter(pl.col("code").is_in(codes) & pl.col("order_dt").is_not_null())
                .with_columns(pl.col("order_dt").dt.truncate("1d").alias("day"))
                .join(targets.lazy(), on=["ENC_HN", "day"], how="inner")
                .join(classes.lazy(), on="code", how="left")
                .filter(((pl.col("drug_class") == "AChEI") & pl.col("achei_ok"))
                        | ((pl.col("drug_class") == "Memantine") & pl.col("memantine_ok")))
                .group_by("ENC_HN").agg(pl.col("order_dt").min())
                .collect())
        if part.height:
            parts.append(part)
    if not parts:
        return pd.Series(dtype="datetime64[ns]")
    allp = pl.concat(parts).group_by("ENC_HN").agg(pl.col("order_dt").min()).to_pandas()
    return allp.set_index("ENC_HN")["order_dt"].astype("datetime64[ns]")


def build_harmonization_input(v2_wide: pd.DataFrame, order_times: pd.Series | None = None) -> pd.DataFrame:
    """Return the harmonization input from a v2 wide table (and the medication order times)."""
    df = v2_wide.rename(columns={"Medication Date": "Unspecified (med) Date"}).copy()
    if order_times is not None:
        t = df["ENC_HN"].map(order_times)
        df["Unspecified (med) Date"] = t.where(t.notna(), df["Unspecified (med) Date"]).astype("datetime64[ns]")
    # Mixed Date: the date the label becomes Mixed = first date of the second specific type.
    specific = df[[f"{t} Date" for t in SPECIFIC_TYPES]]
    df["Mixed Date"] = specific.apply(
        lambda r: r.dropna().sort_values().iloc[1] if r.notna().sum() >= 2 else pd.NaT, axis=1
    ).astype("datetime64[ns]")
    return df[OUTPUT_COLS].sort_values("ENC_HN").reset_index(drop=True)


def write_harmonization_input(strict_dir: Path = STRICT_DIR, root: Path = STRICT_ROOT) -> pd.DataFrame:
    v2_wide = pd.read_parquet(strict_dir / "dementia_index_labelled_v2.parquet")
    print(f"\n=== MRI harmonization input: {strict_dir / OUTPUT_NAME} ===")
    med = v2_wide.loc[v2_wide["Medication Date"].notna(), ["ENC_HN", "Medication Date"]]
    ev = pd.read_parquet(strict_dir / "exact_med_evaluated.parquet",
                         columns=["ENC_HN", "qualified_achei_date", "qualified_memantine_date"])
    med = med.merge(ev, on="ENC_HN", how="left")
    day = med["Medication Date"].dt.normalize()
    med["achei_ok"] = med["qualified_achei_date"].dt.normalize() == day
    med["memantine_ok"] = med["qualified_memantine_date"].dt.normalize() == day
    print(f"  qualified class on the medication date: AChEI {int(med.achei_ok.sum()):,}, "
          f"memantine {int(med.memantine_ok.sum()):,}, neither {int((~med.achei_ok & ~med.memantine_ok).sum()):,}")
    times = medication_order_times(med, root)
    out = build_harmonization_input(v2_wide, times)
    out.to_parquet(strict_dir / OUTPUT_NAME, index=False)

    found = med["ENC_HN"].isin(times.index)
    print(f"patients: {len(out):,}")
    print(f"  medication patients: {len(med):,}; order time found: {int(found.sum()):,}; "
          f"not found (day kept): {int((~found).sum()):,}")
    for col in TYPE_DATE_COLS + ["Mixed Date"]:
        print(f"  {col:<24} {out[col].notna().sum():>7,}")
    day_same = (out["Unspecified (med) Date"].dt.normalize().values
                == out["ENC_HN"].map(v2_wide.set_index("ENC_HN")["Medication Date"]).values)
    both_null = out["Unspecified (med) Date"].isna().values
    checks = [
        ("rows == v2 wide rows", len(out) == len(v2_wide)),
        ("ENC_HN unique", out["ENC_HN"].is_unique),
        ("every patient has at least one type date", out[TYPE_DATE_COLS].notna().any(axis=1).all()),
        ("Mixed Date set <=> Final Label is Mixed", (out["Mixed Date"].notna() == (out["Final Label"] == "Mixed")).all()),
        ("medication order time is on the cohort Medication Date", (day_same | both_null).all()),
        ("order time found for every medication patient", found.all()),
    ]
    for name, ok in checks:
        print(f"  {'OK   ' if ok else 'CHECK'} {name}")
    return out


if __name__ == "__main__":
    write_harmonization_input()
