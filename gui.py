import os
import re
import csv
import json
import math
import shutil
import base64
import sqlite3
import zipfile
import tempfile
import mimetypes
import threading
import webbrowser
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from urllib.parse import urlparse
import requests
import pyttsx3
import speech_recognition as sr
import pymupdf
from ddgs import DDGS
from tkinter import filedialog
import customtkinter as ctk

# Optional libraries for extended dataset formats (safe fallbacks included)
try:
    import openpyxl
except ImportError:
    openpyxl = None

try:
    import pandas as pd
except ImportError:
    pd = None

try:
    import docx as python_docx
except ImportError:
    python_docx = None

# Your existing project modules (unchanged)
import musiclibrary
import groqinfo
import urlconstruction
import commandparser

# ==========================================
# CONFIGURATION (Change name anytime later)
# ==========================================
AGENT_NAME = "VISION AI"
SUBTITLE = "MNNIT Avishkar Edition"
NEWS_API_KEY = "0b55c1ffc4c54fbda1f22da5225766cb"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ==========================================
# REGEX SPEECH CLEANER & SAFE TTS ENGINE
# ==========================================
def clean_text_for_speech(text):
    """Strips Markdown symbols, dividers, URLs, code blocks, and emojis before TTS reads."""
    if not text:
        return ""
    text = re.sub(r"```[\s\S]*?```", " Code snippet is displayed on your screen. ", text)
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+|www\.\S+", "", text)
    text = re.sub(r"[-*=_~#`>|]{2,}", " ", text)
    text = re.sub(r"[*#`~>|_]", "", text)
    text = re.sub(r"(?m)^\s*[-+•]\s+", ", ", text)
    text = re.sub(r"[^\w\s.,?!'\":;()/%&+-]", "", text)
    text = re.sub(r"\n+", ". ", text)
    text = re.sub(r"([.?!,])\s*[.?!,]+", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


class SpeechController:
    def __init__(self):
        self.auto_speak = False  # Silent by default until you toggle Auto-Speak ON
        self._lock = threading.Lock()

    def speak(self, text, force=False):
        if not text:
            return
        if not force and not self.auto_speak:
            return
        spoken_text = clean_text_for_speech(text)
        if not spoken_text:
            return

        def _run():
            with self._lock:
                try:
                    engine = pyttsx3.init()
                    engine.say(spoken_text)
                    engine.runAndWait()
                except Exception as e:
                    print("TTS Error:", e)

        threading.Thread(target=_run, daemon=True).start()


def extract_filename(text):
    pattern = r'[\w\-\.]+\.(?:java|py|c\+\+|cpp|c|txt|css)\b'
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(0) if match else None


def open_browser(url):
    try:
        webbrowser.get("custom_edge").open(url)
    except Exception:
        webbrowser.open(url)


# ==========================================
# LIVE WEB SOURCE FETCHER (FOR CITATIONS)
# ==========================================
KNOWN_PUBLISHERS = {
    "timesofindia.indiatimes.com": "Times of India",
    "economictimes.indiatimes.com": "The Economic Times",
    "hindustantimes.com": "Hindustan Times",
    "indianexpress.com": "The Indian Express",
    "thehindu.com": "The Hindu",
    "ndtv.com": "NDTV",
    "livemint.com": "Mint",
    "forbes.com": "Forbes",
    "wikipedia.org": "Wikipedia",
    "britannica.com": "Britannica",
    "bbc.com": "BBC",
    "bbc.co.uk": "BBC",
    "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg",
    "cnbc.com": "CNBC",
    "cnn.com": "CNN",
    "techcrunch.com": "TechCrunch",
    "theverge.com": "The Verge",
    "geeksforgeeks.org": "GeeksforGeeks",
    "stackoverflow.com": "Stack Overflow",
    "github.com": "GitHub",
}


def get_source_name(url):
    """Converts a URL into a readable publisher name (e.g., Forbes, Times of India)."""
    try:
        domain = urlparse(url).netloc.lower()
        domain = re.sub(r"^(?:www|m|en)\.", "", domain)
        for key, label in KNOWN_PUBLISHERS.items():
            if domain == key or domain.endswith("." + key):
                return label
        parts = domain.split(".")
        if len(parts) >= 2:
            return parts[-2].capitalize()
        return domain
    except Exception:
        return "Web Source"


def fetch_web_sources(query, max_results=4):
    """Fetches live web snippets and URLs to ground Groq's answer with citations."""
    clean_query = re.sub(
        r"^(?:tell me (?:something |more )?about|who is|what is|explain|give me info(?:rmation)? about)\s+",
        "",
        query.strip(),
        flags=re.IGNORECASE,
    ).strip() or query.strip()

    sources = []
    try:
        results = DDGS().text(clean_query, max_results=max_results)
        for item in results or []:
            url = item.get("href", "")
            title = item.get("title", "").strip()
            snippet = item.get("body", "").strip()
            if url and title:
                sources.append({
                    "publisher": get_source_name(url),
                    "title": title,
                    "snippet": snippet,
                    "url": url,
                })
    except Exception as e:
        print("Web source fetch error:", e)
    return sources


# ==========================================
# HYBRID DATASET & REPOSITORY ENGINE
# (Multi-Hop SQL + Inverted BM25 + Exact Grep)
# ==========================================
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could", "should",
    "may", "might", "can", "this", "that", "these", "those", "it", "its", "as",
    "about", "into", "through", "during", "before", "after", "above", "below",
    "between", "what", "which", "who", "whom", "whose", "where", "when", "why",
    "how", "all", "any", "both", "each", "few", "more", "most", "other", "some",
    "such", "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very",
    "tell", "me", "give", "show", "find", "list", "explain", "describe", "please",
    "there", "their", "them", "they", "then", "also", "just", "much", "many",
}

SQL_RESERVED = {
    "select", "from", "where", "table", "index", "order", "group", "by", "insert",
    "update", "delete", "create", "drop", "alter", "join", "union", "values",
    "primary", "foreign", "key", "check", "default", "null", "not", "and", "or",
    "case", "when", "then", "else", "end", "limit", "offset", "view", "trigger",
    "transaction", "as", "in", "is", "like", "distinct", "having", "set",
}

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode", "__MACOSX"}

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".log", ".ini", ".cfg", ".conf",
    ".yaml", ".yml", ".xml", ".html", ".htm", ".py", ".js", ".ts", ".java",
    ".c", ".cpp", ".h", ".css", ".sh", ".bat", ".env",
}

DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


