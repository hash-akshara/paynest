# One image, two Cloud Run services: SERVICE=api (FastAPI) or SERVICE=ui (Streamlit).
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# Synthetic data + offline index are built into the image. The Vertex embedding index is built on first start.
RUN python -m data.generate_data && python -m app.rag.store
ENV SERVICE=api PORT=8080
CMD if [ "$SERVICE" = "ui" ]; then \
      streamlit run ui/streamlit_app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true; \
    else \
      uvicorn app.api:app --host 0.0.0.0 --port $PORT; \
    fi
