FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY --from=frontend /build/dist/ frontend/dist/
RUN useradd -m appuser && mkdir -p /app/chroma_data && chown -R appuser:appuser /app/chroma_data
USER appuser
EXPOSE 10000
CMD ["sh","-c","exec uvicorn backend.render_app:app --host 0.0.0.0 --port ${PORT:-10000}"]
