# Dementia Data Warehouse

- **Author:** Htun Teza
- **Date:** 29 October 2026

## Contents
- [Dementia Data Warehouse](#dementia-data-warehouse)
  - [Contents](#contents)
  - [Dementia Data Warehouse](#dementia-data-warehouse-1)
  - [Dementia cohort update](#dementia-cohort-update)
  - [MRI subtype harmonization](#mri-subtype-harmonization)
---

## Dementia Data Warehouse

### 2010-2026/06 (16.5 years)

Documentation on cohort identification procedure can be found [here](cohort_identification.md).

#### Data Flow

![Data Flow](images/dataflow/260630/flowchart-260630-rama.png)

---

## Dementia cohort update

### Data Warehouse Timeline

#### ETL timeline

With our latest data extraction (ETL) in June 2026,

- New case update to June 2026 (Bi-Annually)
- Follow up visits update to June 2026 (Quarterly).

<!-- ### Update Summary

#### Cohort Update

![Cohort Update](images/dataflow/update_202512.png) -->

<!-- #### Dementia Cohort (16 years)

![Dementia Cohort](images/dataflow/2010_202512.png) -->

#### Subtypes

From the 2010-2026/06 cohort, patients are classified with the v2 subtype labels: FTD, PDD, PSP and MSA are separate subtypes, and Unspecified is split into Unspecified (ICD) and Unspecified (med). As mentioned in cohort identification documentation, patients can be classified by either index diagnosis or final diagnosis. The flowchart above groups patients by final diagnosis. The subtype distribution at index and at final, and the transitions between them, can be found [here](cohort_identification.md#subtype-distribution).

### Supplementary

#### Code

The example code used in CEB data warehouse can be found in the code folder.

To run it at another center, set `CENTER_NAME` and the data folders in `code/update_config.py`. Each run writes its flowchart as numbers (`flowchart_numbers_<stage>.txt`), a picture (`flowchart_<stage>.png`) and an editable draw.io file (`flowchart_<stage>.drawio`). The database box of the picture shows `<CENTER_NAME> Database`. The pictures need Chromium or Google Chrome; without it, only the draw.io file is written.

| Run | Picture |
|---|---|
| `python code/cohort_identification.py` | `<output folder>/flowchart_strict.png` |
| `python code/cohort_harmonization.py` | `<output folder>/harmonized/flowchart_harmonized.png` |

|Type|Usage|Link|
|---|---|---|
|Cohort identification|Example code for cohort identification, subtype labels (v2), wide and long outputs|[here](code/cohort_identification.py)|
|Settings|Center name, data delivery, study window, output folder and MRI label file used by the example code|[here](code/update_config.py)|
|Harmonization input|ICD-10/medication input for the MRI subtype harmonization (called at the end of cohort identification)|[here](code/harmonization_input.py)|
|Subtype harmonization|Approach 1 harmonization of the ICD-10/medication cohort and the MRI report labels|[here](code/harmonize.py)|
|Harmonization runner|Runs the harmonization with the folders of the settings file|[here](code/cohort_harmonization.py)|
|Flowchart numbers|Counts each flowchart box with checks; cohort identification and the harmonization runner call it|[here](code/flow_figures.py)|
|Flowchart pictures|Draws the flowchart pictures (PNG and editable draw.io) from the flowchart numbers|[here](code/flow_plots.py)|

#### Maplist

The maplist of ICD-10 codes and medication codes used for cohort identification can be found in the maplist folder. 

| Type | Usage | Link |
| --- | --- | --- |
| Dementia (ICD-10) | Cohort identification and subtype labels (`subtype_detail` column) | [here](maplist/cohort/dementia_icd10_map.csv) |
| Medication (Intrahospital Code) | Cohort identification | [here](maplist/cohort/medication_map.csv) |
| | | |
| MCI (ICD-10) | Exclusion criteria for AChEI | [here](maplist/cohort/mci_icd10_map.csv) |
| Schizophrenia (ICD-10) | Exclusion criteria for Memantine | [here](maplist/cohort/schizophrenia_icd10_map.csv) |
| Clozazpine (Intrahospital Code) | Exclusion criteria for Memantine | [here](maplist/cohort/clozapine_map.csv) |
| Radiotherapy (ICD-9) | Exclusion criteria for Memantine | [here](maplist/cohort/radiotherapy_icd9_map.csv) |
| | | |
| MCI (ICD-10) | Codes under review | [here](maplist/cohort/review_code_map.csv) |
| BPSD (ICD-10) | Codes under review | [here](maplist/cohort/review_code_map.csv) |
| Degenerative / Uncertain (ICD-10) | Codes under review | [here](maplist/cohort/review_code_map.csv) |

#### Data Request
More details regarding this and other cohorts can be found [here](https://www.rama.mahidol.ac.th/ceb/CEBdatawarehouse/Data/Dementia) at CEB-RAMA-MU. Data request can be made on the same webpage.

---

## MRI subtype harmonization

After the strict stage, the cohort goes to the MRI group. When the MRI group sends its report labels for the same period, the harmonization gives each patient one subtype from both sources. The 2010-2025 harmonized cohort has 21,282 patients with dementia.

![Harmonization flowchart](images/dataflow/251231/harmonization-251231-rama.png)

Documentation on the harmonization method, with de-identified worked examples, can be found [here](mri_harmonization.md).
