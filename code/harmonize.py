"""Dementia subtype harmonization of ICD-10/medication and MRI (Approach 1).

Usage:
    python harmonize.py --cohort <dementia_mri_harmonization_input.parquet>
                        --mri <dex002_longtiudinal_mri_labels_*.parquet>
                        --out <output folder> [--notebook]

Requirements: Python >= 3.10, pandas, pyarrow. See README.md for the input formats,
the rules (docs/approach1_rules.jpg) and the outputs.

The script reproduces the four Approach 1 notebooks (dpp008, dex004, dpp009, dpp010):
  1. Split the patients into three groups: both sources, MRI only, ICD-10/medication only.
  2. Both sources: match every clinical event to the nearest positive MRI (else the nearest
     normal MRI), apply rules 1.1 to 2.2, then keep the cumulative label over the history.
  3. MRI only: remove MRI PDD and keep the patients that stay positive.
  4. Combine the groups and find the first date of every subtype.
Default method = the notebooks plus three decisions of the cohort team (2026-12-08):
  D1  Events of one patient on the same day become one event with one label (after the melt).
  D2  Dates have no time of day. An MRI on the same day as the event counts as after the event.
  D3  The date used for a clinical event is the event date, not the earlier matched MRI date.
--notebook turns D1 to D3 off and reproduces the notebooks exactly (dates with the time of day,
same-day events kept apart, date used = earlier of event date and matched MRI date).
Everything the script does is written to <out>/harmonization.log.
"""
from __future__ import annotations

import argparse
import hashlib
import platform
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd

SCRIPT_VERSION = "1.1 (2026-12-08)"

# ----------------------------------------------------------------------------------------
# Names
# ----------------------------------------------------------------------------------------
SPECIFIC = ["AD", "VaD", "FTD", "MSA", "PDD", "PSP", "Other"]          # specific (core) subtypes
UNSPECIFIED = ["Unspecified (ICD)", "Unspecified (med)"]
CLINICAL_TYPES = SPECIFIC + UNSPECIFIED                               # event order = notebook melt order
MRI_TYPES = {"ad": "AD", "vad": "VaD", "ftd": "FTD", "msa": "MSA", "pdd": "PDD", "psp": "PSP"}
MRI_FLAG_ORDER = ["AD", "VaD", "FTD", "MSA", "PDD", "PSP"]            # notebook order of MRI flags
SUPPORT_TEXT = {"No": 0, "Possible": 1, "Probable": 2}
LABEL_ORDER = ["VaD", "AD", "Mixed", "Other", "MSA", "PDD", "FTD", "PSP",
               "Unspecified (ICD)", "Unspecified (med)", "No Dementia"]
RULE_ORDER = ["1.1", "1.2", "1.3", "2.1_(a)", "2.1_(b)", "2.2", "No MRI data"]
SOURCES = ["both_sources", "mri_only", "icd10_meds_only"]

COHORT_REQUIRED = ["ENC_HN"] + [f"{t} Date" for t in CLINICAL_TYPES]
COHORT_OPTIONAL = ["Index Date", "Mixed Date", "dx_icd_codes", "medication_codes", "Initial Label", "Final Label"]
MRI_REQUIRED = ["ENC_HN", "StudyDatetime"] + [f"{k}_support_num" for k in MRI_TYPES]
MRI_TEXT = [f"{k}_support" for k in MRI_TYPES]


class InputError(Exception):
    """An input file does not follow the documented format."""


# ----------------------------------------------------------------------------------------
# Log: every line goes to the console and to the log file at once
# ----------------------------------------------------------------------------------------
class Log:
    def __init__(self, path: Path | None):
        self.fh = open(path, "w", encoding="utf-8") if path else None
        self.checks: list[tuple[str, bool]] = []

    def line(self, text: str = "") -> None:
        print(text)
        if self.fh:
            self.fh.write(text + "\n")
            self.fh.flush()

    def section(self, title: str) -> None:
        self.line()
        self.line("=" * 100)
        self.line(title)
        self.line("=" * 100)

    def table(self, df: pd.DataFrame, indent: int = 2) -> None:
        for row in df.to_string().splitlines():
            self.line(" " * indent + row)

    def count(self, label: str, n, note: str = "") -> None:
        self.line(f"  {label:<70} {n:>10,}" + (f"   {note}" if note else ""))

    def check(self, name: str, ok: bool) -> None:
        self.checks.append((name, bool(ok)))
        self.line(f"  {'OK   ' if ok else 'CHECK'}  {name}")

    def close(self) -> None:
        if self.fh:
            self.fh.close()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def counts_table(s: pd.Series, order: list[str] | None = None, name: str = "Count") -> pd.DataFrame:
    vc = s.value_counts()
    if order:
        vc = vc.reindex([o for o in order if o in vc.index] + [i for i in vc.index if i not in order])
    out = pd.DataFrame({name: vc, "Percent": (vc / vc.sum() * 100).round(2)})
    out.loc["Total"] = [vc.sum(), 100.0]
    out[name] = out[name].astype(int)
    return out


def transition(initial: pd.Series, final: pd.Series, title_rows: str, title_cols: str) -> pd.DataFrame:
    labels = [l for l in LABEL_ORDER if l in set(initial) | set(final)]
    tab = pd.crosstab(pd.Categorical(initial, labels), pd.Categorical(final, labels),
                      rownames=[title_rows], colnames=[title_cols], dropna=False, margins=True, margins_name="Total")
    return tab


