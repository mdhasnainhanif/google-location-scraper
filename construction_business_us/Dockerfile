# Construction leads scraper — Python + Playwright (Chromium), same browser stack as the Go scraper.
FROM mcr.microsoft.com/playwright/python:v1.49.1-jammy

WORKDIR /app

COPY construction_business_us/requirements.txt /app/construction_business_us/requirements.txt
RUN pip install --no-cache-dir -r /app/construction_business_us/requirements.txt

COPY construction_business_us /app/construction_business_us

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

ENTRYPOINT ["python", "-m", "construction_business_us"]
CMD []
