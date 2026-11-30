# NammaVoice

A Tamil-first Chennai civic complaint **local demo**, with **Wispr Flow Pro desktop dictation** and **no LLM**. Complaints stay in the local database. No submissions are made to government departments.

## What works

- Mobile-first Next.js UI with a warm cream/teal visual theme, illustrated voice welcome panel, category icons, large Tamil controls, conversation history, editable text input, quick replies, review and explicit confirmation. Citizen and staff screens share the same visual language, keyboard focus indicators and reduced-motion support; no remote fonts or image services are required.
- FastAPI and a deterministic LangGraph conversation: category, locality, street, landmark, duration, urgency, review, registration.
- Rules for Tamil, English and common Tanglish phrases; ambiguous categories and unknown locations require clarification.
- Local SQLite persistence by default, with PostgreSQL support through SQLAlchemy/psycopg.
- Duplicate warnings for the same category, supported locality and normalized street among unresolved complaints. No automatic merging; no disclosure of another citizen's reference.
- Retry-safe confirmation, unique reference numbers, reference/access-code tracking, and same-browser voice/text status requests.
- A prominent **புதிய புகார் / New conversation** button starts again with the Tamil welcome, empty chat history and an empty draft, while keeping registered complaints available for tracking.
- Staff dashboard with no password, for easy demo access: filters, search, assignee, status transitions and citizen-visible audit notes.
- Local neural Tamil speech through Meta's MMS-TTS model, running on the laptop CPU without a cloud TTS service. Hear reply, automatic reading, and Stop use real generated WAV audio.

## Requirements

- Python 3.12+ and Node.js 20.9+ (Node 22+ recommended).
- Wispr Flow desktop app, signed in to your existing Pro account.
- A browser with JavaScript and localStorage enabled.
- A modern browser with Web Audio enabled and working speakers/headphones; no Windows Tamil voice installation is needed.
- Internet for initial dependencies/model downloads, and sufficient RAM/disk for CPU PyTorch and the roughly 145 MB Tamil model. Speech generation is offline afterward. The model license is **CC-BY-NC-4.0**, not a blanket commercial-use license.

## Run with Docker

Install Docker Desktop and start it. From this folder, run:

```powershell
docker compose up --build
```

Open <http://localhost:3000>. The staff dashboard is at <http://localhost:3000/staff>. The first build downloads the dependencies and Tamil speech model and can take some time. No `.env` file is required. The database is stored in the `nammavoice-data` Docker volume, separately from any existing local installation.

Stop with `docker compose down`; the data volume is retained. The API is private to the containers, but port 3000 is published on all host interfaces. Because the staff dashboard has no password, anyone who can reach port 3000 can view all complaints and change their status. Restrict access to trusted users: this remains a local demo and is not hardened for public deployment.

## Run on Windows

Open two terminals. Use `npm.cmd` rather than `npm` if PowerShell blocks `npm.ps1`.

The existing Python environment used during development is in `..\.venv`. To create one if needed, from this folder:

```powershell
py -3.12 -m venv ..\.venv
```

For the smaller **CPU-only Windows** PyTorch installation, install it before the other requirements:

```powershell
& '..\.venv\Scripts\python.exe' -m pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu
& '..\.venv\Scripts\python.exe' -m pip install -r .\backend\requirements.txt
& '..\.venv\Scripts\python.exe' .\backend\setup_speech.py
```

The one-time setup downloads the pinned neural model and verifies real Tamil synthesis. Model weights stay outside this project, under `%LOCALAPPDATA%\NammaVoice\models` on Windows, so they are not added to GitHub or the project folder. On systems without `LOCALAPPDATA`, the cache is under `~/.cache/NammaVoice/models`.

### Terminal 1: API

From this folder:

```powershell
Set-Location .\backend
& '..\..\.venv\Scripts\python.exe' -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Alternatively, run `.\start-backend.ps1` if your organization's script policy permits it. Do not change your execution policy just for this project.

### Terminal 2: frontend

From this folder:

```powershell
Set-Location .\frontend
npm.cmd ci
npm.cmd run dev
```

Open <http://127.0.0.1:3000>. API health: <http://127.0.0.1:8000/api/health>. Interactive API documentation: <http://127.0.0.1:8000/docs>.

When running without Docker, both servers deliberately bind only to loopback. A phone cannot connect to your laptop's `127.0.0.1`. The responsive UI can be tested using browser device emulation. This is **not** a public, multi-device deployment.

### Staff access

Open <http://127.0.0.1:3000/staff>. No password is required, so anyone who can open the app can view all complaints and update their status. This is intended for the demo only.

### PostgreSQL (optional)

Create a database in your existing PostgreSQL server and set an environment variable before launching the API:

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/nammavoice'
```

Tables are created at startup. SQLite data is not automatically migrated. PostgreSQL support uses the same SQLAlchemy models but needs testing against your installed PostgreSQL instance; the automated local tests use SQLite.

## Using Wispr Flow Pro

