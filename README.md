# Vision-The-Revolution (VISION AI)

An intelligent, dual-LLM desktop AI assistant built with Python and CustomTkinter that goes far beyond a standard chatbot—combining multi-hop dataset and repository forensics, multimodal vision and document analysis, real-time web intelligence, voice interaction, and desktop automation.

---

## Core Capabilities

### 1. Dual-LLM Intelligence Architecture
* **OpenAI (`gpt-6-luna` via `agentgpt.py`):** Powers heavy-context dataset/ZIP ingestion, iterative multi-hop investigation, SQL query generation/repair, and cross-document synthesis without hitting token bottlenecks.
* **Groq (`groqinfo.py`):** Powers ultra-fast general Q&A, real-time web-grounded answers, image vision analysis, and standalone PDF analysis.

### 2. Multi-Hop Dataset & ZIP Repository Analyst
Load any local **folder** or **`.zip` archive** to automatically index structured databases and unstructured documents into a unified investigative engine:
* **Automated Schema & Data Profiling:** Converts structured files into an in-memory SQLite analytical database with automatic type inference, low-cardinality value profiling, and date-range detection.
* **Iterative Multi-Hop Investigation:** Runs up to 4 investigation rounds combining read-only SQL queries, inverted-index BM25 document search (with per-file diversity capping), and cross-corpus exact entity grep (tracing IDs, names, and codes across tables, PDFs, emails, and Slack logs simultaneously).
* **Self-Healing SQL Execution:** Automatically detects SQLite syntax or column errors and repairs queries against the live schema before retrying.
* **Verifiable Inline Citations & Audit Trail:** Grounds every figure, ID, and claim in exact file paths, table names, page numbers, or record IDs, appending a full verification log to every answer.
* **Direct SQL Console Mode:** Query loaded tables directly from the chat bar using `sql: SELECT ...`.

### 3. Multimodal Image & PDF Analysis
* **Image Analysis:** Upload `.png`, `.jpg`, `.jpeg`, `.webp`, or `.bmp` files and ask visual questions.
* **Multi-PDF Reader:** Analyze up to 2 PDF documents simultaneously with page-level text and table extraction and cited answers.

### 4. Voice-First Interaction & Desktop Automation
* **Speech-to-Text (`Listen`):** Hands-free voice command recognition via microphone (`SpeechRecognition`).
* **Clean Text-to-Speech (`pyttsx3`):** Strips Markdown formatting, URLs, emojis, and code blocks before reading replies aloud, with an **Auto-Speak** toggle and on-demand **Speak Last Answer** control.
* **Live Web-Grounded Answers:** Fetches real-time search snippets (`ddgs`) to ground general knowledge queries with publisher context.
* **Quick Utilities:** Instant headline lookup via NewsAPI (`news <topic>`), smart URL launching (`open <site>`), and built-in music playback (`play <track>`).

### 5. Modern Desktop Command Workspace
* Dark-themed **CustomTkinter** interface with rich Markdown rendering (formatted tables, syntax-styled code blocks, inline code badges, headings, and blockquotes).
* Live **Activity Log** sidebar tracking dataset scanning, SQL repair steps, voice recognition, and model routing in real time.

---

## Supported Dataset & File Formats

| Category | Supported Extensions | Ingestion Engine |
| :--- | :--- | :--- |
| **Databases & Dumps** | `.db`, `.sqlite`, `.sqlite3`, `.sql` | In-memory SQLite + SQL text indexing |
| **Tabular & Spreadsheets** | `.csv`, `.tsv`, `.xlsx`, `.xls`, `.parquet` | SQLite tables with schema & value profiling |
| **Structured / Hybrid Logs** | `.json`, `.jsonl` | Flattened SQLite tables + record-level BM25 chunks |
| **Documents & Reports** | `.pdf`, `.docx`, `.pptx` | Page/slide/table extraction + BM25 search |
| **Text, Logs & Code** | `.txt`, `.md`, `.log`, `.html`, `.xml`, `.yaml`, `.py`, `.js`, `.java`, `.cpp` | Line-aware chunking + exact entity grep |

---

## Project Structure

```text
Vision-The-Revolution/
├── Mainmodel_gui.py             # It contains overall code ,Main CustomTkinter GUI, DatasetEngine, voice & command router,connects all the features
├── agentgpt.py          # OpenAI (gpt-6-luna) wrapper for dataset/ZIP analysis & Q&A
├── groqinfo.py          # Groq API integration for general Q&A, vision & PDF tasks and other tasks
├── urlconstruction.py   # Smart URL builder for web navigation commands
├── commandparser.py     # Command parsing utilities
├── musiclibrary.py      # Custom music track mappings
└── requirements.txt     # Python dependencies
