FROM python:3.12-slim
WORKDIR /app
COPY app.py .
COPY static ./static
ENV VERI=/data PORT=8080 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/saglik')" || exit 1
CMD ["python", "app.py"]
