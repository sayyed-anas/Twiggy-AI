FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m genie && mkdir /store && chown genie /store
COPY . .
ENV HOST=0.0.0.0 PORT=8000 DB=/store/twiggy.db PYTHONUNBUFFERED=1
USER genie
EXPOSE 8000
CMD ["python", "run.py"]