class DatasetEngine:
    """
    Domain-agnostic multi-format repository/dataset analyst.
    Ingests structured databases (SQLite, SQL, CSV, TSV, Excel, Parquet, JSON/JSONL)
    and unstructured documents/logs (PDF, DOCX, PPTX, TXT, MD, HTML, JSON, LOG).
    Runs an iterative multi-hop investigation loop combining:
      1. Lossless SQLite schema + categorical/date profiling
      2. Read-only SQLite execution with auto-repair & 0-row diagnostics
      3. Inverted-index BM25 with per-file diversity capping
      4. Cross-corpus exact entity grep (across documents AND SQL tables)
      5. On-demand table inspection
    """

    def __init__(self, logger=None):
        self.logger = logger or (lambda msg: None)
        self._db_lock = threading.Lock()
        self.conn = None
        self._temp_dirs = []
        self.reset()

    def reset(self):
        with self._db_lock:
            if self.conn is not None:
                try:
                    self.conn.close()
                except Exception:
                    pass
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)

        for d in self._temp_dirs:
            shutil.rmtree(d, ignore_errors=True)
        self._temp_dirs = []

        self.loaded = False
        self.dataset_name = ""
        self.root_path = ""
        self.files_manifest = []      # [{rel_path, ext, kind, details}]
        self.tables_meta = {}         # table_name -> {source_file, original_name, row_count, columns, col_profiles, sample_rows}
        self.chunks = []              # [{id, source_file, location, text, text_lower, tf, length, is_log}]
        self.doc_summaries = {}       # source_file -> opening snippet
        self.inverted_index = defaultdict(list)  # term -> [chunk_ids]
        self.idf = {}
        self.avg_chunk_len = 1.0
        self.skipped_files = []
        self.history = []             # last 3 (question, short_answer) turns

    # ---------------- TOKENIZATION & SANITIZATION ----------------
    @staticmethod
    def _tokenize(text):
        raw = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_\-\./]*", text.lower())
        tokens = []
        for tok in raw:
            tok = tok.strip(".-/")
            if not tok or tok in STOPWORDS:
                continue
            tokens.append(tok)
            if "-" in tok or "_" in tok or "/" in tok or "." in tok:
                for sub in re.split(r"[-_/.]+", tok):
                    if sub and sub not in STOPWORDS and sub != tok:
                        tokens.append(sub)
        return tokens

    @staticmethod
    def _sanitize_ident(name, fallback="item", suffix_if_reserved="_tbl"):
        cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", str(name).strip())
        cleaned = re.sub(r"_+", "_", cleaned).strip("_")
        if not cleaned:
            cleaned = fallback
        if cleaned[0].isdigit():
            cleaned = f"t_{cleaned}"
        if cleaned.lower() in SQL_RESERVED:
            cleaned = f"{cleaned}{suffix_if_reserved}"
        return cleaned

    def _unique_table_name(self, desired):
        base = self._sanitize_ident(desired, fallback="table_data", suffix_if_reserved="_tbl")
        candidate = base
        idx = 2
        existing_lower = {k.lower() for k in self.tables_meta}
        while candidate.lower() in existing_lower:
            candidate = f"{base}_{idx}"
            idx += 1
        return candidate

    @staticmethod
    def _infer_col_types(headers, rows):
        int_re = re.compile(r"^-?(?:0|[1-9]\d{0,2}(?:,\d{3})*|[1-9]\d*)$")
        float_re = re.compile(r"^-?(?:0|[1-9]\d{0,2}(?:,\d{3})*|[1-9]\d*)\.\d+$")
        col_types = []
        sample = rows[:600]
        for c_idx in range(len(headers)):
            non_empty = []
            for r in sample:
                if c_idx < len(r):
                    v = "" if r[c_idx] is None else str(r[c_idx]).strip()
                    if v != "" and v.lower() not in {"null", "none", "nan", "n/a", "na"}:
                        non_empty.append(v)
            if not non_empty:
                col_types.append("TEXT")
                continue
            if all(int_re.match(v) for v in non_empty):
                col_types.append("INTEGER")
            elif all(int_re.match(v) or float_re.match(v) for v in non_empty):
                col_types.append("REAL")
            else:
                col_types.append("TEXT")
        return col_types

    @staticmethod
    def _coerce_value(val, col_type):
        if val is None:
            return None
        s = str(val).strip()
        if s == "" or s.lower() in {"null", "none", "nan"}:
            return None
        if col_type == "INTEGER":
            try:
                return int(s.replace(",", ""))
            except Exception:
                return s
        if col_type == "REAL":
            try:
                return float(s.replace(",", ""))
            except Exception:
                return s
        return s

    @staticmethod
    def _profile_columns(clean_cols, col_types, prepared_rows):
        """
        Profiles low-cardinality categorical values (e.g., PENDING|VERIFIED|PAID)
        and ISO date ranges so the LLM never guesses enum strings or date formats.
        """
        profiles = {}
        if not prepared_rows:
            return profiles
        sample = prepared_rows[:5000]
        for idx, (col, ctype) in enumerate(zip(clean_cols, col_types)):
            if ctype != "TEXT":
                continue
            uniq = set()
            too_many = False
            max_len = 0
            date_vals = []
            for r in sample:
                v = r[idx]
                if v is None:
                    continue
                sv = str(v).strip()
                if not sv:
                    continue
                if DATE_ISO_RE.match(sv):
                    date_vals.append(sv[:10])
                if not too_many:
                    max_len = max(max_len, len(sv))
                    uniq.add(sv)
                    if len(uniq) > 8 or max_len > 36:
                        too_many = True

            if date_vals and len(date_vals) >= max(2, int(0.5 * len(sample[:100]))):
                profiles[col] = f"dates:{min(date_vals)}..{max(date_vals)}"
            elif not too_many and 1 <= len(uniq) <= 8:
                vals_str = "|".join(sorted(uniq))
                profiles[col] = f"vals:{vals_str}"
        return profiles

    # ---------------- CHUNKING & UNSTRUCTURED STORAGE ----------------
    def _add_chunks_from_text(self, rel_path, text, location_prefix="Lines", chunk_size=1100, overlap=160, is_log=False):
        text = text.strip()
        if not text:
            return 0
        if rel_path not in self.doc_summaries:
            self.doc_summaries[rel_path] = text[:500].replace("\n", " ")

        if len(text) <= chunk_size:
            loc = f"{location_prefix}" if location_prefix != "Lines" else "Lines 1-end"
            self._append_chunk(rel_path, loc, text, is_log=is_log)
            return 1

        lines = text.splitlines()
        count = 0
        start_line = 0
        while start_line < len(lines):
            buf = []
            char_len = 0
            end_line = start_line
            while end_line < len(lines) and (char_len + len(lines[end_line]) < chunk_size or not buf):
                buf.append(lines[end_line])
                char_len += len(lines[end_line]) + 1
                end_line += 1

            chunk_text = "\n".join(buf).strip()
            if chunk_text:
                if location_prefix == "Lines":
                    loc = f"Lines {start_line + 1}-{end_line}"
                else:
                    loc = f"{location_prefix} (Part {count + 1})" if count > 0 or end_line < len(lines) else location_prefix
                self._append_chunk(rel_path, loc, chunk_text, is_log=is_log)
                count += 1

            if end_line >= len(lines):
                break
            back_chars = 0
            next_start = end_line
            while next_start > start_line + 1 and back_chars < overlap:
                next_start -= 1
                back_chars += len(lines[next_start]) + 1
            start_line = next_start
        return count

    def _add_chunks_from_records(self, rel_path, records, chunk_size=1200, is_log=False):
        """
        Chunks structured JSON records cleanly on record boundaries while preserving
        ALL short metadata fields (IDs, sender, receiver, channel, timestamp, subject, body).
        """
        if not records:
            return 0

        id_candidates = ("id", "email_id", "message_id", "msg_id", "slack_id", "ticket_id", "event_id", "record_id")
        formatted_entries = []
        for idx, item in enumerate(records, start=1):
            if not isinstance(item, dict):
                formatted_entries.append((f"#{idx}", str(item)))
                continue
            flat = self._flatten_dict(item)
            rec_id = None
            for cand in id_candidates:
                if cand in flat and flat[cand] is not None and str(flat[cand]).strip():
                    rec_id = str(flat[cand]).strip()
                    break
            if rec_id is None:
                for k, v in flat.items():
                    if k.lower().endswith("_id") and v is not None and 1 <= len(str(v).strip()) <= 24:
                        rec_id = str(v).strip()
                        break
            if rec_id is None:
                rec_id = f"#{idx}"

            parts = []
            for k, v in flat.items():
                if v is None:
                    continue
                sv = str(v).strip()
                if not sv or sv in {"[]", "{}"}:
                    continue
                if len(sv) > 700:
                    sv = sv[:700] + "..."
                parts.append(f"{k}: {sv}")
            if parts:
                formatted_entries.append((rec_id, f"[{rec_id}] " + " | ".join(parts)))

        if not formatted_entries:
            return 0

        if rel_path not in self.doc_summaries:
            self.doc_summaries[rel_path] = formatted_entries[0][1][:500]

        count = 0
        buf = []
        buf_ids = []
        buf_len = 0

        for rec_id, line in formatted_entries:
            if buf and buf_len + len(line) + 1 > chunk_size:
                loc = f"Record {buf_ids[0]}" if len(buf_ids) == 1 else f"Records {buf_ids[0]}..{buf_ids[-1]}"
                self._append_chunk(rel_path, loc, "\n".join(buf), is_log=is_log)
                count += 1
                buf, buf_ids, buf_len = [], [], 0
            buf.append(line)
            buf_ids.append(rec_id)
            buf_len += len(line) + 1

        if buf:
            loc = f"Record {buf_ids[0]}" if len(buf_ids) == 1 else f"Records {buf_ids[0]}..{buf_ids[-1]}"
            self._append_chunk(rel_path, loc, "\n".join(buf), is_log=is_log)
            count += 1

        return count

    def _append_chunk(self, rel_path, location, text, is_log=False):
        tokens = self._tokenize(f"{rel_path} {location} {text}")
        if not tokens:
            return
        chunk_id = len(self.chunks)
        tf = Counter(tokens)
        self.chunks.append({
            "id": chunk_id,
            "source_file": rel_path,
            "location": location,
            "text": text,
            "text_lower": text.lower(),
            "tf": tf,
            "length": len(tokens),
            "is_log": is_log,
        })

    def _build_bm25_index(self):
        self.inverted_index = defaultdict(list)
        n_docs = len(self.chunks)
        if n_docs == 0:
            self.idf = {}
            self.avg_chunk_len = 1.0
            return
        df = Counter()
        total_len = 0
        for ch in self.chunks:
            cid = ch["id"]
            total_len += ch["length"]
            for term in ch["tf"].keys():
                df[term] += 1
                self.inverted_index[term].append(cid)
        self.avg_chunk_len = max(1.0, total_len / n_docs)
        self.idf = {
            term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    # ---------------- STRUCTURED TABLE STORAGE ----------------
    def _create_sql_table(self, desired_name, headers, rows, source_file, original_name):
        if not headers:
            return None
        table_name = self._unique_table_name(desired_name)

        clean_cols = []
        seen_cols = {}
        for idx, h in enumerate(headers):
            col = self._sanitize_ident(
                h if h is not None else f"col_{idx + 1}",
                fallback=f"col_{idx + 1}",
                suffix_if_reserved="_col",
            )
            key = col.lower()
            if key in seen_cols:
                seen_cols[key] += 1
                col = f"{col}_{seen_cols[key]}"
            else:
                seen_cols[key] = 1
            clean_cols.append(col)

        col_types = self._infer_col_types(clean_cols, rows)
        col_defs = ", ".join(f'"{c}" {t}' for c, t in zip(clean_cols, col_types))
        placeholders = ", ".join(["?"] * len(clean_cols))

        prepared_rows = []
        for r in rows:
            padded = list(r[:len(clean_cols)]) + [None] * max(0, len(clean_cols) - len(r))
            prepared_rows.append(tuple(self._coerce_value(v, t) for v, t in zip(padded, col_types)))

        with self._db_lock:
            cur = self.conn.cursor()
            cur.execute(f'CREATE TABLE "{table_name}" ({col_defs})')
            if prepared_rows:
                cur.executemany(f'INSERT INTO "{table_name}" VALUES ({placeholders})', prepared_rows)
            self.conn.commit()

        col_profiles = self._profile_columns(clean_cols, col_types, prepared_rows)
        sample_rows = [
            {c: (str(v)[:100] if v is not None else None) for c, v in zip(clean_cols, r)}
            for r in prepared_rows[:3]
        ]
        self.tables_meta[table_name] = {
            "source_file": source_file,
            "original_name": original_name,
            "row_count": len(prepared_rows),
            "columns": list(zip(clean_cols, col_types)),
            "col_profiles": col_profiles,
            "sample_rows": sample_rows,
        }
        return table_name

    # ---------------- FORMAT-SPECIFIC INGESTORS ----------------
    def _ingest_sqlite_db(self, full_path, rel_path):
        tables_added = []
        src_conn = sqlite3.connect(full_path)
        try:
            src_cur = src_conn.cursor()
            src_cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            tables = [row[0] for row in src_cur.fetchall()]
            stem = os.path.splitext(os.path.basename(full_path))[0]
            for tbl in tables:
                src_cur.execute(f'SELECT * FROM "{tbl}"')
                col_names = [desc[0] for desc in src_cur.description] if src_cur.description else []
                rows = src_cur.fetchall()
                desired = tbl if tbl.lower() not in {k.lower() for k in self.tables_meta} else f"{stem}__{tbl}"
                created = self._create_sql_table(desired, col_names, rows, rel_path, tbl)
                if created:
                    tables_added.append(f"{created} ({len(rows)} rows)")
        finally:
            src_conn.close()
        return tables_added

    def _ingest_sql_dump(self, full_path, rel_path):
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            raw_sql = f.read()

        self._add_chunks_from_text(rel_path, raw_sql, location_prefix="Lines")

        tables_added = []
        cleaned_sql = re.sub(r"\bAUTO_INCREMENT\b", "AUTOINCREMENT", raw_sql, flags=re.IGNORECASE)
        cleaned_sql = re.sub(r"\bENGINE\s*=\s*\w+[^;]*", "", cleaned_sql, flags=re.IGNORECASE)
        cleaned_sql = re.sub(r"\bDEFAULT\s+CHARSET\s*=\s*\w+[^;]*", "", cleaned_sql, flags=re.IGNORECASE)
        cleaned_sql = re.sub(r"\bUNSIGNED\b", "", cleaned_sql, flags=re.IGNORECASE)

        tmp_conn = sqlite3.connect(":memory:")
        try:
            tmp_conn.executescript(cleaned_sql)
            cur = tmp_conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            tables = [row[0] for row in cur.fetchall()]
            stem = os.path.splitext(os.path.basename(full_path))[0]
            for tbl in tables:
                cur.execute(f'SELECT * FROM "{tbl}"')
                col_names = [d[0] for d in cur.description] if cur.description else []
                rows = cur.fetchall()
                desired = tbl if tbl.lower() not in {k.lower() for k in self.tables_meta} else f"{stem}__{tbl}"
                created = self._create_sql_table(desired, col_names, rows, rel_path, tbl)
                if created:
                    tables_added.append(f"{created} ({len(rows)} rows)")
        except Exception:
            pass
        finally:
            tmp_conn.close()
        return tables_added

    def _ingest_csv_tsv(self, full_path, rel_path, delimiter=","):
        with open(full_path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
            reader = list(csv.reader(f, delimiter=delimiter))
        if not reader:
            return []
        headers = [h.strip() or f"col_{i+1}" for i, h in enumerate(reader[0])]
        rows = [r for r in reader[1:] if any(str(cell).strip() for cell in r)]
        stem = os.path.splitext(os.path.basename(full_path))[0]
        created = self._create_sql_table(stem, headers, rows, rel_path, os.path.basename(full_path))
        return [f"{created} ({len(rows)} rows)"] if created else []

    def _ingest_excel(self, full_path, rel_path):
        tables_added = []
        stem = os.path.splitext(os.path.basename(full_path))[0]
        ext = os.path.splitext(full_path)[1].lower()

        if ext == ".xlsx" and openpyxl is not None:
            wb = openpyxl.load_workbook(full_path, data_only=True, read_only=True)
            try:
                for sheet_name in wb.sheetnames:
                    ws = wb[sheet_name]
                    all_rows = list(ws.iter_rows(values_only=True))
                    non_empty = [r for r in all_rows if r and any(v is not None and str(v).strip() != "" for v in r)]
                    if not non_empty:
                        continue
                    headers = [str(h).strip() if h is not None else f"col_{i+1}" for i, h in enumerate(non_empty[0])]
                    rows = non_empty[1:]
                    desired = f"{stem}__{sheet_name}" if len(wb.sheetnames) > 1 else stem
                    created = self._create_sql_table(desired, headers, rows, rel_path, sheet_name)
                    if created:
                        tables_added.append(f"{created} ({len(rows)} rows)")
            finally:
                wb.close()
        elif pd is not None:
            sheets = pd.read_excel(full_path, sheet_name=None)
            for sheet_name, df in sheets.items():
                if df.empty:
                    continue
                headers = [str(c) for c in df.columns]
                rows = df.where(pd.notnull(df), None).values.tolist()
                desired = f"{stem}__{sheet_name}" if len(sheets) > 1 else stem
                created = self._create_sql_table(desired, headers, rows, rel_path, sheet_name)
                if created:
                    tables_added.append(f"{created} ({len(rows)} rows)")
        else:
            self.skipped_files.append(f"{rel_path} (install openpyxl/pandas to read Excel)")
        return tables_added

    def _ingest_parquet(self, full_path, rel_path):
        if pd is None:
            self.skipped_files.append(f"{rel_path} (install pandas+pyarrow to read Parquet)")
            return []
        df = pd.read_parquet(full_path)
        if df.empty:
            return []
        stem = os.path.splitext(os.path.basename(full_path))[0]
        headers = [str(c) for c in df.columns]
        rows = df.where(pd.notnull(df), None).values.tolist()
        created = self._create_sql_table(stem, headers, rows, rel_path, os.path.basename(full_path))
        return [f"{created} ({len(rows)} rows)"] if created else []

    @staticmethod
    def _flatten_dict(d, parent_key=""):
        items = {}
        for k, v in d.items():
            new_key = f"{parent_key}_{k}" if parent_key else str(k)
            if isinstance(v, dict):
                items.update(DatasetEngine._flatten_dict(v, new_key))
            elif isinstance(v, list):
                items[new_key] = json.dumps(v, ensure_ascii=False)
            else:
                items[new_key] = v
        return items

    def _ingest_json_records(self, records, desired_name, rel_path, orig_name):
        flat_rows = [self._flatten_dict(r) for r in records if isinstance(r, dict)]
        if not flat_rows:
            return None
        headers = []
        seen = set()
        for r in flat_rows:
            for k in r.keys():
                if k not in seen:
                    seen.add(k)
                    headers.append(k)
        rows = [[r.get(h) for h in headers] for r in flat_rows]
        return self._create_sql_table(desired_name, headers, rows, rel_path, orig_name)

    def _ingest_json_or_jsonl(self, full_path, rel_path, is_jsonl=False):
        tables_added = []
        chunks_added = 0
        stem = os.path.splitext(os.path.basename(full_path))[0]
        file_size = os.path.getsize(full_path)
        is_log_like = ("log" in rel_path.lower() or "audit" in rel_path.lower())

        with open(full_path, "r", encoding="utf-8-sig", errors="replace") as f:
            if is_jsonl:
                data = []
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            data.append(json.loads(line))
                        except Exception:
                            pass
            else:
                data = json.load(f)

        def _index_list_of_dicts(records, tbl_desired, orig_label):
            nonlocal chunks_added
            created = self._ingest_json_records(records, tbl_desired, rel_path, orig_label)
            if created:
                tables_added.append(f"{created} ({len(records)} rows)")
            # Always index ALL narrative records (emails, Slack, tickets, etc.) into BM25.
            # For multi-MB machine audit JSONs, they remain 100% searchable via SQL + exact SQL grep,
            # and we chunk with larger windows so BM25 stays fast and unpolluted.
            if file_size <= 900_000 or len(records) <= 2000:
                chunks_added += self._add_chunks_from_records(
                    rel_path, records, chunk_size=1200, is_log=is_log_like
                )
            else:
                chunks_added += self._add_chunks_from_records(
                    rel_path, records[:1500], chunk_size=2400, is_log=True
                )

        if isinstance(data, list) and data and all(isinstance(x, dict) for x in data[:25]):
            _index_list_of_dicts(data, stem, os.path.basename(full_path))
        elif isinstance(data, dict):
            non_table_parts = {}
            for k, v in data.items():
                if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:25]):
                    _index_list_of_dicts(v, f"{stem}__{k}", f"{os.path.basename(full_path)}[{k}]")
                else:
                    non_table_parts[k] = v
            if non_table_parts or not tables_added:
                pretty = json.dumps(non_table_parts if non_table_parts else data, indent=2, ensure_ascii=False)
                chunks_added += self._add_chunks_from_text(rel_path, pretty, location_prefix="Lines", is_log=is_log_like)
        else:
            pretty = json.dumps(data, indent=2, ensure_ascii=False)
            chunks_added += self._add_chunks_from_text(rel_path, pretty, location_prefix="Lines", is_log=is_log_like)

        return tables_added, chunks_added

    def _ingest_pdf(self, full_path, rel_path):
        chunks_added = 0
        doc = pymupdf.open(full_path)
        page_count = len(doc)
        try:
            for p_idx, page in enumerate(doc, start=1):
                page_text = page.get_text("text").strip()
                table_blocks = []
                try:
                    tabs = page.find_tables()
                    for t in tabs.tables:
                        extracted = t.extract()
                        if extracted:
                            rows_str = [
                                " | ".join(str(c or "").replace("\n", " ").strip() for c in row)
                                for row in extracted
                            ]
                            table_blocks.append("\n".join(rows_str))
                except Exception:
                    pass

                combined = page_text
                if table_blocks:
                    combined += "\n\n[Extracted Table]\n" + "\n\n".join(table_blocks)

                if combined.strip():
                    chunks_added += self._add_chunks_from_text(
                        rel_path, combined, location_prefix=f"Page {p_idx}", chunk_size=1300, overlap=160
                    )
        finally:
            doc.close()
        return page_count, chunks_added

    def _ingest_docx(self, full_path, rel_path):
        parts = []
        if python_docx is not None:
            doc = python_docx.Document(full_path)
            for p in doc.paragraphs:
                if p.text.strip():
                    parts.append(p.text.strip())
            for t_idx, table in enumerate(doc.tables, start=1):
                parts.append(f"\n[Table {t_idx}]")
                for row in table.rows:
                    cells = [c.text.replace("\n", " ").strip() for c in row.cells]
                    parts.append(" | ".join(cells))
        else:
            with zipfile.ZipFile(full_path) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for para in root.findall(".//w:p", ns):
                texts = [t.text for t in para.findall(".//w:t", ns) if t.text]
                if texts:
                    parts.append("".join(texts).strip())
        full_text = "\n".join(parts)
        return self._add_chunks_from_text(rel_path, full_text, location_prefix="Lines", chunk_size=1200, overlap=160)

    def _ingest_pptx(self, full_path, rel_path):
        chunks_added = 0
        with zipfile.ZipFile(full_path) as zf:
            slide_names = sorted(
                [n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                key=lambda x: int(re.search(r"(\d+)", os.path.basename(x)).group(1)),
            )
            for idx, sname in enumerate(slide_names, start=1):
                root = ET.fromstring(zf.read(sname))
                texts = [elem.text.strip() for elem in root.iter() if elem.tag.endswith("}t") and elem.text and elem.text.strip()]
                if texts:
                    chunks_added += self._add_chunks_from_text(
                        rel_path, "\n".join(texts), location_prefix=f"Slide {idx}"
                    )
        return len(slide_names), chunks_added

    def _ingest_text_file(self, full_path, rel_path, ext):
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        if ext in {".html", ".htm"}:
            content = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", content, flags=re.IGNORECASE)
            content = re.sub(r"<[^>]+>", " ", content)
            content = re.sub(r"[ \t]{2,}", " ", content)
        is_log = (ext == ".log" or "/logs/" in f"/{rel_path.lower()}")
        c_size = 2200 if is_log else 1200
        return self._add_chunks_from_text(rel_path, content, location_prefix="Lines", chunk_size=c_size, overlap=150, is_log=is_log)

    # ---------------- LOAD FULL FOLDER OR ZIP ----------------
    def load_path(self, path):
        self.reset()
        work_root = path

        if os.path.isfile(path) and path.lower().endswith(".zip"):
            tmp_dir = tempfile.mkdtemp(prefix="vision_dataset_")
            self._temp_dirs.append(tmp_dir)
            with zipfile.ZipFile(path, "r") as zf:
                zf.extractall(tmp_dir)
            entries = [e for e in os.listdir(tmp_dir) if not e.startswith("__MACOSX")]
            if len(entries) == 1 and os.path.isdir(os.path.join(tmp_dir, entries[0])):
                work_root = os.path.join(tmp_dir, entries[0])
            else:
                work_root = tmp_dir
            self.dataset_name = os.path.splitext(os.path.basename(path))[0]
        else:
            self.dataset_name = os.path.basename(os.path.normpath(path))

        self.root_path = work_root
        self.logger(f"Scanning dataset: {self.dataset_name}...")

        all_files = []
        for dirpath, dirnames, filenames in os.walk(work_root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in sorted(filenames):
                if fn.startswith(".") or fn == ".DS_Store":
                    continue
                full_p = os.path.join(dirpath, fn)
                rel_p = os.path.relpath(full_p, work_root).replace("\\", "/")
                all_files.append((full_p, rel_p))

        for full_p, rel_p in all_files:
            ext = os.path.splitext(full_p)[1].lower()
            try:
                if ext in {".db", ".sqlite", ".sqlite3"}:
                    tbls = self._ingest_sqlite_db(full_p, rel_p)
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "structured_db", "details": ", ".join(tbls) or "empty db"})
                elif ext == ".sql":
                    tbls = self._ingest_sql_dump(full_p, rel_p)
                    det = f"tables: {', '.join(tbls)}" if tbls else "indexed as SQL text"
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "structured_sql", "details": det})
                elif ext in {".csv", ".tsv"}:
                    tbls = self._ingest_csv_tsv(full_p, rel_p, delimiter="\t" if ext == ".tsv" else ",")
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "structured_table", "details": ", ".join(tbls)})
                elif ext in {".xlsx", ".xls"}:
                    tbls = self._ingest_excel(full_p, rel_p)
                    if tbls:
                        self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "structured_excel", "details": ", ".join(tbls)})
                elif ext == ".parquet":
                    tbls = self._ingest_parquet(full_p, rel_p)
                    if tbls:
                        self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "structured_parquet", "details": ", ".join(tbls)})
                elif ext in {".json", ".jsonl"}:
                    tbls, ch_cnt = self._ingest_json_or_jsonl(full_p, rel_p, is_jsonl=(ext == ".jsonl"))
                    kind = "hybrid_json" if (tbls and ch_cnt) else ("structured_json" if tbls else "unstructured_json")
                    parts = []
                    if tbls:
                        parts.append("tables: " + ", ".join(tbls))
                    if ch_cnt:
                        parts.append(f"{ch_cnt} text chunks")
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": kind, "details": "; ".join(parts) or "parsed"})
                elif ext == ".pdf":
                    pages, ch_cnt = self._ingest_pdf(full_p, rel_p)
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "unstructured_pdf", "details": f"{pages} pages, {ch_cnt} chunks"})
                elif ext == ".docx":
                    ch_cnt = self._ingest_docx(full_p, rel_p)
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "unstructured_docx", "details": f"{ch_cnt} chunks"})
                elif ext == ".pptx":
                    slides, ch_cnt = self._ingest_pptx(full_p, rel_p)
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext, "kind": "unstructured_pptx", "details": f"{slides} slides, {ch_cnt} chunks"})
                elif ext in TEXT_EXTENSIONS or ext == "":
                    ch_cnt = self._ingest_text_file(full_p, rel_p, ext)
                    self.files_manifest.append({"rel_path": rel_p, "ext": ext or ".txt", "kind": "unstructured_text", "details": f"{ch_cnt} chunks"})
                else:
                    self.skipped_files.append(f"{rel_p} (unsupported format: {ext})")
            except Exception as e:
                self.skipped_files.append(f"{rel_p} (error: {e})")

        self._build_bm25_index()
        self.loaded = bool(self.files_manifest)
        self.logger(
            f"Loaded {len(self.files_manifest)} files | {len(self.tables_meta)} SQL tables | {len(self.chunks)} text chunks."
        )
        return self.get_overview_markdown()

    # ---------------- OVERVIEW & LOSSLESS SCHEMA CONTEXT ----------------
    def get_short_status(self):
        if not self.loaded:
            return "No dataset loaded"
        return f"{self.dataset_name} ({len(self.files_manifest)} files | {len(self.tables_meta)} tables | {len(self.chunks)} chunks)"

    def get_overview_markdown(self):
        if not self.loaded:
            return "No dataset is currently loaded. Click **Load Dataset Folder** or **Load Dataset ZIP** in the sidebar."

        lines = [
            f"### Dataset Loaded: {self.dataset_name}",
            f"- **Total Ingested Files:** {len(self.files_manifest)}",
            f"- **Structured SQL Tables Ready:** {len(self.tables_meta)}",
            f"- **Unstructured Indexed Chunks:** {len(self.chunks)}",
        ]

        if self.tables_meta:
            lines.append("\n### Structured Tables (SQLite Analytical Engine)")
            for tbl, info in self.tables_meta.items():
                cols_str = ", ".join(f"{c} ({t})" for c, t in info["columns"][:12])
                if len(info["columns"]) > 12:
                    cols_str += f", ... (+{len(info['columns']) - 12} more)"
                lines.append(f"- **`{tbl}`** ({info['row_count']} rows) — from `{info['source_file']}`")
                lines.append(f"  Columns: {cols_str}")

        unstructured_files = [f for f in self.files_manifest if f["kind"].startswith("unstructured") or f["kind"] == "hybrid_json"]
        if unstructured_files:
            lines.append("\n### Unstructured Documents & Reports")
            for f in unstructured_files[:45]:
                lines.append(f"- **`{f['rel_path']}`** — {f['details']}")
            if len(unstructured_files) > 45:
                lines.append(f"- ...and {len(unstructured_files) - 45} more documents.")

        if self.skipped_files:
            lines.append("\n### Skipped Files")
            for s in self.skipped_files[:15]:
                lines.append(f"- {s}")

        lines.append("\nDataset Q&A Mode is now **ON**. Ask any analytical, cross-document, comparison, or aggregation question directly in the chat box (or run `sql: SELECT ...` to query tables manually).")
        return "\n".join(lines)

    def _build_compact_schema(self):
        """Returns a compact, LOSSLESS schema listing EVERY table and column + value profiles."""
        if not self.tables_meta:
            return "SQLITE TABLES: None."

        lines = ["SQLITE TABLES (exact double-quoted names):"]
        short_type = {"INTEGER": "INT", "REAL": "REAL", "TEXT": "TXT"}
        for tbl, info in self.tables_meta.items():
            profiles = info.get("col_profiles", {})
            col_strs = []
            for c, t in info["columns"][:60]:
                st = short_type.get(t, t)
                prof = profiles.get(c)
                if prof:
                    col_strs.append(f'"{c}" {st}[{prof}]')
                else:
                    col_strs.append(f'"{c}" {st}')
            if len(info["columns"]) > 60:
                col_strs.append(f"...(+{len(info['columns']) - 60} cols)")
            lines.append(f'- "{tbl}" ({info["row_count"]} rows, src="{info["source_file"]}"): ' + ", ".join(col_strs))
        return "\n".join(lines)

    def _build_planner_context(self):
        parts = [f"DATASET NAME: {self.dataset_name}"]
        manifest_lines = [f"- {f['rel_path']} [{f['kind']}]" for f in self.files_manifest[:80]]
        if len(self.files_manifest) > 80:
            manifest_lines.append(f"- ...(+{len(self.files_manifest) - 80} more files)")
        parts.append("REPOSITORY FILES:\n" + "\n".join(manifest_lines))
        parts.append(self._build_compact_schema())
        return "\n\n".join(parts)

    def inspect_table(self, table_name, limit=4):
        """Returns column list + sample rows for a requested table (case-insensitive match)."""
        actual = None
        for k in self.tables_meta:
            if k.lower() == table_name.strip('" ').lower():
                actual = k
                break
        if not actual:
            return f'Table "{table_name}" not found. Available tables: {", ".join(self.tables_meta.keys())}'
        info = self.tables_meta[actual]
        cols = [c for c, _ in info["columns"]]
        res = self.execute_sql(f'SELECT * FROM "{actual}" LIMIT {limit}')
        header = f'INSPECT TABLE "{actual}" (rows={info["row_count"]}, src={info["source_file"]})\nColumns: {", ".join(cols)}'
        if res["ok"] and res["rows"]:
            rows_txt = "\n".join(" | ".join("NULL" if v is None else str(v)[:100] for v in r) for r in res["rows"])
            return f"{header}\nSample Rows:\n{rows_txt}"
        return f"{header}\n(Table is empty)"

    # ---------------- SAFE READ-ONLY SQL EXECUTION ----------------
    @staticmethod
    def _extract_sql_from_llm(text):
        cleaned = re.sub(r"```(?:sql)?", "", text or "", flags=re.IGNORECASE).replace("```", "").strip()
        cleaned = re.sub(r"^(?:SQL|Corrected SQL|Query)\s*:\s*", "", cleaned, flags=re.IGNORECASE).strip()
        # Locate first SELECT or WITH statement if the model added prose before it
        m = re.search(r"\b(WITH|SELECT)\b[\s\S]*", cleaned, flags=re.IGNORECASE)
        if m:
            cleaned = m.group(0).strip()
        # Cut off at first semicolon outside quotes
        out = []
        in_sq, in_dq = False, False
        for ch in cleaned:
            if ch == "'" and not in_dq:
                in_sq = not in_sq
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
            elif ch == ";" and not in_sq and not in_dq:
                break
            out.append(ch)
        return "".join(out).strip()

    @staticmethod
    def _is_safe_select_sql(sql):
        q = sql.strip().rstrip(";").strip()
        if not q:
            return False
        if not re.match(r"^(?:SELECT|WITH)\b", q, flags=re.IGNORECASE):
            return False
        no_strings = re.sub(r"'[^']*'|\"[^\"]*\"", "", q)
        if ";" in no_strings:
            return False
        forbidden = r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE|REPLACE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b"
        if re.search(forbidden, no_strings, flags=re.IGNORECASE):
            return False
        return True

    def execute_sql(self, sql, max_rows=35):
        q = self._extract_sql_from_llm(sql)
        if not self._is_safe_select_sql(q):
            return {"ok": False, "sql": q or sql, "error": "Blocked: only single read-only SELECT/WITH queries are allowed."}
        try:
            with self._db_lock:
                cur = self.conn.cursor()
                cur.execute(q)
                cols = [d[0] for d in cur.description] if cur.description else []
                all_rows = cur.fetchall()
            total_rows = len(all_rows)
            shown_rows = all_rows[:max_rows]
            referenced_tables = [
                tbl for tbl in self.tables_meta
                if re.search(rf'(?:^|[\s,"\'(.]){re.escape(tbl)}(?:$|[\s,"\').;])', q, flags=re.IGNORECASE)
            ]
            referenced_files = sorted({self.tables_meta[t]["source_file"] for t in referenced_tables})
            return {
                "ok": True,
                "sql": q,
                "columns": cols,
                "rows": shown_rows,
                "total_rows": total_rows,
                "truncated": total_rows > max_rows,
                "tables": referenced_tables,
                "source_files": referenced_files,
            }
        except Exception as e:
            return {"ok": False, "sql": q, "error": str(e)}

    def _execute_sql_with_repair(self, sql, compact_schema):
        res = self.execute_sql(sql)
        for attempt in range(2):
            if res["ok"] or "Blocked:" in res.get("error", ""):
                break
            self.logger(f"Repairing SQL (attempt {attempt + 1})...")
            fix_prompt = (
                "Fix this SQLite SELECT query so it runs cleanly against the exact schema below.\n"
                "Return ONLY the corrected SQL SELECT query (no explanations, no markdown).\n\n"
                f"Failed SQL: {res['sql']}\n"
                f"SQLite Error: {res['error']}\n\n"
                f"{compact_schema}"
            )
            fixed_raw = groqinfo.ans(fix_prompt) or ""
            res = self.execute_sql(fixed_raw)
        return res

    @staticmethod
    def _format_sql_result_for_llm(res, compact=False):
        if not res["ok"]:
            return f"SQL FAILED: {res['sql']}\nError: {res['error']}"
        header = " | ".join(str(c) for c in res["columns"])
        limit_rows = 15 if compact else len(res["rows"])
        cell_cap = 110 if compact else 180
        row_lines = [
            " | ".join("NULL" if v is None else str(v)[:cell_cap] for v in r)
            for r in res["rows"][:limit_rows]
        ]
        src_note = ", ".join(res["source_files"]) if res["source_files"] else "SQLite"
        if res["total_rows"] == 0:
            body = "(0 rows returned — NOTE: verify string casing with LOWER(), relax date/quarter filters, or inspect_tables to see actual values)"
        else:
            body = "\n".join(row_lines)
        trunc = f" (showing {len(row_lines)} of {res['total_rows']} rows)" if res["total_rows"] > len(row_lines) else f" ({res['total_rows']} rows)"
        return f"SQL: {res['sql']}\nSource: {src_note}{trunc}\nColumns: {header}\n{body}"

    # ---------------- FAST INVERTED-INDEX BM25 + DIVERSITY ----------------
    def search_chunks(self, query, top_k=6, target_files=None, max_per_file=2):
        if not self.chunks:
            return []
        q_tokens = self._tokenize(query)
        q_lower = query.lower().strip()
        target_set = {t.lower().strip() for t in (target_files or []) if t and t.strip()}

        # Gather candidate chunk IDs using inverted index (10x-50x faster on large datasets)
        candidate_ids = set()
        for term in set(q_tokens):
            for cid in self.inverted_index.get(term, ()):
                candidate_ids.add(cid)

        if target_set and len(candidate_ids) < 30:
            for ch in self.chunks:
                src_l = ch["source_file"].lower()
                if any(t in src_l for t in target_set):
                    candidate_ids.add(ch["id"])

        if not candidate_ids:
            return []

        wants_logs = any(w in q_lower for w in ("log", "error", "acl", "rtmp", "auth", "ip", "audit", "moderation", "latency", "gateway"))
        k1, b = 1.5, 0.75
        scored = []

        for cid in candidate_ids:
            ch = self.chunks[cid]
            score = 0.0
            dl = ch["length"]
            tf_map = ch["tf"]
            for term in q_tokens:
                freq = tf_map.get(term, 0)
                if freq == 0:
                    continue
                idf = self.idf.get(term, 0.0)
                score += idf * (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / self.avg_chunk_len))

            if len(q_lower) >= 4 and q_lower in ch["text_lower"]:
                score += 4.0

            src_lower = ch["source_file"].lower()
            if target_set and any(t in src_lower for t in target_set):
                score += 3.5

            for term in set(q_tokens):
                if len(term) >= 3 and term in src_lower:
                    score += 1.4

            # Slightly dampen noisy machine logs unless query is about logs/audit
            if ch["is_log"] and not wants_logs:
                score *= 0.65

            if score > 0:
                scored.append((score, ch))

        scored.sort(key=lambda x: x[0], reverse=True)

        # Enforce per-file diversity so one small doc cannot crowd out other sources
        selected = []
        per_file_counts = Counter()
        for score, ch in scored:
            sf = ch["source_file"]
            cap = max_per_file + 2 if (target_set and any(t in sf.lower() for t in target_set)) else max_per_file
            if per_file_counts[sf] >= cap:
                continue
            per_file_counts[sf] += 1
            selected.append((score, ch))
            if len(selected) >= top_k:
                break
        return selected

    # ---------------- CROSS-CORPUS EXACT ENTITY GREP ----------------
    def grep_corpus(self, terms, max_chunks_per_term=5, max_sql_rows_per_table=3):
        """
        Searches exact case-insensitive substrings (e.g., IDs like CR-208, PAY-8801,
        EMP-040, names, error codes) across BOTH unstructured chunks AND SQLite tables.
        """
        clean_terms = []
        for t in terms:
            if isinstance(t, str):
                st = t.strip()
                if len(st) >= 3 and st.lower() not in STOPWORDS and st not in clean_terms:
                    clean_terms.append(st)
        clean_terms = clean_terms[:6]

        matched_chunks = {}
        sql_hits = []

        # 1. Exact substring search across all unstructured chunks (with file diversity)
        for term in clean_terms:
            tl = term.lower()
            per_file = Counter()
            hits_for_term = 0
            # Prioritize non-log docs/emails/Slack first, then logs
            ordered_chunks = sorted(self.chunks, key=lambda c: (c["is_log"], c["id"]))
            for ch in ordered_chunks:
                if tl in ch["text_lower"]:
                    sf = ch["source_file"]
                    if per_file[sf] >= 2:
                        continue
                    per_file[sf] += 1
                    matched_chunks[ch["id"]] = (15.0 + matched_chunks.get(ch["id"], (0.0, ch))[0], ch)
                    hits_for_term += 1
                    if hits_for_term >= max_chunks_per_term:
                        break

        # 2. Exact substring search across SQLite tables (for <= 25,000 rows)
        if clean_terms and self.tables_meta:
            for tbl, info in self.tables_meta.items():
                if info["row_count"] == 0 or info["row_count"] > 25000:
                    continue
                text_cols = [c for c, _ in info["columns"][:25]]
                if not text_cols:
                    continue
                for term in clean_terms:
                    like_val = f"%{term.lower()}%"
                    where_clause = " OR ".join(f'LOWER(CAST("{c}" AS TEXT)) LIKE ?' for c in text_cols)
                    params = [like_val] * len(text_cols)
                    try:
                        with self._db_lock:
                            cur = self.conn.cursor()
                            cur.execute(f'SELECT * FROM "{tbl}" WHERE {where_clause} LIMIT {max_sql_rows_per_table}', params)
                            rows = cur.fetchall()
                            cols = [d[0] for d in cur.description] if cur.description else []
                        if rows:
                            sql_hits.append({
                                "table": tbl,
                                "source_file": info["source_file"],
                                "term": term,
                                "columns": cols,
                                "rows": rows,
                            })
                    except Exception:
                        pass

        return matched_chunks, sql_hits

    @staticmethod
    def _extract_json_object(text):
        cleaned = re.sub(r"```(?:json)?", "", text or "", flags=re.IGNORECASE).replace("```", "").strip()
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return {}
        try:
            return json.loads(cleaned[start:end + 1])
        except Exception:
            # Attempt minor cleanup for trailing commas
            snippet = re.sub(r",\s*([}\]])", r"\1", cleaned[start:end + 1])
            try:
                return json.loads(snippet)
            except Exception:
                return {}

    # ---------------- MAIN MULTI-HOP INVESTIGATIVE PIPELINE ----------------
    def answer_question(self, question):
        if not self.loaded:
            return "No dataset is loaded yet. Please click **Load Dataset Folder** or **Load Dataset ZIP** in the sidebar first."

        planner_context = self._build_planner_context()
        compact_schema = self._build_compact_schema()
        history_block = ""
        if self.history:
            hist_lines = [f"Q: {q}\nA: {a}" for q, a in self.history[-3:]]
            history_block = "\nRECENT CONVERSATION CONTEXT:\n" + "\n---\n".join(hist_lines) + "\n"

        all_sql_results = []           # list of sql result dicts
        seen_sql_norm = set()
        chunk_scores = {}              # chunk_id -> [best_score, chunk]
        all_grep_sql_hits = []
        inspected_notes = []
        step_observations = []
        broad_overview = False
        max_rounds = 4

        # -------- ITERATIVE MULTI-HOP INVESTIGATION LOOP --------
        for round_idx in range(1, max_rounds + 1):
            self.logger(f"Investigation step {round_idx}/{max_rounds}...")

            obs_text = "\n\n".join(step_observations[-6:]) if step_observations else "None yet (Round 1)."
            if len(obs_text) > 5500:
                obs_text = obs_text[-5500:]

            investigator_prompt = f"""You are a senior forensic data investigator analyzing a multi-format dataset ("{self.dataset_name}").
Your goal is to gather COMPLETE, VERIFIED evidence from BOTH structured SQLite tables AND unstructured documents/emails/Slack/logs before answering.

OUTPUT ONLY a valid JSON object (no extra text) with this exact schema:
{{
  "sql_queries": ["up to 3 SQLite SELECT/WITH queries using exact double-quoted table & column names"],
  "doc_queries": ["up to 3 targeted keyword phrases to search documents, PDFs, DOCX, emails, Slack, logs"],
  "exact_terms": ["up to 5 exact IDs, names, emails, or codes discovered so far to grep across ALL files and tables"],
  "target_files": ["optional relevant relative filenames from the manifest"],
  "inspect_tables": ["optional up to 2 table names if you need sample rows to verify date/value formats"],
  "broad_overview": false,
  "done": false
}}

INVESTIGATION RULES:
1. Round 1: Query relevant SQL tables AND search relevant policy/report/email/Slack documents in parallel.
2. NEVER hard-filter dates too narrowly on the first try (e.g., Q3 payouts may be disbursed in early October; inspect dates or filter broadly first). Use LOWER() for text comparisons.
3. Follow-up rounds (Rounds 2-4): Whenever you discover IDs, entities, or codes (e.g., creator IDs, payout IDs, employee IDs, usernames, ticket IDs), put them in "exact_terms" AND run follow-up SQL joins (e.g., resolving employee names/roles) to cross-verify across databases, PDFs, emails, and Slack!
4. If a SQL query returned 0 rows, relax its WHERE filter or use "inspect_tables" to check actual values.
5. Set "done": true ONLY when you have concrete evidence answering ALL parts of the question from all relevant sources (or have thoroughly checked all plausible tables & docs).

{planner_context}
{history_block}
USER QUESTION:
{question}

EVIDENCE GATHERED SO FAR (Round {round_idx - 1} completed):
{obs_text}

NEXT ACTION JSON:"""

            raw_plan = groqinfo.ans(investigator_prompt) or ""
            plan = self._extract_json_object(raw_plan)

            if not plan and round_idx == 1:
                plan = {"sql_queries": [], "doc_queries": [question], "exact_terms": [], "done": False}
            elif not plan:
                break

            if plan.get("broad_overview"):
                broad_overview = True

            sql_queries = [q for q in plan.get("sql_queries", []) if isinstance(q, str) and q.strip()][:3]
            doc_queries = [q for q in plan.get("doc_queries", []) if isinstance(q, str) and q.strip()][:3]
            exact_terms = [t for t in plan.get("exact_terms", []) if isinstance(t, str) and t.strip()][:5]
            target_files = [f for f in plan.get("target_files", []) if isinstance(f, str) and f.strip()][:5]
            inspect_tbls = [t for t in plan.get("inspect_tables", []) if isinstance(t, str) and t.strip()][:2]
            is_done = bool(plan.get("done", False))

            if is_done and round_idx > 1 and not (sql_queries or doc_queries or exact_terms or inspect_tbls):
                break

            round_obs = []

            # A. Inspect requested tables
            for tname in inspect_tbls:
                note = self.inspect_table(tname, limit=4)
                inspected_notes.append(note)
                round_obs.append(note)

            # B. Execute SQL queries (with auto-repair)
            if self.tables_meta and sql_queries:
                self.logger(f"Step {round_idx}: Running {len(sql_queries)} SQL query(s)...")
                for sql in sql_queries:
                    norm = re.sub(r"\s+", " ", sql.strip().lower())
                    if norm in seen_sql_norm:
                        continue
                    seen_sql_norm.add(norm)
                    res = self._execute_sql_with_repair(sql, compact_schema)
                    all_sql_results.append(res)
                    round_obs.append(self._format_sql_result_for_llm(res, compact=True))

            # C. Execute BM25 document searches (with per-file diversity)
            if self.chunks and doc_queries:
                self.logger(f"Step {round_idx}: Searching documents/emails/Slack...")
                new_doc_snippets = []
                for dq in doc_queries:
                    for score, ch in self.search_chunks(dq, top_k=5, target_files=target_files, max_per_file=2):
                        cid = ch["id"]
                        prev = chunk_scores.get(cid, (0.0, ch))[0]
                        chunk_scores[cid] = (prev + score, ch)
                        if len(new_doc_snippets) < 4:
                            new_doc_snippets.append(f"[{ch['source_file']} | {ch['location']}] {ch['text'][:380]}")
                if new_doc_snippets:
                    round_obs.append("DOC SEARCH HITS:\n" + "\n".join(new_doc_snippets))

            # D. Execute cross-corpus exact grep (docs + SQL tables)
            if exact_terms:
                self.logger(f"Step {round_idx}: Cross-referencing {', '.join(exact_terms[:3])}...")
                g_chunks, g_sql = self.grep_corpus(exact_terms)
                grep_preview = []
                for cid, (sc, ch) in g_chunks.items():
                    prev = chunk_scores.get(cid, (0.0, ch))[0]
                    chunk_scores[cid] = (prev + sc, ch)
                    if len(grep_preview) < 5:
                        grep_preview.append(f"[{ch['source_file']} | {ch['location']}] {ch['text'][:360]}")
                for hit in g_sql:
                    all_grep_sql_hits.append(hit)
                    row_preview = "; ".join(
                        " | ".join("NULL" if v is None else str(v)[:80] for v in r)
                        for r in hit["rows"][:2]
                    )
                    grep_preview.append(f"[TABLE {hit['table']} ({hit['source_file']}) match '{hit['term']}'] cols=({', '.join(hit['columns'][:10])}): {row_preview}")
                if grep_preview:
                    round_obs.append("EXACT GREP MATCHES:\n" + "\n".join(grep_preview))

            if not round_obs:
                if round_idx == 1 and self.chunks:
                    for sc, ch in self.search_chunks(question, top_k=6, max_per_file=2):
                        chunk_scores[ch["id"]] = (sc, ch)
                break

            step_observations.append(f"--- ROUND {round_idx} ---\n" + "\n\n".join(round_obs))
            if is_done:
                break

        # -------- AUTO CROSS-ENTITY SAFETY NET --------
        # If SQL returned concrete IDs (e.g., CR-208, EMP-040, PAY-8801) that weren't grepped yet, grep them automatically!
        auto_ids = []
        id_pattern = re.compile(r"\b[A-Z]{2,5}-\d{2,6}\b")
        for res in all_sql_results:
            if res["ok"] and res["rows"]:
                for row in res["rows"][:8]:
                    for val in row:
                        if isinstance(val, str):
                            for found_id in id_pattern.findall(val):
                                if found_id not in auto_ids:
                                    auto_ids.append(found_id)
                        if len(auto_ids) >= 5:
                            break
        if auto_ids:
            g_chunks, g_sql = self.grep_corpus(auto_ids, max_chunks_per_term=4, max_sql_rows_per_table=2)
            for cid, (sc, ch) in g_chunks.items():
                prev = chunk_scores.get(cid, (0.0, ch))[0]
                chunk_scores[cid] = (prev + sc, ch)
            for hit in g_sql:
                all_grep_sql_hits.append(hit)

        # Broad overview fallback
        if (broad_overview or not chunk_scores) and self.chunks:
            seen_files = set()
            for ch in self.chunks:
                if ch["source_file"] not in seen_files:
                    seen_files.add(ch["source_file"])
                    chunk_scores[ch["id"]] = (1.0, ch)
                    if len(seen_files) >= 12:
                        break

        # -------- RANK & SELECT DIVERSE EVIDENCE CHUNKS --------
        ranked_chunks = sorted(chunk_scores.values(), key=lambda x: x[0], reverse=True)
        selected_chunks = []
        per_file_final = Counter()
        for _, ch in ranked_chunks:
            sf = ch["source_file"]
            if per_file_final[sf] >= 3:
                continue
            per_file_final[sf] += 1
            selected_chunks.append(ch)
            if len(selected_chunks) >= 14:
                break

        # -------- BUILD FINAL GROUNDED EVIDENCE PACKET --------
        evidence_sections = []

        # Prioritize successful SQL queries with rows first
        good_sql = [r for r in all_sql_results if r["ok"] and r["total_rows"] > 0]
        other_sql = [r for r in all_sql_results if not (r["ok"] and r["total_rows"] > 0)]
        ordered_sql = good_sql + other_sql[:3]

        if ordered_sql:
            sql_blocks = [self._format_sql_result_for_llm(r, compact=False) for r in ordered_sql]
            sql_text = "\n\n".join(sql_blocks)
            if len(sql_text) > 6500:
                sql_text = sql_text[:6500] + "\n...[SQL output truncated]..."
            evidence_sections.append("=== STRUCTURED SQLITE QUERY RESULTS ===\n" + sql_text)

        if all_grep_sql_hits:
            dedup_hits = []
            seen_hit_keys = set()
            for hit in all_grep_sql_hits:
                key = (hit["table"], hit["term"])
                if key in seen_hit_keys:
                    continue
                seen_hit_keys.add(key)
                cols_str = " | ".join(str(c) for c in hit["columns"])
                rows_str = "\n".join(
                    " | ".join("NULL" if v is None else str(v)[:140] for v in r)
                    for r in hit["rows"]
                )
                dedup_hits.append(
                    f'Table "{hit["table"]}" ({hit["source_file"]}) matched "{hit["term"]}":\nColumns: {cols_str}\n{rows_str}'
                )
            grep_sql_text = "\n\n".join(dedup_hits[:10])
            if len(grep_sql_text) > 4000:
                grep_sql_text = grep_sql_text[:4000] + "\n...[additional table grep matches truncated]..."
            evidence_sections.append("=== CROSS-TABLE ENTITY MATCHES ===\n" + grep_sql_text)

        if selected_chunks:
            chunk_blocks = []
            total_chars = 0
            for ch in selected_chunks:
                block = f"[{ch['source_file']} | {ch['location']}]\n{ch['text']}"
                if total_chars + len(block) > 11000:
                    continue
                chunk_blocks.append(block)
                total_chars += len(block)
            if chunk_blocks:
                evidence_sections.append("=== UNSTRUCTURED DOCUMENT / EMAIL / SLACK / LOG EXCERPTS ===\n" + "\n\n".join(chunk_blocks))

        if broad_overview:
            overview_lines = [
                f"- {f['rel_path']} ({f['kind']}): {f['details']}"
                for f in self.files_manifest[:50]
            ]
            evidence_sections.append("=== REPOSITORY INVENTORY ===\n" + "\n".join(overview_lines))

        evidence_packet = "\n\n".join(evidence_sections) if evidence_sections else "No matching records or document excerpts found."

        # -------- FINAL SYNTHESIS WITH STRICT CITATIONS --------
        self.logger("Synthesizing verified cross-source answer...")
        synthesis_prompt = f"""You are a rigorous domain AI analyst answering a user's question strictly from the loaded dataset "{self.dataset_name}".

INSTRUCTIONS:
1. Ground EVERY claim, ID, name, timestamp, and monetary figure strictly in the provided Structured Query Results, Cross-Table Matches, and Unstructured Excerpts. Never invent facts or numbers.
2. Synthesize across ALL corroborating sources (SQLite tables, policy/financial PDFs/DOCX, emails, Slack messages, logs) to give a complete, high-precision answer.
3. Include exact inline citations (e.g., `[database/mwi_enterprise.db | table: payouts]`, `[documents/Q3_2026_Financial_Summary.pdf | Page 2]`, `[emails/emails.json | Record EM-0013]`, `[slack/messages.json | Record SL-0196]`).
4. Present key figures, entities, dates, and supporting evidence clearly using concise bullet points or Markdown tables.
5. Only state information is missing if it truly does not appear anywhere in the provided evidence.
6. Do NOT repeat a giant bibliography at the end—a verified audit trail will be appended automatically.
{history_block}
USER QUESTION:
{question}

VERIFIED DATASET EVIDENCE:
{evidence_packet}

FINAL VERIFIED ANSWER:"""

        answer = (groqinfo.ans(synthesis_prompt) or "Unable to generate a response from the model.").strip()

        # -------- APPEND VERIFIABLE AUDIT & CITATION TRAIL --------
        citation_lines = []
        for res in good_sql:
            src_str = ", ".join(res["source_files"]) if res["source_files"] else "SQLite Engine"
            citation_lines.append(f"- **Structured (`{src_str}`)** — `{res['sql']}` ({res['total_rows']} rows)")

        seen_grep_tbls = set()
        for hit in all_grep_sql_hits:
            key = (hit["source_file"], hit["table"])
            if key not in seen_grep_tbls:
                seen_grep_tbls.add(key)
                citation_lines.append(f"- **Table Match (`{hit['source_file']}`)** — table `{hit['table']}`")

        seen_doc_refs = set()
        for ch in selected_chunks:
            ref = f"{ch['source_file']} | {ch['location']}"
            if ref not in seen_doc_refs:
                seen_doc_refs.add(ref)
                citation_lines.append(f"- **Document (`{ch['source_file']}`)** — {ch['location']}")

        if citation_lines:
            answer += "\n\n### Dataset Sources & Verification\n" + "\n".join(citation_lines[:16])

        short_ans = answer.split("### Dataset Sources")[0].strip()[:400]
        self.history.append((question, short_ans))
        if len(self.history) > 3:
            self.history.pop(0)

        return answer


