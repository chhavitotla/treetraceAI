# Backend API

Run from the FYP root:

```bash
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app:app --reload --port 8000
```

The API keeps Ollama extraction and deterministic calculations away from the
presentation layer. The React app receives human-readable result objects and
never needs to display the internal JSON representation.
