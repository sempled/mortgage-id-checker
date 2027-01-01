FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY id_checker ./id_checker
RUN pip install --no-cache-dir .

RUN useradd --no-create-home appuser
USER appuser

ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD \
  ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/config')"]
CMD ["python", "-m", "id_checker"]
