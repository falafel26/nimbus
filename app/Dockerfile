# Small, official base image — keeps attack surface and pull time down
FROM python:3.12-slim

# Prevent .pyc files and enable unbuffered stdout (so logs stream to kubectl logs immediately)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install only what's needed for the app; --no-cache-dir keeps the image small
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

# Create a non-root user and switch to it — don't run the app as root
RUN useradd --create-home --shell /bin/false appuser
USER appuser

EXPOSE 8080

# gunicorn is a production-grade WSGI server (Flask's dev server is not meant for production)
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "main:app"]
