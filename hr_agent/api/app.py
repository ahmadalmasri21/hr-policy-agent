"""The HTTP API.

    uvicorn hr_agent.api.app:app

    POST /ask                       a question, in English or Arabic
    POST /certificates              a medical certificate (PDF) to request leave with
    POST /drafts/{draft_id}/confirm the employee's yes to a draft
    GET  /health                    is it up, and can it reach the database
    GET  /                          the demo page, in static/

It does the same as the CLI. The differences are that the employee comes from the token
and that the yes arrives in a request of its own. http://localhost:8000/docs lists
everything and lets you try it.
"""

import logging
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from hr_agent.agents import document
from hr_agent.api import demo, drafts
from hr_agent.api.auth import current_employee
from hr_agent.db.connection import documents_session
from hr_agent.llm import LLM, LLMError
from hr_agent.main import DISCLAIMER, ask, read_certificate
from hr_agent.rag.embed import embed_question
from hr_agent.schemas import Language, MessageText, Question, Receipt, Reply
from hr_agent.tools.actions import ActionError
from hr_agent.tools.base import RequestContext

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: MessageText


class ApiReply(Reply):
    draft_id: UUID | None = None      # confirm this to submit the draft
    disclaimer: str | None = None     # when the answer cites the law


@asynccontextmanager
async def lifespan(app: FastAPI):
    embed_question("warm up")   # loads the model now, not during someone's first question
    yield


app = FastAPI(title="Ghaf HR assistant", lifespan=lifespan)
app.include_router(demo.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@lru_cache
def _shared_llm() -> LLM:
    return LLM()


def get_llm() -> LLM:
    shared = _shared_llm()
    return LLM(shared.settings, shared.client)   # same connection, own token count


Employee = Annotated[RequestContext, Depends(current_employee)]
Model = Annotated[LLM, Depends(get_llm)]


# The endpoints are plain def on purpose. FastAPI runs those in threads, so one slow
# answer from the model doesn't hold up everyone else.

@app.post("/ask")
def ask_question(message: Message, employee: Employee, llm: Model) -> ApiReply:
    question = Question(text=message.text, employee_id=employee.employee_id)
    return _send(ask(question, llm), employee, llm)


@app.post("/certificates")
def upload_certificate(file: UploadFile, employee: Employee, llm: Model, lang: Language = "en") -> ApiReply:
    pdf = file.file.read(document.MAX_BYTES + 1)   # one byte over is enough to see that it's too big
    return _send(read_certificate(pdf, employee.employee_id, lang, llm), employee, llm)


@app.post("/drafts/{draft_id}/confirm")
def confirm_draft(draft_id: UUID, employee: Employee, lang: Language = "en") -> Receipt:
    try:
        return drafts.confirm(employee, draft_id)
    except ActionError as e:
        raise HTTPException(409, e.text[lang]) from e
    except drafts.DraftNotFound as e:
        raise HTTPException(404, "There is no such draft") from e


@app.get("/", include_in_schema=False)
def demo_page() -> FileResponse:
    # the browser only runs our own files, so a script inside an answer couldn't start
    return FileResponse(STATIC / "index.html", headers={"Content-Security-Policy": "default-src 'self'"})


@app.get("/health")
def health() -> dict[str, str]:
    with documents_session() as cur:
        cur.execute("SELECT 1")
    return {"status": "ok"}


def _send(reply: Reply, employee: RequestContext, llm: LLM) -> ApiReply:
    log.info("%s answered, %d tokens in, %d out", reply.agent, llm.input_tokens, llm.output_tokens)
    return ApiReply(
        **dict(reply),
        draft_id=drafts.add(employee, reply.draft) if reply.draft else None,
        disclaimer=DISCLAIMER[reply.answer.language] if reply.answer.cites_law else None,
    )


# The reasons go to the log. They can hold table names or what the model wrote.

@app.exception_handler(LLMError)
def _llm_error(request: Request, e: LLMError) -> JSONResponse:
    log.error("no answer from the model: %s", e)
    return JSONResponse({"detail": "The assistant couldn't answer, please try again later"}, status_code=502)


@app.exception_handler(psycopg.OperationalError)
def _database_error(request: Request, e: psycopg.OperationalError) -> JSONResponse:
    log.error("database: %s", e)
    return JSONResponse({"detail": "The HR database can't be reached, please try again later"}, status_code=503)
