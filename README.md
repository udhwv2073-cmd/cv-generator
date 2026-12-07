# 🎯 مولّد السيرة الذاتية الاحترافي

تطبيق ويب مبني على Flask لإنشاء وتخصيص السيرة الذاتية بالعربية، مع تصدير فوري إلى **HTML** و **PDF** بجودة طباعة A4، ودعم كامل لـ RTL.

---

## ✨ المميزات

- 🎨 قالبان: عصري (Modern) وكلاسيكي (Classic) مع لون رئيسي قابل للتخصيص.
- 📸 صورة شخصية عبر رابط `http/https` أو صورة `data:image` آمنة (بدون SVG).
- ➕ أقسام ديناميكية للخبرات والمشاريع.
- 📄 تصدير HTML و PDF بحجم A4 وقواعد طباعة مناسبة.
- 💾 نسخ احتياطي واستعادة عبر JSON مع تحقق كامل من البيانات.
- 🔒 حماية CSRF، وخيار كلمة مرور للتطبيق عبر `APP_PASSWORD`.
- 🖨️ توليد PDF عبر Edge/Chrome/Chromium المثبّت على النظام.
- 🧪 اختبارات آلية (pytest) وتكامل مستمر عبر GitHub Actions.

---

## 🚀 التشغيل المحلي

### 1. المتطلبات

- Python 3.10+ (تم الاختبار على 3.12 و 3.14).
- متصفح **Microsoft Edge** أو **Google Chrome** لتوليد PDF.
  - على ويندوز يتم اكتشافهما تلقائياً.
  - على لينكس ثبّت `chromium` أو اضبط `CV_BROWSER_BIN`.

### 2. التثبيت والتشغيل

```bash
python -m venv .venv
# ويندوز
.venv\Scripts\activate
# لينكس/ماك
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

افتح: **http://127.0.0.1:5000**

> افتراضياً يستمع التطبيق على `127.0.0.1` فقط. للوصول من الشبكة المحلية استخدم
> `HOST=0.0.0.0`، ولا تفعل ذلك دون ضبط `APP_PASSWORD`.

### 3. توليد سريع من سطر الأوامر

```bash
# أول مرة: انسخ ملف المثال (أو استخدم الواجهة لحفظ بياناتك)
cp cv_data.example.json cv_data.json

python generator.py
python generator.py --data cv_data.json --html build/cv.html --pdf build/cv.pdf
python generator.py --no-pdf
```

> يمكنك أيضاً التجربة مباشرة دون نسخ:
> `python generator.py --data cv_data.example.json`

---

## ⚙️ متغيرات البيئة

| المتغير | الافتراضي | الوصف |
|---|---|---|
| `APP_PASSWORD` | فارغ | عند ضبطه يُطلب تسجيل دخول لكل الصفحات (ما عدا `/healthz`). |
| `SECRET_KEY` | مولّد تلقائياً | مفتاح توقيع الجلسات. يُنصح بضبطه في الإنتاج. |
| `HOST` | `127.0.0.1` | واجهة الاستماع في التشغيل المباشر. |
| `PORT` | `5000` | المنفذ في التشغيل المباشر (Docker يستخدم 7860). |
| `CV_PDF_ENABLED` | `1` | اضبطه على `0` لتعطيل PDF. |
| `CV_PDF_TIMEOUT` | `60` | مهلة توليد PDF بالثواني. |
| `CV_BROWSER_BIN` | تلقائي | مسار Edge/Chrome/Chromium يدوياً. |
| `CV_BROWSER_NO_SANDBOX` | `0` | اضبطه على `1` إذا كان Chromium يعمل داخل حاوية بلا sandbox. |
| `CV_DATA_FILE` | `cv_data.json` | مسار ملف البيانات. |
| `CV_HTML_OUTPUT` | `my_cv.html` | مسار ملف HTML الناتج. |
| `CV_PDF_OUTPUT` | `my_cv.pdf` | مسار ملف PDF الناتج. |
| `COOKIE_SECURE` | `0` | اضبطه على `1` عند النشر عبر HTTPS. |

---

## 🐳 التشغيل عبر Docker

الصورة تثبّت Chromium وخطوط Noto لتوليد PDF عربي تلقائياً.

```bash
docker build -t cv-generator .

