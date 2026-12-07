# استخدام صورة بايثون الرسمية
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    HOST=0.0.0.0 \
    CV_BROWSER_NO_SANDBOX=1

WORKDIR /app

# Chromium + خطوط عربية/إيموجي لتوليد PDF مطابق للمعاينة
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        chromium \
        fonts-noto-core \
        fonts-noto-color-emoji \
        fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# تثبيت تبعيات بايثون أولاً للاستفادة من طبقات التخزين المؤقت
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# نسخ ملفات المشروع
COPY . .

# تشغيل بصلاحيات مستخدم غير جذري، وتهيئة مجلد بيانات اختياري للـ volume
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /app /data
USER appuser

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '7860') + '/healthz', timeout=3)"

# عامل واحد + خيوط متعددة: يمنع تعارض الكتابة على الملفات المشتركة
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-7860} --worker-class gthread --workers 1 --threads 8 --timeout 120 app:app"]
