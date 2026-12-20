FROM python:3.12-slim
WORKDIR /app
COPY app.py test_app.py ./
RUN mkdir -p /app/data
ENV PORT=8000 STATE_PATH=/app/data/state.json
EXPOSE 8000
CMD ["python3", "app.py"]
