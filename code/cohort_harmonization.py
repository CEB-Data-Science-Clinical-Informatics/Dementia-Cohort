"""MRI subtype harmonization (Approach 1) of one cohort period.

Run it after cohort_identification.py, when the MRI group has sent its labels.

Inputs (set in update_config.py):
    STRICT_DIR/dementia_mri_harmonization_input.parquet   written by cohort_identification.py
    MRI_LABELS_FILE                                       MRI label file of the MRI group
Output:
    HARMONIZED_DIR/   harmonized_cohort_wide.parquet, harmonized_cohort_long.parquet,
                      harmonized_events.parquet, harmonization.log,
                      flowchart_harmonized.png and .drawio

The method is harmonize.py. Extra arguments go to harmonize.py, for example --notebook.

    python code/cohort_harmonization.py
"""

from __future__ import annotations

import sys

from update_config import COHORT_START_DATE, END_DATE, HARMONIZED_DIR, MRI_LABELS_FILE, STRICT_DIR
from harmonization_input import OUTPUT_NAME, write_harmonization_input
from harmonization_figure import write_figure
import harmonize

PERIOD = f"{COHORT_START_DATE:%Y}-{END_DATE:%Y%m}"


def main(extra: list[str]) -> int:
    cohort = STRICT_DIR / OUTPUT_NAME
    if not (STRICT_DIR / "dementia_index_labelled_v2.parquet").is_file():
        sys.exit(f"No cohort in {STRICT_DIR}: run cohort_identification.py first.")
    if not cohort.is_file():
        print(f"{cohort.name} is missing: writing it from the v2 wide file")
        write_harmonization_input()
    if not MRI_LABELS_FILE.is_file():
        sys.exit(f"MRI label file not found: {MRI_LABELS_FILE}. Set MRI_LABELS_FILE in update_config.py.")
    code = harmonize.main(["--cohort", str(cohort), "--mri", str(MRI_LABELS_FILE),
                           "--out", str(HARMONIZED_DIR), *extra])
    if code == 0:
        write_figure(HARMONIZED_DIR, PERIOD)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
