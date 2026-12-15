FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 vera
COPY bot.py composer.py conversation.py storage.py intent.py language.py temporal.py templates.py ./
COPY ai/ ./ai/
COPY prompts/ ./prompts/
USER vera
EXPOSE 8000
CMD ["sh", "-c", "uvicorn bot:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
