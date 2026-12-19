FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install --no-install-recommends -y libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --user-group --shell /usr/sbin/nologin miracle \
    && install -d -o miracle -g miracle /var/lib/miracle

WORKDIR /srv/miracle/backend
COPY backend/requirements.txt backend/requirements-signals.txt ./
RUN python -m pip --disable-pip-version-check install --no-cache-dir \
        -r requirements.txt -r requirements-signals.txt \
    && python -m pip --disable-pip-version-check download --no-cache-dir --no-deps \
        --index-url https://download.pytorch.org/whl/cpu --dest /tmp/miracle-torch 'torch==2.9.1+cpu' \
    && python -m pip --disable-pip-version-check install --no-cache-dir /tmp/miracle-torch/torch-*.whl \
    && rm -rf /tmp/miracle-torch

COPY warehouse.json ../warehouse.json
COPY backend/app ./app

ENV DATABASE_URL=sqlite:////var/lib/miracle/fleet.db
USER miracle
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
