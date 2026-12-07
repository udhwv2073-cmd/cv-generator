# استخدام صورة بايثون الرسمية
FROM python:3.12-slim

# تعيين دليل العمل
WORKDIR /app

# نسخ ملف المتطلبات وتثبيتها
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# نسخ ملفات المشروع
COPY . .

# كشف المنفذ
EXPOSE 7860

# تشغيل التطبيق
CMD ["python", "app.py"]
