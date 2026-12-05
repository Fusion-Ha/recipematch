# API image for RecipeMatch. Build context: the backend/ folder (see docker-compose.yml).
FROM python:3.12-slim

# uv installs the locked dependencies; never download another Python, use this image's.
RUN pip install --no-cache-dir uv==0.12.10
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1

# The package finds the repository's data/ folder two levels above its source (config.py),
# so the code lives in /app/backend and docker-compose mounts ./data at /app/data.
WORKDIR /app/backend
COPY pyproject.toml uv.lock .python-version ./
COPY recipematch ./recipematch
RUN uv sync --locked --no-dev

ENV PATH="/app/backend/.venv/bin:$PATH"
# The app runs offline: load the model copy in data/index and never contact the model hub.
ENV HF_HUB_OFFLINE=1
EXPOSE 8000
CMD ["uvicorn", "recipematch.api:app", "--host", "0.0.0.0", "--port", "8000"]
