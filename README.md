# ApplyMind AI — Intelligent Job Application Memory Assistant

A local-first assistant for tracking applications in English, Hindi and Hinglish. The terminal tracker supports persistent conversations through Phase 8. See [Conversational memory](#phase-8--conversational-memory) for startup and verification. The diagram below describes the target system.

## How a message will travel through the system

```mermaid
flowchart TD
    UI[React chat and dashboard] --> API[FastAPI authentication and validation]
    API --> Chat[Session context and intent routing]
    Chat --> Plan[Rules or inference provider]
    Plan --> Tools[Validated predefined operations]
    API --> Tools
    Tools --> SQL[(Applications, history, reminders and chat)]
    SQL -->|Changed notes and descriptions| Index[Chunk and embed by user and application]
    Index --> Search[User-scoped vector and BM25 indexes]
    Tools -->|Semantic question| Search
    Search --> Answer[Answer with source excerpts]
    SQL -->|Exact records and aggregates| UI
    Answer --> UI
```

| Component | Responsibility |
|---|---|
| React, Vite, Tailwind CSS, Lucide React | Build and serve the interface, style responsive pages and label actions with icons |
| React Router, Axios, Recharts | Navigate pages, call the API and chart real database aggregates |
| FastAPI, Uvicorn, Pydantic | Define HTTP routes, run the server and validate requests and model-proposed tool arguments |
| SQLAlchemy, Alembic, DATABASE_URL | Execute parameterized queries and transactions, version schema changes and select the database by environment |
| SQLite, Supabase PostgreSQL | Persist structured records locally and on the hosted service |
| Ollama, quantized Qwen2.5 3B Instruct | Interpret language and generate answers on the laptop. Measure CPU latency and memory use with a short context in Phase 5 |
| Provider interface, optional Workers AI | Keep inference behind a backend adapter. Hosted inference requires explicit consent before personal text leaves the application |
| Sentence Transformers, all-MiniLM-L6-v2, FAISS | Encode chunks and queries into the same vector space and search by meaning locally. Evaluate Hindi and Hinglish separately |
| BM25, pgvector | Match literal skill names and acronyms, and store searchable vectors in hosted PostgreSQL |
| LangChain | Optional prompt or retriever composition when it simplifies a concrete pipeline |
| pytest, Git, GitHub, Docker | Verify behavior, version changes, share the repository when ready and package a repeatable server runtime |

### Three conversations

1. **Save.** “Kal maine Amazon me SDE internship ke liye apply kiya tha.” Classify as an add, extract Amazon and the role, and resolve the past-tense “kal” as yesterday in Asia/Kolkata. Leave missing compensation null. Validate fields, check for duplicates under the authenticated user, then save the application and initial history entry in one transaction. Acknowledge only after commit.
2. **Recall and update.** “Uska stipend kitna tha?” Resolve “uska” using the active application ID saved in this user's chat session. Read its stipend from SQL. If missing, say it hasn't been recorded. If two Amazon roles fit a later update, show both before writing. Confirm the selected record before deletion. Chat messages and status history persist across restarts.
3. **Find evidence.** “Which roles mention retrieval experience?” Split saved notes and descriptions at paragraph or sentence boundaries. Store each chunk's source, owner, application and embedding model version. Search only the user's eligible chunks with vector similarity and BM25, fuse their ranks and pass the best excerpts as quoted evidence to the answer generator. Return application links and excerpts. Treat document text as untrusted content with no tool authority. Refresh changed chunks, discard deleted ones and rebuild vectors when changing encoders. Report insufficient evidence when needed.

Exact totals, filters, dates and stipend comparisons use SQL. The language model proposes one of the supported operations. The service checks ownership, allowed fields, dates and confirmation before executing it. An ambiguous “kal” or “parso” prompts a date question. Manual forms, SQL reports and keyword evidence remain usable during inference outages.

### Deployment target

The frontend will be a static build. A separate FastAPI service will keep durable state in Supabase. Its optional hosted inference and embedding adapters will run independently of the laptop. With external AI disabled, the backend will serve structured operations and lexical search. Keep PyTorch and local checkpoints out of the cloud image. Recheck free allowances and card requirements at deployment and skip any signup that asks for billing details.

- Render lists free static sites and free web services. Free services can sleep and have an ephemeral filesystem. [Render Free](https://render.com/docs/free)
- Supabase Free lists 500 MB of database storage and pausing after one week of inactivity. Vector storage uses that database budget. [Plan limits](https://supabase.com/pricing) · [pgvector](https://supabase.com/docs/guides/database/extensions/pgvector)
- Workers AI lists a daily free allocation of 10,000 neurons. Handle quota errors by falling back to database tools and retrieved excerpts. [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)

## Phase 1 — Reproducible local setup

**Objective.** Create an isolated interpreter and verify it can execute a SQLite query offline.

**Hinglish.** Venv project ka apna Python environment hai. Jab hum isi Python se pip chalate hain, packages isi project mein install hote hain. Check script memory mein ek chhoti query chalati hai. Terminal band karne ke baad koi test database saaf karna nahi padta.

**Engineering concept.** A virtual environment has its own package directory and uses a base Python installation. Running pip as a module of the chosen interpreter binds installation and execution to the same environment.

```text
ApplyMind_AI/
  .venv/                  generated local environment, ignored by Git
  .gitignore              excludes packages, secrets and local data
  README.md               architecture and setup lesson
  requirements.txt        dependency manifest, standard library only for Phase 1
  scripts/check_setup.py  executable environment and SQLite smoke check
```

### Windows PowerShell

Python 3.14.3 is the verified interpreter for this phase. Python supplies venv, ensurepip and sqlite3. Subsequent phases will install and test their own dependencies.

```powershell
Set-Location "$env:USERPROFILE\Desktop\ApplyMind_AI"
# First-time setup on a fresh checkout
python -m venv .venv
# Run on each machine to verify the environment
.\.venv\Scripts\python.exe -m pip --version
.\.venv\Scripts\python.exe scripts\check_setup.py
.\.venv\Scripts\python.exe -m pip check
```

In VS Code use **Python: Select Interpreter** and choose the project's `.venv\Scripts\python.exe`. Activation is optional. In PowerShell, `.\.venv\Scripts\Activate.ps1` makes this environment's interpreter available as `python` for the current terminal.

### Smoke test and expected output

The script compares the interpreter's prefix to the project's .venv path and runs SELECT 1 against an in-memory SQLite database. Success returns exit code 0. Check the exit status immediately with `$LASTEXITCODE`.

```text
Python 3.14.3 | C:\Users\Maurya Shubham\Desktop\ApplyMind_AI\.venv\Scripts\python.exe
SQLite 3.50.4 | in-memory query passed
ApplyMind AI Phase 1 setup passed.
```

The final pip check should print `No broken requirements found.` As a negative test, run the script with the global Python from a terminal without activation. It should exit with code 1 and display the project interpreter command.

### Troubleshooting

| Symptom | Resolution |
|---|---|
| PowerShell blocks Activate.ps1 | Use the explicit interpreter commands above. They work with activation disabled |
| py reports no installed versions | Run `Get-Command python` and `python --version`. Use the working Python executable to create the environment |
| The script asks for the project interpreter | Open the project root and use the exact .venv executable in the commands above |
| VS Code resolves a different Python | Select the interpreter again, open a new terminal and inspect `python -c "import sys; print(sys.executable)"` |

### Interview practice

- **Why invoke pip as python -m pip?** It selects the package installer associated with that interpreter.
- **What does this smoke test prove?** The project interpreter starts, imports SQLite and executes a query. Persistence and application behavior need later tests.
- **Why rebuild a venv on another machine?** Its interpreter paths and binary packages depend on the machine. Track dependency specifications in Git and recreate the environment.

## Phase 2 — Database design and SQLAlchemy models

**Objective.** Persist applications, conversations and reminders under a known owner. Alembic revision `0001` installs the schema, indexes and history triggers. SQLAlchemy 2.x typed mappings describe how Python objects relate to those tables.

**Hinglish.** Ek user ki do applications ho sakti hain, dono same company mein bhi. Isliye history aur reminders ko company name se nahi, application ID se jodte hain. Agar status update rollback ho jaaye, uski history entry bhi rollback ho jaati hai.

| Table | Relationships and rules |
|---|---|
| users | Unique, trimmed, lowercase email. Owns applications and chat sessions. Stores a password hash |
| applications | Belongs to one user. Holds role, location, compensation, application date, status and optional posting details. Indexes start with user ID for company, date and status queries |
| application_history | Belongs to one application. A database trigger records the initial status and each actual transition. Order by ID for ties in timestamp |
| chat_sessions | Belongs to one user and groups conversation turns |
| chat_messages | Belongs to one session. Records sender, text and timestamp |
| reminders | Belongs to one application. The application ID and user ID must match a single application row. Indexed for a user's upcoming reminders |
| document_chunks | Uses the same ownership constraint. Holds source text, JSON metadata and an optional embedding reference for later phases |

Foreign keys cascade deletions down these relationships. Each table has an integer primary key. Mutable entities have creation and modification timestamps. SQLAlchemy updates the modification time when issuing updates. Messages and history entries carry event timestamps. Applied and reminder dates are calendar dates. A missing date, role or amount can remain SQL NULL. The status defaults to Applied and the database accepts only the 13 supported values. Applications at the same company can represent different roles or recruiting cycles.

**Configuration.** A process-level `DATABASE_URL` takes precedence over the project-root `.env`. The local default is `sqlite:///data/applymind.db`. The engine resolves a relative SQLite filename against the project root and enables foreign keys on every connection. Standard PostgreSQL URLs select the installed Psycopg 3 driver. The example shows the SSL option. Keep credentials in the backend environment and percent-encode special characters in URL credentials. Ownership constraints protect relationships. Code serving users must also scope reads and writes to the authenticated user.

### Install and verify in Windows PowerShell

From the project root, use the Phase 1 environment. On a fresh checkout, create it using the Phase 1 instructions first.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -v backend\tests\test_database.py
```

Expected revision is `0001 (head)`. The schema check should report `No new upgrade operations detected.` The tests override DATABASE_URL before every migration, use disposable SQLite files, close their engines and verify cleanup. The persistence test commits changes, disposes the first engine and queries through a new one. Other cases exercise bad ownership, rollback, constraints, cascade deletion and a downgrade/upgrade round trip.

### Files for this phase

```text
.env.example                           local and PostgreSQL connection examples
.env                                   local configuration, ignored
alembic.ini                            CLI configuration
backend/__init__.py                    backend package
backend/db/__init__.py                 database package
backend/db/base.py                     naming conventions and timestamps
backend/db/connection.py               shared connection configuration
backend/db/models.py                   all seven mappings and status values
backend/tests/test_database.py          isolated integration tests
data/applymind.db                      migrated local SQLite file, ignored
migrations/env.py                      online and offline migration runners
migrations/script.py.mako              revision template
migrations/README                      Alembic environment description
migrations/versions/0001_initial_schema.py
requirements.txt                       tested direct dependency versions
.gitignore                             also excludes SQLite sidecar files
```

### Troubleshooting and interview practice

| Symptom | Resolution |
|---|---|
| The CLI shows no current revision | Check which DATABASE_URL the process uses, then run upgrade head against the intended database |
| SQLite reports a foreign key failure | Check that the parent exists and that both IDs on a reminder or chunk belong to that application |
| A table is missing after cloning | Install from requirements.txt and run the migration before opening a session |

- **Why a composite foreign key?** Independent references to a valid user and a valid application would still allow a reminder to combine two different owners.
- **Why use a trigger for history?** It records transitions even for direct SQL updates and participates in the same transaction as the status change.
- **Why run migrations in tests?** This exercises what a fresh installation receives, including database triggers that table metadata alone cannot create.

Phase 2 ends with the migrated database and its integration tests. Application CRUD is Phase 3.

## Phase 3 — CRUD operations and business logic

**Objective.** Use a validated Python interface to manage one user's applications, reminders and conversations. The caller supplies the trusted acting user's ID when constructing `Tracker(engine, user_id)`. Authentication is a later phase.

**Hinglish.** Agar Google mein do roles hain, search dono dikha sakti hai. Update ke liye exact application ID deni hoti hai. Sirf notes bhejne par stipend aur role pehle jaise rehte hain. Status badalne par usi transaction mein timeline bhi update hoti hai.

| File | Responsibility |
|---|---|
| backend/services.py | Registration, owner-scoped operations, validation errors and transaction boundaries |
| backend/repositories.py | Parameterized lookups, owner locks, filtering, sorting and pagination |
| backend/schemas.py | Pydantic request and response contracts, partial updates and Asia/Kolkata calendar periods |
| backend/analytics.py | SQL counts, groupings, stipend summaries and historical conversion rates |
| backend/errors.py | Domain errors and sanitized database failures |
| backend/tests/conftest.py | Shared, migrated, disposable SQLite test database |
| backend/tests/test_services.py | Integration tests through the service interface |

### Service interface

Call `create_user(engine, data)` with a name, email and password. It hashes the password with Argon2 and returns a public profile. Construct a tracker using that user's ID. Its methods accept validated schemas or equivalent Python dictionaries.

| Area | Methods |
|---|---|
| Profile | get_user_by_id, get_user_by_email |
| Applications | create_application, get_application_by_id, get_applications_by_company, get_all_applications, update_application, update_application_status, delete_application, check_duplicate_application |
| History | create_history_entry, get_application_history |
| Reminders | create_reminder, get_upcoming_reminders, update_reminder, delete_reminder |
| Chat | create_chat_session, save_chat_message, get_chat_history |
| Analytics | get_analytics |

Example inside an existing user session:

```python
from backend.services import Tracker

tracker = Tracker(engine, user_id)
app = tracker.create_application({"company_name": "Google", "job_role": "ML Intern"})
print(app.company_name, app.job_role, app.application_status.value, app.stipend)
# Google ML Intern Applied None
tracker.update_application_status(app.id, "Shortlisted")
print([event.new_status.value for event in tracker.get_application_history(app.id)])
# ['Applied', 'Shortlisted']
```

Creation defaults to today's Kolkata date. An explicit null date means unknown. A patch updates only the fields supplied. An explicit null clears a nullable field. Duplicate candidates have the same owner and trimmed, case-insensitive company name, with matching roles or a missing role on either record. Distinct known roles are allowed. Review candidates before passing `confirm_reapplication=True`. Application and reminder deletion require an ID and `confirmed=True`.

Each write holds an owner lock until commit. PostgreSQL uses a row lock. SQLite reserves its writer before reading candidates. The Phase 2 trigger maintains history for all status changes. Use `create_history_entry(application_id, new_status, remarks)` for a transition with a note. A failure rolls back both changes. Upcoming reminders are incomplete and due on or after today's Kolkata date, or the supplied start date.

### Search and metrics

`get_all_applications({"company_name": "goo", "period": "last_7_days", "page": 1, "page_size": 20})` combines filters with AND. Company, role, platform, location, work mode, employment type and status support case-insensitive partial search. Exact dates, inclusive custom ranges and stipend bounds can be combined. Presets are today, yesterday, last_7_days, last_30_days, this_month and previous_month. Rolling periods include today. This month runs through today. Pages default to 50 rows, with a maximum of 200. Sorting accepts the fields listed in ApplicationFilter, breaks ties by ID and places missing values last.

| Metric | Definition for this user's surviving applications |
|---|---|
| Total and pending | Total counts all rows. Pending counts current Applied and Under Review |
| Shortlisted, offers, rejections | Current Shortlisted, Offered and Rejected counts, respectively |
| Interviews | Currently Interview Scheduled, Interview Completed or HR Round |
| By date, location and status | Count by applied date, stored location or current status. Missing dates and locations have their own group |
| Stipends | SQL average and maximum per currency, excluding missing amounts and including zero. Unknown currency has its own group. No recorded stipends yields an empty list |
| Response rate | Percentage ever reaching any status except Applied, Withdrawn and No Response |
| Interview conversion rate | Percentage ever reaching one of the three interview statuses |
| Offer conversion rate | Percentage ever reaching Offered |

Rates count distinct application IDs in history, divide by total applications and return zero for an empty portfolio. An offer followed by a rejection contributes to historical offer conversion and current rejections.

### Verification in PowerShell

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest -q
```

Expected revision is 0001. Tests migrate temporary databases and clean them up. If a fresh checkout has no current revision, run the Phase 2 upgrade command. If an operation raises DuplicateApplication, inspect check_duplicate_application before confirming. If an application lookup fails, check the acting user and application ID.

**Interview practice.** Why check duplicates under a write lock? Two simultaneous submissions can otherwise both see zero matches. Why count distinct application IDs in history? Several interviews for one application should contribute one conversion. Why use exclude_unset for a patch? It preserves the difference between omission and an explicit request to clear a field.

## Phase 4 — Terminal-based job application tracker

Run the following in Windows PowerShell. The existing project environment has Rich installed. For a fresh environment, first follow the Phase 1 setup and install `requirements.txt`.

```powershell
Set-Location "$env:USERPROFILE\Desktop\ApplyMind_AI"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe main.py
```

**Your first application.** Enter your name and email to create a local profile. On later launches select the displayed ID or type `new`. The picker is for a trusted local machine. Anyone with access to the database can select any profile. Profile selection provides no authentication.

1. Select **1. Add Application**. Enter the company and any known details. Press Enter to skip optional fields. A blank application date uses today in Asia/Kolkata.
2. Enter one skill list separated by commas. For a job description or notes, type as many lines as needed and finish with a single period on its own line. An empty first line skips the field.
3. Review the preview and type `y` to save. If a possible duplicate appears, review the matching IDs and confirm only for a separate application.
4. Select **2. View All Applications** and type `d` to open an ID. Use **5** for a status transition and **7** to inspect its history. Type `:back` to cancel at any prompt. Choose **0** at the main menu to exit.

**Hinglish.** Terminal form input leta hai. Service usko validate karti hai aur database mein save karti hai. Edit karte waqt Enter dabane se purani value rehti hai. Additional notes purane notes ke neeche judte hain.

| Menu | Behavior |
|---|---|
| 2–3 | Browse ten applications per page. Combine search fields, stipend bounds and quick date periods. Use n/p for pages, s for sorting and d for full details |
| 4–7 | Edit one or more fields, change status, confirm permanent deletion or read history by application ID |
| 8 and 12 | Inspect database-backed metrics. The dashboard shows today's count, Monday through today in Kolkata, the five most recently inserted applications and upcoming reminders. Stipends are grouped by currency |
| 9 | Add, update, complete or delete reminders. Incomplete reminders before today are overdue. Those due today or later are upcoming. Both lists appear at startup |
| 10–11 | Export all or filtered applications, or import valid rows into the active profile. Replacing an existing CSV requires confirmation |

### CSV format

Copy `examples/applications_template.csv` and replace the example row with your own. The only required header is company_name. Other headers must be unique and match ApplicationCreate fields. For skills use a JSON array inside the CSV cell. UTF-8, quoted commas, double quotes and multiline text are supported. A missing applied_date column uses today's date. A present but empty date cell preserves an unknown date. Import commits each valid row, skips duplicate candidates and reports line numbers for errors. Rerunning an interrupted import checks previously saved rows for duplicates.

Export writes one consistent, owner-scoped query result, quotes every cell and prefixes formula-like text with the visible marker `text:`. The importer reverses the exporter's encoding. Existing literal prefixes are escaped for round trips. The spreadsheet can display the marker. Export transfers application fields. IDs, accounts, reminders and status history belong to the original database.

### Implementation and verification

```text
main.py                           terminal entry point and engine lifecycle
cli/__init__.py                   terminal package
cli/app.py                        profile picker, forms, menus and dashboard
cli/ui.py                         Rich tables, panels and cancellable prompts
cli/csv_io.py                     UTF-8 import/export and row summaries
examples/applications_template.csv example to copy and edit
backend/services.py               local profile list, overdue and individual reminder reads, export stream
backend/tests/test_cli.py         terminal workflows, CSV and process restart tests
requirements.txt                  adds Rich 15.0.0
```

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q backend\tests\test_cli.py
.\.venv\Scripts\python.exe -m pytest -q
```

The tests use temporary migrated databases, scripted keyboard input and two launches of main.py in separate processes. If the launcher reports missing tables, run the upgrade command above against the intended DATABASE_URL. If an ID is unavailable, check the active profile. If an import rejects a row, correct the reported field and retry the file. Enter dates as YYYY-MM-DD and use a plain number for stipend and salary.

**Interview practice.** Why keep the UI outside the service layer? Every interface can share the same ownership rules and transactions. Why keep one query open for export? The result stays consistent across batches while the terminal writes the file. Why import row by row? A bad record can be reported while valid records commit independently.

## Phase 5 — Local Ollama assistant

Choose **13. AI Assistant** after selecting a local profile. Ask career questions in English, Hindi or Hinglish. The assistant runs on the laptop. Use the existing tracker menus to read or change records. Chat receives only the system prompt and the messages typed in this chat session.

```powershell
Set-Location "$env:USERPROFILE\Desktop\ApplyMind_AI"
ollama --version
ollama list
Invoke-RestMethod http://localhost:11434/api/version
.\.venv\Scripts\python.exe main.py
```

**Hinglish.** Menu 13 tumhara sawaal laptop par chal rahe Ollama ko bhejta hai. Agar tum bolo “Aaj maine Google mein apply kiya hai”, chat guidance de sakti hai. Record save karne ke liye main menu mein option 1 use karo.

| Command | Behavior |
|---|---|
| /status | Check the server version and installed model list again |
| /model | Show the configured model tag |
| /clear | Discard the current chat context |
| /help | Display the chat commands |
| /exit | Return to the main menu and discard this chat |

### Local configuration

The existing laptop has Ollama 0.40.24 and the 1.9 GB `qwen2.5:3b` tag. The project's ignored `.env` selects this installed model. The shared `.env.example` lists the preferred `qwen2.5:3b-instruct` tag. Set OLLAMA_MODEL to an exact installed chat tag on each machine. The service never downloads or switches models automatically.

| Variable | Default | Purpose |
|---|---|---|
| LLM_PROVIDER | ollama | Provider selected by the local service factory |
| OLLAMA_BASE_URL | http://localhost:11434 | Loopback daemon address |
| OLLAMA_MODEL | qwen2.5:3b-instruct | Single generation model used for this session |
| LLM_TEMPERATURE | 0.1 | Low sampling temperature |
| LLM_MAX_TOKENS | 512 | Maximum generated tokens per reply |
| LLM_CONTEXT_WINDOW | 2048 | Context capacity sent to Ollama |
| LLM_TIMEOUT | 180 | HTTP socket timeout in seconds |

Process environment variables override project .env settings. Re-enter menu 13 after editing the configuration. The CLI keeps at most four completed turns and drops older turns to fit its approximate character budget. Ollama applies the configured token limit. Input and output token counts come from the server when supplied. Elapsed time uses the client clock and includes model checks, loading and generation.

### Files and provider contract

```text
backend/ai/
  __init__.py           AI package
  base_provider.py      provider contract, message and reply types, structured validation
  config.py             local endpoint and model settings
  exceptions.py         provider and response errors
  llm_service.py        injected provider and transient conversation
  ollama_provider.py    loopback REST requests and incremental stream decoding
  prompts.py            multilingual assistant instructions
cli/ai_chat.py          terminal chat commands and status
cli/app.py              main menu entry
backend/tests/test_ai.py mocked provider and chat tests
scripts/check_ollama.py  live inference check
```

The transport uses Python's standard library and the existing Pydantic dependency. BaseLLMProvider exposes check_connection, list_models, generate_response, chat, generate_structured_response and stream_response. The structured method passes the requested Pydantic schema to Ollama and validates the returned JSON. The streaming method yields text fragments and requires a completion event. Closing the iterator releases the HTTP connection. The local adapter checks model metadata before sending prompt text and rejects remote-model metadata. [Ollama chat API](https://docs.ollama.com/api/chat) · [Structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

### Verify and troubleshoot

```powershell
# Mocked AI tests and full offline regression suite
.\.venv\Scripts\python.exe -m pytest -q backend\tests\test_ai.py
.\.venv\Scripts\python.exe -m pytest -q
# Actual inference, including structured JSON and streaming
.\.venv\Scripts\python.exe -m scripts.check_ollama
```

| Symptom | Action |
|---|---|
| ollama command unavailable | Check `Get-Command ollama`. Install Ollama for Windows if missing, then reopen PowerShell |
| Connection failed | Run `Invoke-RestMethod http://localhost:11434/api/version`. If the daemon is down, start `ollama serve` in a separate terminal |
| Model missing | Run `ollama list` and copy the exact name of an installed local chat model into .env |
| Slow or resource-limited generation | Run `ollama ps` to inspect running models. Close memory-heavy apps, shorten the prompt, or reduce context and output limits together |
| Invalid JSON or truncated response | Use a smaller schema or allow more output tokens within the context window |

**Interview practice.** Why validate structured output twice? Constrained generation guides the model and Pydantic verifies what the application receives. Why mock transport and also run live tests? Mocked responses exercise errors repeatably, while live requests measure actual model behavior and latency on the target laptop.

## Phase 6 — Intent analysis

**Objective.** Interpret a single English, Hindi or Hinglish message as a candidate operation that a person can inspect. The analyzer has no database connection, dispatcher or persistent conversation. A clarification question describes missing information. Submitting another message starts a new interpretation.

```powershell
Set-Location "$env:USERPROFILE\Desktop\ApplyMind_AI"
.\.venv\Scripts\python.exe main.py
```

Select your profile, choose **13. AI Assistant**, and enter **/analyze**. Type a message. The result includes an intent, extracted entities, selectors, proposed updates and clarification state. The compact CLI display omits null fields. **/debug** toggles the raw model JSON, parser method, elapsed time and validation errors. Input handled entirely by rules has no raw model output. Enter **/analyze** again to resume normal chat or **/exit** to return to the tracker.

**Hinglish.** “Amazon ka stipend 25k se 40k kar do” mein 25k purani value hai, 40k nayi. Parser pehli value filter mein aur doosri updates mein rakhta hai. Screen par result dekh sakte ho. Application mein abhi koi badlav nahi hota.

```json
{
  "intent": "UPDATE_APPLICATION",
  "entities": {},
  "filters": {"stipend": 25000, "company_name": "Amazon"},
  "updates": {"stipend": 40000},
  "company_candidates": [],
  "missing_required_fields": [],
  "requires_clarification": false
}
```

### From message to validated JSON

For “Uska stipend kitna hai?” the analyzer returns SEARCH_APPLICATION, requests the stipend field, and sets context_reference to previous_application. With no application identifier, it asks “Which previous application do you mean?” The clarification flag prevents a caller from treating the result as a resolved target.

1. Check explicit intent cues and guard against reports of negation, plans and hypothetical actions. A question about *whether* a submission happened can still be a search.
2. For unfamiliar language or unresolved targets, ask the existing Ollama provider for an enum intent and labeled quotations in one schema-constrained request. Check each quotation against the input. Reject invalid fields, conflicting values and unsupported names. Retry malformed or ungrounded drafts once. A transport failure goes directly to the limited rules path.
3. Normalize explicit amounts, currencies, employment and work modes, status, IDs, contacts and time expressions. Retain source spelling for company names and titles. Preserve unknown values as null. An add interpretation defaults its status to Applied. Its applied date stays null if the message supplies no date.
4. Separate identifiers and previous values from proposed changes. A pronoun can yield a previous_application reference and a clarification question. Multiple company names can yield candidates and a request to clarify. The discriminated Pydantic result union validates add, update, reminder and lookup outputs before rendering.

**Calendar conventions.** Use the current Kolkata date at analysis time. Calendar weeks start on Monday. This week and this month run through today. Last week and last month cover the preceding calendar period. Rolling windows include today. Explicit numeric slash dates use day/month/year. A bare day and month needs a year. Conflicting event dates prompt clarification. A fixed date can be supplied to MessageParser.analyze for repeatable tests.

### Files

```text
backend/ai/intent_schemas.py    intent enum, quoted spans and final result contracts
backend/ai/intent_rules.py      classification cues and non-event guards
backend/ai/entity_extractor.py  deterministic extraction and normalization
backend/ai/date_resolver.py     dates, inclusive ranges and ambiguous expressions
backend/ai/message_parser.py    hybrid routing, validation, fallback and clarification
backend/ai/prompts.py           structured interpretation instructions
cli/ai_chat.py                  analysis and debug toggles
backend/tests/test_nlu.py       deterministic, mocked and CLI regression tests
examples/nlu_evaluation.jsonl   60 annotated messages
scripts/evaluate_nlu.py         repeatable rules and live evaluation
examples/nlu_live_results.json  default hybrid evaluation and case-level failures
examples/nlu_model_results.json model-led sample and case-level failures
requirements.txt                Phase 6 reuses existing dependencies
```

### Verify the implementation

```powershell
# No model required for these commands
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.evaluate_nlu --mode rules

# Actual local inference using the installed model configured in .env
ollama list
.\.venv\Scripts\python.exe -m scripts.evaluate_nlu --mode live
.\.venv\Scripts\python.exe -m scripts.evaluate_nlu --mode force-model --per-group 3
```

The 60-row development corpus contains 15 English, 15 Hindi, 20 Hinglish and 10 difficult messages. The reference date is 2026-12-20. Live mode measures the production routing policy, including fast paths and rejected drafts. Force-model mode asks Ollama for the intent even on normally deterministic inputs, retaining the non-event guard, normalization, validation and fallback. The sample selects three evenly spaced rows per group.

Intent accuracy scores the final label. Entity precision and recall use exact normalized field-path/value pairs across all rows. Multiple values count individually. The numeric F1 score weights pairs across the corpus. A case is reported as failed if its intent, any scored slot, or its clarification flag differs. Final JSON validity measures revalidation of returned objects. Model draft validity counts valid model JSON across all attempted requests, including retries. A valid draft can still mislabel an entity or fail the evidence check. Mean latency includes rule-only messages and retries. Consult the saved reports for counts and actual failure details.

**Troubleshooting.** If analysis is unexpectedly slow, use /debug to check whether Ollama was called twice. Use /status and the Phase 5 troubleshooting commands for a stopped server. If a date or company is ambiguous, supply an explicit YYYY-MM-DD date and one company or application ID. Short or complex utterances can still be misclassified. A source quotation proves the words occurred, but does not prove the model assigned the right field.

**Interview practice.** Why keep old and new stipends separate? A later caller needs different information to identify the record and describe a change. Why include a rules-only baseline? It reveals which cases need model inference and how much latency those calls add. Why record both semantic and JSON failures? Structurally valid output can still describe the wrong operation.

## Phase 7 — Natural-language database operations

Choose **13. AI Assistant** after selecting a profile. Normal chat can now save, find, update and delete that profile's applications, manage reminders and answer portfolio questions. Use **/analyze** for a read-only interpretation before trying a message in connected chat. Phase 7 uses the existing virtual environment, local Ollama model, database schema and dependencies.

```powershell
Set-Location "$env:USERPROFILE\Desktop\ApplyMind_AI"
.\.venv\Scripts\python.exe main.py
```

### Try a conversation

| Your message | What happens |
|---|---|
| Aaj maine Amazon mein SDE Intern ke liye apply kiya hai, stipend 40k hai. | The tracker returns the saved ID, company, role, applied date, status and stipend. Currency stays empty unless supplied |
| Maine Amazon mein kab apply kiya tha? | A profile-scoped SQL lookup returns the recorded date |
| Amazon ka stipend kitna hai? | The response uses the saved monthly amount. A missing value is reported as unrecorded |
| Kal Amazon ka interview hai reminder laga do. | A single transaction schedules the interview, records the transition and saves a dated reminder |
| Amazon ki application history dikhao. | Shows the actual transitions for the resolved application |
| Amazon wali application delete kar do. | Displays the matching application and waits for an explicit Yes, Confirm or Haan. No, Cancel and Nahi discard the proposal |

**Hinglish.** Agar Google mein do roles hain, assistant dono ki ID, role aur date dikhata hai. ID chune bina update nahi hota. Delete ke liye ID chunne ke baad bhi confirmation dena hota hai. Agar application is beech badal jaaye, assistant purani confirmation use nahi karta.

### Execution workflow

1. The local profile picker constructs the Tracker. Its owner ID comes from the caller. Chat messages contain the natural-language request only.
2. The Phase 6 parser proposes a typed intent and entities. Clear requests use rules. Other supported phrases can use local Ollama. The orchestrator validates the result again, checks the write intent and rejects uncertain changes. Model-assisted writes display a review before saving.
3. An explicit allowlist routes each intent to existing Python service methods. Pydantic validates arguments. Mutations resolve exact company names or IDs within the profile. An old stipend or salary can further constrain the lookup. Unresolved references, multiple candidates, missing company, date or job-description text can prompt another turn.
4. A pending choice or confirmation belongs to one chat and owner. It expires after 120 seconds. Selecting a record rechecks its ID and saved fields against the displayed snapshot. A confirmation is consumed once. Closing chat, /clear, /cancel or switching analysis mode discards it.
5. The tracker locks the owner while resolving and executing a write. A scheduled interview or OA with a date can update status, write history and create a reminder in one database transaction. Duplicate adds use the existing duplicate check. Identical chat reminders reuse the saved row. Repeating an unchanged status produces no additional transition.
6. Deterministic responses contain success, intent, performed action, applicable application ID, returned data, message, clarification state and error information. Success is returned after commit. General career conversation uses the separate LLM service. Stored job descriptions are data and are never executed.

| Command | Effect |
|---|---|
| /applications, /dashboard | Read this profile's applications or actual portfolio metrics |
| /debug | Show intent, redacted fields, selectors, validated parameters, selected function, execution status and elapsed time alongside the result |
| /analyze | Toggle read-only Phase 6 analysis. This also cancels a pending write |
| /cancel, /clear | Discard a pending action. Clear also discards transient career chat context |
| /status, /model, /help, /exit | Inspect local inference, list commands or leave chat |

### Reporting conventions and boundaries

- Date-filtered analytics use the applied-date cohort. Distinct companies use trimmed, case-insensitive names. Interview-company counts use recorded interview history. Selection percentage is the percentage of applications that have ever reached Selected or Offered.
- Stipend summaries compare amounts within each recorded currency, with a separate group for unknown currency. Highest-stipend results include tied companies. Missing amounts are excluded.
- Dates use Asia/Kolkata. A weekday means its next occurrence. A weekday matching today or a date lacking its year prompts for a full ISO date. Timed reminders use the existing date column with the local time in the description.
- The local picker assumes trusted access to the machine. Use one operation per message. For a confirmed reapplication after a duplicate warning, use the manual Add Application flow.

### Files and verification

```text
backend/ai/orchestrator.py         profile-bound routing, pending actions and execution
backend/ai/action_tools.py         allowlist, typed results, exact lookup and analytics adapters
backend/ai/intent_rules.py         additional English and Hinglish request forms
backend/ai/entity_extractor.py     status, role and internship filters
backend/ai/date_resolver.py        weekday reminders
backend/schemas.py                 exact company, application ID and pending filters
backend/repositories.py            SQL filter implementations
backend/services.py                shared owner transaction and reminder reuse
backend/analytics.py               date cohorts, distinct companies, selections and stipend leaders
cli/app.py, cli/ai_chat.py         tracker binding, commands and result display
backend/tests/test_actions.py      isolated conversation and integrity tests
scripts/evaluate_actions.py        local Ollama end-to-end evaluation
examples/phase7_live_results.json  measured per-turn results
```

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend\tests\test_actions.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.evaluate_actions
```

Pytest uses migrated temporary databases and scripted provider responses. The live command creates its own temporary database, uses the configured local model when the parser requests it, and independently reads back the applications, history and reminder count after each task. The report compares expected and actual intent, selected function, committed state and answer. Latency includes the review/confirm exchange for a model-assisted write, excluding human think time. Read the method and model-call count on each observation when comparing rule and inference latency.

**Troubleshooting.** If a confirmation expires, repeat the original request. For an ambiguous company, use one of the displayed IDs. Government or employer names outside the rules vocabulary can require a model review. When Ollama is down, use an explicit ID, a supported phrase, or the existing manual menu.

**Interview practice.** Why keep resolution and updates in one transaction? Another writer could otherwise change the target between lookup and execution. Why verify state separately in the live test? A plausible answer alone does not demonstrate that a transaction committed.

## Phase 8 — Conversational memory

Run these commands from the project root in PowerShell. The migration upgrades existing conversations and applications in place. Select a profile and choose **13. AI Assistant**. Each entry starts a fresh conversation and displays its ID.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe main.py
```

| Command | Behavior |
|---|---|
| `/new`, `/sessions`, `/resume [ID]` | Start a conversation, list this profile's conversations, or reopen one. |
| `/rename [title]`, `/history` | Rename the open conversation or read its chronological transcript. |
| `/memory` | Inspect the active company, role, application ID, displayed order, last intent, summary and pending question. |
| `/clear` | Clear active references, summaries and pending actions. A saved message boundary keeps earlier turns out of future context after restart. The transcript remains available in `/history`. |
| `/delete-session [ID]` | Review and confirm deletion of the selected conversation and its messages. The applications remain available to the tracker. |
| `/cancel`, `/correct role AI Intern` | Cancel a pending action or correct the company, role or location of a pending edit or addition. Changing a deletion target requires fresh confirmation. |
| `/debug`, `/analyze`, `/help`, `/exit` | Inspect turn diagnostics, toggle interpretation previews, list commands, or leave chat. |

**Example conversation.** After “Aaj maine Amazon mein SDE Intern ke liye apply kiya hai, stipend 35k hai,” ask “Uski location Bangalore kar do” and “Uska stipend kitna tha?” The tracker saves Bangalore and reads 35000.00 from the application. “Uska interview kal schedule hua hai” records the interview and its reminder. Reopen the CLI, resume the original session and ask “Uska current status kya hai?” to retrieve Interview Scheduled.

**Working with a list.** “Show my latest three applications” orders by application date, using the tracker’s ID tie-breaker. “Dusri wali ka stipend kitna hai?” selects the second displayed row. A later insert leaves those positions intact. When two applications could match, supply one displayed ID. A pending submission asks only for fields required by the application schema. The company is required and the role is optional.

### Storage and execution

Migration `0002` extends `chat_sessions` with a title, summary and structured memory state, and `chat_messages` with turn metadata. Earlier messages remain readable. Each remembered application has a stable key in `application_memory_keys` linked by a cascading foreign key. This prevents a reused SQLite integer ID from identifying a different application after deletion.

Each session stores the active and previous application references, the exact displayed order, the last intent and requested field, and message boundaries for clearing and summarization. Fact lookups read the current application, history or reminders through the profile-bound tracker. A turn commits its tool action, transcript and updated references together under the existing owner lock. The session revision detects competing turns. Pending confirmations live in the open process and expire after the configured timeout.

Career chat receives a bounded selection of recent messages and an optional summary. The budget reserves space for system text, the new prompt, message framing and generation. Older messages are summarized in bounded batches through local Ollama. If the model is unavailable, recorded intents supply a short topic summary. The last processed message ID prevents duplicate summarization of the same rows. The classifier and tool dispatcher receive the current request and verified references independently of the generated summary.

| Environment variable | Default | Meaning |
|---|---:|---|
| MEMORY_ENABLED | true | Enable persistent chat for the selected profile. Set false for transient chat. |
| MEMORY_WINDOW_SIZE | 8 | Maximum number of recent individual messages. A user/assistant exchange contributes two. |
| MEMORY_SUMMARIZATION_ENABLED | true | Summarize older messages once enough history accumulates. |
| MEMORY_SUMMARY_THRESHOLD | 20 | Unprocessed message threshold. The newest window stays available. |
| MEMORY_CONTEXT_TOKEN_LIMIT | 1200 | Ceiling on conversational context. The model budget may reduce it further. |
| PENDING_ACTION_TIMEOUT | 300 | Seconds allowed to finish a clarification or confirmation. |
| MEMORY_RETENTION_DAYS | 0 | Zero keeps history until deletion. A positive value prunes this profile’s inactive sessions when opening or listing conversations. |

The local SQLite file contains chat transcripts. Credential labels and recognized token formats trigger whole-message omission before storage. Arbitrary unlabeled text can be indistinguishable from a secret. The local profile picker assumes trusted access to the operating-system account. Unfamiliar phrases, company aliases and compound requests may need an explicit company, ID or separate turns. Local inference latency varies with the model and CPU.

### Files and verification

```text
backend/
  ai/
    config.py, intent_rules.py, orchestrator.py
    memory/
      __init__.py, state.py       typed references, session state and credential filtering
      sessions.py                session lifecycle, retention and ownership checks
      resolver.py                language cues, ordered references and explicit targets
      conversation.py            turn execution, clarification and persistence
      context.py                 prompt budgeting and incremental summarization
  db/models.py
  services.py
  tests/test_memory.py
cli/ai_chat.py
migrations/versions/0002_conversation_memory.py
scripts/evaluate_memory.py
examples/phase8_live_results.json
.env.example, requirements.txt, README.md
```

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend\tests\test_memory.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m scripts.evaluate_memory
```

Pytest uses isolated migrated SQLite databases. Provider-dependent unit tests use scripted replies or an offline provider. The live evaluator uses the locally configured Ollama model, a separate temporary database and a second Python process. It independently reads back the application, status transitions and reminder. For a short reproducible run it uses a four-message window and a 12-message summary threshold. The report counts tested follow-ups, target IDs, completed workflows and clarification answers with their denominators. Turn latency includes any summarization. A comparison prompt with the same system and user text measures the extra input tokens attributable to memory. The comparison call is outside the timed turn.

On the project's Windows Python 3.14.3 environment, the full suite passed all 294 tests in 41.19 seconds, including 64 Phase 8 cases and 230 regressions. Alembic reported revision `0002` at head and found no pending schema changes.

The saved [live evaluation](examples/phase8_live_results.json) contains the per-turn measurements. Run `python -m scripts.evaluate_memory --save-report` in the activated project environment to refresh it.

## Phase 9 — Local semantic retrieval

The existing tracker now supports similarity search across job descriptions, required skills, notes, interview feedback, responsibilities and eligibility criteria. It returns the highest-scoring supporting passage for each application, with a cosine score and source field.

### Setup and commands

Windows Python 3.14.3 is compatible with the installed binary wheels. The project uses Sentence Transformers 6.3.0, PyTorch 2.16.0, FAISS CPU 1.16.1 and NumPy 2.5.5. The pinned all-MiniLM-L6-v2 model produces normalized 384-dimensional float32 embeddings on CPU and has a 256-token maximum sequence length. The model loads lazily from the local Hugging Face cache. ([Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2))

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
# Run only if the model is missing from the local cache:
.\.venv\Scripts\python.exe -m scripts.index_applications --download-model
.\.venv\Scripts\python.exe -m scripts.index_applications
.\.venv\Scripts\python.exe main.py
```

Select menu 13 with your profile.

| Command | Behavior |
|---|---|
| `/semantic Which roles require Python and FastAPI?` | Search current profile's documents and show evidence, score and application ID. |
| `/index` | Retry pending indexing work. |
| `/reindex` | Reconcile all source fields and regenerate the FAISS snapshot using valid cached embeddings. |
| `/index-stats` | Inspect chunks, applications, pending work and snapshot size. |
| `/embedding Python services` | Inspect model, dimensions, normalization, datatype and sample components. |
| `/similarity` | Enter two texts and compare NumPy cosine similarity with FAISS inner product. |
| `/debug` | Toggle safe turn diagnostics. |

Natural questions such as “Which companies involve computer vision?” also route to semantic retrieval. In a conversation, the displayed application order can be used for follow-up references. Use the main application's add or edit menu to enter any of the six searchable source fields.

### Storage and indexing

Migrations `0003` and `0004` add the missing searchable application fields, dirty markers, chunk hashes, binary embeddings, a unique application/content-hash index and an owner-specific `search_indexes` table. The chunk's SQL primary key serves as its FAISS ID. Metadata records the source, original field span, token count, company and role. Application and profile foreign keys preserve ownership and cascade deletion.

The application write and pending marker commit together. The service then attempts indexing under the existing owner lock. Unchanged content hashes reuse cached vectors; document edits replace only affected chunks. The serialized IndexIDMap2 wrapping IndexFlatIP is stored as a binary snapshot in SQLite alongside its checksum. This avoids a separate index file drifting out of sync with the relational transaction. A subsequent search or /index retries unfinished work. A missing or damaged snapshot can be reconstructed from the SQL embeddings. The vector store protocol provides the boundary for a future pgvector implementation.

| Variable | Default |
|---|---:|
| CHUNK_SIZE_TOKENS | 180 |
| CHUNK_OVERLAP_TOKENS | 30 |
| EMBEDDING_BATCH_SIZE | 8 |
| SEMANTIC_TOP_K | 5 |
| SEMANTIC_MIN_SCORE | 0.42 |

The tokenizer splits WordPiece windows within the actual model limit, after cleaning HTML and repeated lines. Embeddings and FAISS searches use two CPU threads and batch encoding to limit resource use. Normalized inner products equal cosine similarity ([FAISS metric documentation](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances)).

### Evaluation

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend\tests\test_retrieval.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.evaluate_semantic --save-report
.\.venv\Scripts\python.exe -m alembic check
```

The [56 labeled queries and 30 synthetic applications](examples/semantic_evaluation.json) exercise real local embedding inference and FAISS in a disposable SQLite database. The [measured report](examples/phase9_retrieval_results.json) records every retrieved application ID, score, top excerpt and retrieval time. Precision@5 counts returned relevant applications divided by five, including unfilled slots. Recall, hit rate and MRR are averaged across 46 positive queries. The ten negative queries separately measure no-match accuracy. Search timing includes query encoding, snapshot loading and SQL evidence lookup.

| Metric | Measured result |
|---|---:|
| Precision@5 | 24.35% |
| Recall@5 | 95.13% |
| Hit rate@5 | 97.83% |
| MRR@5 | 0.9783 |
| No-match accuracy | 100% (10/10) |
| Mean / p95 retrieval time | 22.43 / 30.61 ms |
| Indexed chunks | 64 |
| Serialized FAISS snapshot | 98,906 bytes |

Similarity scores are relevance estimates. Related concepts may be missed, especially with the English-focused model or the configured score cutoff, and exact multi-skill requirements need manual inspection of the supporting evidence. The evaluation is synthetic, with results specific to the labeled corpus and current cutoff.

## Phase 10 — FastAPI backend, authentication and RAG

Phase 10 adds a versioned HTTP interface to the shared Tracker, memory and retrieval services. Start the backend from the project directory.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Swagger at http://127.0.0.1:8000/docs, ReDoc at http://127.0.0.1:8000/redoc, and OpenAPI at http://127.0.0.1:8000/openapi.json describe the API. All business endpoints use /api/v1. Import the [Postman collection](examples/ApplyMind.postman_collection.json) for runnable requests. Set its ID variables to the records created during your test.

### Authentication and chat

1. In Swagger or Postman, call POST /api/v1/auth/register with a name, email and password of at least eight characters.
2. POST /api/v1/auth/login with the email and password. The response contains the short-lived access token and CSRF token. The browser receives the HTTP-only refresh cookie.
3. In Swagger, click Authorize and paste the access token. Postman stores the token automatically on successful login/refresh. Protected calls use Authorization: Bearer TOKEN.
4. POST /api/v1/chat/sessions with a title. Send POST /api/v1/chat/message with its session ID, a message and a unique Idempotency-Key request header. Reuse that same key when retrying that same message.
5. POST /api/v1/auth/refresh and /auth/logout with the refresh cookie and X-CSRF-Token from the last token response. Refresh rotates both credentials. Logout and password changes revoke the respective database sessions.

Configuration lives in .env. In development on local HTTP the refresh cookie is HTTP-only and SameSite Strict. In other environments it is marked Secure and JWT_SECRET_KEY must be configured with a random secret of at least 32 characters. With a blank development secret the process generates an ephemeral key and restarting it invalidates access tokens. Keep the local CLI profile picker restricted to trusted operating-system users.

The auth and chat request tables are introduced by migration 0005. Chat idempotency reserves a key durably before executing a turn. Completed requests replay their result, concurrent or interrupted reserved requests return conflict instead of risking another mutation. A pending confirmation remains process-local and is lost when the server restarts. Use one Uvicorn worker for the local deployment. SSE emits the completed result and a done event after execution; token-by-token generation is not implemented. Ollama requests use its configured timeout, and the API waits up to 30 seconds for its serialized AI slot.

### Endpoints

| Area | Routes under /api/v1 |
|---|---|
| Authentication | POST /auth/register, /auth/login, /auth/logout, /auth/refresh; GET /auth/me; PUT /auth/change-password |
| Applications | POST/GET /applications; GET/PATCH/DELETE /applications/{id}; PATCH /applications/{id}/status; GET /applications/{id}/history; GET /applications/export; POST /applications/import |
| Chat | POST /chat/message, /chat/stream, /chat/confirm, /chat/cancel; POST/GET /chat/sessions; GET/PATCH/DELETE /chat/sessions/{id} |
| RAG | POST /rag/search, /rag/ask, /rag/reindex; GET /rag/stats |
| Analytics | GET /analytics/dashboard, /summary, /trends, /status-distribution, /location-distribution, /role-distribution, /conversion-rates (each under /analytics) |
| Reminders | POST/GET /reminders; GET /reminders/upcoming, /reminders/overdue; PATCH/DELETE /reminders/{id}; PATCH /reminders/{id}/complete |

The three public health routes are /health, /health/database and /health/ai. CSV uploads accept UTF-8 CSV up to 2 MB. Application and reminder deletion requires confirmed=true.

### Hybrid retrieval

The RAG pipeline filters SQL chunks by authenticated owner and optional company, application ID or source field, ranks them with MiniLM cosine similarity and BM25, and combines ranked IDs using reciprocal rank fusion with constant 60. The ask endpoint selects evidence within the configured model budget, instructs Ollama to answer from those excerpts, and validates that returned citation numbers point to the supplied sources. Numeric citation validation does not guarantee that every model claim is supported. Exact application facts are handled by existing SQL tracker operations. Low-evidence or unavailable-model responses include a clear fallback and available excerpts. The existing /semantic CLI command continues to show raw semantic matches.

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend\tests\test_api.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.check_api_live
.\.venv\Scripts\python.exe -m scripts.generate_postman
```

The API tests use isolated migrated databases and exercise real local embeddings; mocked provider responses cover offline and citation handling. The live script invokes local Ollama through FastAPI against an isolated database. The current backend assumes local single-process hosting; distributed job coordination, shared rate limiting, hosted inference and remote vector storage are future deployment work.

Verification on Windows Python 3.14.3: 303 tests passed in 59.81 seconds. A live request using Ollama 0.40.25 returned HTTP 200 and the answer “Based on the provided evidence, Demo Labs uses generative AI. [1]” with the matching SQL excerpt, a cosine score of 0.45275 and an RRF score of 0.03279. Uvicorn served /health and /docs with HTTP 200. Alembic is at revision 0005.

## Phase 11 — React career workspace

The frontend uses React, Vite, Tailwind CSS, React Router, Axios, TanStack Query, Recharts, Lucide icons, React Hook Form, Zod, React Hot Toast, Motion and date-fns. It uses backend data from the authenticated profile. The dashboard and analytics pages show actual SQL aggregates.

### Run locally on Windows

In one PowerShell terminal, from the project root:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open http://127.0.0.1:5173 and register a new account (the existing local CLI profile picker is separate from web authentication). To enable the local AI model, open Ollama or run `ollama serve` if it is not running, then verify the model with `ollama list`. The rule-based tracker and conventional CRUD work when Ollama is unavailable.

The Vite development/preview server proxies /api and /health to the local backend by default. To override it, copy frontend/.env.example to frontend/.env and edit VITE_API_BASE_URL. For a future production deployment, configure the actual HTTPS API endpoint or a same-origin reverse proxy. The server's ALLOWED_ORIGINS must include the frontend origin. Refresh cookies use SameSite Strict, so host the frontend and API on the same site or proxy the API through the frontend origin. There is a fallback routing file for SPA hosting. No hosting or deployment was performed.

### Authentication and screens

Access tokens are held in memory, refresh credentials are HTTP-only cookies managed by the backend, and the CSRF token is in session storage for page reloads. The client performs a single shared token refresh on 401 and clears authenticated state on session expiry. Logout and password change revoke server-side sessions.

Dashboard, applications (table, Kanban, details, CSV import and export), analytics, calendar (month and week), reminders, conversational AI and settings are available in the responsive navigation. The AI chat consumes the backend's SSE result event and displays structured results, citations, markdown and confirmation controls. Stop closes the client request; the current server implementation may still finish work. Check the conversation before retrying a stopped write. The current API sends a completed SSE result after processing and does not yet support token-by-token streaming or backend cancellation. Calendar reminders are date-based because the backend stores reminder dates (Asia/Kolkata), with no background notification scheduler.

The backend adds PATCH /api/v1/auth/me for profile name updates and includes the configured model name in GET /health/ai. Browser verification also found and fixed the role-distribution query and concurrent SQLite writer reservation. SQLite uses WAL mode for file databases and reserves write transactions with BEGIN IMMEDIATE. CORS preflight requests no longer count against the auth attempt limiter. No schema migration is needed for these changes.

The Add application dialog defaults to a single natural-language sentence. For example, enter “Aaj maine Google mein AI Intern ke liye apply kiya hai, Pune location, ₹35k stipend, LinkedIn se.” POST /api/v1/applications/from-text extracts and validates the details with the existing AI parser, then saves the owner-scoped record. Missing optional details may be edited later, and unclear submissions ask for clarification. The manual form is available through Enter manually.

### Verification

```powershell
cd frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
npm.cmd run test:e2e
```

The Playwright tests launch Chrome, Vite and FastAPI against a temporary database using scripts/frontend_test_server.py. The test scripts create their own accounts and the screenshots contain synthetic test data. A compatible installed Chrome browser is required. Unit tests use Node's built-in test runner.

Local verification on Node 22.16.0 and Python 3.14.3: 4 frontend unit tests, 3 Playwright end-to-end tests and 303 backend regression tests passed. The browser tests verified registration, session reload, application CRUD, status changes, reminders, calendar, CSV transfer, conversation memory, confirmation handling, live RAG citations and responsive layouts at 1280, 768 and 393 pixels. The production build and lint command passed. The installed dependency tree reported zero vulnerabilities. Browser tests save screenshots in frontend/test-results (ignored by Git).

## Phase 12 — Cloud deployment

The cloud configuration uses a single Render Docker web service hosting both FastAPI and the built React SPA on the same origin. Supabase provides persistent PostgreSQL storage, including serialized owner-scoped FAISS snapshots. Groq provides generation and extraction. Cloudflare Workers AI provides 384-dimensional BGE embeddings. Cloud deployments exclude PyTorch and Sentence Transformers from the runtime dependencies. Local development continues to use Ollama, SQLite, and MiniLM.

Create a free Supabase project and use its session pooler connection URL with SSL required. Create a Groq API key on the free plan and a Cloudflare scoped API token with Workers AI access to the relevant account. Store the following values in Render's environment secret fields:

- DATABASE_URL
- GROQ_API_KEY
- CLOUDFLARE_ACCOUNT_ID
- CLOUDFLARE_API_TOKEN

Deploy the project from a dedicated Git repository using the supplied render.yaml Blueprint and Dockerfile. The Blueprint generates a JWT secret and selects the free instance type. The container runs Alembic migrations before Uvicorn starts. A public URL will be assigned by Render after successful deployment. Confirm /health/database and /health/ai and register a new test account before sharing the URL.

The existing local database and credentials are excluded from the deployment image. A separate migration of existing personal records requires review before transferring them to the cloud. Groq and Cloudflare process application text when hosted AI features are used. Free plans have usage limits and may pause or cold-start. The application is configured to remain on free plans, but provider account verification requirements are determined by the providers.
