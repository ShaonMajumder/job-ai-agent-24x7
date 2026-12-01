# 24/7 Government Job Circular Agent

An autonomous, 100% locally hosted background AI agent that continuously polls filtered government job circular feeds, classifies and extracts structured details using a local `llamafile` LLM server, deduplicates and tracks circulars in SQLite, serves a live local monitoring dashboard, and generates scheduled Markdown digests so job seekers never miss new openings or approaching deadlines.

![24/7 Government Job Circular Agent Live Dashboard](SS-2026-12-01_10-09.png)

* **Project Directory:** `E:\localAI\agents\gov-job-circular-agent`
* **Local LLM Runtime:** `E:\localAI\llm\llamafile-0.10.5.exe`
* **Active Model:** `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` (`E:\localAI\llm\Qwen3-4B-Instruct-2507-Q4_K_M.gguf`)
* **Alternative Lightweight Model:** `Qwen3.5-2B-Q4_K_M.gguf` (`E:\localAI\llm\Qwen3.5-2B-Q4_K_M.gguf`)
* **LLM Endpoint:** `http://127.0.0.1:8080/v1`
* **Local Web Dashboard:** `http://127.0.0.1:8050`
* **Dashboard Screenshot:** `SS-2026-12-01_10-09.png`
* **Last Updated:** December 1, 2026 (12:46 PM +06)

---

## Why This Project Matters (For Recruiters, Engineering Leaders & Investors)

Most LLM demos wrap a cloud API call inside a chat interface that requires manual prompting, incurs recurring token costs, and sends user data externally. This system demonstrates **production-grade agentic systems engineering** designed for continuous 24/7 operation on consumer/local hardware:

* **Zero Per-Token Cloud Cost & Local Data Privacy:** Runs inference locally on `127.0.0.1:8080` via `llamafile` using quantized GGUF models (`Qwen3-4B-Instruct-2507-Q4_K_M.gguf` and `Qwen3.5-2B-Q4_K_M.gguf`), with SQLite state (`data/circulars.db`), Markdown digests (`data/digests/`), and runtime logs (`logs/agent.log`) stored locally on disk.
* **Deterministic State Before Probabilistic Inference:** Deduplicates incoming URLs in SQLite first (`circulars` and `circular_sources`) so already-seen circulars never trigger redundant LLM calls, while still recording multi-feed matches.
* **Fault-Tolerant Polling & Schema-Validated Extraction:** Combines polite request headers, retries/backoff, and jitter in HTTP fetching with schema-validated structured JSON output (`Pydantic`) and real-time operational observability via a live web dashboard and log stream.
* **Commercial & Productization Potential:** The same architecture—continuous feed/source monitoring, deduplication, local/hybrid LLM classification & structured extraction, scheduled digest delivery, and live operational telemetry—transfers directly to tender/procurement monitoring, regulatory/compliance alerts, grant/scholarship tracking, and vertical job-intelligence SaaS or B2B workflows.

---

## Built By: Shaon Majumder

**Senior Software Engineer (8.8 yrs industrial experience; 18.8 yrs coding since 2008; 5 yrs robotics startup founder)** specializing in scalable APIs/microservices for 200M+ users, AI agent architectures, forward-deployed engineering, and high-throughput systems.

