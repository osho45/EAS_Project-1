# AI-Powered SQL Query Assistant for Healthcare Data

## Project Overview

This application helps users explore a relational healthcare dataset by asking questions in plain English. A Streamlit interface sends the question and a description of the PostgreSQL schema to the OpenAI API, shows the generated SQL for review and editing, and executes it only when the user clicks **Run Query**. A separate Python loader creates and populates the patient, admission, diagnosis, and laboratory tables from four checked-in files. The application is for **data exploration**, not medical diagnosis or clinical decision-making.

## Problem Statement

Healthcare records often span several related tables: patients have admissions, admissions have diagnoses and lab results, and coded values need lookup tables for readable descriptions. Answering a question can require multiple joins and date or aggregate functions. This project drafts PostgreSQL queries from natural-language questions while giving the user a chance to inspect the SQL before it reaches the database. The generated query can still be wrong or unsafe, so review and database permissions matter.

## Key Features

- Shared-password login checked against a salted bcrypt hash.
- Natural-language-to-SQL generation using a prompt that describes the healthcare schema and common join paths.
- Editable SQL preview and a separate execution button; generated SQL is not run automatically.
- Tabular results with a returned-row count and session history for successful queries; the five most recent history entries can be rerun.
- PostgreSQL ingestion through staging tables, lookup dimensions, core tables, foreign keys, and batched loading for the large lab file.
- Database connection check with a standalone `SELECT version()` script.

The app does not provide charts, exports, persistent query history, or code-enforced read-only SQL validation.

See the [local verification report](output/verification-report.md) for measured database counts, functional checks, and the limits of the two-question SQL-generation sample.

## Technology Stack

| Technology | Verified role |
| --- | --- |
| Python | Loader, utilities, and application logic |
| Streamlit | Login, question form, SQL editor, result table, session history |
| PostgreSQL and psycopg2 | Relational storage and query execution |
| pandas | SQL results as DataFrames |
| OpenAI Python SDK | Chat Completions request for SQL generation |
| bcrypt | Password hashing and verification |
| python-dotenv | `.env` loading for standalone database scripts |

Dependencies are listed in [`requirements.txt`](requirements.txt). The [development container](.devcontainer/devcontainer.json) specifies Python 3.11, but the current `streamlit_app.py` uses same-quote f-string expressions that require Python 3.12 or newer. Use Python 3.12+ locally until that configuration or source code is reconciled.

## Healthcare Dataset

The four included files are tab-separated text files with a header row. The counts below were checked against both the source files and a local PostgreSQL load. Dataset provenance, licensing, and whether the records are real, synthetic, or de-identified are not documented in this repository. No patient-level values are reproduced here.

| File | Rows | Columns | Role |
| --- | ---: | --- | --- |
| [`PatientCorePopulatedTable.txt`](PatientCorePopulatedTable.txt) | 100 | `PatientID`, `PatientGender`, `PatientDateOfBirth`, `PatientRace`, `PatientMaritalStatus`, `PatientLanguage`, `PatientPopulationPercentageBelowPoverty` | Patient identifiers, demographics, and a population-level poverty percentage |
| [`AdmissionsCorePopulatedTable.txt`](AdmissionsCorePopulatedTable.txt) | 372 | `PatientID`, `AdmissionID`, `AdmissionStartDate`, `AdmissionEndDate` | Admission identifiers and timestamps |
| [`AdmissionsDiagnosesCorePopulatedTable.txt`](AdmissionsDiagnosesCorePopulatedTable.txt) | 372 | `PatientID`, `AdmissionID`, `PrimaryDiagnosisCode`, `PrimaryDiagnosisDescription` | One primary diagnosis record per source admission key |
| [`LabsCorePopulatedTable.txt`](LabsCorePopulatedTable.txt) | 111,483 | `PatientID`, `AdmissionID`, `LabName`, `LabValue`, `LabUnits`, `LabDateTime` | Laboratory values, units, and timestamps associated with admissions |

The loader validates required headers with `csv.DictReader` and reads UTF-8 text with optional byte-order mark. PostgreSQL casts admission IDs to integers, poverty percentages and lab values to `REAL`, and date fields to `TIMESTAMP` when staging or inserting. Empty numeric strings become SQL `NULL` for poverty percentage and lab value. Missing lookup descriptions are omitted from dimension tables. The lab file is inserted into staging in batches of 100,000 rows; the other files use 5,000-row batches. The loader does not provide a general data-quality report.

