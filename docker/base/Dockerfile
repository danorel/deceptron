# Base layer of every environment image: deceptron-base:<python version>.
# Built automatically by deceptron.environments.image.ensure_base_image.
ARG PYTHON_VERSION=3.11
FROM python:${PYTHON_VERSION}-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/
RUN apt-get update -qq \
 && apt-get install -y --no-install-recommends -qq git build-essential \
 && rm -rf /var/lib/apt/lists/*

# Cache mounts live on another filesystem, so uv copies instead of hard-linking;
# installs go into the image's system Python.
ENV UV_LINK_MODE=copy \
    UV_SYSTEM_PYTHON=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1
