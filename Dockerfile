FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common ./common
COPY plugins ./plugins
COPY recovery_plugins ./recovery_plugins
COPY baseline_rules ./baseline_rules
COPY collectors ./collectors
COPY services ./services
COPY tools ./tools

ENV PYTHONUNBUFFERED=1

CMD ["python", "-m", "services.observer.main"]