## Database Schema and Relationships

[`populate_db.py`](populate_db.py) creates **15 PostgreSQL tables**: four temporary-purpose staging tables that remain in the database, seven lookup tables, and four core tables. It drops and recreates all 15 tables each time it runs.

| Group | Tables | Important keys and constraints |
| --- | --- | --- |
| Staging | `stage_patients`, `stage_admissions`, `stage_diagnoses`, `stage_labs` | Raw import columns; no primary or foreign keys defined |
| Demographic lookups | `genders`, `races`, `marital_statuses`, `languages` | Generated integer primary keys; description values are unique |
| Clinical lookups | `lab_units`, `lab_tests`, `diagnosis_codes` | Unit and test IDs are primary keys; lab test name is unique and references `lab_units`; diagnosis code is the primary key |
| Patients | `patients` | `patient_id` text primary key; coded demographic columns reference lookup tables; date of birth is required |
| Admissions | `admissions` | Composite primary key (`patient_id`, `admission_id`); `patient_id` references `patients` |
| Diagnoses | `admission_primary_diagnoses` | Composite primary key (`patient_id`, `admission_id`); references `admissions` and `diagnosis_codes` |
| Labs | `admission_lab_results` | References `admissions` by the composite admission key and `lab_tests` by ID; unique on patient, admission, test, and lab timestamp |

```mermaid
erDiagram
    genders ||--o{ patients : classifies
    races ||--o{ patients : classifies
    marital_statuses ||--o{ patients : classifies
    languages ||--o{ patients : classifies
    patients ||--o{ admissions : has
    admissions ||--o| admission_primary_diagnoses : has_primary_diagnosis
    diagnosis_codes ||--o{ admission_primary_diagnoses : identifies
    admissions ||--o{ admission_lab_results : has
    lab_tests ||--o{ admission_lab_results : identifies
    lab_units ||--o{ lab_tests : uses
```

The arrows above represent **database-enforced foreign keys** in the core and lookup tables. The staging tables share identifiers with the core tables but have no enforced relationships. `admission_primary_diagnoses` can hold at most one primary diagnosis per admission because its primary key is the admission key. `admission_lab_results` has no separate surrogate primary key; its four-column uniqueness constraint prevents duplicate test results at the same timestamp for an admission.

### Data-loading sequence

1. `populate_db.py` drops prior tables and creates staging, lookup, and core tables.
2. `load_tsv_to_stage` checks headers and loads the four files into staging tables, committing each batch.
3. `build_dimensions` deduplicates lookup values from staged patients, diagnoses, and labs.
4. `load_entities` inserts patients and admissions, resolving demographic lookup IDs.
5. `build_facts` inserts primary diagnoses and lab results, resolving diagnosis codes and lab test IDs.

The code uses primary keys, `UNIQUE` constraints, and `ON CONFLICT DO NOTHING` in several inserts. These can make final database row counts lower than raw source counts. In the local validation load, the four core table counts matched their corresponding source files exactly.

## System Architecture

```mermaid
flowchart LR
    User[User] --> UI[Streamlit login and question form]
    UI --> Prompt[Python prompt with schema text]
    Prompt --> OpenAI[OpenAI Chat Completions]
    OpenAI --> Editor[Editable generated SQL]
    Editor -->|Run Query| DB[PostgreSQL via psycopg2]
    DB --> Results[pandas DataFrame]
    Results --> UI
    Files[Four TSV files] --> Loader[populate_db.py]
    Loader --> DB
```

The database loader is separate from the interactive app. `utils.py` reads `.env` for the loader and connection-test script. `streamlit_app.py` reads its password hash and database settings from Streamlit secrets; it accepts the OpenAI API key from Streamlit secrets or `.env`. Its SQL prompt is hard-coded in the app; it does not inspect the live schema at runtime.

## How the Application Works