docker run --rm -p 7860:7860 \
  -e APP_PASSWORD='كلمة-مرور-قوية' \
  -v cv_data:/data \
  -e CV_DATA_FILE=/data/cv_data.json \
  -e CV_HTML_OUTPUT=/data/my_cv.html \
  -e CV_PDF_OUTPUT=/data/my_cv.pdf \
  cv-generator
```

ثم افتح: **http://localhost:7860**

- تُخزَّن البيانات في volume باسم `cv_data` حتى لا تضيع عند إعادة تشغيل الحاوية.
- أمر التشغيل يستخدم **gunicorn** بعامل واحد وعدة خيوط (لتفادي تعارض الكتابة على الملفات).
- يوجد `HEALTHCHECK` على المسار `/healthz`.

---

## ☁️ النشر السحابي

### Hugging Face Spaces (Docker)

1. أنشئ Space من نوع **Docker**.
2. ارفع الملفات (أو اربط مستودع GitHub).
3. HF يفتح المنفذ **7860** افتراضياً، وهو نفس منفذ الصورة.
4. اضبط `APP_PASSWORD` في إعدادات الـ Space.
5. بيانات الحاوية مؤقتة؛ استخدم زر تصدير JSON أو volume إن أمكن.

### Render.com

- اختر **Web Service → Docker** أو استخدم `Procfile`.
- اضبط `APP_PASSWORD` و`SECRET_KEY`.
- اضبط `CV_PDF_ENABLED=1` (Chromium مثبّت داخل الصورة).
- نظام ملفات Render مؤقت؛ احتفظ بنسخة JSON دورياً.

---

## 🔐 ملاحظات الأمان

- التطبيق **أحادي المستخدم**؛ كل البيانات في ملف واحد ومخرجات واحدة. لا تستخدمه
  لخدمة عدة أشخاص في نفس الوقت دون إعادة تصميم التخزين.
- بدون `APP_PASSWORD` لا توجد مصادقة. لا تنشره على الإنترنت بهذه الحالة.
- جميع حقول النموذج تُفلتر عبر Jinja2 autoescape، والروابط تُتحقق قبل استخدامها.
- استيراد JSON يمر بتحقق صارم؛ الملفات التالفة تُنقل جانباً تلقائياً مع الاحتفاظ
  بنسخة `.bak` من آخر بيانات سليمة.
- عند التشغيل خلف reverse proxy استخدم HTTPS واضبط `COOKIE_SECURE=1`.

---

## 🧪 الاختبارات

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

تغطي الاختبارات: التحقق من البيانات، منع XSS، CSRF، الاستيراد التالف، المصادقة،
تعقب القوالب، وتوليد HTML. توليد PDF الحقيقي يُختبر يدوياً لأن المتصفح غير متاح
داخل CI.

---

## 📂 هيكل المشروع

```
cv-generator/
├── app.py                  # خادم Flask + المصادقة + CSRF
├── cv_service.py           # التحقق والتوليد و PDF (منطق مشترك)
├── generator.py            # سكربت سطر الأوامر
├── cv_data.example.json    # نموذج بيانات للتجربة السريعة
├── cv_template.html        # قالب احتياطي
├── templates/
│   ├── index.html          # الواجهة
│   ├── login.html          # تسجيل الدخول (اختياري)
│   ├── error.html          # صفحات الأخطاء
│   ├── classic.html        # قالب كلاسيكي
│   └── modern.html         # قالب عصري
├── tests/                  # اختبارات pytest
├── .github/workflows/      # CI
├── Dockerfile
├── Procfile
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

الملفات التالية تُنشأ وقت التشغيل وليست جزءاً من المستودع:
`cv_data.json`, `my_cv.html`, `my_cv.pdf`, `.secret_key`, `*.bak`.

---

## 🛠️ التقنيات

- Python 3.12+ / Flask 3.1 / Jinja2 3.1
- Gunicorn (Docker/سحابة)
- Chromium/Edge Headless لتوليد PDF
- HTML5 + CSS3 (RTL + print CSS)
- pytest + GitHub Actions

---

## 📝 الترخيص

هذا المشروع متاح للاستخدام الشخصي والتجاري. أضف ملف `LICENSE` بالمدة التي تختارها
قبل إعادة النشر إن أردت.
