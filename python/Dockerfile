# Stage 1 - Build

FROM python:3.12-slim-bookworm AS build

WORKDIR /build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir --upgrade pip hatch

COPY main.py README.md pyproject.toml ./
COPY user_profile_service ./user_profile_service

RUN hatch build -t wheel

# Stage 2 - Run

FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd -u 1000 --user-group appuser

COPY --from=build /build/dist/*.whl /tmp/
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir /tmp/*.whl \
    && rm -f /tmp/*.whl

USER appuser:appuser

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "user_profile_service.main:app", "--host", "0.0.0.0", "--port", "8000"]
