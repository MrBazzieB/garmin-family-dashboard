FROM node:24-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY pyproject.toml ./
COPY garmin_dashboard/ ./garmin_dashboard/
RUN uv pip install --system --no-cache .
COPY --from=frontend /build/dist ./frontend/dist
ENV GARMIN_DATA_DIR=/data
VOLUME /data
EXPOSE 8123
CMD ["garmin-dashboard", "serve"]
