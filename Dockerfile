FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app.py .

# Port is set by the platform (Railway, Render, Fly.io)
ENV PORT=8000
EXPOSE $PORT

# Run application
CMD uvicorn app:app --host 0.0.0.0 --port $PORT
