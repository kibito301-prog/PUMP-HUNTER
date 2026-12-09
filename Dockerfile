FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . /tmp/src
RUN python /tmp/src/setup_layout.py /tmp/src /app && rm -rf /tmp/src
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "app.main"]
