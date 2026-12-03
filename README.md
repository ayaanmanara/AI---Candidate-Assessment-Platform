# GitHub Candidate Assessment Platform

A full-stack candidate assessment application that analyzes a candidate's public GitHub repositories and presents repository-level code quality metrics to an interviewer.

> Final Year Project

## Features

### Assessment backend
- Fetches public GitHub profile, contribution, and repository metadata through the GitHub GraphQL API.
- Lets an interviewer select repositories for assessment (maximum of 3).
- Shallow-clones selected repositories and cleans up temporary clones after analysis.
- Runs static analysis on Python, JavaScript, JSX, TypeScript, and TSX source files.
- Reports code metrics, complexity, code smells, potential secrets, test detection, and static scores.
- Runs assessments as FastAPI background tasks and exposes status/report endpoints.
- Generates repository-oriented interview questions with Gemini.
- Accepts an optional job description, extracts technical requirements with Gemini, and compares them against indexed repository text with file/line evidence.

### AI and RAG components
- Extracts technical skills from a job description with Gemini.
- Safely ingests supported repository text files, skips common secret/config and generated directories, and creates source-line-aware chunks.
- Embeds chunks with Gemini Embeddings and retrieves relevant code using an in-memory FAISS index.
- Generates evidence-grounded repository answers with Gemini. Source paths and line ranges in returned citations come from retrieved chunk metadata.

**Integration status:** Repository RAG is connected to the assessment pipeline. Each successfully cloned repository is chunked and indexed before temporary clone cleanup; the completed assessment exposes a repository-question endpoint that retrieves code and returns evidence-backed answers with file/line citations. Indexes are held in process memory and are lost when the backend restarts. Job-description matching is also integrated: Gemini extracts explicit technical requirements, and a deterministic matcher checks for those skill names in indexed repository text, returning a weighted match percentage and source locations. This is a code-evidence signal, not proof of proficiency.

## Tech stack

- **Backend:** Python 3.10+, FastAPI, Uvicorn
- **AI:** Google Gemini API (google-genai)
- **Retrieval:** FAISS and NumPy
- **Static analysis:** Python AST and Tree-sitter
- **GitHub data:** GitHub GraphQL API, HTTPX
- **Frontend:** React 19 and Vite

## Project structure

```text
.
├── app/
│   ├── api/                 # FastAPI routes
│   ├── services/            # GitHub, cloning, analysis, scoring, and RAG services
│   ├── ai_service.py        # Gemini client
│   ├── question_generator.py
│   └── main.py              # FastAPI entry point
├── frontend/                # React + Vite application
├── tests/                   # Backend unit tests
├── requirements-rag.txt     # Optional RAG dependencies
└── README.md
```

## Getting started

### 1. Prerequisites

Install Python 3.10+, Node.js and npm, Git, a GitHub personal access token, and a Gemini API key.

### 2. Clone the feature branch

```bash
git clone --branch feature/ai-job-description-matching https://github.com/ayaanmanara/AI---Candidate-Assessment-Platform.git
cd AI---Candidate-Assessment-Platform
```

If you already cloned the repository:

```bash
git checkout feature/ai-job-description-matching
git pull origin feature/ai-job-description-matching
```

