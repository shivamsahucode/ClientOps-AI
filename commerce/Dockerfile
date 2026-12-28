FROM python:3.12-alpine
RUN apk upgrade --no-cache
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY *.py ./
COPY static ./static
ARG GIT_SHA
ENV COMMERCE_GIT_SHA=$GIT_SHA
USER 10001
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8080","--no-access-log"]
