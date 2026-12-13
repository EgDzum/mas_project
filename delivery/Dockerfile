FROM python:3.13.15-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26
COPY linux-lock.txt /opt/linux-lock.txt
RUN python -m pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: -r /opt/linux-lock.txt && python -m pip check
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
WORKDIR /study
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN python -m pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: --no-deps tiktoken==0.12.0 regex==2026.12.10 && python -m pip check && python -c "import tiktoken; print(tiktoken.get_encoding('o200k_base').name)"
