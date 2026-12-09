FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt \
    # Bake the tokenizer into the image so runs need no extra download.
    && python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"

COPY app ./app
COPY main.py ask.py ./
COPY prompts ./prompts

RUN useradd --create-home runner && chown -R runner /app
USER runner

# `docker run <image>` and `docker run <image> main.py` both run one sync and exit.
ENTRYPOINT ["python"]
CMD ["main.py"]