1. Open Wispr Flow on the same laptop.
2. Select **Tamil** explicitly in Wispr's language settings.
3. Open NammaVoice and click the response text area (or the large **Wispr input** button).
4. Activate **your configured Wispr desktop shortcut** and dictate.
5. Finish dictation; review/correct the inserted text and press Send.
6. Answer guided questions using Wispr, typing or the large quick-reply buttons.
7. Review the complete summary. Choose **ஆம்** to save, or **இல்லை** to discard and re-enter the details.
8. Save the reference and access code. Use the tracking tab later, or dictate `status` / `புகார் நிலை` in the same browser session.

The large Wispr button **focuses the input only**. A website cannot programmatically activate the Pro desktop dictation shortcut. This app does not pretend to capture or stream audio. Wispr Pro does not supply an embedded STT/TTS API through this integration, and its MCP connector is not used.

Wispr manages audio capture, transcription and its own noise handling. The app receives **text only**, not speech confidence, VAD events or raw audio. Therefore it cannot independently measure recording quality, guarantee accent recognition, provide interruption-aware duplex conversation, or reliably distinguish an incorrectly transcribed but plausible sentence. Always review the transcript. Unrecognized text triggers clarification rather than inferred complaint details.

## Tamil speech output

Click **பதிலைக் கேள்** to read the latest assistant reply. Enable **தானாக வாசி** to hear that reply and automatically read subsequent replies. **நிறுத்து** stops playback, including a pending audio request. Turning off automatic reading also stops audio. Loading and playing indicators show the actual playback state.

