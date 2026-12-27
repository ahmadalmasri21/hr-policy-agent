FROM python:3.14-slim

# "today" and "next Monday" mean the employee's day, a container is on UTC otherwise
ENV TZ=Asia/Dubai \
    PYTHONUNBUFFERED=1 \
    MODEL_CACHE_DIR=/models

WORKDIR /app

# before the code, so changing a .py file doesn't install everything again
COPY requirements.txt requirements-db.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-db.txt

COPY hr_agent hr_agent
COPY scripts scripts
COPY data data

RUN useradd --uid 1000 app && mkdir /models && chown app /models
USER app

CMD ["uvicorn", "hr_agent.api.app:app", "--host", "0.0.0.0"]
