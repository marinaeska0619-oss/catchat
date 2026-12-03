FROM python:3.11-slim
WORKDIR /app
COPY web/requirements.txt /app/web/requirements.txt
RUN pip install --no-cache-dir -r /app/web/requirements.txt && \
    useradd --create-home --uid 10001 catchat && \
    mkdir -p /app/web/.data && chown -R catchat:catchat /app
COPY main.py icon.png /app/
COPY web/server.py web/protocol.py /app/web/
COPY web/static /app/web/static
ENV CATCHAT_WEB_TRANSPORT=local PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER catchat
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "web.server:app", "--host", "0.0.0.0", "--port", "8000"]
