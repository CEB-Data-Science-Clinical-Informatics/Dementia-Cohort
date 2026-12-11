# Dementia Data Warehouse

- **Author:** Htun Teza
- **Date:** 11 December 2026

## Contents

- [Dementia Data Warehouse](#dementia-data-warehouse)
  - [Contents](#contents)
  - [Release status](#release-status)
  - [Dementia cohort 2010-2026/06](#dementia-cohort-2010-202606)
  - [Dementia cohort update](#dementia-cohort-update)
  - [MRI subtype harmonization](#mri-subtype-harmonization)
  - [Supplementary](#supplementary)

---

## Release status

The table shows the period of each stage. Each update changes this table and the flowcharts below.

| Stage | Period | Updated | Flowchart |
|---|---|---|---|
| Cohort identification (strict) | 1 Jan 2010 to 30 Jun 2026 | 29 Oct 2026 | [2010-2026/06](images/dataflow/260630/flowchart-260630-rama.png) |
| MRI report labels (MRI group) | Reports up to 31 Dec 2025 | 12 Sep 2026 | |
| MRI subtype harmonization | 1 Jan 2010 to 31 Dec 2025 | 11 Dec 2026 | [2010-2025/12](images/dataflow/251231/harmonization-251231-rama.png) |

The harmonization needs the MRI labels of the same period. The MRI group has labelled the reports up to December 2025. Thus, the harmonized cohort ends on 31 December 2025, and the identification cohort ends on 30 June 2026.

---

## Dementia cohort 2010-2026/06

### Cohort identification

The cohort covers 16.5 years. The document [cohort_identification.md](cohort_identification.md) gives the identification procedure.

![Cohort identification flowchart](images/dataflow/260630/flowchart-260630-rama.png)

### MRI subtype harmonization

> [!NOTE]
> The MRI labels cover the reports up to December 2025. Thus, this flowchart shows the 2010-2025/12 cohort. The flowchart changes to 2010-2026/06 when the MRI group labels the reports up to June 2026.

The document [mri_harmonization.md](mri_harmonization.md) gives the harmonization method.

![MRI subtype harmonization flowchart](images/dataflow/251231/harmonization-251231-rama.png)

---

## Dementia cohort update

### ETL timeline

The latest data extraction (ETL) was in June 2026:

- New cases are updated to June 2026 (every six months).
- Follow-up visits are updated to June 2026 (every three months).

### Subtypes

From the 2010-2026/06 cohort, the v2 subtype labels are the standard labels:

- FTD, PDD, PSP and MSA are separate subtypes.
- Unspecified is split into Unspecified (ICD) and Unspecified (med).

Each patient has an initial label (at the index date) and a final label. The identification flowchart groups the patients by the final label. The document [cohort_identification.md](cohort_identification.md#subtype-distribution) gives the distribution of the subtypes and the change from the initial to the final label.

---

## MRI subtype harmonization

After the strict stage, the cohort team sends the ICD-10/medication cohort to the MRI group. The MRI group labels the brain MRI reports of the same period. The harmonization then gives each patient one subtype from the two sources.

| Group | Result |
|---|---|
| Patients in both sources | The Approach 1 rules compare each clinical event with its matched MRI |
| Patients with MRI only | A positive MRI gives the subtype; MRI PDD only does not count |
| Patients with ICD-10/medication only | The clinical labels stay |

The 2010-2025/12 harmonized cohort has 21,282 patients with dementia. The document [mri_harmonization.md](mri_harmonization.md) gives the rules, three decisions of the cohort team (D1 to D3), de-identified worked examples and the results.

The slide deck [presentation/approach1_walkthrough.html](presentation/approach1_walkthrough.html) shows the method step by step with the same eight example patients. Download the file and open it in a web browser. Use the arrow keys to move between the slides.

---

## Supplementary

### How to run at another center

1. Set `CENTER_NAME`, the data folder and the study window in `code/update_config.py`.
2. Run `python code/cohort_identification.py`. The script writes the cohort and `dementia_mri_harmonization_input.parquet`.
3. Send `dementia_mri_harmonization_input.parquet` to the MRI group, and get the MRI label file of the same period.
4. Set `MRI_LABELS_FILE` in `code/update_config.py`.
5. Run `python code/cohort_harmonization.py`.
6. Read the `CHECKS` lines of the two `flowchart_numbers_<stage>.txt` files. All lines must show `ok`.

Each run writes its flowchart in three files:

| File | Contents |
|---|---|
| `flowchart_numbers_<stage>.txt` | The number of each box, and the checks |
| `flowchart_<stage>.png` | The picture. The database box shows `<CENTER_NAME> Database` |
| `flowchart_<stage>.drawio` | The same picture, editable in draw.io |

| Run | Picture |
|---|---|
| `python code/cohort_identification.py` | `<output folder>/flowchart_strict.png` |
| `python code/cohort_harmonization.py` | `<output folder>/harmonized/flowchart_harmonized.png` |

The pictures need Chromium or Google Chrome. Without one of them, the scripts write only the draw.io file.

### How to update this page

1. Copy the new pictures to `images/dataflow/<yymmdd>/`. Use the names `flowchart-<yymmdd>-<center>.png` and `harmonization-<yymmdd>-<center>.png`, with the `.drawio` file beside each picture.
2. Change the [Release status](#release-status) table.
3. Change the image paths, the period titles and the note in [Dementia cohort 2010-2026/06](#dementia-cohort-2010-202606).
4. Change the "Results" section of `mri_harmonization.md`.

### Code

The `code` folder holds the example code of the CEB data warehouse.

| Type | Usage | Link |
|---|---|---|
| Cohort identification | Cohort identification, subtype labels (v2), wide and long outputs | [here](code/cohort_identification.py) |
| Settings | Center name, data delivery, study window, output folder and MRI label file | [here](code/update_config.py) |
| Harmonization input | ICD-10/medication input for the MRI subtype harmonization. Cohort identification calls it at the end | [here](code/harmonization_input.py) |
| Subtype harmonization | Approach 1 harmonization of the ICD-10/medication cohort and the MRI report labels | [here](code/harmonize.py) |
| Harmonization runner | Runs the harmonization with the folders of the settings file | [here](code/cohort_harmonization.py) |
| Flowchart numbers | Counts each flowchart box and checks the sums. Cohort identification and the harmonization runner call it | [here](code/flow_figures.py) |
| Flowchart pictures | Draws the flowchart pictures (PNG and draw.io) from the flowchart numbers | [here](code/flow_plots.py) |

### Maplist

The `maplist` folder holds the ICD-10 and medication codes that the cohort identification uses.

| Type | Usage | Link |
| --- | --- | --- |
| Dementia (ICD-10) | Cohort identification and subtype labels (`subtype_detail` column) | [here](maplist/cohort/dementia_icd10_map.csv) |
| Medication (Intrahospital Code) | Cohort identification | [here](maplist/cohort/medication_map.csv) |
| | | |
| MCI (ICD-10) | Exclusion criteria for AChEI | [here](maplist/cohort/mci_icd10_map.csv) |
| Schizophrenia (ICD-10) | Exclusion criteria for Memantine | [here](maplist/cohort/schizophrenia_icd10_map.csv) |
| Clozapine (Intrahospital Code) | Exclusion criteria for Memantine | [here](maplist/cohort/clozapine_map.csv) |
| Radiotherapy (ICD-9) | Exclusion criteria for Memantine | [here](maplist/cohort/radiotherapy_icd9_map.csv) |
| | | |
| MCI (ICD-10) | Codes under review | [here](maplist/cohort/review_code_map.csv) |
| BPSD (ICD-10) | Codes under review | [here](maplist/cohort/review_code_map.csv) |
| Degenerative / Uncertain (ICD-10) | Codes under review | [here](maplist/cohort/review_code_map.csv) |

### Data request

The [CEB-RAMA-MU web page](https://www.rama.mahidol.ac.th/ceb/CEBdatawarehouse/Data/Dementia) gives more details about this cohort and the other cohorts. Use the same page to request data.
