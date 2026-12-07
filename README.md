# FYP Event Tree Risk Assessment

This project automates the quantitative Event Tree Analysis (ETA) workflow
described in Chapter 11 of Crowl and Louvar's *Chemical Process Safety*.

- Ollama extracts a scenario into strict JSON.
- The deterministic calculator validates the data and performs all arithmetic.
- Every branch retains its probability, frequency, outcome, and reached/skipped
  safety functions. Branch conditions can bypass functions that do not apply.
- Extracted PFDs, the initiating frequency, and unsafe branch rules can be
  edited before calculation. Unresolved extraction uncertainties block it.

Run:

```bash
python3 -m fyp_eta.cli validate-textbook
.venv/bin/uvicorn backend.app:app --reload --port 8000
```

The Chapter 11 references are shown in the Textbook validation panel. They are
not sent to Ollama as prompts. The panel identifies when an expected value is
derived from exercise inputs rather than printed as a worked answer.

## React frontend and backend

The presentation interface now lives in `frontend/` and the local API lives in
`backend/`. The existing Python event-tree engine and Ollama adapter remain the
source of truth; Streamlit is retained separately as the earlier prototype.

Start the API from the FYP root:

```bash
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app:app --reload --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

The backend also exposes `GET /api/validation` for the deterministic textbook
reference checks. The extraction accepts natural-language scenario questions;
it reads explicit probability-of-failure-on-demand values such as decimals,
percentages, and “1 out of 100” statements, while keeping ambiguous text for
human review.
