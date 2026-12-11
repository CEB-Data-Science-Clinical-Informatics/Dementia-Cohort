# Dementia Subtype Harmonization: ICD-10/Medication and MRI

- **Author:** Htun Teza
- **Date:** 11 December 2026
- **Script version:** 1.1 (2026-12-08)

## Contents

- [Overview](#overview)
- [Requirements](#requirements)
- [How to run](#how-to-run)
- [Input 1: ICD-10/medication cohort](#input-1-icd-10medication-cohort)
- [Input 2: MRI report labels](#input-2-mri-report-labels)
- [Input checks](#input-checks)
- [The rules](#the-rules)
- [What the script does](#what-the-script-does)
- [Worked examples](#worked-examples)
- [Outputs](#outputs)
- [The log](#the-log)
- [Decisions of the cohort team](#decisions-of-the-cohort-team)
- [Known behaviour of Approach 1](#known-behaviour-of-approach-1)
- [Original method](#original-method)
- [Results: 2010-2025](#results-2010-2025)

## Overview

This stage comes after the strict stage of the [cohort identification](cohort_identification.md). It combines the ICD-10/medication cohort with the MRI report labels of the MRI group, and gives each patient one harmonized dementia subtype. It applies the Approach 1 rules that the working group accepted, with three decisions of the cohort team (D1 to D3, see [Decisions of the cohort team](#decisions-of-the-cohort-team)). The option `--notebook` turns D1 to D3 off and gives the original Approach 1 results.

```mermaid
flowchart LR
    A[cohort_identification.py] --> B[dementia_mri_harmonization_input.parquet]
    B --> C[MRI group]
    C --> D[MRI report labels]
    B --> E[cohort_harmonization.py / harmonize.py]
    D --> E
    E --> F[harmonized/]
```

| File | Role |
|---|---|
| [`code/harmonization_input.py`](code/harmonization_input.py) | Writes the ICD-10/medication input. `cohort_identification.py` calls it at the end of the strict stage |
| [`code/harmonize.py`](code/harmonize.py) | The harmonization. It runs on its own, with the two input files as arguments |
| [`code/cohort_harmonization.py`](code/cohort_harmonization.py) | Runs `harmonize.py` with the folders of `update_config.py` |
| [`code/flow_figures.py`](code/flow_figures.py) | Counts the flowchart boxes from the log, with checks |
| [`code/flow_plots.py`](code/flow_plots.py) | Draws the flowchart (PNG and editable draw.io file); the database box shows `CENTER_NAME` |
| [`code/update_config.py`](code/update_config.py) | `CENTER_NAME`, `MRI_LABELS_FILE` and `HARMONIZED_DIR` |

## Requirements

- Python 3.10 or later
- pandas (tested with 2.2.2 and 3.0.3; both give the same output files)
- pyarrow (tested with 15.0.2 and 25.0.1)

The script uses no other package. It runs on Windows and Linux.

## How to run

1. Run `code/cohort_identification.py`. It writes `dementia_mri_harmonization_input.parquet` in the output folder.
2. Send this file to the MRI group. Wait for their MRI labels of the same period.
3. Set `MRI_LABELS_FILE` in `code/update_config.py` to the MRI label file.
4. Run the harmonization:

```
python code/cohort_harmonization.py
```

5. Read `harmonized/flowchart_numbers_harmonized.txt`: all CHECKS lines must show `ok`. The picture is `harmonized/flowchart_harmonized.png`.
6. Read the last lines of `harmonized/harmonization.log`. The line `RESULT: all N checks OK` means that the run is complete and every check passed. N is 16 when the cohort file has `Final Label`, else 15 (13 or 12 with `--notebook`).

`harmonize.py` also runs on its own, for example at the MRI group:

```
python code/harmonize.py --cohort <cohort file> --mri <MRI file> --out <output folder>
```

Add `--notebook` to either command to get the original Approach 1 results.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | Run complete, all checks OK | Use the outputs |
| 2 | An input file does not follow the format below | Read the `INPUT ERROR` line in the log, fix the file, run again |
| 3 | Run complete, but one or more `CHECK` lines failed | Send the log to the cohort team |
| 1 | Unexpected error | Send the log to the cohort team; the log holds the full error text |

## Input 1: ICD-10/medication cohort

`code/harmonization_input.py` writes this file: `dementia_mri_harmonization_input.parquet`. It has one row per patient. The strict stage writes it for each cohort period.

| Column | Required | Format | Meaning |
|---|---|---|---|
| `ENC_HN` | yes | text | Patient ID (hashed; the same hash as the MRI file) |
| `AD Date`, `VaD Date`, `FTD Date`, `PDD Date`, `PSP Date`, `MSA Date`, `Other Date` | yes | date or null | First date of each specific type (ICD-10) |
| `Unspecified (ICD) Date` | yes | date or null | First F03 date |
| `Unspecified (med) Date` | yes | date-time or null | First qualified anti-dementia medication, with the order time |
| `Index Date` | no | date | Earlier of the first diagnosis and the first medication |
| `Mixed Date` | no | date or null | First date of the second specific type |
| `dx_icd_codes`, `medication_codes` | no | text | Codes on the first diagnosis date and the first medication date |
| `Initial Label`, `Final Label` | no | text | Clinical labels of the cohort pipeline; the script compares them with its own clinical labels |

The `Other` type includes Lewy body dementia (G318) and the other F02 codes. Each patient has at least one type date.

## Input 2: MRI report labels

The MRI group delivers this file: `dex002_longtiudinal_mri_labels_<date>.parquet`. It has one row per brain MRI report and holds every report, also the normal reports. The script reads only the columns below and ignores the other columns.

| Column | Required | Format | Meaning |
|---|---|---|---|
| `ENC_HN` | yes | text | Patient ID (same hash as the cohort file) |
| `StudyDatetime` | yes | date and time | Scan date and time |
| `ad_support_num`, `vad_support_num`, `ftd_support_num`, `pdd_support_num`, `psp_support_num`, `msa_support_num` | yes | 0, 1 or 2 | 0 = No, 1 = Possible, 2 = Probable |
| `ad_support` ... `msa_support` | no | `No`, `Possible`, `Probable` | When present, the script checks that each text agrees with its number |

A subtype is positive on a report when its number is 1 or 2.

## Input checks

The script stops with an `INPUT ERROR` and writes no output file when:

- a required column is missing,
- the cohort file has a duplicate or empty `ENC_HN`, or a patient with no type date,
- a date cannot be read,
- a `*_support_num` value is not 0, 1 or 2, or disagrees with its text column,
- no `ENC_HN` is in both files (for example, a different hash, or `ENC_HN` read as a number).

The script drops MRI rows without `ENC_HN` or without `StudyDatetime` and writes the count to the log.

## The rules

![Approach 1 rules](images/harmonization/approach1_rules.jpg)

The script applies the rules to each clinical event (the first date of each type) and the MRI matched to that event.

| Rule | Situation | Result |
|---|---|---|
| 1.1 | MRI positive for VaD, MSA or PSP | MRI subtype |
| 1.2 | MRI positive for another subtype (AD, FTD) | MRI subtype |
| 1.3 | MRI positive only for PDD, or clinical label PDD or Other (LBD) | Clinical label |
| 2.1 (a) | Normal MRI after the clinical event; clinical label VaD, MSA or PSP | No Dementia |
| 2.1 (b) | Normal MRI after the clinical event; any other clinical label | Clinical label |
| 2.2 | Normal MRI before the clinical event (D2: an MRI on the same day counts as after) | Clinical label |

## What the script does

```mermaid
flowchart TD
    A[Load and check both files] --> C{Split the patients}
    C -->|in both files| D[Match each clinical event to the nearest positive MRI, else the nearest normal MRI]
    D --> E[Apply rules 1.1 to 2.2 to each event]
    E --> F[Cumulative label over the history]
    F --> G[Remove patients whose final label is No Dementia]
    C -->|MRI file only, positive| H[Do not use MRI PDD; keep patients that stay positive]
    C -->|cohort file only| I[Keep the clinical labels]
    G --> J[Combine the three groups]
    H --> J
    I --> J
    J --> K[First date of every subtype]
    K --> L[Write the output files and the log]
```

1. **Dates without time (D2).** The script removes the time of day from every date. An MRI is "after" a clinical event when it is on the same day or later. Reports of one patient on one day become one scan (highest support per subtype).
2. **Split.** A patient in both files is in the "both sources" group. A patient in the MRI file only is in the "MRI only" group. A patient in the cohort file only is in the "ICD-10/medication only" group.
3. **Both sources.** The script makes one event per patient and type. Types on the same day become one event (D1): one specific type gives that type, two or more give Mixed, else `Unspecified (ICD)` comes before `Unspecified (med)`. Each event has the cumulative clinical label on that date. It matches each event to the nearest positive MRI of the patient. If the patient has no positive MRI, it uses the nearest normal MRI. Then it applies the rules. The harmonized label is cumulative: a specific subtype stays, two different specific subtypes give Mixed, and Mixed stays.
4. **MRI only.** The script does not use MRI PDD. A patient who is positive only through PDD leaves the cohort. The first positive scan gives the initial label.
5. **ICD-10/medication only.** The clinical labels stay.
6. **First dates.** For each patient, the script finds the first date of each subtype in the harmonized history. A subtype date is the date of a clinical event (D3). In the MRI-only group, it is the scan date.

## Worked examples

This section follows one patient for each rule through the six stages of the script:

| Stage | What the table shows | Where it comes from |
|---|---|---|
| 1 | The patient in the ICD-10/medication input | Input 1 |
| 2 | The patient in the MRI input | Input 2 |
| 3 | Each clinical event and its matched MRI | `harmonized_events.parquet` |
| 4 | The rule and the harmonized label of each event | `harmonized_events.parquet` (`Applied_Rule`, `step1_label`) |
| 5 | The cumulative label over the history | `harmonized_events.parquet` (`Approach_1_Diagnosis`) |
| 6 | The patient in the final output | `harmonized_cohort_wide.parquet` |

The slide deck [presentation/approach1_walkthrough.html](presentation/approach1_walkthrough.html) shows the same examples as timelines. The examples come from real patients of the 2010-2025 run, de-identified. Their IDs are replaced with P1 to P8. All dates of one patient are moved by the same random number of days, so the days between the events stay the same. The script made every table of stages 3 to 6.

In stage 3, "Clinical label" is the cumulative clinical label on the event date. "MRI subtype" is the cumulative MRI state on the scan date: it includes the subtypes of the earlier scans of the patient.

### P1. Rule 1.1: MRI shows VaD

AD (G309) and a medication on the same day join into one AD event. The only scan, 21 days before, shows Probable VaD. Rule 1.1 gives the MRI subtype, so VaD replaces AD.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | AD Date | Unspecified (med) Date | dx_icd_codes | medication_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|---|
| P1 | 2016-11-19 | 2016-11-19 | 2016-11-19 | G309 | ARIPT | AD | AD |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P1 | 2016-10-29 12:44 | 0 | 2 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2016-11-19 | AD + Unspecified (med) | AD | AD | positive | 2016-10-29 | VaD | -21 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2016-11-19 | AD | 1.1 | VaD |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2016-11-19 | VaD | VaD |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | VaD Date | Final Label | Final Label Date | Medication Date | medication_codes | First MRI Dementia Date |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | both_sources | VaD | 2016-11-19 | 2016-11-19 | 2016-11-19 | VaD | 2016-11-19 | 2016-11-19 | ARIPT | 2016-10-29 |

### P2. Rule 1.2: MRI shows AD

The clinical history has no specific type. The scan shows Possible AD, and a Possible (1) value counts as positive. Both events match this scan, also the medication event 1,125 days before it, because it is the only positive MRI. Rule 1.2 gives AD to both events.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | Unspecified (ICD) Date | Unspecified (med) Date | dx_icd_codes | medication_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|---|
| P2 | 2012-07-14 | 2015-08-08 | 2012-07-14 | F034 | ARIPT | Unspecified (med) | Unspecified (ICD) |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P2 | 2015-08-13 10:49 | 1 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2012-07-14 | Unspecified (med) | Unspecified (med) | Unspecified (med) | positive | 2015-08-13 | AD | 1125 |
| 2015-08-08 | Unspecified (ICD) | Unspecified (ICD) | Unspecified (ICD) | positive | 2015-08-13 | AD | 5 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2012-07-14 | Unspecified (med) | 1.2 | AD |
| 2015-08-08 | Unspecified (ICD) | 1.2 | AD |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2012-07-14 | AD | AD |
| 2015-08-08 | AD | AD |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | AD Date | Final Label | Final Label Date | Medication Date | medication_codes | First MRI Dementia Date |
|---|---|---|---|---|---|---|---|---|---|---|
| P2 | both_sources | AD | 2012-07-14 | 2012-07-14 | 2012-07-14 | AD | 2015-08-08 | 2012-07-14 | ARIPT | 2015-08-13 |

### P3. Rule 1.3: MRI shows PDD only

The first scan shows PDD only. It is the nearest positive scan for both events, so the later AD scan is not used. MRI PDD is not used as a subtype, so rule 1.3 keeps the clinical labels. The cumulative label goes from `Unspecified (med)` to `VaD`.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | VaD Date | Unspecified (med) Date | dx_icd_codes | medication_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|---|
| P3 | 2016-07-25 | 2016-10-17 | 2016-07-25 | F0190 | DONDT | Unspecified (med) | VaD |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P3 | 2016-06-16 21:58 | 0 | 0 | 0 | 1 | 0 | 0 |
| P3 | 2024-09-04 15:04 | 2 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2016-07-25 | Unspecified (med) | Unspecified (med) | Unspecified (med) | positive | 2016-06-16 | PDD | -39 |
| 2016-10-17 | VaD | VaD | VaD | positive | 2016-06-16 | PDD | -123 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2016-07-25 | Unspecified (med) | 1.3 | Unspecified (med) |
| 2016-10-17 | VaD | 1.3 | VaD |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2016-07-25 | Unspecified (med) | Unspecified (med) |
| 2016-10-17 | VaD | VaD |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | VaD Date | Unspecified (med) Date | Final Label | Final Label Date | Medication Date | medication_codes | First MRI Dementia Date |
|---|---|---|---|---|---|---|---|---|---|---|---|
| P3 | both_sources | Unspecified (med) | 2016-07-25 | 2016-07-25 | 2016-10-17 | 2016-07-25 | VaD | 2016-10-17 | 2016-07-25 | DONDT | 2016-06-16 |

### P4. Rule 2.1 (a): clinical VaD, normal MRI after

The patient has two normal scans. The second scan is nearer to the VaD event than the first scan, and it is after the event. Rule 2.1 (a) rejects the VaD. The patient leaves the cohort.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | VaD Date | dx_icd_codes | Initial Label | Final Label |
|---|---|---|---|---|---|
| P4 | 2021-03-26 | 2021-03-26 | F0190 | VaD | VaD |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P4 | 2011-10-26 12:15 | 0 | 0 | 0 | 0 | 0 | 0 |
| P4 | 2023-11-12 09:31 | 0 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2021-03-26 | VaD | VaD | VaD | normal | 2023-11-12 | Normal | 961 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2021-03-26 | VaD | 2.1_(a) | No Dementia |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2021-03-26 | No Dementia | No Dementia |

**6. Final output**

The final label is No Dementia. The patient is not in the output files. The log counts the patient under "Subtype harmonization: No Dementia (removed)".

### P5. Rule 2.1 (b): normal MRI after, clinical label kept

The normal scan is after both events. Rule 2.1 (b) keeps each clinical label. The cumulative label goes from `Unspecified (ICD)` to `AD`.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | AD Date | Unspecified (ICD) Date | dx_icd_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|
| P5 | 2022-11-15 | 2022-11-22 | 2022-11-15 | F030 | Unspecified (ICD) | AD |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P5 | 2022-11-30 21:38 | 0 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2022-11-15 | Unspecified (ICD) | Unspecified (ICD) | Unspecified (ICD) | normal | 2022-11-30 | Normal | 15 |
| 2022-11-22 | AD | AD | AD | normal | 2022-11-30 | Normal | 8 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2022-11-15 | Unspecified (ICD) | 2.1_(b) | Unspecified (ICD) |
| 2022-11-22 | AD | 2.1_(b) | AD |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2022-11-15 | Unspecified (ICD) | Unspecified (ICD) |
| 2022-11-22 | AD | AD |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | AD Date | Unspecified (ICD) Date | Final Label | Final Label Date |
|---|---|---|---|---|---|---|---|---|
| P5 | both_sources | Unspecified (ICD) | 2022-11-15 | 2022-11-15 | 2022-11-22 | 2022-11-15 | AD | 2022-11-22 |

### P6. Rule 2.2: normal MRI before the clinical events

The normal scan is before both events. Rule 2.2 keeps each clinical label.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | AD Date | Unspecified (med) Date | dx_icd_codes | medication_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|---|
| P6 | 2019-01-23 | 2022-03-03 | 2019-01-23 10:43 | F0010 | ARIPT | Unspecified (med) | AD |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P6 | 2011-08-30 10:50 | 0 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2019-01-23 | Unspecified (med) | Unspecified (med) | Unspecified (med) | normal | 2011-08-30 | Normal | -2703 |
| 2022-03-03 | AD | AD | AD | normal | 2011-08-30 | Normal | -3838 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2019-01-23 | Unspecified (med) | 2.2 | Unspecified (med) |
| 2022-03-03 | AD | 2.2 | AD |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2019-01-23 | Unspecified (med) | Unspecified (med) |
| 2022-03-03 | AD | AD |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | AD Date | Unspecified (med) Date | Final Label | Final Label Date | Medication Date | medication_codes |
|---|---|---|---|---|---|---|---|---|---|---|
| P6 | both_sources | Unspecified (med) | 2019-01-23 | 2019-01-23 | 2022-03-03 | 2019-01-23 | AD | 2022-03-03 | 2019-01-23 | ARIPT |

### P7. Cumulative label: a second subtype gives Mixed

The patient has one normal scan. The first event is before the scan (rule 2.1 (b)), and the next two are after it (rule 2.2). Both rules keep the clinical label. When VaD arrives, the clinical label is already Mixed (AD and VaD), so the Mixed comes from the clinical history, not from the rule.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | AD Date | VaD Date | Unspecified (ICD) Date | Mixed Date | dx_icd_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|---|---|
| P7 | 2013-05-15 | 2019-11-23 | 2022-09-17 | 2013-05-15 | 2022-09-17 | F032 | Unspecified (ICD) | Mixed |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P7 | 2019-11-17 09:22 | 0 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2013-05-15 | Unspecified (ICD) | Unspecified (ICD) | Unspecified (ICD) | normal | 2019-11-17 | Normal | 2377 |
| 2019-11-23 | AD | AD | AD | normal | 2019-11-17 | Normal | -6 |
| 2022-09-17 | VaD | VaD | Mixed | normal | 2019-11-17 | Normal | -1035 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2013-05-15 | Unspecified (ICD) | 2.1_(b) | Unspecified (ICD) |
| 2019-11-23 | AD | 2.2 | AD |
| 2022-09-17 | Mixed | 2.2 | Mixed |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2013-05-15 | Unspecified (ICD) | Unspecified (ICD) |
| 2019-11-23 | AD | AD |
| 2022-09-17 | Mixed | Mixed |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | AD Date | VaD Date | Unspecified (ICD) Date | Mixed Date | Final Label | Final Label Date |
|---|---|---|---|---|---|---|---|---|---|---|
| P7 | both_sources | Unspecified (ICD) | 2013-05-15 | 2013-05-15 | 2019-11-23 | 2022-09-17 | 2013-05-15 | 2022-09-17 | Mixed | 2022-09-17 |

### P8. Cumulative label: a later normal MRI does not remove VaD

The first event gets VaD from rule 2.2 (normal scan before). The second event matches the later normal scan. Its clinical label is still VaD, so rule 2.1 (a) gives No Dementia. The cumulative step keeps the VaD that the history established, and the patient stays in the cohort.

**1. ICD-10/medication input** (empty columns left out)

| ENC_HN | Index Date | VaD Date | Unspecified (ICD) Date | dx_icd_codes | Initial Label | Final Label |
|---|---|---|---|---|---|---|
| P8 | 2018-09-24 | 2018-09-24 | 2022-12-05 | F0190 | VaD | VaD |

**2. MRI input** (one row per report; 0 = No, 1 = Possible, 2 = Probable)

| ENC_HN | StudyDatetime | ad | vad | ftd | pdd | psp | msa |
|---|---|---|---|---|---|---|---|
| P8 | 2018-06-23 08:26 | 0 | 0 | 0 | 0 | 0 | 0 |
| P8 | 2023-08-07 18:23 | 0 | 0 | 0 | 0 | 0 | 0 |

**3. Merge: each clinical event and its matched MRI**

| Event date | Types on the day | Event type | Clinical label | Matched MRI | MRI date | MRI subtype | MRI - event (days) |
|---|---|---|---|---|---|---|---|
| 2018-09-24 | VaD | VaD | VaD | normal | 2018-06-23 | Normal | -93 |
| 2022-12-05 | Unspecified (ICD) | Unspecified (ICD) | VaD | normal | 2023-08-07 | Normal | 245 |

**4. Harmonized label of each event**

| Event date | Clinical label | Rule | Harmonized label |
|---|---|---|---|
| 2018-09-24 | VaD | 2.2 | VaD |
| 2022-12-05 | VaD | 2.1_(a) | No Dementia |

**5. Cumulative label over the history**

| Event date | Harmonized label | Cumulative label |
|---|---|---|
| 2018-09-24 | VaD | VaD |
| 2022-12-05 | No Dementia | VaD |

**6. Final output** (`harmonized_cohort_wide.parquet`, empty columns left out)

| ENC_HN | source | Initial Label | Initial Label Date | Initial Label Date (event) | VaD Date | Final Label | Final Label Date |
|---|---|---|---|---|---|---|---|
| P8 | both_sources | VaD | 2018-09-24 | 2018-09-24 | 2018-09-24 | VaD | 2022-12-05 |

## Outputs

| File | Grain | Contents |
|---|---|---|
| `harmonized_cohort_wide.parquet` | One row per patient | See the table below |
| `harmonized_cohort_long.parquet` | One row per patient and subtype | `ENC_HN`, `source`, `Date`, `Subtype` |
| `harmonized_events.parquet` | One row per clinical event | Matched MRI, rule, label before and after the cumulative step |
| `harmonization.log` | Text | Everything the script did, with counts, flowchart numbers and checks |

Wide file columns:

| Column | Meaning |
|---|---|
| `ENC_HN` | Patient ID |
| `source` | `both_sources`, `mri_only` or `icd10_meds_only` |
| `Initial Label` | First harmonized label |
| `Initial Label Date` | Earliest subtype date of the patient |
| `Initial Label Date (event)` | Date of the first clinical event (both sources, ICD-10/medication only) or first positive scan (MRI only) |
| `AD Date` ... `Other Date`, `Unspecified (ICD) Date`, `Unspecified (med) Date` | First date of each subtype in the harmonized history |
| `Mixed Date` | Date the harmonized label became Mixed |
| `Final Label` | Last harmonized label |
| `Final Label Date` | Date of the last harmonized event |
| `Medication Date`, `medication_codes` | First qualified medication date and its codes (from the cohort file) |
| `First MRI Dementia Date` | First positive MRI date, PDD included |

Labels: `AD`, `VaD`, `FTD`, `PDD`, `PSP`, `MSA`, `Other`, `Mixed`, `Unspecified (ICD)`, `Unspecified (med)`.

Events file columns: `source`, `ENC_HN`, `date`, `trigger_diagnosis` (the type of the event), `day_types` (all types on that day, D1; absent with `--notebook`), `cumulative_clin_dx` (clinical label on that date), `matched_mri` (`positive`, `normal` or `none`), `mri_date`, `mri_triggered_subtype`, the flags `mri_AD` ... `mri_PSP`, `mri_Mixed`, `mri_Normal`, `mri_time_diff_days` (MRI date minus event date), `Applied_Rule`, `step1_label` (the rule result), `Approach_1_Diagnosis` (the cumulative label) and `date_used` (the date the subtype dates in the wide file use: the event date; with `--notebook`, the earlier of `date` and `mri_date`). Use this file to follow one patient step by step.

## The log

The log has one section per step. Each section shows the counts of that step. The end of the log has the flowchart numbers and the checks.

| Section | Contents |
|---|---|
| Header | Script version, Python and pandas versions, input paths |
| INPUT 1, INPUT 2 | File fingerprint (sha256), rows, date ranges, support counts per subtype, times removed, same-day reports merged |
| STEP 1 | The three groups and the MRI-only labels before harmonization |
| STEP 2 | Events, MRI matches, rule counts, time from event to MRI per rule, changes by the cumulative step, first-to-last label table, No Dementia patients |
| STEP 3a, 3b | MRI-only patients (PDD removed) and ICD-10/medication-only patients |
| STEP 4 | Patients per group, initial and final labels, transition table, medication by final label |
| FLOWCHART NUMBERS | One line per box of the flowchart |
| CHECKS | `OK` or `CHECK` for each sum and each output rule |

The sha256 fingerprint identifies the exact input file. Two runs with the same fingerprints and the same script version give the same results.

## Decisions of the cohort team

The cohort team made three decisions on 2026-12-08. They change the original Approach 1 method. `--notebook` turns them off.

| # | Decision | Reason |
|---|---|---|
| D1 | Types of one patient on the same day become one event with one label. | The order of events inside one day has no clinical meaning. In the original method, the order decided the initial or final label. |
| D2 | Dates have no time of day. An MRI on the same day as the event counts as after the event. | A diagnosis date has no time, so the order time of a medication or a scan made the comparison unequal. |
| D3 | The date used for a clinical event is the event date. The original method used the earlier of the event date and the matched MRI date. | The clinical event is the anchor that brings the MRI to the patient. |

Effect on the 2010-2025 run, compared with `--notebook`:

| Item | Change |
|---|---|
| Flowchart numbers | None (total 21,282) |
| Specific final labels (AD, VaD, Mixed and the others) | None |
| Clinical events of both-sources patients | 15,555 → 14,651 (D1) |
| Final Label | 62 patients change from `Unspecified (med)` to `Unspecified (ICD)` (same day, D1) |
| Initial Label | 123 patients (same day, D1) |
| Patients with two different labels on one date | 609 → 0 |
| Label dates of both-sources patients | Initial Label Date 4,212 and Final Label Date 5,955 patients move to the event date (D3) |

## Known behaviour of Approach 1

The working group accepted these points of the method:

- A positive MRI has priority over a closer normal MRI, at any time distance.
- The rules read the cumulative clinical label. A VaD that rule 2.1 (a) rejects can later form Mixed with a new specific type.
- A normal MRI with clinical PDD or Other gets rule 1.3, not 2.1 (b). The label is the same.
- A normal MRI with a clinical Unspecified or Mixed label keeps the clinical label (rule 2.1 (b)).
- MRI PDD is not a subtype: PDD is a clinical observation, so the clinical diagnosis decides.
- Without a specific type, the clinical label is the latest unspecified event. F03 and then medication on a later day gives `Unspecified (med)`. The cohort pipeline gives F03 priority, so the log reports these patients for information.

## Original method

The original Approach 1 method is a set of notebooks of the working group. `--notebook` gives the same results as these notebooks:

- The script uses the same dates (with the time of day) and the same sort order.
- On synthetic data, the script and the notebook code give the same events, rules, labels and dates for every patient, also for patients with two diagnoses on the same day.
- On the 2010-2025 files, the script gives the notebook value for every flowchart box (total 21,282) and every rule count.
- The script removes code that never ran. The notebook lock had a branch for rule `2.1`, but the rules return `2.1_(a)` or `2.1_(b)`, so the branch never applied.

## Results: 2010-2025

Run of 2026-12-11, script version 1.1 (D1 to D3). Inputs: the strict cohort 2010-2025 (15,940 patients) and the MRI labels of the MRI group (reports up to 2025). The run ended with all 16 checks OK.

### Flowchart

![Harmonization flowchart 2010-2025](images/dataflow/251231/harmonization-251231-rama.png)

| Box | Patients |
|---|---:|
| Patients with a brain MRI | 44,448 |
| ICD-10/medication cohort | 15,940 |
| MRI only | 36,581 |
| MRI only: MRI negative | 30,420 |
| MRI only: MRI positive | 6,161 |
| MRI only: PDD only (removed) | 766 |
| MRI only: other subtypes | 5,395 |
| Both MRI and ICD-10/medication | 7,867 |
| Both: MRI negative | 3,107 |
| Both: MRI positive | 4,760 |
| Both: No Dementia after harmonization (removed) | 53 |
| Both: Dementia after harmonization | 7,814 |
| ICD-10/medication only | 8,073 |
| **Total dementia** | **21,282** |

### Rule counts

One count per clinical event of the patients in both files (14,651 events).

| Rule | Events |
|---|---:|
| 1.1 | 5,586 |
| 1.2 | 3,663 |
| 1.3 | 701 |
| 2.1 (a) | 109 |
| 2.1 (b) | 1,289 |
| 2.2 | 3,303 |

### Final labels

| Final Label | Both files | ICD-10/medication only | MRI only | Total |
|---|---:|---:|---:|---:|
| AD | 2,439 | 2,406 | 551 | 5,396 |
| VaD | 1,627 | 559 | 3,835 | 6,021 |
| FTD | 48 | 9 | 113 | 170 |
| PDD | 37 | 156 | 0 | 193 |
| PSP | 51 | 14 | 55 | 120 |
| MSA | 93 | 17 | 302 | 412 |
| Other | 219 | 1,079 | 0 | 1,298 |
| Mixed | 2,040 | 624 | 539 | 3,203 |
| Unspecified (ICD) | 461 | 1,454 | 0 | 1,915 |
| Unspecified (med) | 799 | 1,755 | 0 | 2,554 |
| Total | 7,814 | 8,073 | 5,395 | 21,282 |

### Initial to final labels

Patients by `Initial Label` (rows) and `Final Label` (columns). An empty cell is 0. 17,987 patients (84.5%) keep the initial label.

| Initial Label ↓ / Final Label → | AD | VaD | FTD | MSA | PSP | PDD | Mixed | Other | Unspecified (ICD) | Unspecified (med) | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AD | 4,110 |  |  |  |  |  | 318 |  |  |  | 4,428 |
| VaD |  | 5,656 |  |  |  |  | 184 |  |  |  | 5,840 |
| FTD |  |  | 167 |  |  |  | 13 |  |  |  | 180 |
| MSA |  |  |  | 410 |  |  | 18 |  |  |  | 428 |
| PSP |  |  |  |  | 115 |  | 6 |  |  |  | 121 |
| PDD |  |  |  |  |  | 123 | 29 |  |  |  | 152 |
| Mixed |  |  |  |  |  |  | 2,076 |  |  |  | 2,076 |
| Other |  |  |  |  |  |  | 48 | 1,276 |  |  | 1,324 |
| Unspecified (ICD) | 399 | 133 |  |  | 1 | 27 | 176 | 11 | 1,661 | 161 | 2,569 |
| Unspecified (med) | 887 | 232 | 3 | 2 | 4 | 43 | 335 | 11 | 254 | 2,393 | 4,164 |
| Total | 5,396 | 6,021 | 170 | 412 | 120 | 193 | 3,203 | 1,298 | 1,915 | 2,554 | 21,282 |
