FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models/hf-home HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    DISABLE_SAFETENSORS_CONVERSION=1 TOKENIZERS_PARALLELISM=false
WORKDIR /app
# torch CPU build: MUST come from the CPU index (the PyPI build pulls in CUDA, several GB)
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1+cpu
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# A newly created volume inherits the ownership of /models in the image, so chown must run before USER
RUN useradd --create-home appuser && mkdir -p /models && chown appuser:appuser /models
USER appuser
EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
