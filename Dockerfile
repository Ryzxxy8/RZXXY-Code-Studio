FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m studio && mkdir /data && chown studio:studio /data
COPY app ./app
USER studio
ENV RZXXY_DATABASE_PATH=/data/rzxxy.db
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
