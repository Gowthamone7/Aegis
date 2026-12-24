# Stage 1: Build React/Vite dashboard
FROM node:20-alpine AS dashboard-builder

WORKDIR /build/dashboard

COPY dashboard/package*.json ./
RUN npm ci

COPY dashboard/ ./
RUN npm run build

# Stage 2: FastAPI backend serving API + built dashboard
FROM python:3.14-slim AS backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app/ai-service

COPY ai-service/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY ai-service/ /app/ai-service/
COPY data/ /app/data/
COPY --from=dashboard-builder /build/dashboard/dist /app/dashboard/dist

EXPOSE 8000

CMD ["sh", "-c", "python -m alembic upgrade head && python -m uvicorn eka.api:app --host 0.0.0.0 --port 8000"]
