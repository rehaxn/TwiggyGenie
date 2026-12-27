FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY data ./data

RUN pip install --no-cache-dir .

ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
CMD ["uvicorn", "genie.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