1. **Startup:** `streamlit_app.py` loads required Streamlit secrets and builds a PostgreSQL URL. Missing secret keys prevent startup, even before login.
2. **Login:** `login_screen` compares the submitted password with `HASHED_PASSWORD` using `bcrypt.checkpw`; `require_login` keeps the main UI hidden until the session is authenticated.
3. **Question:** The user enters a natural-language healthcare question and clicks **Generate SQL**. Sidebar examples cover demographics and admission length of stay.
4. **Prompt:** `generate_sql_with_gpt` combines the question with a manually written schema summary and instructions for joins, aggregates, timestamps, aliases, and a suggested `LIMIT 100` for large results.
5. **Generation and review:** The OpenAI response is passed through `extract_sql_from_response`, displayed in an editable text area, and **not executed yet**.
6. **Execution:** Clicking **Run Query** sends the edited SQL to `run_query`, which calls `pandas.read_sql_query` on a cached psycopg2 connection. The app shows a row count and DataFrame, or displays an error.
7. **History:** A successful run adds the question, SQL, and returned-row count to Streamlit session state. The latest five entries are shown with a rerun button; **Clear History** removes the session list.

History is not persisted to PostgreSQL or a file, and the result tables are not saved for later reuse.

## Natural Language to SQL Generation

The app calls `client.chat.completions.create` using **`gpt-4o-mini`**, temperature **0.1**, and `max_tokens=1000`. Its prompt includes the table names and relevant columns, relationships, and date calculations. It asks for SQL only and suggests `LIMIT 100` for large queries. These are **instructions to the model**, not enforced query checks.

`extract_sql_from_response` strips surrounding whitespace and a complete Markdown SQL code fence when present. The returned SQL remains editable. The app does not parse or validate it, restrict statements to `SELECT`, enforce a row limit, or parameterize a model-generated query. The database account's privileges determine what a submitted statement can do. API and database exceptions are shown in the UI; failed API calls return no SQL, and failed database queries roll back the connection.

## Example Healthcare Questions

The following are **illustrative SQL queries**, not recorded app outputs. They use tables and columns defined in `populate_db.py` and return aggregates rather than patient-identifiable rows.

| Natural-language question | Representative PostgreSQL SQL | Expected result |
| --- | --- | --- |
| How many patients are recorded by gender? | `SELECT g.gender_desc, COUNT(*) AS patient_count FROM patients p LEFT JOIN genders g ON g.gender_id = p.patient_gender GROUP BY g.gender_desc ORDER BY patient_count DESC;` | One count per gender description |
| What is the average length of completed admissions? | `SELECT AVG(EXTRACT(EPOCH FROM (admission_end - admission_start)) / 86400.0) AS avg_stay_days FROM admissions WHERE admission_end IS NOT NULL;` | One average duration in days |
| Which primary diagnoses occur most often? | `SELECT c.diagnosis_code, c.diagnosis_description, COUNT(*) AS admission_count FROM admission_primary_diagnoses d JOIN diagnosis_codes c ON c.diagnosis_code = d.diagnosis_code GROUP BY c.diagnosis_code, c.diagnosis_description ORDER BY admission_count DESC LIMIT 10;` | Up to ten diagnosis groups |
| Which lab tests have the most results? | `SELECT t.lab_name, COUNT(*) AS result_count FROM admission_lab_results r JOIN lab_tests t ON t.lab_test_id = r.lab_test_id GROUP BY t.lab_name ORDER BY result_count DESC LIMIT 10;` | Up to ten lab-test groups |

## Project Structure

```text
AI-SQL-Assistant-Healthcare-Data/
|-- readme.md                              Project documentation
|-- streamlit_app.py                       Login, SQL generation, execution, results
|-- populate_db.py                         PostgreSQL schema and TSV ingestion
|-- utils.py                               Database URL from .env for scripts
|-- test_render_database.py                PostgreSQL connection check
|-- generate_password.py                   Interactive bcrypt hash generator
|-- PatientCorePopulatedTable.txt          Patient source data
|-- AdmissionsCorePopulatedTable.txt       Admission source data
|-- AdmissionsDiagnosesCorePopulatedTable.txt  Diagnosis source data
|-- LabsCorePopulatedTable.txt             Lab source data
|-- requirements.txt                       Python dependencies
|-- sample.env                             Configuration template
|-- .gitignore                             Local secrets and cache exclusions
|-- output/                                UI screenshots, aggregate analytics, and validation results
`-- .devcontainer/
    `-- devcontainer.json                  Development environment and port forwarding
```

