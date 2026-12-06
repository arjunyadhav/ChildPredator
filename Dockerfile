FROM node:22-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements*.txt ./
ARG INSTALL_ML=0
RUN pip install --no-cache-dir -r requirements.txt && if [ "$INSTALL_ML" = 1 ]; then pip install --no-cache-dir -r requirements-ml.txt; fi
RUN useradd --system --uid 10001 app && mkdir /data && chown app /data
COPY review ./review
COPY fixtures ./fixtures
COPY --from=frontend /app/frontend/dist ./frontend/dist
USER app
ENV REVIEW_DB=/data/review.sqlite REVIEW_SECURE_COOKIE=1
EXPOSE 8000
CMD ["sh","-c","exec uvicorn review.api:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
