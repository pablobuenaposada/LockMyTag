FROM python:3.13-slim

WORKDIR /app

# Runs scheduled jobs (see crontab) as a container-friendly cron. The download
# is checked against the checksum published for each architecture.
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG TARGETARCH
ARG SUPERCRONIC_VERSION=v0.2.52
ADD https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-${TARGETARCH} /usr/local/bin/supercronic
RUN case "${TARGETARCH}" in \
      amd64) sha256=e618162b8c48b42027460defcfebf68349011c99c65e263a9965623a035be48f ;; \
      arm64) sha256=24b5a952bd025cb4d49f900b9c68e3d7c525e155296b08457cb9bc6514be2a1d ;; \
    esac \
    && echo "${sha256}  /usr/local/bin/supercronic" | sha256sum -c - \
    && chmod +x /usr/local/bin/supercronic

COPY api /app/api
COPY locations /app/locations
COPY account /app/account
COPY locks /app/locks
COPY notifications /app/notifications
COPY safe_places /app/safe_places
COPY main /app/main
COPY tests /app/tests
COPY .python-version crontab manage.py pyproject.toml uv.lock /app/

RUN pip install --no-cache-dir uv
ENV UV_PROJECT_ENVIRONMENT="/usr/local/"
RUN uv sync