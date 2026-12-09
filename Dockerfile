FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TERM=xterm-256color
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ src/
COPY testes/ testes/
RUN mkdir -p resultados
ENTRYPOINT ["python"]
CMD ["src/monitor.py"]