* **Education:** MSc in Computer Science (Jahangirnagar University, 2023–2024) | BSc in Mechatronics Engineering, Robotics (World University of Bangladesh, 2016–2022)
* **Experience & Engineering Highlights:**
  * **Sr. SWE (Forward Deployed & Tech Lead), Spectrum IT Solutions Limited (Apr 2026 – Oct 2026):** Led architectural refactoring of a nationwide e-revenue platform from a legacy monolith into modular microservices, directed data digitization across 10 municipal tax zones, and partnered on-site with government stakeholders.
  * **Sr Software Engineer (L5), Cyber Squad Inc. (Feb 2026 – Mar 2026):** Built scalable backend systems, APIs, and databases with NestJS.
  * **Developer, PenOS (Nov 2025 – Jan 2026):** Architected PenOS-RT kernel subsystems and CAD/physics simulators, scaling control-loop capacity from 500 Hz to 1600+ Hz (>3x throughput) under microsecond jitter bounds.
  * **Engineering Manager, ClarioScope AI (Jun 2025 – Oct 2025):** Architected a HIPAA-compliant AI medical diagnostics platform, SMART on FHIR EHR integrations, and an in-house Model Context Protocol (MCP) server powering workflow-automating AI agents; delivered 3 MVPs in 4 months and reduced diagnostic bias/error rates (~20% accuracy gain).
  * **Software Engineer, Portonics Limited (Mar 2024 – Apr 2025):** Optimized high-traffic Laravel systems serving 200M+ users through 10x traffic spikes, cut API latency by 40%, built device-aware auth with Redis session revocation, and contributed to fintech/gaming workflows.
  * **Executive Software Engineer, BYSL (Oct 2021 – Feb 2024):** Engineered 89% route-history-map accuracy for logistics/transport, built QR attendance with geo/fingerprint/encryption validation, and designed warehouse & garment production workflows.
  * **Full Stack Developer, Global Pay Ltd. (Dec 2020 – Feb 2021):** Architected an ML YOLOv3 async video tagging system for an HLS live streaming app (improving search discoverability by 99%) and provisioned complete server infrastructure for global availability.
  * **Technical Project Manager, Eragon R&D GmbH (May 2018 – Jul 2018):** Directed technical planning, architecture decisions, R&D, component sourcing, documentation, and budgeting for IoT prototypes, and built a smart home IoT system with a real-time dashboard and automation.
  * **Data Analyst, Machine Learning Intern, Rokomari.com (Feb 2018 – Mar 2020):** Automated business workflows via Python (saving 89% manual effort), designed large-scale scraping systems with auto-recovery, and performed statistical analysis and reporting for product decisions.
  * **Robotics Software Developer & Founder, Robist.com (Jan 2015 – Feb 2018):** Founded a robotics startup delivering IoT automation, smart home automation, UAV drones, and industrial prototypes across 50+ client hardware-software projects, while training 200+ students and supervising research projects.
  * **Founder, Shaon Robotics (Feb 2013 – Jan 2015):** Built competitive robots to secure funding and won 2nd place at National Robotics Festival 2014 (NRF14) with a multi-mode robot.