# ==========================================
# MAIN CUSTOMTKINTER GUI APPLICATION
# ==========================================
class JarvisGUI(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"{AGENT_NAME} — Desktop Assistant")
        self.geometry("1160x740")
        self.minsize(960, 640)

        self.speech = SpeechController()
        self.recognizer = sr.Recognizer()
        self.last_response = ""
        self.dataset_mode = False
        self.dataset_engine = DatasetEngine(logger=self.log_activity)

        self._build_layout()
        self.append_chat(
            AGENT_NAME,
            "System initialized. Type a command, click Listen to speak, use the sidebar tools for Image/PDF analysis, or load a Dataset Folder / ZIP for full multi-hop structured + unstructured analysis.",
        )

    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---------------- LEFT SIDEBAR ----------------
        sidebar = ctk.CTkFrame(self, width=275, corner_radius=0, fg_color="#0F172A")
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_rowconfigure(1, weight=1)
        sidebar.grid_columnconfigure(0, weight=1)

        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.grid(row=0, column=0, sticky="ew")

        ctk.CTkLabel(
            brand_frame,
            text=AGENT_NAME,
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color="#38BDF8",
        ).pack(anchor="w", padx=20, pady=(20, 2))

        ctk.CTkLabel(
            brand_frame,
            text=SUBTITLE,
            font=ctk.CTkFont(size=12),
            text_color="#94A3B8",
        ).pack(anchor="w", padx=20, pady=(0, 10))

        controls = ctk.CTkScrollableFrame(sidebar, fg_color="transparent", corner_radius=0)
        controls.grid(row=1, column=0, sticky="nsew", padx=4)

        # Voice Controls
        ctk.CTkLabel(
            controls,
            text="VOICE CONTROL",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#64748B",
        ).pack(anchor="w", padx=16, pady=(6, 0))

        self.auto_speak_switch = ctk.CTkSwitch(
            controls,
            text="Auto-Speak Replies",
            command=self._toggle_auto_speak,
            progress_color="#38BDF8",
        )
        self.auto_speak_switch.pack(anchor="w", padx=16, pady=(8, 8))

        ctk.CTkButton(
            controls,
            text="Speak Last Answer",
            fg_color="#1E293B",
            hover_color="#334155",
            command=lambda: self.speech.speak(self.last_response, force=True),
        ).pack(fill="x", padx=16, pady=(0, 16))

        # Dataset / Repo Analysis Tools
        ctk.CTkLabel(
            controls,
            text="DATASET / REPO ANALYSIS",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#38BDF8",
        ).pack(anchor="w", padx=16)

        self.dataset_status_label = ctk.CTkLabel(
            controls,
            text="No dataset loaded",
            font=ctk.CTkFont(size=11),
            text_color="#94A3B8",
            wraplength=215,
            justify="left",
        )
        self.dataset_status_label.pack(anchor="w", padx=16, pady=(4, 8))

        self.dataset_mode_switch = ctk.CTkSwitch(
            controls,
            text="Dataset Q&A Mode",
            command=self._toggle_dataset_mode,
            progress_color="#22C55E",
        )
        self.dataset_mode_switch.pack(anchor="w", padx=16, pady=(0, 8))

        ctk.CTkButton(
            controls,
            text="Load Dataset Folder",
            fg_color="#059669",
            hover_color="#047857",
            command=lambda: self._run_in_thread(self.handle_load_dataset_folder),
        ).pack(fill="x", padx=16, pady=(0, 6))

        ctk.CTkButton(
            controls,
            text="Load Dataset ZIP",
            fg_color="#0D9488",
            hover_color="#0F766E",
            command=lambda: self._run_in_thread(self.handle_load_dataset_zip),
        ).pack(fill="x", padx=16, pady=(0, 6))

        ctk.CTkButton(
            controls,
            text="Dataset Overview",
            fg_color="#1E293B",
            hover_color="#334155",
            command=self._show_dataset_overview,
        ).pack(fill="x", padx=16, pady=(0, 16))

        # Multimodal & Quick Tools
        ctk.CTkLabel(
            controls,
            text="MULTIMODAL & TOOLS",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#64748B",
        ).pack(anchor="w", padx=16)

        ctk.CTkButton(
            controls,
            text="Analyze Image",
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=lambda: self._run_in_thread(self.handle_image_analysis),
        ).pack(fill="x", padx=16, pady=(8, 6))

        ctk.CTkButton(
            controls,
            text="Analyze PDF (Max 2)",
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=lambda: self._run_in_thread(self.handle_pdf_analysis),
        ).pack(fill="x", padx=16, pady=(0, 6))

        ctk.CTkButton(
            controls,
            text="Quick News",
            fg_color="#1E293B",
            hover_color="#334155",
            command=self._trigger_news_dialog,
        ).pack(fill="x", padx=16, pady=(0, 6))

        ctk.CTkButton(
            controls,
            text="Music Library",
            fg_color="#1E293B",
            hover_color="#334155",
            command=self._show_music_library,
        ).pack(fill="x", padx=16, pady=(0, 10))

        # Activity Log Panel
        log_container = ctk.CTkFrame(sidebar, fg_color="transparent")
        log_container.grid(row=2, column=0, sticky="ew", pady=(4, 14))

        ctk.CTkLabel(
            log_container,
            text="ACTIVITY LOG",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#64748B",
        ).pack(anchor="w", padx=20)

        self.log_box = ctk.CTkTextbox(
            log_container,
            height=135,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color="#020617",
            text_color="#38BDF8",
        )
        self.log_box.pack(fill="x", padx=20, pady=(6, 0))
        self.log_box.configure(state="disabled")
        self.log_activity("GUI ready.")

        # ---------------- RIGHT MAIN CHAT AREA ----------------
        main_area = ctk.CTkFrame(self, corner_radius=0, fg_color="#0B1120")
        main_area.grid(row=0, column=1, sticky="nsew")
        main_area.grid_rowconfigure(1, weight=1)
        main_area.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(main_area, height=54, corner_radius=0, fg_color="#111827")
        header.grid(row=0, column=0, sticky="ew")

        ctk.CTkLabel(
            header,
            text="Command Workspace",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#E2E8F0",
        ).pack(side="left", padx=20, pady=14)

        self.status_label = ctk.CTkLabel(
            header,
            text="● ONLINE",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#22C55E",
        )
        self.status_label.pack(side="right", padx=20)

        self.chat_display = ctk.CTkTextbox(
            main_area,
            font=ctk.CTkFont(size=14),
            fg_color="#0B1120",
            text_color="#F1F5F9",
            wrap="word",
        )
        self.chat_display.grid(row=1, column=0, sticky="nsew", padx=20, pady=16)
        self.chat_display.configure(state="disabled")
        self._setup_chat_styles()

        input_bar = ctk.CTkFrame(main_area, fg_color="#111827", corner_radius=12)
        input_bar.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 20))
        input_bar.grid_columnconfigure(0, weight=1)

        self.cmd_entry = ctk.CTkEntry(
            input_bar,
            placeholder_text="Ask about loaded dataset, run 'sql: SELECT ...', or type any command ('open...', 'news...', 'make a file...')...",
            height=44,
            font=ctk.CTkFont(size=13),
            border_width=0,
            fg_color="#1E293B",
        )
        self.cmd_entry.grid(row=0, column=0, sticky="ew", padx=(12, 8), pady=10)
        self.cmd_entry.bind("<Return>", lambda e: self._on_send_clicked())

        self.listen_btn = ctk.CTkButton(
            input_bar,
            text="Listen",
            width=90,
            height=44,
            fg_color="#1E293B",
            hover_color="#334155",
            command=self._on_listen_clicked,
        )
        self.listen_btn.grid(row=0, column=1, padx=4, pady=10)

        self.send_btn = ctk.CTkButton(
            input_bar,
            text="Send",
            width=95,
            height=44,
            fg_color="#0284C7",
            hover_color="#0369A1",
            font=ctk.CTkFont(weight="bold"),
            command=self._on_send_clicked,
        )
        self.send_btn.grid(row=0, column=2, padx=(4, 12), pady=10)

    # ---------------- THREAD-SAFE UI HELPERS ----------------
    def _setup_chat_styles(self):
        tb = self.chat_display._textbox
        tb.tag_config("sender_ai", font=("Segoe UI", 13, "bold"), foreground="#38BDF8", spacing1=10, spacing3=4)
        tb.tag_config("sender_user", font=("Segoe UI", 13, "bold"), foreground="#34D399", spacing1=10, spacing3=4)
        tb.tag_config("body", font=("Segoe UI", 14), foreground="#E2E8F0", spacing1=2, spacing3=4, lmargin1=8, lmargin2=8)
        tb.tag_config("bold", font=("Segoe UI", 14, "bold"), foreground="#FFFFFF", spacing1=2, spacing3=4)
        tb.tag_config("heading", font=("Segoe UI", 16, "bold"), foreground="#38BDF8", spacing1=10, spacing3=4, lmargin1=8)
        tb.tag_config("bullet", font=("Segoe UI", 14), foreground="#E2E8F0", spacing1=2, spacing3=3, lmargin1=22, lmargin2=36)
        tb.tag_config("bullet_mark", font=("Segoe UI", 14, "bold"), foreground="#38BDF8")
        tb.tag_config("inline_code", font=("Consolas", 13), foreground="#FBBF24", background="#1E293B")
        tb.tag_config("code_header", font=("Consolas", 11, "bold"), foreground="#94A3B8", background="#020617", lmargin1=16, spacing1=6)
        tb.tag_config("code_block", font=("Consolas", 13), foreground="#38BDF8", background="#020617", lmargin1=16, lmargin2=16, rmargin=16)
        tb.tag_config("table_row", font=("Consolas", 12), foreground="#E2E8F0", background="#0F172A", lmargin1=16, lmargin2=16, spacing1=2, spacing3=2)
        tb.tag_config("quote", font=("Segoe UI", 13, "italic"), foreground="#94A3B8", lmargin1=22, lmargin2=22, spacing1=3, spacing3=3)
        tb.tag_config("divider", font=("Segoe UI", 10), foreground="#1E293B", spacing1=8, spacing3=8)

    def _insert_inline_formatted(self, tb, text, base_tag="body"):
        tokens = re.split(r"(\*\*.*?\*\*|`[^`]+`)", text)
        for token in tokens:
            if not token:
                continue
            if token.startswith("**") and token.endswith("**") and len(token) > 4:
                tb.insert("end", token[2:-2], ("bold", base_tag))
            elif token.startswith("`") and token.endswith("`") and len(token) > 2:
                tb.insert("end", f" {token[1:-1]} ", ("inline_code",))
            else:
                tb.insert("end", token, (base_tag,))

    def append_chat(self, sender, message):
        def _update():
            tb = self.chat_display._textbox
            self.chat_display.configure(state="normal")

            cleaned = re.sub(r"<br\s*/?>", "\n", message.strip())
            cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

            sender_tag = "sender_user" if sender.startswith("You") else "sender_ai"
            tb.insert("end", f"\n{sender}\n", (sender_tag,))

            segments = re.split(r"(```[\s\S]*?```)", cleaned)
            for seg in segments:
                if not seg:
                    continue
                if seg.startswith("```") and seg.endswith("```"):
                    lines = seg[3:-3].splitlines()
                    lang = lines[0].strip().upper() if (lines and lines[0].strip().isalpha()) else "CODE"
                    code_body = "\n".join(lines[1:] if lang != "CODE" else lines).strip("\n")
                    tb.insert("end", f"  {lang}\n", ("code_header",))
                    tb.insert("end", f"{code_body}\n\n", ("code_block",))
                    continue

                for line in seg.splitlines():
                    stripped = line.strip()
                    if not stripped:
                        tb.insert("end", "\n", ("body",))
                        continue
                    if re.match(r"^[-*_]{3,}$", stripped):
                        tb.insert("end", "──────────────────────────────────────────────────\n", ("divider",))
                        continue
                    if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
                        tb.insert("end", f" {stripped} \n", ("table_row",))
                        continue
                    heading_match = re.match(r"^#{1,4}\s+(.*)", stripped)
                    if heading_match:
                        clean_heading = heading_match.group(1).replace("**", "")
                        tb.insert("end", f"{clean_heading}\n", ("heading",))
                        continue
                    bullet_match = re.match(r"^[-*•]\s+(.*)", stripped)
                    if bullet_match:
                        tb.insert("end", "  •  ", ("bullet_mark",))
                        self._insert_inline_formatted(tb, bullet_match.group(1), base_tag="bullet")
                        tb.insert("end", "\n", ("bullet",))
                        continue
                    num_match = re.match(r"^(\d+\.)\s+(.*)", stripped)
                    if num_match:
                        tb.insert("end", f"  {num_match.group(1)} ", ("bullet_mark",))
                        self._insert_inline_formatted(tb, num_match.group(2), base_tag="bullet")
                        tb.insert("end", "\n", ("bullet",))
                        continue
                    if stripped.startswith(">"):
                        quote_text = stripped.lstrip(">").strip().replace("**", "")
                        tb.insert("end", f"❝ {quote_text}\n", ("quote",))
                        continue
                    self._insert_inline_formatted(tb, stripped, base_tag="body")
                    tb.insert("end", "\n", ("body",))

            tb.insert("end", "────────────────────────────────────────────────────────\n", ("divider",))
            self.chat_display.see("end")
            self.chat_display.configure(state="disabled")

        self.after(0, _update)

    def log_activity(self, text):
        def _update():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"> {text}\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.after(0, _update)

    def set_status(self, text, color="#22C55E"):
        self.after(0, lambda: self.status_label.configure(text=text, text_color=color))

    def _run_in_thread(self, target, *args):
        threading.Thread(target=target, args=args, daemon=True).start()

    def _toggle_auto_speak(self):
        self.speech.auto_speak = bool(self.auto_speak_switch.get())
        self.log_activity(f"Auto-Speak {'ON' if self.speech.auto_speak else 'OFF'}.")

    def _toggle_dataset_mode(self):
        self.dataset_mode = bool(self.dataset_mode_switch.get())
        if self.dataset_mode and not self.dataset_engine.loaded:
            self.append_chat(AGENT_NAME, "No dataset loaded yet. Click **Load Dataset Folder** or **Load Dataset ZIP** first.")
            self.dataset_mode = False
            self.after(0, self.dataset_mode_switch.deselect)
            return
        self.log_activity(f"Dataset Q&A Mode {'ON' if self.dataset_mode else 'OFF'}.")

    # ---------------- DATASET HANDLERS ----------------
    def _finish_dataset_load(self, path):
        self.set_status("● LOADING DATASET...", "#F59E0B")
        try:
            overview = self.dataset_engine.load_path(path)
            self.dataset_mode = self.dataset_engine.loaded
            status_txt = self.dataset_engine.get_short_status()
            self.after(0, lambda: self.dataset_status_label.configure(text=status_txt, text_color="#34D399"))
            if self.dataset_mode:
                self.after(0, self.dataset_mode_switch.select)
            self.last_response = overview
            self.append_chat(AGENT_NAME, overview)
        except Exception as e:
            self.log_activity(f"Dataset load error: {e}")
            self.append_chat(AGENT_NAME, f"Failed to load dataset: `{e}`")
        finally:
            self.set_status("● ONLINE", "#22C55E")

    def handle_load_dataset_folder(self):
        path = filedialog.askdirectory(title="Select Dataset / Repository Folder")
        if path:
            self._finish_dataset_load(path)

    def handle_load_dataset_zip(self):
        path = filedialog.askopenfilename(
            title="Select Dataset ZIP Archive",
            filetypes=[("ZIP Archives", "*.zip"), ("All Files", "*.*")],
        )
        if path:
            self._finish_dataset_load(path)

    def _show_dataset_overview(self):
        overview = self.dataset_engine.get_overview_markdown()
        self.last_response = overview
        self.append_chat(AGENT_NAME, overview)

    # ---------------- MULTIMODAL & QUICK TOOLS ----------------
    def handle_image_analysis(self):
        file_path = filedialog.askopenfilename(
            title="Select Image to Analyze",
            filetypes=[("Image Files", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All Files", "*.*")],
        )
        if not file_path:
            return
        dialog = ctk.CTkInputDialog(text="What would you like to ask about this image?", title="Image Question")
        question = dialog.get_input() or "Describe this image in detail."
        self.append_chat("You", f"[Image: {os.path.basename(file_path)}] {question}")
        self.set_status("● ANALYZING IMAGE...", "#F59E0B")
        try:
            if hasattr(groqinfo, "analyze_image"):
                reply = groqinfo.analyze_image(file_path, question)
            elif hasattr(groqinfo, "vision"):
                reply = groqinfo.vision(file_path, question)
            else:
                with open(file_path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("utf-8")
                mime = mimetypes.guess_type(file_path)[0] or "image/jpeg"
                reply = groqinfo.ans(f"Image provided ({mime}, {len(b64)} base64 chars). Question: {question}")
            self.last_response = reply
            self.append_chat(AGENT_NAME, reply)
            self.speech.speak(reply)
        except Exception as e:
            self.append_chat(AGENT_NAME, f"Image analysis error: `{e}`")
        finally:
            self.set_status("● ONLINE", "#22C55E")

    def handle_pdf_analysis(self):
        file_paths = filedialog.askopenfilenames(
            title="Select up to 2 PDF Files",
            filetypes=[("PDF Files", "*.pdf")],
        )
        if not file_paths:
            return
        selected = list(file_paths)[:2]
        dialog = ctk.CTkInputDialog(text="What would you like to ask about the PDF(s)?", title="PDF Question")
        question = dialog.get_input() or "Summarize the key findings and highlights."
        names = ", ".join(os.path.basename(p) for p in selected)
        self.append_chat("You", f"[PDF: {names}] {question}")
        self.set_status("● READING PDF...", "#F59E0B")
        try:
            extracted_blocks = []
            for path in selected:
                doc = pymupdf.open(path)
                try:
                    pages_text = []
                    for i, page in enumerate(doc, start=1):
                        txt = page.get_text("text").strip()
                        if txt:
                            pages_text.append(f"[Page {i}]\n{txt}")
                    extracted_blocks.append(f"=== {os.path.basename(path)} ===\n" + "\n\n".join(pages_text))
                finally:
                    doc.close()
            combined = "\n\n".join(extracted_blocks)[:14000]
            prompt = f"Answer the question strictly using the PDF content below with page citations.\n\nQUESTION: {question}\n\nPDF CONTENT:\n{combined}"
            reply = groqinfo.ans(prompt)
            self.last_response = reply
            self.append_chat(AGENT_NAME, reply)
            self.speech.speak(reply)
        except Exception as e:
            self.append_chat(AGENT_NAME, f"PDF analysis error: `{e}`")
        finally:
            self.set_status("● ONLINE", "#22C55E")

    def _trigger_news_dialog(self):
        dialog = ctk.CTkInputDialog(text="Enter news topic (e.g., India, technology, sports):", title="Quick News")
        topic = (dialog.get_input() or "").strip()
        if topic:
            self._run_in_thread(self._fetch_news, topic)

    def _fetch_news(self, topic):
        self.append_chat("You", f"News: {topic}")
        self.set_status("● FETCHING NEWS...", "#F59E0B")
        try:
            url = f"https://newsapi.org/v2/everything?q={requests.utils.quote(topic)}&sortBy=publishedAt&pageSize=5&apiKey={NEWS_API_KEY}"
            resp = requests.get(url, timeout=10).json()
            articles = resp.get("articles", [])[:5]
            if not articles:
                reply = f"No recent news articles found for **{topic}**."
            else:
                lines = [f"### Latest News: {topic}"]
                for a in articles:
                    title = a.get("title", "Untitled")
                    src = (a.get("source") or {}).get("name", "News")
                    lines.append(f"- **{title}** — *{src}*")
                reply = "\n".join(lines)
            self.last_response = reply
            self.append_chat(AGENT_NAME, reply)
            self.speech.speak(reply)
        except Exception as e:
            self.append_chat(AGENT_NAME, f"News fetch failed: `{e}`")
        finally:
            self.set_status("● ONLINE", "#22C55E")

    def _show_music_library(self):
        tracks = getattr(musiclibrary, "music", {})
        if not tracks:
            self.append_chat(AGENT_NAME, "Music library is empty.")
            return
        lines = ["### Music Library"] + [f"- **{k}**" for k in tracks.keys()]
        self.append_chat(AGENT_NAME, "\n".join(lines))

    # ---------------- VOICE & COMMAND ROUTING ----------------
    def _on_listen_clicked(self):
        self._run_in_thread(self._listen_voice)

    def _listen_voice(self):
        self.set_status("● LISTENING...", "#F59E0B")
        self.log_activity("Listening via microphone...")
        try:
            with sr.Microphone() as source:
                self.recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = self.recognizer.listen(source, timeout=6, phrase_time_limit=12)
            text = self.recognizer.recognize_google(audio)
            self.log_activity(f"Heard: {text}")
            self.after(0, lambda: self._submit_text(text))
        except Exception as e:
            self.log_activity(f"Voice error: {e}")
        finally:
            self.set_status("● ONLINE", "#22C55E")

    def _on_send_clicked(self):
        text = self.cmd_entry.get().strip()
        if not text:
            return
        self.cmd_entry.delete(0, "end")
        self._submit_text(text)

    def _submit_text(self, text):
        self.append_chat("You", text)
        self._run_in_thread(self.process_command, text)

    def process_command(self, cmd):
        self.set_status("● THINKING...", "#38BDF8")
        try:
            low = cmd.lower().strip()

            # Direct manual SQL query mode
            if low.startswith("sql:"):
                if not self.dataset_engine.loaded:
                    reply = "Load a dataset first before running `sql:` queries."
                else:
                    res = self.dataset_engine.execute_sql(cmd[4:].strip())
                    reply = "```text\n" + self.dataset_engine._format_sql_result_for_llm(res) + "\n```"
                self.last_response = reply
                self.append_chat(AGENT_NAME, reply)
                return

            # Dataset Q&A mode
            if self.dataset_mode and self.dataset_engine.loaded:
                reply = self.dataset_engine.answer_question(cmd)
                self.last_response = reply
                self.append_chat(AGENT_NAME, reply)
                self.speech.speak(reply)
                return

            # Music playback
            if low.startswith("play "):
                song = low.replace("play ", "", 1).strip()
                tracks = getattr(musiclibrary, "music", {})
                if song in tracks:
                    open_browser(tracks[song])
                    reply = f"Playing **{song}**."
                    self.last_response = reply
                    self.append_chat(AGENT_NAME, reply)
                    return

            # URL opening
            if low.startswith("open "):
                url = urlconstruction.construct_url(cmd) if hasattr(urlconstruction, "construct_url") else None
                if url:
                    open_browser(url)
                    reply = f"Opened `{url}`."
                    self.last_response = reply
                    self.append_chat(AGENT_NAME, reply)
                    return

            # News shortcut
            if low.startswith("news "):
                self._fetch_news(cmd[5:].strip())
                return

            # General web-grounded Q&A via Groq
            sources = fetch_web_sources(cmd, max_results=3)
            if sources:
                ctx = "\n".join(f"- [{s['publisher']}] {s['title']}: {s['snippet']}" for s in sources)
                prompt = f"Answer clearly and concisely using these live snippets where helpful.\n\nSOURCES:\n{ctx}\n\nQUESTION: {cmd}"
            else:
                prompt = cmd
            reply = groqinfo.ans(prompt)
            self.last_response = reply
            self.append_chat(AGENT_NAME, reply)
            self.speech.speak(reply)
        except Exception as e:
            self.log_activity(f"Error: {e}")
            self.append_chat(AGENT_NAME, f"An error occurred: `{e}`")
        finally:
            self.set_status("● ONLINE", "#22C55E")


if __name__ == "__main__":
    app = JarvisGUI()
    app.mainloop()