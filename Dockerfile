FROM python:3.12.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1
WORKDIR /app
COPY LICENSE /app/LICENSE
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 aegis \
    && useradd --uid 10001 --gid 10001 --no-create-home --no-log-init \
        --home-dir /tmp --shell /usr/sbin/nologin aegis
COPY aegis/ aegis/
COPY policy/workflow.rego policy/
COPY web/public/snapshot.json web/public/
COPY scripts/workflow-smoke.py scripts/
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "aegis.api:app", "--host", "0.0.0.0", "--port", "8080"]
