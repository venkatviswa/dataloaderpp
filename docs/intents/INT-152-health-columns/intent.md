# INT-152: Health conditions and diagnoses in the privacy scan

- **Release:** 0.6.0 (privacy studio), on the current branch
- **SPEC IDs:** PRV-01, PRV-03, PRV-05, §8.1 supported categories
- **ADRs touched:** none
- **Size:** a few hours
- **Status:** built locally Dec 26, 2026 (Venkat's "Yes, add to 0.6.0"); not pushed
- **Mockup:** none (one more category name where the others already show)

## Why

Preparing the 0.6.0 test files showed that the scan had no category for a diagnosis or
health condition column, because the §8.1 list had none. In a normal workspace such a
column could be masked only if someone noticed it. Venkat, Dec 26, 2026: "Yes, add to
0.6.0", to the scan flagging columns named like diagnosis, condition or ICD code as health
data, with masking still optional in normal workspaces.

## Scope

- A new category, `health`, shown as "Health condition or diagnosis", after financial
  attributes and before free text.
- Three built-in detectors:
  - `health.condition`, by name only (medium confidence): diagnosis or diagnoses, dx, icd,
    icd9, icd10, icd code, a medical, health, chronic, primary, secondary or pre-existing
    condition (singular or plural), disease, illness, comorbidity, allergy.
  - `health.icd10`, ICD-10 code shapes (E11, E119, E11.9) in a column with one of those
    names; most values matching makes the finding high.
  - `health.icd10_dotted`, the dotted upper-case shape alone (E11.9), in a column whose
    name says nothing, such as a bare `Condition__c`.
- A bare "condition" is not a health name, so a product's condition, terms and conditions
  and payment conditions are left alone. Three-character codes are not read without a
  health name, because values such as B2B and C30 have that shape.
- The finding shows wherever the other categories show: the Mask step's Found as column
  and side panel, `dlpp privacy scan` (text and JSON), the coverage check's "kept, but it
  looks like" warning and the privacy gate's review list. Evidence is a redacted shape,
  never a code or word from the file.

## Out of scope

- No new warning at export or load in a normal workspace. As for every other category, the
  scan runs on the Mask step and in `dlpp privacy`; Export, Validate, Plan this load and
  Quick Load don't scan. Adding a warning there needs Venkat's say.
- Kept health fields go to the gate's review list, not to the list that blocks (SSN, tax
  IDs, government IDs, financial accounts).
- Medication, procedure and lab result columns, and words inside free text (PRV-07, later).

## Acceptance

- Columns named for a diagnosis, ICD code, condition (qualified), allergy and the like are
  flagged as health; a bare-named column of dotted ICD-10 codes is too.
- Condition (product state), Terms and Conditions, Payment Conditions, a B2B/B2C segment,
  three-character product codes, version numbers and a short condition code are not.
- No code or word from the file appears in the report.

## Evidence

- `tests/unit/test_privacy_detection.py`: health columns flagged with the right detector and
  level; eight ordinary columns not flagged; evidence never holds a value; every category
  has a label.
- On the 0.6.0 test files: `10_members.csv` Primary_Condition__c and `11_claims.csv`
  Diagnosis_Code__c are now found as health (medium). The practice policies already redact
  both, so the gate outcome is unchanged; the run sheet's step P6 needs its wording changed.