* **Connect & Portfolio:**
  * **Email:** `smazoomder@gmail.com` | **Phone:** `+8801832540116`
  * **Portfolio:** [shaonresume.netlify.app](https://shaonresume.netlify.app)
  * **GitHub:** [github.com/ShaonMajumder](https://github.com/ShaonMajumder)
  * **LinkedIn:** [linkedin.com/in/shaonmajumder](https://linkedin.com/in/shaonmajumder)
  * **Medium (50+ articles):** [medium.com/@shaonmajumder](https://medium.com/@shaonmajumder)

---

## Primary Target Feeds

The agent monitors the following `bdgovtjob.net` filtered views (active deadlines published within the last 24 hours):

1. **Masters Pass:** `https://bdgovtjob.net/?edu=masters-pass&deadline=active_deadline&published=24_hours`
2. **BSc Engineering:** `https://bdgovtjob.net/?edu=bsc-engineering&deadline=active_deadline&published=24_hours`
3. **Bachelors Degree Pass:** `https://bdgovtjob.net/?edu=bachelors-degree-pass&deadline=active_deadline&published=24_hours`
4. **Diploma Pass:** `https://bdgovtjob.net/?edu=diploma-pass&deadline=active_deadline&published=24_hours`

---

## How It Works (vs. a Chatbox)

Instead of waiting for manual prompts in a chat loop, the agent separates **deterministic state/polling** from **LLM extraction/summarization**:

1. **Heartbeat & Polling Loop:** A background daemon ticks on a regular interval (for example, every 60 seconds overall, with polite per-feed polling intervals such as every 10–15 minutes per URL).
2. **Deduplication First (Zero Wasted LLM Calls):** Newly fetched circular links/items are checked against a local SQLite database (`circulars.db`). If no unseen circulars are found, the LLM is **not** invoked.
3. **Structured Extraction (`llamafile`):** For each unseen circular, the agent calls your local OpenAI-compatible `llamafile` endpoint (`http://127.0.0.1:8080/v1`) to extract key fields (organization/ministry, post/role highlights, education match, application channel/link, deadline, and a concise summary) and tags which education feed(s) matched.
4. **Scheduled Digest Delivery:** On a configured schedule (such as `09:00` and `20:00` daily), the agent bundles undigested circulars (and optionally highlights circulars closing soon) into a clean digest output (Markdown report, console/log summary, or optional notification hook) and marks items as digested.

> **Verification Note:** Listing/aggregator pages can lag behind official notices or summarize details found in circular images/PDFs. Always verify final eligibility criteria, fees, and application deadlines on the official circular or portal (such as Teletalk AllJobs where applicable) before applying.

---

## Model Strategy (`Qwen3-4B-Instruct-2507-Q4_K_M.gguf` & `Qwen3.5-2B-Q4_K_M.gguf`)

For continuous 24/7 polling and scheduled digest generation, this setup uses Unsloth's quantized `.gguf` builds stored locally in `E:\localAI\llm`:

* **Primary / Higher-Accuracy Extractor (`Qwen3-4B-Instruct-2507-Q4_K_M.gguf`):**
  * **Source:** [unsloth/Qwen3-4B-Instruct-2507-GGUF — Qwen3-4B-Instruct-2507-Q4_K_M.gguf](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf)
  * **Local Path:** `E:\localAI\llm\Qwen3-4B-Instruct-2507-Q4_K_M.gguf`
  * **Role:** Best when circulars have dense text, multiple posts/grades, mixed qualification requirements, or nuanced eligibility notes, and when formatting structured fields or rich scheduled digests.
* **Fast / Lightweight Poller (`Qwen3.5-2B-Q4_K_M.gguf`):**
  * **Source:** [unsloth/Qwen3.5-2B-GGUF — Qwen3.5-2B-Q4_K_M.gguf](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/Qwen3.5-2B-Q4_K_M.gguf)
  * **Local Path:** `E:\localAI\llm\Qwen3.5-2B-Q4_K_M.gguf`
  * **Role:** Best when you want ultra-fast turnaround, smaller memory footprint, and low latency during frequent background runs or lighter extraction/triage passes.
* **Practical Routing Options:**
  * **Single-model default:** Pick `Qwen3.5-2B-Q4_K_M.gguf` for speed and light resource use, or `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` for stronger structured extraction accuracy.
  * **Two-tier workflow:** Use `Qwen3.5-2B-Q4_K_M.gguf` for routine classification/triage on incoming circulars and `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` for detailed field extraction or digest synthesis (either by swapping `-m` for scheduled runs or running a second server instance on a separate port).
* **Compatibility Check:** Verify that your server binary (`llamafile-0.10.5.exe` or a newer `llama.cpp` server build on `http://127.0.0.1:8080/v1`) loads your chosen `.gguf` file cleanly before starting the 24/7 loop.

---

## Local Setup & Prerequisites

### 1. Local LLM Runtime (`E:\localAI\llm`)
This project is designed around your local `llamafile` setup in `E:\localAI\llm`:
* Runtime: `E:\localAI\llm\llamafile-0.10.5.exe`
* Models directory: `E:\localAI\llm\`
  * `E:\localAI\llm\Qwen3-4B-Instruct-2507-Q4_K_M.gguf` ([Hugging Face](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf))
  * `E:\localAI\llm\Qwen3.5-2B-Q4_K_M.gguf` ([Hugging Face](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/Qwen3.5-2B-Q4_K_M.gguf))

Start `llamafile` in server mode (example using `Qwen3.5-2B-Q4_K_M.gguf` or swap in `Qwen3-4B-Instruct-2507-Q4_K_M.gguf`):

```bat
E:\localAI\llm\llamafile-0.10.5.exe -m E:\localAI\llm\Qwen3.5-2B-Q4_K_M.gguf --server --host 127.0.0.1 --port 8080 -ngl 999 --nobrowser
```

Confirm the local server responds at `http://127.0.0.1:8080/v1/models`.

### 2. Python Environment
Create the project folder at `E:\localAI\agents\gov-job-circular-agent` and install dependencies:

```bash
mkdir E:\localAI\agents\gov-job-circular-agent
cd E:\localAI\agents\gov-job-circular-agent
python -m venv .venv
.venv\Scripts\activate
pip install requests beautifulsoup4 openai schedule pydantic
```

---

## Current Project Structure

```text
E:\localAI\agents\gov-job-circular-agent\
├── config.py              # Target bdgovtjob.net URLs, poll intervals, digest schedule, LLM endpoint
├── db.py                  # SQLite schema & helpers (circulars, circular_sources, digest_runs)
├── fetcher.py             # Resilient HTTP client (retry/backoff/jitter) & HTML candidate parser
├── extractor.py           # OpenAI-compatible client for LLM classification & structured extraction
├── notifier.py            # Scheduled Markdown digest generator & status updater (pending -> sent)
├── job_circular_daemon.py              # 24/7 background loop running polling + scheduled digest jobs
├── dashboard.py           # Local live web dashboard on http://127.0.0.1:8050
├── run_24x7.bat           # Orchestrates start_llamafile.bat, dashboard.bat, and continue_daemon.bat
├── start_llamafile.bat    # Starts local llamafile server on 127.0.0.1:8080
├── dashboard.bat          # Launches the local web dashboard
├── fresh-start.bat        # Stops daemon, resets DB/digests/logs cleanly, and starts fresh
├── continue_daemon.bat    # Stops any duplicate daemon and resumes from existing DB/logs/digests
├── SS-2026-12-01_10-09.png# Live local dashboard screenshot captured during active run
├── data/
│   ├── circulars.db       # SQLite state database (created automatically)
│   └── digests/           # Generated local Markdown digest files (*.md)
├── logs/
│   └── agent.log          # Live runtime, HTTP, parse, LLM, and digest logs
└── README.md
```

---

## SQLite State Model (`data/circulars.db`)

* **`circulars`**: Stores unique circular `url` (or canonical ID), `title`, `organization`, `roles_summary`, `deadline_text`, `apply_info`, `one_line_summary`, `first_seen_at`, `digest_status` (`pending` | `sent`), and `sent_at`.
* **`circular_sources`**: Maps `circular_url` to each matched education query (`masters-pass`, `bsc-engineering`, `bachelors-degree-pass`, `diploma-pass`) so you can see every category a circular appeared under.
* **`digest_runs`**: Records when scheduled digests were generated and how many items were included.

---

## Running & Monitoring on Windows

1. **One-command full stack startup:** Run `run_24x7.bat` to launch `start_llamafile.bat` and `dashboard.bat` in background/minimized windows, wait 8 seconds for initialization, and hand off to `continue_daemon.bat`.
2. **Individual component control:**
   * Run `start_llamafile.bat` alone if you only want the local LLM server on `127.0.0.1:8080`.
   * Use `continue_daemon.bat` to stop any duplicate daemon and resume from existing `data\circulars.db`, `data\digests`, and `logs\agent.log`.
   * Use `fresh-start.bat` when you want a clean database, digest, and log reset before a fresh run.
3. **Monitor live in browser:** Run `dashboard.bat` (or let `run_24x7.bat` launch it) and open `http://127.0.0.1:8050` (as shown in `SS-2026-12-01_10-09.png`) to inspect circulars, filter by status/feed/keyword, check the **24/7 Agent Live** badge, and watch the live agent log stream.

---

## Configuration Checklist

Before starting the daemon for 24/7 operation, configure:
* **Model selection:** Choose `Qwen3.5-2B-Q4_K_M.gguf` ([Hugging Face](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/Qwen3.5-2B-Q4_K_M.gguf)) for faster/lighter runs, `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` ([Hugging Face](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf)) for higher extraction fidelity, or a two-tier setup across both.
* **Per-feed polling interval:** e.g., check each of the 4 `bdgovtjob.net` URLs every `15` minutes (staggered) inside the daemon loop rather than hammering the server every second.
* **Request politeness:** Include a clear `User-Agent`, reasonable request timeout, retry/backoff on transient HTTP errors, and a short delay between requests.
* **Digest schedule:** Set your preferred digest times (e.g., `09:00` and `20:00` local time) and output destination (Markdown file in `data/digests/`, desktop/webhook/bot alert).
* **Personal filters (optional):** Filter or highlight specific keywords (such as ministries, banks, engineering disciplines, or districts) during digest formatting.

---

## Running as a 24/7 Background Task on Windows

1. Test `run_24x7.bat` (or `python job_circular_daemon.py` interactively) first and inspect `logs/agent.log` and `data/digests/` to confirm new circulars are extracted and deduplicated cleanly.
2. Run continuously in the background via `run_24x7.bat` or **Windows Task Scheduler** (configured to start at logon or boot and restart on failure), keeping the `llamafile` server, dashboard, and daemon running together.

---

## Step Status Log

### Step 1 — Model & Runtime Preparation (`[DONE]`)

* **What was done:** Confirmed `llamafile-0.10.5.exe`, `Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, and `Qwen3.5-2B-Q4_K_M.gguf` are available for `E:\localAI\llm` from [unsloth/Qwen3-4B-Instruct-2507-GGUF](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf) and [unsloth/Qwen3.5-2B-GGUF](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/Qwen3.5-2B-Q4_K_M.gguf).
* **How verified:** Inspected the `E:\localAI\llm` directory in Windows File Explorer (`llamafile-0.10.5.exe` and `Qwen3-4B-Instruct-2507-Q4_K_M.gguf`).
* **Copy/paste verification command (PowerShell):**

```powershell
Get-ChildItem "E:\localAI\llm\llamafile-0.10.5.exe", "E:\localAI\llm\Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "E:\localAI\llm\Qwen3.5-2B-Q4_K_M.gguf"
```

---

### Step 2 — Launcher Script & Server Startup (`[DONE]`)

* **What was done:** Created `start_llamafile.bat` (`cd /d` into the LLM directory, `-t 4 -c 4096` on `127.0.0.1:8080`), switched back to `E:\localAI\agents\gov-job-circular-agent`, and verified `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` responds at `http://127.0.0.1:8080/v1/models` (with `Qwen3.5-2B-Q4_K_M.gguf` ready to swap in when desired).
* **Copy/paste verification command (PowerShell):**

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8080/v1/models"
```

---

### Step 3 — Project Folder & Virtual Environment (`[DONE]`)

* **What was done:** Created `E:\localAI\agents\gov-job-circular-agent` and `.venv`, bypassed PowerShell script execution policy for the active process (`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`), activated `.\.venv\Scripts\Activate.ps1`, installed `requests`, `beautifulsoup4`, `openai`, `schedule`, and `pydantic`, and created `data\digests` and `logs`.
* **Copy/paste setup commands (PowerShell):**

```powershell
Set-Location -Path "E:\localAI\agents\gov-job-circular-agent"
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
pip install requests beautifulsoup4 openai schedule pydantic
mkdir data\digests, logs
```

---

### Step 4 — Core Agent Modules, LLM Filtering & Live Tracing (`[DONE]`)

* **What was done:** Built and iteratively refined `config.py`, `db.py`, `fetcher.py`, `extractor.py`, `notifier.py`, and `job_circular_daemon.py` to poll `bdgovtjob.net` feeds with jittered delays, retry/backoff, and candidate scoping; use the LLM to classify circulars vs. non-circular/private/garments posts and extract structured details; track `pending` vs. `sent` items in SQLite; write local Markdown digests in `data\digests`; and log every HTTP, parse, LLM, and DB/digest step in real time.

---

### Step 5 — Live Local Dashboard & Batch Controls (`[DONE]`)

* **What was done:** Created `dashboard.py` (served locally at `http://127.0.0.1:8050`, captured in `SS-2026-12-01_10-09.png`) with live circular cards, search/status/feed filters, a dynamic **24/7 Agent Live** / standby / offline status badge, local hosting metadata, and a top-right auto-scrolling live log stream. Added `dashboard.bat`, `fresh-start.bat`, and `continue_daemon.bat` for clean local management.

---

### Step 6 — 24/7 Background Execution (`[DONE]`)

* **What was done:** Implemented `run_24x7.bat` with step-by-step progress `echo` messages so the user has clear visibility during startup: switches to `E:\localAI\agents\gov-job-circular-agent`, launches `start_llamafile.bat` in a minimized `LlamafileServer` window and `dashboard.bat` in a minimized `CircularDashboard` window, waits 8 seconds for server initialization, and hands off to `continue_daemon.bat` to resume the background daemon without losing existing state.
* **Copy/paste creation command (PowerShell):**

```powershell
@'
@echo off
setlocal

set "PROJECT_DIR=E:\localAI\agents\gov-job-circular-agent"

echo [1/4] Switching to project directory: %PROJECT_DIR%
cd /d "%PROJECT_DIR%" || (
    echo [ERROR] Failed to switch to %PROJECT_DIR%
    pause
    exit /b 1
)

echo [2/4] Starting llamafile server via start_llamafile.bat...
start "LlamafileServer" /min cmd /c "call .\start_llamafile.bat"

echo [3/4] Starting local web dashboard via dashboard.bat...
start "CircularDashboard" /min cmd /c "call .\dashboard.bat"

timeout /t 8 /nobreak >nul

echo [4/4] Continuing daemon via continue_daemon.bat...
call .\continue_daemon.bat
endlocal
'@ | Set-Content -Path "E:\localAI\agents\gov-job-circular-agent\run_24x7.bat" -Encoding ascii
```