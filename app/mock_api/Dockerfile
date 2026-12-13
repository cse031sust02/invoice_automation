# Local copy of the accounting system's API. Standard library only.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /srv
COPY accounting_api.py .

EXPOSE 8080
CMD ["python", "accounting_api.py"]
