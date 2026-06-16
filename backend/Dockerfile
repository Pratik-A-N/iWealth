FROM python:3.11-slim

WORKDIR /backend

# Install system dependencies (pg_restore for seed dump)
RUN apt-get update && apt-get install -y --no-install-recommends \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Strip Windows CRLF line endings from entrypoint.sh (safe on both platforms)
RUN sed -i 's/\r$//' entrypoint.sh && chmod +x entrypoint.sh

ENTRYPOINT ["bash", "entrypoint.sh"]