The authenticated `POST /api/speech` endpoint generates 16 kHz, 16-bit mono WAV audio on the laptop using [Meta's Tamil MMS-TTS checkpoint](https://huggingface.co/facebook/mms-tts-tam), a roughly 36-million-parameter VITS neural speech model. It replaces the previous eSpeak output. The browser plays the returned audio using Web Audio; no cloud TTS, browser-installed voice, GPU, API key or conversational LLM is required.

The model is pinned to revision `e9cf59dae34f0f51e3b1842876a658e4516f9fe4`. Runtime inference loads local **safetensors** weights only, does not download files or run remote model code, and disables Hugging Face telemetry. No complaint text is sent to Hugging Face, and no generated audio files are saved. The setup command alone downloads public model files.

The voice has one pretrained speaker, not voice cloning or studio-quality expressive speech. Assess Tamil pronunciation and naturalness with target users before presenting it as human-like. The Tamil model cannot naturally speak arbitrary English: the app names/common duration words are rendered in Tamil, while other Latin words and reference/access-code letters are spelled out using Tamil letter names. Digits are spoken individually, including digits the raw model vocabulary would otherwise omit. Displayed/stored complaint text is unchanged. Prefer Tamil-script addresses for smoother speech.

Long replies are split into bounded chunks with short pauses, and CPU inference is serialized with two compute threads to limit peak memory/CPU usage. Speech requests allow up to two minutes, with cancellation still available. Unsupported alphabetic characters or missing/corrupt model data produce an explicit error, not silent omissions or a fallback robotic voice.

To reduce response lag, API startup now prepares the Tamil model, welcome and standard guided questions **in the background**. The webpage and complaint APIs remain available during this preparation; a voice request made before preparation finishes can still wait. Before a screen recording, allow startup preparation to finish.

Generated replies are reused from an **8 MB, least-recently-used in-memory WAV cache**. This includes personalized replies: their text/audio stays only in this API process's cache until evicted or restarted, with no additional audio files on disk. Cached audio does not wait behind another request's synthesis. New personalized summaries and registration messages still need CPU generation the first time, so they are not guaranteed instant. Before this change, the development laptop took about 50 seconds for cold initialization and 7-11 seconds for a repeated two-sentence reply. Timing depends on hardware, text length and whether audio is already prepared.

After preparation, a browser check received the same cached two-sentence reply in **160 ms**, versus **10.8 seconds** before caching. A standard automatic reply started native audio playback about **1.4 seconds after the actual Send click**, including the chat request. These are local measurements, not guarantees for uncached replies or other hardware.

Authentication releases its database transaction before inference, so speech generation does not block a new conversation or complaint update.

**Attribution and license:** Tamil MMS-TTS is by Meta AI / Vineel Pratap et al.; see [Scaling Speech Technology to 1,000+ Languages](https://arxiv.org/abs/2305.13516) and the [model card](https://huggingface.co/facebook/mms-tts-tam). Its **CC-BY-NC-4.0** license restricts commercial use. Retain attribution and review the license and hackathon terms before redistribution, commercial deployment or monetization.

After updating an existing installation, from the backend folder:

```powershell
& '..\..\.venv\Scripts\python.exe' -m pip install -r requirements.txt
& '..\..\.venv\Scripts\python.exe' setup_speech.py
```

Restart the API. If running the production frontend (`npm.cmd run start`), stop it, run `npm.cmd run build`, and start it again. Refresh the browser.

If playback fails, an explicit error is shown and automatic reading switches off. Correct the problem and click **பதிலைக் கேள்** to retry. Check the backend, completed model setup, available RAM, site sound permissions, device output selection and volume. Re-run setup to repair an incomplete model download. Stopping a request discards any late response so canceled audio cannot start unexpectedly; CPU work already running may finish in the background, but its result will not play.

Speech output is offline after dependency installation and the one-time model download. **Wispr speech input still uses Wispr's service**, so the entire speech pipeline is not offline.

## Demo script

1. Dictate `Enga area-la moonu naala thanni varala`.
2. Choose `Adyar` / `அடையாறு`.
3. Enter `First Main Road`.
4. Enter `Public library`.
5. The duration `moonu naala` was extracted; choose normal urgency.
6. Hear/read the summary and confirm explicitly.
7. In the staff dashboard, move the complaint to `in_progress` with an update, then `resolved`.
8. Return to the citizen tracking tab and refresh the complaint status.

Click **புதிய புகார் / New conversation** above the conversation/tracking tabs (or the button in the draft card) to start fresh. If you have messages or unsent text, confirm before clearing them. The current conversation history, draft, unsent input and displayed tracking credentials are cleared; active speech is stopped. You return to the Tamil welcome and the first complaint step. Registered complaints remain available in the tracking tab, under the same browser session, and the fresh state persists after a reload. Save any reference/access code before resetting. This is not a full database erasure: retry receipts and registered complaints are retained. Choosing edit at review restarts the draft within the existing conversation.

## Routing and location limits

The directory covers nine selected Chennai localities; it is not a complete Chennai GIS directory. Tambaram is explicitly outside this demo's Chennai-city scope. Streets and landmarks are citizen-provided, **not geocoded or independently validated**. Locality selection narrows the demo service area; it does not prove a real address.

Routing is indicative: drinking water and sewerage to CMWSSB; waste, municipal roads and streetlights to the relevant Greater Chennai Corporation function. Storm-water drains versus sewers, and road ownership, need staff verification. No ward, officer contact or guaranteed jurisdiction is invented.

Official reference portals for manual verification:

- [Greater Chennai Corporation](https://chennaicorporation.gov.in/)
- [Chennai Metropolitan Water Supply and Sewerage Board](https://cmwssb.tn.gov.in/)

These are reference links, not live integrations. There is no RAG service, online government lookup, official complaint API, external LLM or LangSmith tracing.

## Privacy and operating limits

- No name, Aadhaar or phone number is required. Avoid personal information in free text.
- Conversation transcripts, complaints, confirmation receipts and audit history are stored unencrypted in the local database. Protect the laptop and backups. Access codes are hashed for lookup, but the original confirmation is present in the owner's conversation/receipt.
- A random bearer token in browser localStorage restores the same conversation after reload. Clearing browser data loses that session; reference plus access code still allows tracking.
- Other citizens cannot list your complaints from the citizen app. Exact reference and access code are required for cross-session tracking. Do not share them. However, the password-free staff dashboard shows all complaints to anyone who opens it.
- Wispr processes dictation under its own service/privacy settings. This is not a fully offline speech pipeline.
- Do not bind these services publicly: no production identity system, rate limiting, retention automation, database migrations, or production hosting hardening is included.
- SQLite uses serialized transactions for retry-safe registration. Use one API worker for the local demo. PostgreSQL uses row locking.
- This is a rule-based prototype: limited phrase vocabulary, no guaranteed dialect understanding, no autonomous government action. Emergency callers should contact **112**, not wait for this app.

## Validation

From the backend folder:

```powershell
& '..\..\.venv\Scripts\python.exe' -m pytest -q
```

From the frontend folder:

```powershell
npm.cmd run build
npm.cmd run typecheck
```

Tests cover Tamil/Tanglish intent rules, extracted duration, missing/uncertain details, jurisdiction rejection, repeat handling, cancellation, explicit confirmation, concurrent retries, duplicate privacy, tracking permissions, persistence across app recreation and audited staff status transitions.

### Verified on this laptop

- Backend tests cover complaint behavior, fresh-conversation persistence with registered complaints preserved, actual non-silent neural Tamil WAV generation with outbound HTTP blocked, identifier/digit preprocessing, bounded chunking, missing-model setup guidance, input/authentication validation, explicit synthesis failures, and concurrent speech isolation. The production frontend build and TypeScript check are also part of local validation.
- Browser-tested guided registration with explicit confirmation, staff status changes and audit history, and cross-session reference/access-code tracking.
- Checked 390px mobile layout, desktop layout, Wispr-button input focus, and conversation recovery after browser reload.
- The browser exposes only English device voices; speech output now uses local neural MMS-TTS instead. Actual Wispr desktop audio dictation and speaker/headphone volume still require a manual device check.
- Browser-tested real WAV decoding and native Web Audio playback from Hear reply and automatic reading of new replies. Verified Stop, cancellation when automatic reading is unchecked, visible synthesis errors, and recovery by retrying.
- Latency tests cover cache reuse, byte-budget eviction, failed/oversized synthesis not being cached, ready audio bypassing concurrent slow synthesis, and startup preparation of standard questions. Browser checks preserve the original citizen conversation.
