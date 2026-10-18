FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY frizzle/ ./frizzle/

CMD ["gunicorn", "-w", "1", "--threads", "4", "-b", "0.0.0.0:8430", "frizzle.app:create_app()"]
