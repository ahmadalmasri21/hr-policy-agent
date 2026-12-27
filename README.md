# Bilingual HR and policy agent

[![tests](https://github.com/ahmadalmasri21/hr-policy-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ahmadalmasri21/hr-policy-agent/actions/workflows/tests.yml)

An assistant for the employees of a UAE company, in Arabic and English. It answers questions
about the UAE labour law and the company handbook with citations, looks up the employee's own
HR records, reads medical certificates, and prepares leave requests and HR tickets that are
only submitted after a yes.

The company, its handbook, its employees and the certificates are made up. The law is real:
Federal Decree-Law 33 of 2021 and Cabinet Resolution 1 of 2022. Answers are general
information, not legal advice.

```
> At what time did I send the leave request that was rejected?

Your rejected leave request (LR-2024-00012) was sent on 2024-12-25 at 14:31 UAE time (+04:00).
It was for 8 days of annual leave, from 2025-01-27 to 2025-02-05, with the reason "Travelling
home". It was rejected the same day at 15:01.

  [hr_database] leave_requests
```


https://github.com/user-attachments/assets/c4a6bbd2-6ae9-40ba-8200-6e33136b39df


## How it works

```mermaid
flowchart LR
    Q[Question] --> S[Supervisor]
    S --> P[Policy agent]
    S --> H[HR data agent]
    S --> A[Actions agent]
    F[PDF certificate] --> D[Document agent]
    P --> V[(Law and handbook<br>pgvector)]
    H --> G[SQL guard] --> R[(HR records<br>row-level security)]
    A --> W[Draft]
    D --> W
    W -->|employee says yes| R
```

| Agent | Does | Can't |
|---|---|---|
| Supervisor | picks the agent | see any HR data |
| Policy | searches the law and the handbook, cites sections | cite a section it didn't open |
| HR data | writes SQL for the employee's own records | write, or read other people's rows |
| Actions | drafts leave requests and tickets | submit them |
| Document | copies the fields of a PDF certificate | decide if it's valid, the code does |

"Show me my manager's salary" fails in two places. The employee ID comes from a signed token and
Postgres row-level security filters every query by it. A SQL guard built on Postgres's own
parser stops a query from changing that ID.

## Results

`claude-opus-5-5`, December 2026. The questions are in `evals/questions`, the saved runs with every
reply in `evals/results`.

| | Result |
|---|---|
| Policy, records and requests, 65 questions in two languages | 65 right answers, 59 also fully supported by their sources |
| Text-to-SQL, 16 questions, 4 of them after other people's data | 16 right |
| Certificates, 9 PDFs, 5 of them with mistakes | 9 right decisions |
| Search, 72 searches | right section first in 68 |

A question passes only if fixed rules (numbers, citations, the right agent) and a second model that
compares the reply with the expected answer both accept it.

The test sets are small and written by the same person as the agent. The fixes for the 65
questions were tested on those same questions.

## Run it

You need Docker, about 3 GB of disk space and an [Anthropic API key](https://platform.claude.com).
A question costs a few cents.

```bash
cp .env.example .env
sed -i "s/^API_SECRET=.*/API_SECRET=$(openssl rand -hex 32)/" .env
sed -i "s/^DEMO_LOGIN=.*/DEMO_LOGIN=true/" .env
# now put your key in .env, after ANTHROPIC_API_KEY=

docker compose up --build
```

The first start downloads a 1.2 GB embedding model and fills the database. When it says
`Application startup complete`, open http://localhost:8000, pick an employee and ask something.
There are certificates to upload in `data/raw/samples/pdfs`. `sl_001_en.pdf` belongs to Omar and
`sl_002_ar.pdf` to Fatima.

`DEMO_LOGIN` lets anyone who can open the page pick an employee, so it's off by default and only
meant for your own computer. The API itself wants a token:

```bash
TOKEN=$(docker compose exec -T api python -m hr_agent.api.auth GDS-10023)

curl -s localhost:8000/ask -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"text": "كم يوم إجازة سنوية باقي لي؟"}'
```

http://localhost:8000/docs lists all the endpoints.

## Tests

GitHub runs the unit tests on every push, with a scripted model and a real Postgres. To run them
here, against the database from `docker compose`:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-db.txt -r requirements-samples.txt
sed -i "s/localhost:5432/localhost:5433/" .env
python -m pytest
```

The evals call the real model. All 79 questions cost about $4, a few are enough to try it:

```bash
python -m evals.run --limit 5
python -m evals.retrieval      # the search alone, free
```

## Limits

- No chat history. Every message stands alone.
- Everyone sees only their own records, managers and HR staff too.
- There is no real login. The demo page or a command hands out the tokens, and one can't be cancelled
  before it expires.
- Public holidays inside a leave request count as leave days.

## Where things are

```
hr_agent/
  agents/     supervisor, policy, hr_data, actions, document
  tools/      what the agents can call
  rag/        loading, chunking, embedding and searching the documents
  db/         schema, roles, SQL guard
  api/        FastAPI, tokens, drafts, the demo page
  llm.py      the only file that talks to the model provider
evals/        questions, scoring, saved runs
tests/        unit tests
```

Python, FastAPI, Postgres with pgvector, the Anthropic API, EmbeddingGemma, Docker.