### 3. Create and activate a Python environment

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
```

### 4. Install backend dependencies

There is currently no base requirements.txt committed on this branch, so install the backend packages directly:

```bash
python -m pip install --upgrade pip
pip install fastapi "uvicorn[standard]" httpx python-dotenv google-genai tree-sitter tree-sitter-javascript tree-sitter-typescript pytest
```

Install the additional dependencies used by RAG retrieval:

```bash
pip install -r requirements-rag.txt
```

FAISS installation depends on a compatible Python version and platform wheel.

### 5. Configure environment variables

Create a file named .env in the repository root:

```dotenv
GITHUB_TOKEN=your_github_personal_access_token
GEMINI_API_KEY=your_gemini_api_key
```

Replace the placeholders with your own keys. Do not commit .env or share keys in screenshots/logs. The backend reads these variables when initializing GitHub and Gemini services.

### 6. Start the backend

From the repository root, with the virtual environment activated:

```bash
uvicorn app.main:app --reload
```

Backend: http://127.0.0.1:8000

Interactive API docs: http://127.0.0.1:8000/docs

Health check: http://127.0.0.1:8000/

### 7. Start the frontend

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite prints the frontend URL (usually http://localhost:5173). Keep the backend running in the first terminal. The current frontend calls http://127.0.0.1:8000.

## How to test locally

### A. Run automated backend tests

From the repository root with the Python environment activated:

```bash
pytest tests/ -v
```

Run only the RAG tests:

```bash
pytest tests/test_rag_ingestion.py tests/test_rag_retriever.py tests/test_rag_answerer.py -v
```

The RAG retrieval, answerer, index-manager, and repository-question endpoint tests mock embedding/index and Gemini generation behavior. They should not make live Gemini requests. Real credentials and the optional FAISS dependencies are required to build live repository indexes.

### B. Check the backend

Open http://127.0.0.1:8000/ or run:

```bash
curl http://127.0.0.1:8000/
```

Expected response:

```json
{"status":"running","service":"GitHub Candidate Assessment Backend"}
```

### C. Try the API

1. Open http://127.0.0.1:8000/docs.
2. Try GET /api/v1/test-gemini to check Gemini connectivity.
3. Try GET /api/v1/repositories/{username} with a public GitHub username.
4. Use POST /api/v1/analyze to start an assessment. Example request:

```json
{
  "github_username": "octocat",
  "selected_repositories": ["Spoon-Knife"],
  "job_description": "Looking for experience with JavaScript, APIs, and testing."
}
```

Use a repository actually returned by the repositories endpoint for your chosen username. The example above is illustrative.

The analyze endpoint returns a task_id. Poll GET /api/v1/status/{task_id} until the status is COMPLETED or FAILED, then fetch GET /api/v1/report/{task_id}.

After the assessment is COMPLETED, ask a question about one of the repositories included in the report:

```json
{
  "task_id": "task-id-from-the-analyze-response",
  "repository": "Spoon-Knife",
  "question": "How does this project handle authentication?"
}
```

Send this body to POST /api/v1/repository-question. The response contains an answer, an `insufficient_context` flag, and source file paths with inclusive line ranges.

The API also includes POST /api/v1/generate-questions for generating interview questions and POST /api/v1/repository-question for asking evidence-grounded questions about a selected repository in a completed assessment. Example repository-question request:

### D. Run frontend checks

From the frontend directory:

```bash
npm run lint
npm run build
```

Then open the Vite URL and use the UI to enter a public GitHub username, select repositories, and start an assessment.

### Notes

- Repository cloning requires Git and network access to GitHub.
- Assessments use public repositories and can take time depending on repository size and API/model response times.
- The GitHub token and Gemini API key must be valid.
- Repository RAG indexes are process-local and are lost on backend restart; a multi-worker or production deployment should move index metadata/storage to a shared persistent service.
- If FAISS/Gemini indexing fails for a repository, the static assessment still completes and the report exposes its `rag_status`.
- Job-description matching is optional. Without a job description, the report returns job_match.status = "not_provided".
- The current skill matcher checks for explicit skill-name mentions in indexed repository text; it does not yet assess depth of implementation or prove candidate proficiency.

## Current API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | / | Backend health check |
| GET | /api/v1/test-gemini | Test Gemini connectivity |
| GET | /api/v1/test-question-generator | Test interview question generation |
| GET | /api/v1/repositories/{username} | Fetch candidate profile and eligible repositories |
| POST | /api/v1/analyze | Start a background assessment |
| GET | /api/v1/status/{task_id} | Check assessment status |
| GET | /api/v1/report/{task_id} | Retrieve a completed report |
| POST | /api/v1/generate-questions | Generate interview questions for a repository |
| POST | /api/v1/repository-question | Ask a question about retrieved repository code |

## License

No license file is currently included.
