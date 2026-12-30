FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    HOME=/home/reconflow

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-lock.txt .

RUN python -m pip install --no-cache-dir --no-deps \
    --index-url https://download.pytorch.org/whl/cpu \
    torch==2.16.0 \
    && python -m pip install --no-cache-dir -r requirements-lock.txt \
    && python -m pip check

RUN groupadd -g 1000 reconflow \
    && useradd -u 1000 -g 1000 -m reconflow \
    && chown reconflow:reconflow /app

COPY --chown=reconflow:reconflow app/ app/
COPY --chown=reconflow:reconflow dashboard/ dashboard/
COPY --chown=reconflow:reconflow scripts/ scripts/
COPY --chown=reconflow:reconflow config/ config/
COPY --chown=reconflow:reconflow data/synthetic/ data/synthetic/
COPY --chown=reconflow:reconflow .streamlit/ .streamlit/
COPY --chown=reconflow:reconflow deployment/ deployment/

RUN chown -R reconflow:reconflow /app/data

USER reconflow

EXPOSE 8501

CMD ["python", "deployment/start.py"]