FROM python:3.11-slim

WORKDIR /service

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/MainScores.py app/Score.py app/ScoreErrors.py ./app/
COPY alembic.ini .
COPY migrations/ ./migrations/

EXPOSE 5000

CMD ["python", "-m", "app.MainScores"]
