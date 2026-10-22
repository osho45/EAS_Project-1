# Healthcare AI SQL Assistant: Local Verification Report

Validated locally on October 22, 2026. This report contains aggregate results only and makes no clinical or privacy-compliance claim.

## Objective and architecture

The app accepts a natural-language healthcare question in Streamlit, sends that question and a hard-coded schema description to OpenAI Chat Completions (`gpt-4o-mini`, temperature 0.1, up to 1,000 output tokens), presents editable SQL, and executes it against PostgreSQL only after a separate **Run Query** click. Results appear in a pandas table. A bcrypt-checked shared password gates the UI.

Four TSV files feed a separate loader. It creates four staging tables, seven lookups, and four core tables. `patients` has a text primary key; `admissions` and `admission_primary_diagnoses` use `(patient_id, admission_id)` as a composite key. Lab results reference the composite admission key and a lab test, with a four-column uniqueness constraint. The schema has ten validated foreign keys. The app uses a dedicated read-only PostgreSQL role with a 30-second statement timeout; the loader has its own owner role.

## Environment and database results

The local test used Python 3.13.5, PostgreSQL 18.3 on port 5432, and an independent virtual environment. The application served at `http://127.0.0.1:8503`. Its existing OpenAI key was read from this repository's ignored `.env`; the login hash and app database credentials were read from ignored Streamlit secrets. The Customer Sales Analytics repository and database were not modified.

| Group | Table | Rows |
| --- | --- | ---: |
| Staging | `stage_patients` | 100 |
| Staging | `stage_admissions` | 372 |
| Staging | `stage_diagnoses` | 372 |
| Staging | `stage_labs` | 111,483 |
| Lookup | `genders` | 2 |
| Lookup | `races` | 4 |
| Lookup | `marital_statuses` | 6 |
| Lookup | `languages` | 4 |
| Lookup | `lab_units` | 14 |
| Lookup | `lab_tests` | 35 |
| Lookup | `diagnosis_codes` | 349 |
| Core | `patients` | 100 |
| Core | `admissions` | 372 |
| Core | `admission_primary_diagnoses` | 372 |
| Core | `admission_lab_results` | 111,483 |

**Total:** 15 tables and **225,068 rows**, including both staging and core copies of the source data. The four source files contain 100 + 372 + 372 + 111,483 = **112,327 source records**; the four core tables contain the same number of rows. Each source, staging, and core count matched. No duplicate source or core keys, orphan admissions, orphan diagnoses, orphan lab results, or unvalidated foreign keys were found. See [database-validation.json](database-validation.json) for all checks.

## Functional checks and measured performance

Ten independently written, aggregate-only [reference queries](reference-queries.json) executed successfully using the app's reader role. They covered patient and admission counts, admissions per patient, diagnosis frequency, lab counts, demographics, admissions by year, and a join across all four core tables. These ten runs validate the database and reference SQL; they are **not** ten OpenAI-generation tests.

| Generated question | SQL execution | Reference comparison | Result |
| --- | --- | --- | --- |
| How many patients are in the database? | Succeeded in the UI and independently | 100 versus 100 | Correct |
| How many distinct admissions have a diagnosis and a lab result, joining all four core tables? | Succeeded | 7 versus 372 | Incorrect: generated SQL counted distinct `admission_id` rather than the composite admission key |

The [generated-SQL evaluation](generated-sql-evaluation.json) records the captured SQL and results. **Two generated questions were tested; 2/2 produced executable SQL, 2/2 executed, and 1/2 answered correctly.** The observed SQL execution success rate was 100% and answer correctness was 50%, each with a sample of only two; neither is a general model-quality estimate. The multi-table failure was reproducible because the database has only seven distinct `admission_id` values across 372 distinct `(patient_id, admission_id)` keys. The schema prompt now explicitly explains this composite key. That prompt correction was **not** retested because the user requested no further API requests.

The measured model-generation time for the multi-table question was **1.7168 seconds** (one request). Its SQL execution took **0.1041 seconds**; the patient-count SQL took **0.0018 seconds**. The mean of those two SQL execution measurements was approximately **0.053 seconds**. No representative average OpenAI or end-to-end UI response time was measured.

The user confirmed successful browser login, question entry, generation, and a displayed patient count of 100. Offline app-function checks returned zero rows for an empty SELECT, handled an invalid SELECT, and successfully ran a valid SELECT afterward. The first browser generation attempt failed due to restricted server network access; restarting the local server with network access resolved it. No patient-level records were printed or sent to OpenAI during these tests.

