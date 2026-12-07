web: gunicorn --bind 0.0.0.0:${PORT:-7860} --worker-class gthread --workers 1 --threads 8 --timeout 120 app:app
