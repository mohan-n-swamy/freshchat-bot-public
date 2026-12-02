FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/
# data/ ships with only a .gitkeep from the repo (CSVs loaded by R3/B-2).
# The directory must exist so the COPY succeeds on a clean checkout.
COPY data/ data/

EXPOSE 8000

CMD ["uvicorn", "src.webhook.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
