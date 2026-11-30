# SmartMed Backend Dockerfile (適用 Google Cloud Run / Zeabur / Railway)
#
# 請從專案根目錄（ProjectSmartMed/）建置，確保 server/ 與 data/ 都能包進映像檔：
#   docker build -f server/Dockerfile -t smartmed-api .
#   docker run --rm -p 8000:8000 smartmed-api

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

# RapidOCR / OpenCV / ONNX Runtime 需要的系統函式庫
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# 先安裝 Python 依賴以利用 Docker layer cache
COPY server/requirements.txt ./server/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r server/requirements.txt

# 保留 server/ 與 data/ 的相對結構，讓 DRUGS_DB (parents[1]/data/drugs.db) 直接生效
COPY server ./server
COPY data ./data

EXPOSE 8000

# 使用 shell 形式讓 Cloud Run 注入的 $PORT 能正確展開
CMD ["sh", "-c", "uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
