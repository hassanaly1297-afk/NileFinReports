FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-ara tesseract-ocr-fas && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE /app/
COPY src /app/src
RUN pip install --no-cache-dir '.[pdf,ocr,research,structured]' && useradd --create-home --uid 10001 nilefin && mkdir /work && chown nilefin:nilefin /work
USER nilefin
WORKDIR /work
ENTRYPOINT ["nilefin"]
CMD ["--help"]