def read_table(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    """Read .parquet or .csv. With columns, read only the columns that exist in that list."""
    suffix = path.suffix.lower()
    if suffix in (".parquet", ".gzip", ".pq"):
        import pyarrow.parquet as pq
        available = pq.read_schema(path).names
        use = [c for c in columns if c in available] if columns else None
        return pd.read_parquet(path, columns=use)
    if suffix == ".csv":
        use = (lambda c: c in columns) if columns else None
        return pd.read_csv(path, usecols=use, dtype={"ENC_HN": str})
    raise InputError(f"{path}: unknown file type '{suffix}'. Use .parquet or .csv.")


def parse_dates(df: pd.DataFrame, col: str, file_label: str, log: Log) -> int:
    """Parse col to datetime and stop on values that cannot be read. The time of day is kept, as in the
    notebooks. Return the number of rows that have a time of day."""
    raw = df[col]
    if pd.api.types.is_numeric_dtype(raw) and raw.notna().any():
        raise InputError(f"{file_label}: column '{col}' holds numbers, not dates (e.g. {raw.dropna().iloc[0]!r}). "
                         f"Write the dates as dates or as text such as 2020-01-31.")
    if isinstance(raw.dtype, pd.DatetimeTZDtype):
        log.line(f"  {file_label}: column '{col}' has the time zone {raw.dt.tz}; the local date is kept")
        raw = raw.dt.tz_localize(None)
    parsed = pd.to_datetime(raw, errors="coerce")
    bad = parsed.isna() & raw.notna() & (raw.astype(str).str.strip() != "")
    if bad.any():
        examples = ", ".join(map(repr, raw[bad].astype(str).unique()[:5]))
        raise InputError(f"{file_label}: column '{col}' has {bad.sum():,} values that are not dates, e.g. {examples}")
    with_time = int((parsed.notna() & (parsed != parsed.dt.normalize())).sum())
    df[col] = parsed.astype("datetime64[ns]")
    return with_time


# ----------------------------------------------------------------------------------------
# Step 0: load and check the inputs
# ----------------------------------------------------------------------------------------
def load_cohort(path: Path, log: Log, day_only: bool) -> pd.DataFrame:
    log.section(f"INPUT 1: ICD-10/medication cohort  ({path})")
    if not path.exists():
        raise InputError(f"cohort file not found: {path}")
    log.line(f"  sha256: {sha256(path)}")
    df = read_table(path)
    missing = [c for c in COHORT_REQUIRED if c not in df.columns]
    if missing:
        raise InputError(f"cohort file: required columns missing: {missing}")
    log.line(f"  rows: {len(df):,}   columns: {len(df.columns)}")
    absent = [c for c in COHORT_OPTIONAL if c not in df.columns]
    if absent:
        log.line(f"  optional columns absent (not needed for the rules): {absent}")
    if df["ENC_HN"].isna().any():
        raise InputError("cohort file: ENC_HN is empty for some rows")
    df["ENC_HN"] = df["ENC_HN"].astype(str).str.strip()
    if df["ENC_HN"].isin(["", "nan", "None"]).any():
        raise InputError("cohort file: ENC_HN is empty for some rows")
    dup = df["ENC_HN"].duplicated()
    if dup.any():
        raise InputError(f"cohort file: {dup.sum():,} duplicate ENC_HN values; the file must have one row per patient")
    date_cols = [c for c in df.columns if c.endswith(" Date")]
    timed = {c: parse_dates(df, c, "cohort file", log) for c in date_cols}
    no_type = ~df[[f"{t} Date" for t in CLINICAL_TYPES]].notna().any(axis=1)
    if no_type.any():
        raise InputError(f"cohort file: {no_type.sum():,} patients have no type date at all")

    log.line(f"  patients: {df['ENC_HN'].nunique():,}")
    log.line("  type dates (first date of each type):")
    for t in CLINICAL_TYPES + ["Mixed"]:
        c = f"{t} Date"
        if c in df:
            s = df[c].dropna()
            rng = f"{s.min().date()} .. {s.max().date()}" if len(s) else "-"
            log.line(f"    {c:<26} non-null {len(s):>8,}   range {rng}")
    if any(timed.values()):
        what = "removed (decision D2)" if day_only else "kept, as in the notebooks"
        log.line(f"  rows with a time of day ({what}): "
                 + ", ".join(f"{c} {n:,}" for c, n in timed.items() if n))
    else:
        log.line("  no time of day in any date column")
    if day_only:
        for c in date_cols:
            df[c] = df[c].dt.normalize()
    for c in ("Initial Label", "Final Label"):
        if c in df:
            log.line(f"  {c} (from the cohort pipeline):")
            log.table(counts_table(df[c], LABEL_ORDER), indent=4)
    return df


def load_mri(path: Path, log: Log, day_only: bool) -> pd.DataFrame:
    """Return one row per patient and scan day: ENC_HN, mri_date, AD, VaD, FTD, MSA, PDD, PSP (0/1/2)."""
    log.section(f"INPUT 2: MRI report labels  ({path})")
    if not path.exists():
        raise InputError(f"MRI file not found: {path}")
    log.line(f"  sha256: {sha256(path)}")
    df = read_table(path, MRI_REQUIRED + MRI_TEXT)
    missing = [c for c in MRI_REQUIRED if c not in df.columns]
    if missing:
        raise InputError(f"MRI file: required columns missing: {missing}")
    log.line(f"  reports (rows): {len(df):,}   columns read: {list(df.columns)}")
    df["ENC_HN"] = df["ENC_HN"].astype("string").str.strip()
    no_id = df["ENC_HN"].isna() | (df["ENC_HN"] == "")
    if no_id.any():
        log.count("reports without ENC_HN (dropped)", int(no_id.sum()))
        df = df[~no_id].copy()
    df["ENC_HN"] = df["ENC_HN"].astype(str)
    with_time = parse_dates(df, "StudyDatetime", "MRI file", log)
    no_date = df["StudyDatetime"].isna()
    if no_date.any():
        log.count("reports without StudyDatetime (dropped)", int(no_date.sum()))
        lost = set(df.loc[no_date, "ENC_HN"]) - set(df.loc[~no_date, "ENC_HN"])
        log.count("patients removed because none of their reports has a date", len(lost))
        df = df[~no_date].copy()
    if day_only:
        log.count("reports with a time of day (time removed, decision D2)", with_time)
        df["StudyDatetime"] = df["StudyDatetime"].dt.normalize()
    else:
        log.count("reports with a time of day (kept, as in the notebooks)", with_time)

    for k in MRI_TYPES:
        col = f"{k}_support_num"
        num = pd.to_numeric(df[col], errors="coerce")
        bad = num.isna() | ~num.isin([0, 1, 2])
        if bad.any():
            ex = ", ".join(map(repr, df.loc[bad, col].astype(str).unique()[:5]))
            raise InputError(f"MRI file: column '{col}' must be 0, 1 or 2; {bad.sum():,} rows are not, e.g. {ex}")
        df[col] = num.astype(int)
    text_present = [c for c in MRI_TEXT if c in df.columns]
    if len(text_present) == len(MRI_TEXT):
        for k in MRI_TYPES:
            expected = df[f"{k}_support"].map(SUPPORT_TEXT)
            disagree = expected.isna() | (expected != df[f"{k}_support_num"])
            if disagree.any():
                raise InputError(f"MRI file: {disagree.sum():,} rows where '{k}_support' and '{k}_support_num' "
                                 f"disagree (expected No=0, Possible=1, Probable=2)")
        log.line("  OK     every *_support_num agrees with its *_support text (No=0, Possible=1, Probable=2)")
    else:
        log.line("  support text columns absent: agreement check skipped")

    s = df["StudyDatetime"]
    log.line(f"  patients: {df['ENC_HN'].nunique():,}   scan dates {s.min().date()} .. {s.max().date()}")
    log.line("  support per report (0 = No, 1 = Possible, 2 = Probable); a subtype is positive at >= 1:")
    sup = pd.DataFrame({MRI_TYPES[k]: df[f"{k}_support_num"].value_counts().reindex([0, 1, 2], fill_value=0)
                        for k in MRI_TYPES}).T
    sup.columns = ["0 No", "1 Possible", "2 Probable"]
    sup["patients positive"] = [df.loc[df[f"{k}_support_num"] >= 1, "ENC_HN"].nunique() for k in MRI_TYPES]
    log.table(sup, indent=4)

    out = df.rename(columns={"StudyDatetime": "mri_date", **{f"{k}_support_num": v for k, v in MRI_TYPES.items()}})
    out = out[["ENC_HN", "mri_date"] + list(MRI_TYPES.values())]
    before = len(out)
    out = out.groupby(["ENC_HN", "mri_date"], as_index=False).max()   # same date (and time): highest support
    same = "same day" if day_only else "same date and time"
    log.count(f"reports merged into one scan (same patient, {same})", before - len(out),
              "highest support kept per subtype")
    log.count(f"scans (patient x {'day' if day_only else 'date-time'}) used from here on", len(out))
    return out


# ----------------------------------------------------------------------------------------
# MRI per patient and MRI states (notebook dpp008 cells 9-15, dex004 cells 23-26)
# ----------------------------------------------------------------------------------------
def mri_patient_level(mri: pd.DataFrame, drop_pdd: bool) -> pd.DataFrame:
    """One row per MRI patient: first positive date per subtype, first and last MRI date, MRI-only labels."""
    types = [t for t in MRI_FLAG_ORDER if not (drop_pdd and t == "PDD")]
    pl = mri.groupby("ENC_HN").agg(last_mri_date=("mri_date", "max"))
    for t in types:
        pl[f"{t} mri date"] = mri[mri[t] >= 1].groupby("ENC_HN")["mri_date"].min()
    date_cols = [f"{t} mri date" for t in types]
    pl["first_mri_dementia_date"] = pl[date_cols].min(axis=1)
    n_on_first = pl[date_cols].eq(pl["first_mri_dementia_date"], axis=0).sum(axis=1)
    first_type = pl[date_cols].fillna(pd.Timestamp.max).idxmin(axis=1).str.replace(" mri date", "", regex=False)
    n_types = pl[date_cols].notna().sum(axis=1)
    pl["initial_mri_subtype"] = "No MRI Support"
    pl.loc[n_types >= 1, "initial_mri_subtype"] = first_type[n_types >= 1].where(n_on_first[n_types >= 1] < 2, "Mixed")
    pl["final_mri_subtype"] = "No MRI Support"
    single = n_types == 1
    pl.loc[single, "final_mri_subtype"] = first_type[single]
    pl.loc[n_types >= 2, "final_mri_subtype"] = "Mixed"
    return pl.reset_index()


def mri_states(mri: pd.DataFrame, pl: pd.DataFrame) -> pd.DataFrame:
    """One row per patient and scan with the cumulative MRI state (notebook build_mri_states).

    A subtype turns on at its first positive scan and stays on. Mixed = 2 or more subtypes on.
    Normal = no subtype on yet.
    """
    st = mri[["ENC_HN", "mri_date"]].merge(pl, on="ENC_HN", how="left")
    for t in MRI_FLAG_ORDER:
        col = f"{t} mri date"
        st[f"mri_{t}"] = ((st[col].notna()) & (st[col] <= st["mri_date"])).astype(int) if col in st else 0
    n_on = st[[f"mri_{t}" for t in MRI_FLAG_ORDER]].sum(axis=1)
    st["mri_Mixed"] = (n_on >= 2).astype(int)
    st["mri_Normal"] = (n_on == 0).astype(int)
    single = st[[f"mri_{t}" for t in MRI_FLAG_ORDER]].idxmax(axis=1).str.replace("mri_", "", regex=False)
    st["mri_triggered_subtype"] = single.where(n_on == 1, "Mixed").where(n_on > 0, "mri_Normal")
    keep = ["ENC_HN", "mri_date", "mri_triggered_subtype"] + [f"mri_{t}" for t in MRI_FLAG_ORDER] + ["mri_Mixed", "mri_Normal"]
    return st[keep].sort_values(["ENC_HN", "mri_date"]).reset_index(drop=True)


# ----------------------------------------------------------------------------------------
# Clinical events and cumulative clinical label (notebook dex004 cells 13, 17, 29)
# ----------------------------------------------------------------------------------------
def unify_same_day(ev: pd.DataFrame) -> pd.DataFrame:
    """Decision D1: the events of one patient on one date become one event.

    day_types lists the types of that date. The event type (trigger_diagnosis) is the one specific
    type of the date, Mixed for two or more specific types, else Unspecified (ICD) before
    Unspecified (med). Example: Unspecified (med) and AD on the same day give one AD event.
    """
    g = (ev.groupby(["ENC_HN", "date"], sort=False)["trigger_diagnosis"]
         .agg(lambda s: tuple(t for t in CLINICAL_TYPES if t in set(s))).reset_index(name="day_types"))

    def day_label(types: tuple) -> str:
        spec = [t for t in types if t in SPECIFIC]
        if len(spec) == 1:
            return spec[0]
        if len(spec) >= 2:
            return "Mixed"
        return types[0]                      # CLINICAL_TYPES order: Unspecified (ICD) first
    g["trigger_diagnosis"] = g["day_types"].map(day_label)
    return g


def clinical_events(cohort: pd.DataFrame, unify_day: bool) -> pd.DataFrame:
    """One row per patient and type (first date of the type), with the cumulative clinical state.
    With unify_day (decision D1): one row per patient and date."""
    ev = (cohort.melt(id_vars=["ENC_HN"], value_vars=[f"{t} Date" for t in CLINICAL_TYPES],
                      var_name="trigger_diagnosis", value_name="date")
          .dropna(subset=["date"]))
    ev["trigger_diagnosis"] = ev["trigger_diagnosis"].str.removesuffix(" Date")
    if unify_day:
        ev = unify_same_day(ev)
    else:
        ev["day_types"] = ev["trigger_diagnosis"].map(lambda t: (t,))
    # Same sort call as the notebook (dex004 cell 13), so the row order is the same.
    ev = ev.sort_values(["ENC_HN", "date"]).reset_index(drop=True)
    for t in CLINICAL_TYPES:
        ev[t] = ev["day_types"].map(lambda ts: t in ts).astype(int).groupby(ev["ENC_HN"], sort=False).cummax()
    n_spec = ev[SPECIFIC].sum(axis=1)
    for u in UNSPECIFIED:                       # an unspecified flag is cleared once a specific type exists
        ev[u] = ev[u].where(n_spec == 0, 0)
    ev["Mixed"] = (n_spec >= 2).astype(int)
    # Cumulative clinical label: Mixed with 2+ specific types, the one specific type when there is one,
    # else the type of this event (Unspecified (ICD) or Unspecified (med)).
    ev["cumulative_clin_dx"] = ev["trigger_diagnosis"]
    one = n_spec == 1
    ev.loc[one, "cumulative_clin_dx"] = ev.loc[one, SPECIFIC].idxmax(axis=1)
    ev.loc[n_spec >= 2, "cumulative_clin_dx"] = "Mixed"
    ev["day_types"] = ev["day_types"].map(" + ".join)
    return ev


def match_nearest_mri(events: pd.DataFrame, states: pd.DataFrame) -> pd.DataFrame:
    """Match every clinical event to the nearest positive MRI of the patient; if the patient has no
    positive MRI, to the nearest normal MRI (notebook dex004 cell 32, step 1)."""
    # Same sort calls as the notebook (dex004 cell 32). The default sort is not stable, so events with
    # the same date and time (two diagnoses on one day) get the order the notebook gave them.
    left = events.sort_values("date")
    right = states.sort_values("mri_date")
    pos = pd.merge_asof(left, right[right["mri_Normal"] == 0], left_on="date", right_on="mri_date",
                        by="ENC_HN", direction="nearest")
    norm = pd.merge_asof(left, right[right["mri_Normal"] == 1], left_on="date", right_on="mri_date",
                         by="ENC_HN", direction="nearest")
    out = pos.copy()
    no_pos = out["mri_date"].isna()
    for c in states.columns:
        if c != "ENC_HN":
            out.loc[no_pos, c] = norm.loc[no_pos, c].values
    out["matched_mri"] = "none"
    out.loc[~no_pos, "matched_mri"] = "positive"
    out.loc[no_pos & out["mri_date"].notna(), "matched_mri"] = "normal"
    return out


# ----------------------------------------------------------------------------------------
# Approach 1 rules (docs/approach1_rules.jpg) and the cumulative lock
# ----------------------------------------------------------------------------------------
def apply_rules(row, same_day_after: bool = False) -> tuple[str, str]:
    """Return (label, rule) for one clinical event and its matched MRI. Notebook apply_approach_1_with_rules.
    same_day_after (decision D2): an MRI on the same day counts as after the event."""
    clin_dx = row["cumulative_clin_dx"]
    if pd.isna(row["mri_date"]):
        return clin_dx, "No MRI data"
    # notebook: later date-time = after; D2: the same day or later = after
    mri_after_clin = row["mri_date"] >= row["date"] if same_day_after else row["mri_date"] > row["date"]
    mri_is_normal = row["mri_Normal"] == 1

    mri_phenotype = None
    if row["mri_Mixed"] == 1: mri_phenotype = "Mixed"
    elif row["mri_AD"] == 1: mri_phenotype = "AD"
    elif row["mri_VaD"] == 1: mri_phenotype = "VaD"
    elif row["mri_FTD"] == 1: mri_phenotype = "FTD"
    elif row["mri_MSA"] == 1: mri_phenotype = "MSA"
    elif row["mri_PSP"] == 1: mri_phenotype = "PSP"
    elif row["mri_PDD"] == 1: mri_phenotype = "PDD"
    mri_was_pdd = mri_phenotype == "PDD"
    if mri_was_pdd:
        mri_phenotype = None

    # Condition 1: both positive -> rely on MRI (1.1 VaD/MSA/PSP on MRI, 1.2 otherwise)
    if mri_phenotype is not None:
        has_probable = row["mri_VaD"] == 1 or row["mri_MSA"] == 1 or row["mri_PSP"] == 1
        return mri_phenotype, ("1.1" if has_probable else "1.2")
    # 1.3: MRI shows PDD, or clinical PDD / Other (LBD) -> rely on ICD-10
    if mri_was_pdd or clin_dx in ("PDD", "Other"):
        return clin_dx, "1.3"
    # Condition 2: normal MRI
    if mri_is_normal:
        if mri_after_clin:                                # 2.1: ICD-10 before MRI
            if clin_dx in ("VaD", "PSP", "MSA"):
                return "No Dementia", "2.1_(a)"
            return clin_dx, "2.1_(b)"
        return clin_dx, "2.2"                             # 2.2: ICD-10 after (or at the time of) the MRI
    return clin_dx, "No MRI data"


def lock_history(labels: pd.Series) -> list[str]:
    """Cumulative label over one patient's events (notebook lock_final_absorbing_states).

    A specific subtype, once given, stays. Two different specific subtypes give Mixed, and Mixed stays.
    Before any specific subtype, the event label passes through (Unspecified or No Dementia).
    The notebook also had a branch for rule == '2.1'. The rules return '2.1_(a)' or '2.1_(b)', so that
    branch never ran; its intent (a later normal MRI must not erase an established subtype, and
    2.1(a) without history gives No Dementia) is already the result of the code below.
    """
    history: set[str] = set()
    out = []
    for dx in labels:
        if dx in SPECIFIC or dx == "Mixed":
            history.add(dx)
        spec = history.intersection(SPECIFIC)
        if "Mixed" in history or len(spec) >= 2:
            history.add("Mixed")
            out.append("Mixed")
        elif len(spec) == 1:
            out.append(next(iter(spec)))
        else:
            out.append(dx)
    return out


def harmonize_events(cohort: pd.DataFrame, states: pd.DataFrame, notebook: bool) -> pd.DataFrame:
    """Clinical events of all cohort patients with the matched MRI, the rule, the step 1 label and the
    cumulative (locked) label. Patients without MRI get rule 'No MRI data' (clinical label)."""
    ev = clinical_events(cohort, unify_day=not notebook)
    al = match_nearest_mri(ev, states)
    res = al.apply(apply_rules, axis=1, result_type="expand", same_day_after=not notebook)
    al["step1_label"], al["Applied_Rule"] = res[0], res[1]
    al = al.sort_values(["ENC_HN", "date"]).reset_index(drop=True)
    al["Approach_1_Diagnosis"] = [x for _, s in al.groupby("ENC_HN", sort=False)["step1_label"] for x in lock_history(s)]
    diff = al["mri_date"] - al["date"]
    al["mri_time_diff_days"] = diff.dt.days
    al["mri_time_diff_years"] = (diff / pd.Timedelta(days=365.25)).round(2)
    return al


# ----------------------------------------------------------------------------------------
# First date of every subtype (notebook dpp010 get_first_subtype_dates)
# ----------------------------------------------------------------------------------------
def first_subtype_dates(df: pd.DataFrame, source: str, event_date: bool) -> pd.DataFrame:
    """One row per patient. event_date (decision D3): the date used is the event date; else (notebook)
    the earlier of the event date and the matched MRI date for both sources."""
    label_col = "Approach_1_Diagnosis" if source != "mri_only" else "mri_triggered_subtype"
    date_col = "date" if source != "mri_only" else "mri_date"
    invalid = ["No Dementia", "No MRI data", "mri_Normal"]
    df = df.copy()
    # As in dpp010: the dates are cut to the day in this step.
    for c in ("date", "mri_date"):
        if c in df:
            df[c] = pd.to_datetime(df[c]).dt.normalize()
    # both sources: a subtype date is the earlier of the clinical date and the matched MRI date
    if source == "both_sources" and not event_date:
        df["effective_date"] = df[["date", "mri_date"]].min(axis=1)
    else:
        df["effective_date"] = df[date_col]
    use_mri = source in ("mri_only", "both_sources")
    use_clin = source in ("icd10_meds_only", "both_sources")
    records = []
    for enc, grp in df.groupby("ENC_HN", sort=True):
        valid = grp[~grp[label_col].isin(invalid)]
        if valid.empty:
            continue
        first, last = valid.iloc[0], valid.iloc[-1]
        final = last[label_col]
        rec = {"ENC_HN": enc, "source": source, "Initial Label": first[label_col],
               "Initial Label Date (event)": first[date_col], "Final Label": final,
               "Final Label Date": last["effective_date"]}

        def subtype_date(t, clinical_only=False, label_match=False):
            mask = pd.Series(False, index=grp.index)
            if use_mri and not clinical_only and f"mri_{t}" in grp:
                mask |= grp[f"mri_{t}"] == 1
            if use_clin and t in grp:
                mask |= grp[t] == 1
            if label_match:
                mask &= grp[label_col] == t
            v = grp.loc[mask, "effective_date"].dropna()
            return v.min() if len(v) else pd.NaT

        # Unspecified dates only if the unspecified label survived in the harmonized labels
        for u in UNSPECIFIED:
            rec[f"{u} Date"] = subtype_date(u, clinical_only=True) if u in grp[label_col].values else pd.NaT
        if final in SPECIFIC:
            rec[f"{final} Date"] = subtype_date(final, label_match=True)
        elif final == "Mixed":
            for t in SPECIFIC:
                active = (use_mri and f"mri_{t}" in last.index and last[f"mri_{t}"] == 1) or \
                         (use_clin and t in last.index and last[t] == 1)
                if active:
                    rec[f"{t} Date"] = subtype_date(t)
        for t in SPECIFIC:
            rec.setdefault(f"{t} Date", pd.NaT)
        mixed = valid.loc[valid[label_col] == "Mixed", "effective_date"]
        rec["Mixed Date"] = mixed.min() if final == "Mixed" and len(mixed) else pd.NaT
        dates = [v for k, v in rec.items() if k.endswith(" Date") and k != "Final Label Date" and pd.notna(v)]
        rec["Initial Label Date"] = min(dates) if dates else rec["Initial Label Date (event)"]
        records.append(rec)
    return pd.DataFrame(records)


# ----------------------------------------------------------------------------------------
# Main pipeline
# ----------------------------------------------------------------------------------------
DATE_COLS_OUT = [f"{t} Date" for t in ["AD", "VaD", "FTD", "MSA", "PSP", "PDD", "Other"]] + \
                [f"{u} Date" for u in UNSPECIFIED] + ["Mixed Date"]
WIDE_COLS = ["ENC_HN", "source", "Initial Label", "Initial Label Date", "Initial Label Date (event)"] + \
            DATE_COLS_OUT + ["Final Label", "Final Label Date", "Medication Date", "medication_codes",
                             "First MRI Dementia Date"]


def run(cohort_path: Path, mri_path: Path, out_dir: Path, log: Log, notebook: bool = False) -> dict:
    cohort = load_cohort(cohort_path, log, day_only=not notebook)
    mri = load_mri(mri_path, log, day_only=not notebook)

    # ---- Split ------------------------------------------------------------------------
    log.section("STEP 1: split the patients into three groups (notebook dpp008)")
    pl_all = mri_patient_level(mri, drop_pdd=False)
    cohort_ids = set(cohort["ENC_HN"])
    mri_ids = set(pl_all["ENC_HN"])
    pos_ids = set(pl_all.loc[pl_all["first_mri_dementia_date"].notna(), "ENC_HN"])
    both = cohort_ids & mri_ids
    mri_only = mri_ids - cohort_ids
    icd_only = cohort_ids - mri_ids
    if not both:
        raise InputError("no ENC_HN is in both files. Check that both files use the same patient hash "
                         "(and that ENC_HN was not read as a number).")
    n = {"mri_patients": len(mri_ids), "cohort_patients": len(cohort_ids), "mri_only": len(mri_only),
         "both": len(both), "icd_only": len(icd_only), "mri_only_negative": len(mri_only - pos_ids),
         "mri_only_positive": len(mri_only & pos_ids), "both_mri_negative": len(both - pos_ids),
         "both_mri_positive": len(both & pos_ids), "any_dementia_before": len(cohort_ids | pos_ids)}
    log.count("patients with a brain MRI (MRI file)", n["mri_patients"])
    log.count("MRI patients found in the cohort", n["both"],
              f"{n['both'] / n['mri_patients'] * 100:.1f}% of MRI patients")
    log.count("cohort patients found in the MRI file", n["both"],
              f"{n['both'] / n['cohort_patients'] * 100:.1f}% of cohort patients")
    log.count("patients in the ICD-10/medication cohort", n["cohort_patients"])
    log.count("  MRI only (MRI, not in the cohort)", n["mri_only"])
    log.count("    MRI dementia negative (never a positive report)", n["mri_only_negative"])
    log.count("    MRI dementia positive (PDD included)", n["mri_only_positive"])
    log.count("  both MRI and ICD-10/medication", n["both"])
    log.count("    MRI dementia negative", n["both_mri_negative"])
    log.count("    MRI dementia positive (PDD included)", n["both_mri_positive"])
    log.count("  ICD-10/medication only (no MRI report)", n["icd_only"])
    log.count("dementia from any source before harmonization (cohort + MRI positive)", n["any_dementia_before"])
    log.line("  MRI labels per patient before harmonization (MRI-positive patients only, all groups, PDD included):")
    log.table(transition(pl_all.loc[pl_all.first_mri_dementia_date.notna(), "initial_mri_subtype"],
                         pl_all.loc[pl_all.first_mri_dementia_date.notna(), "final_mri_subtype"],
                         "initial MRI", "final MRI"), indent=4)

    # ---- Both sources -------------------------------------------------------------------
    log.section("STEP 2: harmonize the patients with both sources (notebook dex004, Approach 1)")
    states_all = mri_states(mri, pl_all)
    events = harmonize_events(cohort, states_all, notebook)
    events["source"] = events["ENC_HN"].map(lambda h: "both_sources" if h in both else "icd10_meds_only")
    ev_both = events[events["source"] == "both_sources"].copy()
    if notebook:
        log.count("clinical events, all cohort patients (one per patient and type)", len(events))
        ties = events.duplicated(["ENC_HN", "date"], keep=False)
        log.count("patients with two or more clinical events at the same date and time", events.loc[ties, "ENC_HN"].nunique(),
                  "order as in the notebook sort")
    else:
        merged = events["day_types"].str.contains(" + ", regex=False)
        log.count("clinical events, all cohort patients (one per patient and day, decision D1)", len(events))
        log.count("  days with two or more types joined into one event", int(merged.sum()),
                  f"{events.loc[merged, 'ENC_HN'].nunique():,} patients")
        if merged.any():
            log.line("  joined days: types of the day -> event type:")
            log.table(events.loc[merged].groupby(["day_types", "trigger_diagnosis"]).size()
                      .rename("Days").sort_values(ascending=False).head(15).to_frame(), indent=4)
    log.count("clinical events of patients with both sources", len(ev_both))
    log.count("  matched to the nearest positive MRI", int((ev_both.matched_mri == "positive").sum()))
    log.count("  matched to the nearest normal MRI (patient has no positive MRI)", int((ev_both.matched_mri == "normal").sum()))
    same_day = ev_both["mri_date"].dt.normalize() == ev_both["date"].dt.normalize()
    log.count("  events with a normal MRI on the same calendar day", int(((ev_both.matched_mri == "normal") & same_day).sum()),
              "MRI on the same day = after (2.1), decision D2" if not notebook else "MRI later in the day = after (2.1), else 2.2")
    log.line("  rules applied per event (both sources):")
    log.table(counts_table(ev_both["Applied_Rule"], RULE_ORDER, "Events"), indent=4)
    log.line("  matched MRI minus clinical date, in years, per rule (negative = MRI before the event):")
    log.table(ev_both.groupby("Applied_Rule")["mri_time_diff_years"].describe(percentiles=[0.05, 0.5, 0.95])
              .reindex([r for r in RULE_ORDER if r in set(ev_both.Applied_Rule)]).round(2), indent=4)
    changed = ev_both["step1_label"] != ev_both["Approach_1_Diagnosis"]
    log.count("events where the cumulative lock changed the step 1 label", int(changed.sum()))
    if changed.any():
        log.line("  changes by the lock (step 1 label -> cumulative label):")
        log.table(pd.crosstab(ev_both.loc[changed, "step1_label"], ev_both.loc[changed, "Approach_1_Diagnosis"]), indent=4)
    pt = ev_both.groupby("ENC_HN").agg(first=("Approach_1_Diagnosis", "first"), last=("Approach_1_Diagnosis", "last"))
    log.line("  harmonized label per patient, first event -> last event:")
    log.table(transition(pt["first"], pt["last"], "first event", "last event"), indent=4)
    no_dem = set(pt.index[pt["last"] == "No Dementia"])
    dem_both = set(pt.index) - no_dem
    n["both_no_dementia"], n["both_dementia"] = len(no_dem), len(dem_both)
    log.count("patients whose final harmonized label is No Dementia (removed)", len(no_dem))
    log.count("patients with dementia after harmonization", len(dem_both))
    ev_both_keep = ev_both[ev_both["ENC_HN"].isin(dem_both)]
    nd_rows = ev_both_keep["Approach_1_Diagnosis"] == "No Dementia"
    log.count("No Dementia events of kept patients (removed; a later event gives dementia)", int(nd_rows.sum()))
    ev_both_keep = ev_both_keep[~nd_rows]

    # ---- MRI only -----------------------------------------------------------------------
    log.section("STEP 3a: MRI-only patients (notebook dpp009 part I): MRI PDD is not used")
    pl_nopdd = mri_patient_level(mri, drop_pdd=True)
    pos_nopdd = set(pl_nopdd.loc[pl_nopdd["first_mri_dementia_date"].notna(), "ENC_HN"])
    mri_only_keep = (pos_nopdd - both) & mri_only
    n["mri_only_pdd_only"] = n["mri_only_positive"] - len(mri_only_keep)
    n["mri_only_non_pdd"] = len(mri_only_keep)
    log.count("MRI-only positive patients (PDD included)", n["mri_only_positive"])
    log.count("  positive only through PDD (removed)", n["mri_only_pdd_only"])
    log.count("  positive for another subtype (kept)", n["mri_only_non_pdd"])
    mri_keep = mri[mri["ENC_HN"].isin(mri_only_keep)]
    st_mo = mri_states(mri_keep, pl_nopdd[pl_nopdd["ENC_HN"].isin(mri_only_keep)])
    log.line("  MRI label per patient, first scan -> last scan (normal scans included):")
    g = st_mo.groupby("ENC_HN")["mri_triggered_subtype"]
    log.table(pd.crosstab(g.first(), g.last(), margins=True, margins_name="Total"), indent=4)
    normal_rows = st_mo["mri_triggered_subtype"] == "mri_Normal"
    log.count("normal scans before the first positive scan (removed)", int(normal_rows.sum()))
    st_mo = st_mo[~normal_rows].reset_index(drop=True)
    g = st_mo.groupby("ENC_HN")["mri_triggered_subtype"]
    log.line("  MRI label per patient, first positive scan -> last scan:")
    log.table(transition(g.first(), g.last(), "first positive", "last"), indent=4)

    # ---- ICD only -----------------------------------------------------------------------
    log.section("STEP 3b: ICD-10/medication-only patients (notebook dpp009 part II): clinical labels kept")
    ev_icd = events[events["source"] == "icd10_meds_only"].copy()
    log.count("patients", ev_icd["ENC_HN"].nunique())
    log.count("clinical events", len(ev_icd))
    g = ev_icd.groupby("ENC_HN")["Approach_1_Diagnosis"]
    log.table(transition(g.first(), g.last(), "first event", "last event"), indent=4)

    # Check: clinical-only cumulative labels agree with the labels of the cohort pipeline
    if "Final Label" in cohort:
        # Approach 1 keeps the LAST unspecified kind when no specific type exists (F03 then medication
        # gives Unspecified (med)); the cohort pipeline gives F03 precedence. So the two Unspecified
        # kinds are compared as one group here; the split is reported for information.
        # The final clinical label is the cumulative (locked) clinical label of the last event.
        last_clin = pd.Series({h: lock_history(g)[-1] for h, g in events.groupby("ENC_HN")["cumulative_clin_dx"]})
        last_clin = last_clin.reindex(cohort["ENC_HN"])
        cohort_final = cohort["Final Label"].set_axis(cohort["ENC_HN"])
        unify = lambda s: s.where(~s.isin(UNSPECIFIED), "Unspecified")
        agree = unify(last_clin) == unify(cohort_final)
        log.line()
        log.check(f"clinical cumulative label (before MRI) = cohort Final Label, Unspecified kinds grouped "
                  f"({int(agree.sum()):,} of {len(agree):,})", agree.all())
        split = (last_clin != cohort_final) & agree
        log.count("  patients where Approach 1 and the cohort pick another Unspecified kind (information)",
                  int(split.sum()), "Approach 1 = last unspecified event; cohort = F03 first")

    # ---- Combine and first dates ----------------------------------------------------------
    log.section("STEP 4: combine the three groups and find the first date of every subtype (dpp009, dpp010)")
    wide = pd.concat([first_subtype_dates(ev_both_keep, "both_sources", event_date=not notebook),
                      first_subtype_dates(ev_icd, "icd10_meds_only", event_date=not notebook),
                      first_subtype_dates(st_mo, "mri_only", event_date=not notebook)], ignore_index=True)
    wide["Medication Date"] = wide["ENC_HN"].map(cohort.set_index("ENC_HN")["Unspecified (med) Date"])
    wide["medication_codes"] = wide["ENC_HN"].map(cohort.set_index("ENC_HN")["medication_codes"]) \
        if "medication_codes" in cohort else pd.NA
    wide["First MRI Dementia Date"] = wide["ENC_HN"].map(pl_all.set_index("ENC_HN")["first_mri_dementia_date"])
    for c in DATE_COLS_OUT + ["Initial Label Date", "Initial Label Date (event)", "Final Label Date"]:
        wide[c] = pd.to_datetime(wide[c]).astype("datetime64[ns]")
    wide = wide[WIDE_COLS].sort_values(["source", "ENC_HN"]).reset_index(drop=True)
    long = (wide.melt(id_vars=["ENC_HN", "source"], value_vars=DATE_COLS_OUT, var_name="Subtype", value_name="Date")
            .dropna(subset=["Date"]))
    long["Subtype"] = long["Subtype"].str.removesuffix(" Date")
    long = long[["ENC_HN", "source", "Date", "Subtype"]].sort_values(["ENC_HN", "Date"], kind="stable").reset_index(drop=True)

    n["total"] = len(wide)
    by_src = wide["source"].value_counts()
    for s in SOURCES:
        log.count(f"patients from {s}", int(by_src.get(s, 0)))
    log.count("total dementia patients after harmonization", n["total"])
    log.line("  initial label:")
    log.table(counts_table(wide["Initial Label"], LABEL_ORDER), indent=4)
    log.line("  final label:")
    log.table(counts_table(wide["Final Label"], LABEL_ORDER), indent=4)
    log.line("  final label by source group:")
    log.table(pd.crosstab(wide["Final Label"], wide["source"], margins=True, margins_name="Total")
              .reindex([l for l in LABEL_ORDER if l in set(wide["Final Label"])] + ["Total"]), indent=4)
    log.line("  initial -> final label (all groups):")
    log.table(transition(wide["Initial Label"], wide["Final Label"], "initial", "final"), indent=4)
    med = wide.assign(init=wide["Medication Date"].notna()).groupby("Final Label")["init"].agg(["count", "sum"])
    med.columns = ["patients", "with anti-dementia medication"]
    med["percent"] = (med.iloc[:, 1] / med.iloc[:, 0] * 100).round(2)
    log.line("  anti-dementia medication (qualified medication date) by final label:")
    log.table(med.reindex([l for l in LABEL_ORDER if l in med.index]), indent=4)
    log.line("  subtype rows in the long file:")
    log.table(counts_table(long["Subtype"], [*SPECIFIC, "Mixed", *UNSPECIFIED], "Rows"), indent=4)

    # ---- Write ----------------------------------------------------------------------------
    log.section("OUTPUT FILES")
    out_dir.mkdir(parents=True, exist_ok=True)
    # date_used: the date the subtype dates use (first_subtype_dates), day only. Decision D3: the event
    # date. Notebook: the earlier of the event date and the matched MRI date (event date without an MRI).
    if notebook:
        events = events.assign(date_used=events[["date", "mri_date"]].min(axis=1).dt.normalize())
        both_ev = events["source"] == "both_sources"
        pulled = both_ev & (events["date_used"] < events["date"].dt.normalize())
        log.count("events of both groups where date_used is the earlier MRI date", int(pulled.sum()),
                  f"of {int(both_ev.sum()):,}; MRI label not used (rules 1.3, 2.2) in "
                  f"{int((pulled & ~events['Applied_Rule'].isin(['1.1', '1.2'])).sum()):,}")
    else:
        events = events.assign(date_used=events["date"].dt.normalize())
        log.line("  date_used = event date for every clinical event (decision D3)")
    ev_cols = ["source", "ENC_HN", "date", "trigger_diagnosis", "cumulative_clin_dx", "matched_mri", "mri_date",
               "mri_triggered_subtype"] + [f"mri_{t}" for t in MRI_FLAG_ORDER] + \
              ["mri_Mixed", "mri_Normal", "mri_time_diff_days", "Applied_Rule", "step1_label", "Approach_1_Diagnosis",
               "date_used"]
    if not notebook:
        ev_cols.insert(ev_cols.index("trigger_diagnosis") + 1, "day_types")
    files = {"harmonized_cohort_wide.parquet": wide, "harmonized_cohort_long.parquet": long,
             "harmonized_events.parquet": events[ev_cols].sort_values(["source", "ENC_HN", "date"], kind="stable")}
    for name, df in files.items():
        df.to_parquet(out_dir / name, index=False)
        log.line(f"  {name:<36} rows {len(df):>9,}   columns {len(df.columns)}")

    # ---- Flowchart and checks ---------------------------------------------------------------
    log.section("FLOWCHART NUMBERS  (figure dpp009_identify_dementia_from_three_sources)")
    rows = [("Patients with a brain MRI", "mri_patients"),
            ("ICD-10/medication cohort", "cohort_patients"),
            ("MRI only", "mri_only"),
            ("   MRI dementia: negative", "mri_only_negative"),
            ("   MRI dementia: positive", "mri_only_positive"),
            ("      Dementia: PDD subtype (removed)", "mri_only_pdd_only"),
            ("      Dementia: non-PDD subtypes", "mri_only_non_pdd"),
            ("Both MRI and ICD-10/medication", "both"),
            ("   MRI dementia: negative", "both_mri_negative"),
            ("   MRI dementia: positive", "both_mri_positive"),
            ("   Subtype harmonization: No Dementia (removed)", "both_no_dementia"),
            ("   Subtype harmonization: Dementia", "both_dementia"),
            ("ICD-10/medication only", "icd_only"),
            ("Total dementia", "total")]
    for label, key in rows:
        log.count(label, n[key])
    log.line()
    log.line("CHECKS")
    log.check("MRI patients = MRI only + both", n["mri_patients"] == n["mri_only"] + n["both"])
    log.check("cohort patients = both + ICD-10/medication only", n["cohort_patients"] == n["both"] + n["icd_only"])
    log.check("MRI only = negative + positive", n["mri_only"] == n["mri_only_negative"] + n["mri_only_positive"])
    log.check("MRI-only positive = PDD only + non-PDD", n["mri_only_positive"] == n["mri_only_pdd_only"] + n["mri_only_non_pdd"])
    log.check("both = MRI negative + MRI positive", n["both"] == n["both_mri_negative"] + n["both_mri_positive"])
    log.check("both = No Dementia + Dementia", n["both"] == n["both_no_dementia"] + n["both_dementia"])
    log.check("total = MRI-only non-PDD + both Dementia + ICD-10/medication only",
              n["total"] == n["mri_only_non_pdd"] + n["both_dementia"] + n["icd_only"])
    log.check("wide file: one row per patient", wide["ENC_HN"].is_unique)
    log.check("wide file: no Final Label 'No Dementia'", not (wide["Final Label"] == "No Dementia").any())
    row_min = wide[DATE_COLS_OUT].min(axis=1)
    log.check("Initial Label Date = earliest subtype date of the patient", (row_min == wide["Initial Label Date"]).all())
    mixed_ok = wide["Mixed Date"].notna() == (wide["Final Label"] == "Mixed")
    log.check("Mixed Date set <=> Final Label is Mixed", mixed_ok.all())
    log.check("long file: same patients as the wide file", set(long["ENC_HN"]) == set(wide["ENC_HN"]))
    if not notebook:
        log.check("D1: one clinical event per patient and day", not events.duplicated(["ENC_HN", "date"]).any())
        log.check("D2: no time of day in the clinical and MRI dates",
                  bool((events["date"] == events["date"].dt.normalize()).all()
                       and (events["mri_date"].dropna() == events["mri_date"].dropna().dt.normalize()).all()))
        clin = wide.loc[wide.source != "mri_only", ["ENC_HN", "Final Label Date"]]
        found = clin.merge(events[["ENC_HN", "date"]].drop_duplicates(), how="left",
                           left_on=["ENC_HN", "Final Label Date"], right_on=["ENC_HN", "date"], indicator=True)
        log.check("D3: Final Label Date is an event date of the patient (not an MRI date)",
                  bool((found["_merge"] == "both").all()))
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Dementia subtype harmonization of ICD-10/medication and MRI (Approach 1).")
    ap.add_argument("--cohort", required=True, type=Path, help="ICD-10/medication input (dementia_mri_harmonization_input.parquet)")
    ap.add_argument("--mri", required=True, type=Path, help="MRI report labels (dex002_longtiudinal_mri_labels_*.parquet)")
    ap.add_argument("--out", required=True, type=Path, help="output folder (created if absent)")
    ap.add_argument("--notebook", action="store_true",
                    help="reproduce the notebooks exactly (turns decisions D1 to D3 off)")
    args = ap.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    log = Log(args.out / "harmonization.log")
    t0 = time.time()
    log.line(f"Dementia subtype harmonization, Approach 1   script version {SCRIPT_VERSION}")
    log.line(f"started   {datetime.now():%Y-%m-%d %H:%M:%S}")
    log.line(f"python {platform.python_version()}   pandas {pd.__version__}   platform {platform.platform()}")
    log.line(f"cohort    {args.cohort.resolve()}")
    log.line(f"mri       {args.mri.resolve()}")
    log.line(f"out       {args.out.resolve()}")
    if args.notebook:
        log.line("method    notebook (--notebook): the Approach 1 notebooks exactly")
    else:
        log.line("method    Approach 1 + decisions D1 (one event per day), D2 (no time; same day = after), "
                 "D3 (date used = event date)")
    code = 0
    try:
        run(args.cohort, args.mri, args.out, log, notebook=args.notebook)
        failed = [name for name, ok in log.checks if not ok]
        log.line()
        if failed:
            log.line(f"RESULT: {len(failed)} CHECK line(s) failed: {failed}")
            code = 3
        else:
            log.line(f"RESULT: all {len(log.checks)} checks OK")
    except InputError as e:
        log.line()
        log.line(f"INPUT ERROR: {e}")
        log.line("Nothing was written except this log. Fix the input file and run again.")
        code = 2
    except Exception:
        log.line()
        log.line("UNEXPECTED ERROR (please send this log to the cohort team):")
        for row in traceback.format_exc().splitlines():
            log.line("  " + row)
        code = 1
    log.line(f"finished  {datetime.now():%Y-%m-%d %H:%M:%S}   ({time.time() - t0:.1f} s)   exit code {code}")
    log.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
