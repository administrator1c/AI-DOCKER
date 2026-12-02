FROM python:3.10-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_DEFAULT_TIMEOUT=120 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MAX_SECONDS=420
WORKDIR /app
ARG INSTALL_FULL=1
ENV ENABLE_FULL=${INSTALL_FULL}
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 libgomp1 build-essential git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip "setuptools==80.9.0" wheel
RUN python -m pip install --no-cache-dir -r requirements.txt
RUN if [ "$INSTALL_FULL" = "1" ]; then python -m pip install --no-cache-dir --retries 5 --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0+cpu'; fi
RUN if [ "$INSTALL_FULL" = "1" ]; then python -m pip install --no-cache-dir -r requirements-full.txt; fi
RUN python -m pip check && python -c "import pkg_resources; import pretty_midi; print('MIDI dependencies OK')"
COPY app.py engine.py ./
COPY static ./static
RUN python -c 'from basic_pitch.inference import Model; from basic_pitch import ICASSP_2022_MODEL_PATH; Model(ICASSP_2022_MODEL_PATH); import app; print("Basic Pitch and API OK")'
RUN if [ "$INSTALL_FULL" = "1" ]; then python -m demucs --help >/dev/null; fi
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
