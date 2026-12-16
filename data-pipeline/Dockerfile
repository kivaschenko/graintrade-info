FROM python:3.14-slim

ENV POETRY_VIRTUALENVS_CREATE=false \
    PYTHONUNBUFFERED=1
WORKDIR /app

RUN pip install --no-cache-dir poetry
COPY pyproject.toml README.md ./
COPY poetry.lock ./
COPY src ./src
RUN poetry install --only main --no-interaction --no-ansi

CMD ["python", "-m", "data_pipeline.main", "marketplace-worker"]