Local UI screenshots, aggregate analytics exports, database validation, and a two-question generated-SQL evaluation are saved in `output/`. The evaluation is a small observed sample, not a general model benchmark.

## Installation and Setup

Use **Python 3.12 or newer** for the current application syntax. You also need an empty, dedicated PostgreSQL database and OpenAI API access. The repository does not include a PostgreSQL server or a database-provisioning container. Render is one possible hosted PostgreSQL provider mentioned in the previous setup notes, but the app only requires a reachable PostgreSQL connection.

From the repository root, create a virtual environment:

```bash
python -m venv .venv
```

Activate it on macOS/Linux:

```bash
source .venv/bin/activate
```

Or in Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Then install dependencies:

```bash
python -m pip install -r requirements.txt
```

### Environment Variables

[`sample.env`](sample.env) lists all six configuration values. The loader and database test read `.env` through `python-dotenv`; the Streamlit app reads database credentials and the login hash from `.streamlit/secrets.toml` through `st.secrets`. It accepts `OPENAI_API_KEY` from Streamlit secrets or `.env`. Configure both files when running all components. Both are ignored by Git.

| Setting | Purpose | Required for |
| --- | --- | --- |
| `POSTGRES_USERNAME` | PostgreSQL login name | Loader, connection test, app |
| `POSTGRES_PASSWORD` | PostgreSQL password | Loader, connection test, app |
| `POSTGRES_SERVER` | Host and optional port, such as `localhost:5432` | Loader, connection test, app |
| `POSTGRES_DATABASE` | Database name | Loader, connection test, app |
| `OPENAI_API_KEY` | OpenAI API access | App |
| `HASHED_PASSWORD` | bcrypt hash for the shared login password | App |

Create local configuration templates on macOS/Linux:

```bash
cp sample.env .env
mkdir -p .streamlit
cp sample.env .streamlit/secrets.toml
```

Or on Windows PowerShell:

```powershell
Copy-Item sample.env .env
New-Item -ItemType Directory -Force .streamlit | Out-Null
Copy-Item sample.env .streamlit/secrets.toml
```

Fill in the database settings in both files and put the OpenAI key in either `.env` or `.streamlit/secrets.toml`. The `KEY="value"` syntax in `sample.env` is also valid for the TOML secrets file. The loader needs create, drop, and insert privileges; the app can use a separate read-only database account in its secrets file. Run `python generate_password.py` to enter and confirm a login password privately; it writes the bcrypt hash directly into `.streamlit/secrets.toml` without printing it. Never put a plaintext login password or API key in version control.

## Running the Application

After configuring `.env`, check connectivity from the repository root:

```bash
python test_render_database.py
```

The script runs `SELECT version()` and reports connection success or failure. Populate an **empty, dedicated database** with the checked-in files:

```bash
python populate_db.py
```

**This loader drops and recreates all 15 tables**, including staging and core healthcare tables. Do not point it at a database with data you need to keep. The input filenames are resolved relative to the current working directory, so run the command from the repository root. The load may take time because the lab source contains 111,483 rows.

With `.streamlit/secrets.toml` configured, start the UI:

```bash
python -m streamlit run streamlit_app.py
```

Open the local address printed by Streamlit, usually `http://localhost:8501`. Log in, ask a question, inspect or edit the generated SQL, then click **Run Query** to display results. Database and OpenAI access are both required for that workflow.

## Authentication and Security

`generate_password.py` hashes an interactively entered password with bcrypt and a generated salt, then saves the hash to the ignored Streamlit secrets file. The app compares the entered password against that hash and stores a Boolean login flag in session state. It has one shared password rather than individual users, roles, or an application-level rate limit.

The web app loads database credentials from `st.secrets`; `.env` is used by the standalone scripts and can supply the OpenAI key. The app caches one psycopg2 connection and displays database and API exception text to the user. It does **not** enforce read-only queries, a SQL allowlist, or a hard execution limit. A least-privilege PostgreSQL role is therefore essential before exposing the app to others. The development container disables Streamlit CORS and XSRF protection in its preview command, so that configuration is appropriate only for a trusted development context.

The files contain healthcare-oriented identifiers and dates of birth. Their provenance and privacy status are not documented. Review permissions, data handling, and any applicable privacy obligations before sharing data or a live instance; this project does not establish clinical suitability or regulatory compliance.

## Testing and Validation

