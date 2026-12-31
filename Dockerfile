FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Buat user non-root UID 1000 sesuai standar Hugging Face Spaces
RUN useradd -m -u 1000 user
COPY --chown=user:user . /app
RUN mkdir -p /app/output && chown -R user:user /app/output

USER user

ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PORT=7860

EXPOSE 7860

CMD ["python", "app.py"]