## Saved UI and analytics artifacts

The [login screen](login-screen.png), [SQL review workspace](sql-workspace.png), and [patient-count result](patient-count-result.png) show the local Streamlit app. The authenticated captures used a temporary local session seeded with the SQL from the completed patient-count generation test. The result view reran that SQL against the read-only database role. No further OpenAI calls were made.

The [aggregate analytics image](analytics-summary.png) and [HTML summary](analytics-summary.html) visualize the measured counts and the two-question generated-SQL comparison. They are separate validation artifacts, not built-in app charts. Supporting CSV exports contain [table counts](table-counts.csv), [top lab tests](top-lab-tests.csv), [gender counts](gender-counts.csv), and the [evaluation summary](evaluation-summary.csv). None of these artifacts contains patient-level records or credentials.

## Defects corrected and remaining limits

- The app now falls back explicitly to the local `.env` key when Streamlit secrets contain a blank `OPENAI_API_KEY`.
- Failed OpenAI calls return no SQL instead of a tuple, and failed database queries roll back the cached connection.
- Complete Markdown SQL fences are removed; database URL credentials are escaped; the schema prompt now stresses composite admission keys.
- The password generator saves a bcrypt hash directly to ignored Streamlit secrets after password confirmation.
- The loader's final non-ASCII console message was replaced after the Windows code page raised an error. All data had already committed, and no reload was needed.

Generated and edited SQL is still passed to the database without a code-level SQL parser or SELECT-only check. The dedicated app role is read-only, but it can read patient-level tables. The app uses one shared password, has no persistent query history, and shows database/API exception details. Dataset provenance, licensing, and privacy status are undocumented. The app sends the schema description and user's question to OpenAI; users must avoid entering patient-identifying information. Results are tables, not charts.

## Completion assessment

| Requirement | Implemented | Tested | Result | Notes |
| --- | --- | --- | --- | --- |
| Healthcare ingestion | Yes | Yes | Passed | All four source counts match staging and core |
| Database creation and population | Yes | Yes | Passed | Dedicated `healthcare_sql_ai`; 15 populated tables |
| Relational data integration | Yes | Yes | Passed | Ten validated FKs; zero orphan records |
| Authentication | Yes | Yes | Passed | Browser login succeeded; incorrect-password hash check rejected |
| OpenAI API integration | Yes | Yes | Passed after network restart | Existing key authenticated; aggregate-only requests |
| Natural-language-to-SQL | Yes | Limited | Partially passed | Two executable queries; one wrong answer |
| SQL execution | Yes | Yes | Passed | Two generated queries executed; invalid SQL recovered |
| Results visualization | Yes | Yes | Passed | Streamlit displays tabular results; no charts in stated scope |
| Error handling | Yes | Yes | Passed for tested paths | API error, invalid SQL, empty result; exceptions still shown to user |
| Security controls | Partial | Yes | Limited | Shared bcrypt login and read-only DB role; no code-level SQL validation or patient-level access control |

**Verdict: Partially Completed.** The application, database, login, OpenAI connection, and result display operate end to end. The one tested multi-table question returned an incorrect answer, and the prompt correction remains untested under the user's no-more-API-requests instruction. This verdict concerns observed answer correctness, not optional cloud deployment, CI/CD, or charts.

## Difference from the Customer Sales Analytics assistant

Both projects use Streamlit, a shared bcrypt login, PostgreSQL, and `gpt-4o-mini` to draft SQL for review. The sales project loads one tab-separated `data.csv` into six tables and executes queries through SQLAlchemy; this healthcare project loads four TSV files through staging into 15 tables and uses a cached psycopg2 connection. Healthcare admissions have a composite patient/admission key and lookup dimensions for demographic, diagnosis, and lab descriptions. Its history records successful query runs and offers reruns of the five most recent entries; the sales app's history records generated SQL and supports load, rerun, and delete actions.

## Resume-ready statements

- Built and locally verified a Streamlit and OpenAI SQL assistant over a 15-table PostgreSQL healthcare schema with password-gated, read-only query access.
- Loaded **112,327 source records** into four core healthcare tables and validated matching staging/core counts, ten foreign keys, and zero orphan or duplicate keys.
- Wrote and ran **ten aggregate reference queries** to validate patient, admission, diagnosis, laboratory, demographic, and multi-table analyses; identified and documented a composite-key error in generated SQL.