- `python test_render_database.py` checks PostgreSQL connectivity and server version. It does not verify table contents.
- After loading a disposable database, inspect table counts with a PostgreSQL client and try an aggregate example above through the UI.
- Compare generated SQL and its result with a manually written query before relying on an answer.

There is no automated application test suite or saved natural-language-to-SQL evaluation set in the repository.

## Results and Capabilities

The checked-in source contains **100 patient**, **372 admission**, **372 primary-diagnosis**, and **111,483 lab** rows. In a local load into the dedicated `healthcare_sql_ai` database, all four staging and core counts matched those source counts. The seven lookup tables contained 2 genders, 4 races, 6 marital statuses, 4 languages, 14 lab units, 35 lab tests, and 349 diagnosis codes. That is **15 tables and 225,068 rows in total**, including both staging and core copies of source records. No duplicate source keys or broken core admission relationships were found. The aggregate-only [database validation](output/database-validation.json) records these checks.

Ten independently written [reference queries](output/reference-queries.json) ran successfully against the read-only app role, covering patient and admission counts, admissions per patient, diagnosis frequency, lab counts, demographics, admissions by year, and a four-core-table join. Separately, two OpenAI-generated aggregate queries were executed and compared with reference answers: both ran, but only the patient-count answer was correct. The four-table query returned **7** instead of **372** because it counted `admission_id` alone, although an admission's key is `(patient_id, admission_id)`. The [generated-SQL evaluation](output/generated-sql-evaluation.json) records this small sample. The prompt now emphasizes the composite key; that change has not been retested with OpenAI. The app's query function also handled an empty result and recovered after an invalid read-only query.

### Screenshots and analytics

The screenshots show the real Streamlit login page and a temporary local capture session of the app. The authenticated views were seeded with the previously generated patient-count SQL, and **Run Query** executed that SQL against the local PostgreSQL database. No new OpenAI request was made for these captures. The images contain aggregate results only, without credentials or patient-level records.

| Login | SQL review |
| --- | --- |
| ![Healthcare assistant login screen](output/login-screen.png) | ![Question and previously generated SQL in the app workspace](output/sql-workspace.png) |

![Patient count result showing 100 patients](output/patient-count-result.png)

The separate analytics summary below visualizes the verified aggregate results. It is a static validation artifact, not a charting feature of the Streamlit app. The generated-SQL comparison includes the incorrect four-table answer so the observed limitation remains visible.

![Aggregate healthcare database validation and generated-SQL comparison](output/analytics-summary.png)

Open the [interactive HTML summary](output/analytics-summary.html) or download the aggregate CSV exports: [table counts](output/table-counts.csv), [top lab tests](output/top-lab-tests.csv), [gender counts](output/gender-counts.csv), and [generated-SQL evaluation](output/evaluation-summary.csv).

## Limitations

- Generated SQL can be incorrect, and the hard-coded prompt schema can drift from the actual database. The prompt's `LIMIT 100` is not enforced by code.
- Arbitrary edited SQL is sent to PostgreSQL with the app account's permissions; no read-only validation is implemented.
- API and database errors are displayed to the user, which can expose implementation details. The app still caches a single database connection across queries.
- Login is a shared password without per-user identity; query history exists only for the current Streamlit session.
- The checked-in devcontainer uses Python 3.11, while the app's f-string syntax requires Python 3.12+, and its preview command disables CORS and XSRF protection.
- Dataset provenance, license, and privacy status are not documented. Two generated questions are insufficient to establish general model accuracy; only one model-generation duration was measured, and no end-to-end UI response-time benchmark exists.

## Future Improvements

- Enforce read-only SQL, set database-side timeouts and row limits, and give the app a dedicated least-privilege account.
- Discover the schema from PostgreSQL, validate generated SQL before execution, and handle API/database failures consistently.
- Add automated tests with a disposable PostgreSQL database and benchmark questions with expected results.
- Add aggregate visualizations and export options where appropriate, with privacy controls for any patient-level data.
- Add individual authentication and audit controls if the app is ever used beyond a private demonstration.

This repository uses a similar Streamlit-to-LLM-to-PostgreSQL pattern to the related customer-sales assistant, but its dataset, staged loader, relational healthcare schema, and example analyses are specific to patient, admission, diagnosis, and lab records.
