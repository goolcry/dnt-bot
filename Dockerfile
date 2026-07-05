FROM python:3.11-slim

WORKDIR /app

# Copy dependency manifest first for Docker layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the codebase
COPY . .

# Create persistent directories for screenshots and product images
RUN mkdir -p screenshots product_images qr_codes

# Expose the webhook port
EXPOSE 8000

# Start the FastAPI webhook server
CMD ["uvicorn", "webhook_server:app", "--host", "0.0.0.0", "--port", "8000"]
