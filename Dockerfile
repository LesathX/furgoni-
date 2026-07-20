FROM python:3.12-slim

WORKDIR /app

# Installa dipendenze
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia il codice
COPY . .

# Crea cartella data
RUN mkdir -p data

# Porta
EXPOSE 8080

# Variabili d'ambiente
ENV PORT=8080
ENV HOST=0.0.0.0

# Avvio
CMD ["python", "server.py"]
