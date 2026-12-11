"""Flowchart numbers and pictures of one cohort run.

    cohort_identification.py -> write_flow("strict")      STRICT_DIR/flowchart_numbers_strict.txt
    cohort_harmonization.py  -> write_flow("harmonized")  HARMONIZED_DIR/flowchart_numbers_harmonized.txt

Each .txt has a .csv beside it (flow_numbers_<stage>.csv) and a picture drawn from the .csv
(flowchart_<stage>.png and an editable flowchart_<stage>.drawio, see flow_plots.py).
The picture shows CENTER_NAME from update_config.py: "<CENTER_NAME> Database".

Standalone (redraw from saved outputs): python code/flow_figures.py <strict|harmonized>
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import polars as pl

from flow_plots import draw_flow, log_numbers
from update_config import CENTER_NAME, COHORT_START_DATE, END_DATE, HARMONIZED_DIR, STRICT_DIR

PERIOD = f"{COHORT_START_DATE:%Y}-{END_DATE:%Y%m}"

STRICT_ROWS = [
    ("dx_candidates", "1. Subjects identified by ICD-10"),
    ("med_candidates", "2. Subjects identified by medication"),
    ("achei_patients", "   AChEI patients"),
    ("excl_mci", "   AChEI excluded by MCI"),
    ("achei_left", "   AChEI left"),
    ("memantine_patients", "   Memantine patients"),
    ("excl_schizo", "   Memantine excluded by schizophrenia/clozapine"),
    ("excl_rt", "   Memantine excluded by radiotherapy"),
    ("memantine_left", "   Memantine left"),
    ("med_qualifying", "3. Inferred diagnosis (qualified medication)"),
    ("pre_icd_only", "4. ICD only"),
    ("pre_both", "   Both ICD and qualified medication"),
    ("inferred", "   Qualified medication only"),
    ("subjects", "5. Dementia subjects"),
    ("below_18", "   Age below 18 at index (excluded)"),
    ("missing_dob", "   Missing date of birth (excluded)"),
    ("cohort", "6. Final cohort (adults)"),
    ("final_icd_only", "   Final cohort: ICD only"),
    ("final_both", "   Final cohort: both"),
    ("final_med_only", "   Final cohort: qualified medication only"),
    ("index_icd_only", "   On the index date: ICD only"),
    ("index_both", "   On the index date: both"),
    ("index_med_only", "   On the index date: qualified medication only"),
]


def strict_numbers(strict_dir: Path) -> dict[str, int]:
    """Count every flowchart row from the saved outputs of one strict run."""
    base = pd.read_parquet(strict_dir / "exact_criteria_base.parquet")
    index = pd.read_parquet(strict_dir / "dementia_index.parquet")
    age_file = strict_dir / "potential_age_issues.xlsx"
    below_18 = len(pd.read_excel(age_file)) if age_file.exists() else 0

    dx, med = base["is_dx_confirmed"].astype(bool), base["is_med_candidate"].astype(bool)
    qualifying = base["is_med_qualifying"].astype(bool)
    subjects = int(base["is_final_cohort"].astype(bool).sum())
    final = base["is_final_cohort"].astype(bool)
    has_med_q = base["qualified_medication_date"].notna()

    dx_date, med_date = index["Diagnosis Date"].dt.normalize(), index["Medication Date"].dt.normalize()
    dx_at_index = dx_date.notna() & (med_date.isna() | (dx_date <= med_date))
    med_at_index = med_date.notna() & (dx_date.isna() | (med_date <= dx_date))
    return {
        "dx_candidates": int(dx.sum()),
        "med_candidates": int(med.sum()),
        "icd_only": int((dx & ~med).sum()),
        "both": int((dx & med).sum()),
        "medication_only": int((~dx & med).sum()),
        "diagnosis": int(dx.sum()),
        "achei_patients": int(base["is_achei_candidate"].astype(bool).sum()),
        "excl_mci": int(base["exclude_mci_achei"].astype(bool).sum()),
        "achei_left": int(base["achei_left"].astype(bool).sum()),
        "memantine_after_schizo": int(base["memantine_after_schizo"].astype(bool).sum()),
        "memantine_left": int(base["memantine_left"].astype(bool).sum()),
        "med_qualifying": int(qualifying.sum()),
        "pre_icd_only": int((final & dx & ~has_med_q).sum()),
        "pre_both": int((final & dx & has_med_q).sum()),
        "memantine_patients": int(base["is_memantine_candidate"].astype(bool).sum()),
        "excl_schizo": int(base["exclude_schizophrenia_memantine"].astype(bool).sum()),
        "excl_rt": int(base["exclude_radiotherapy_memantine"].astype(bool).sum()),
        "excl_total": int((med & ~qualifying).sum()),
        "med_only_excluded": int((~dx & med & ~qualifying).sum()),
        "inferred": int(base["is_inferred_unspecified"].astype(bool).sum()),
        "subjects": subjects,
        "missing_dob": subjects - len(index) - below_18,
        "below_18": below_18,
        "cohort": len(index),
        "final_icd_only": int((dx_date.notna() & med_date.isna()).sum()),
        "final_both": int((dx_date.notna() & med_date.notna()).sum()),
        "final_med_only": int((dx_date.isna() & med_date.notna()).sum()),
        "index_icd_only": int((dx_at_index & ~med_at_index).sum()),
        "index_both": int((dx_at_index & med_at_index).sum()),
        "index_med_only": int((~dx_at_index & med_at_index).sum()),
    }


HARM_ROWS = [
    ("mri", "1. Patients with a brain MRI"),
    ("cohort", "2. ICD-10/medication cohort (strict)"),
    ("-", "3. MRI only:"),
    ("mri_only", "   MRI only"),
    ("mo_neg", "   MRI negative (excluded)"),
    ("mo_pos", "   MRI positive"),
    ("mo_pdd", "   MRI PDD only (excluded)"),
    ("mo_keep", "   Dementia, non-PDD subtypes"),
    ("-", "4. Both MRI and ICD-10/medication:"),
    ("both", "   Both"),
    ("b_neg", "   MRI negative"),
    ("b_pos", "   MRI positive"),
    ("b_nodem", "   No Dementia after harmonization (excluded)"),
    ("b_dem", "   Dementia after harmonization"),
    ("-", "5. ICD-10/medication only:"),
    ("icd_only", "   ICD-10/medication only (clinical labels kept)"),
    ("total", "6. Harmonized dementia cohort (3 + 4 + 5)"),
]




def _write(stage: str, out_dir: Path, rows: list, n: dict[str, int], checks: list[tuple[str, int, int]]) -> Path:
    txt, csv = out_dir / f"flowchart_numbers_{stage}.txt", out_dir / f"flow_numbers_{stage}.csv"
    lines = [f"DEMENTIA FLOWCHART NUMBERS  -  stage: {stage.upper()}   {CENTER_NAME}, {PERIOD}",
             f"written {datetime.now():%Y-%m-%d %H:%M}", ""]
    for key, label in rows:
        lines.append(label if key == "-" else f"{label:<56}{n[key]:>12,}")
    lines += ["", "CHECKS"] + [f"  {'ok' if a == b else 'CHECK'}: {name}: {a:,} vs {b:,}" for name, a, b in checks]
    txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pl.DataFrame([{"key": k, "label": lab.strip(), "combined": n[k], "stage": stage, "period": PERIOD}
                  for k, lab in rows if k != "-"]).write_csv(csv)
    print(f"flowchart numbers: {txt}")
    if any(a != b for _, a, b in checks):
        print(f"WARNING: flowchart CHECK items: review {txt.name}")
    draw_flow(stage, out_dir, PERIOD, CENTER_NAME)
    return txt


def write_flow(stage: str) -> Path:
    if stage == "strict":
        c = strict_numbers(STRICT_DIR)
        v2 = pl.read_parquet(STRICT_DIR / "dementia_index_labelled_v2.parquet", columns=["ENC_HN"]).height
        checks = [
            ("final cohort vs rows in dementia_index_labelled_v2.parquet", c["cohort"], v2),
            ("ICD only + both + medication only = subjects", c["pre_icd_only"] + c["pre_both"] + c["inferred"], c["subjects"]),
            ("AChEI - MCI = AChEI left", c["achei_patients"] - c["excl_mci"], c["achei_left"]),
            ("memantine - schizophrenia - radiotherapy = memantine left",
             c["memantine_patients"] - c["excl_schizo"] - c["excl_rt"], c["memantine_left"]),
            ("subjects - age - missing date of birth = cohort", c["subjects"] - c["below_18"] - c["missing_dob"], c["cohort"]),
            ("final cohort by evidence sums to the cohort", c["final_icd_only"] + c["final_both"] + c["final_med_only"], c["cohort"]),
        ]
        return _write("strict", STRICT_DIR, STRICT_ROWS, c, checks)
    if stage == "harmonized":
        c = log_numbers(HARMONIZED_DIR / "harmonization.log")
        checks = [
            ("MRI = MRI only + both", c["mri"], c["mri_only"] + c["both"]),
            ("cohort = both + ICD-10/medication only", c["cohort"], c["both"] + c["icd_only"]),
            ("MRI only = negative + positive", c["mri_only"], c["mo_neg"] + c["mo_pos"]),
            ("MRI positive = PDD only + non-PDD", c["mo_pos"], c["mo_pdd"] + c["mo_keep"]),
            ("both = MRI negative + MRI positive", c["both"], c["b_neg"] + c["b_pos"]),
            ("both = No Dementia + Dementia", c["both"], c["b_nodem"] + c["b_dem"]),
            ("total = non-PDD + Dementia + ICD-10/medication only", c["total"], c["mo_keep"] + c["b_dem"] + c["icd_only"]),
        ]
        strict_csv = STRICT_DIR / "flow_numbers_strict.csv"
        if strict_csv.exists():
            cohort = pl.read_csv(strict_csv).filter(pl.col("key") == "cohort")["combined"][0]
            checks.append(("ICD-10/medication cohort vs strict final cohort", c["cohort"], cohort))
        return _write("harmonized", HARMONIZED_DIR, HARM_ROWS, c, checks)
    raise SystemExit(f"unknown stage {stage!r}: use strict or harmonized")


if __name__ == "__main__":
    write_flow(sys.argv[1] if len(sys.argv) > 1 else "strict")
