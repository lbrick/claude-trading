FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source — .wolf/ and deploy/ are mounted at runtime, not baked in
COPY bot/ ./bot/
COPY main.py .

# .wolf/ will be mounted as a volume at runtime
# config.yaml will be mounted read-only at runtime
CMD ["python", "main.py"]
