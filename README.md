<div align="center">

# 🎯 مولّد السيرة الذاتية الاحترافي

**تطبيق Flask لبناء سيرة ذاتية عربية متكاملة — معاينة حية، خمسة قوالب، وتصدير فوري إلى HTML و PDF و Word بدعم RTL كامل.**

[![CI](https://github.com/udhwv2073-cmd/udhwv2073-cmd.github.io/actions/workflows/tests.yml/badge.svg)](https://github.com/udhwv2073-cmd/udhwv2073-cmd.github.io/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![RTL](https://img.shields.io/badge/RTL-supported-0A7EA4)](#)
[![PRs](https://img.shields.io/badge/PRs-welcome-brightgreen)](https://github.com/udhwv2073-cmd/udhwv2073-cmd.github.io/pulls)

[المميزات](#features) · [التشغيل](#quickstart) · [الاستخدام](#usage) · [البيئة](#env) · [Docker](#docker) · [النشر](#deploy) · [الأمان](#security) · [الاختبارات](#tests) · [الهيكل](#structure)

> [!TIP]
> **جرّب النسخة السحابية الآن:** [**مولّد السيرة الذاتية — نسخة المتصفح**](https://udhwv2073-cmd.github.io/) — نسخة تفاعلية كاملة تعمل داخل متصفحك (بدون خادم): القوالب الخمسة، المعاينة الحية، مطابقة الوظائف، والتصدير إلى HTML و PDF و Word.

</div>

---

| 🎨 القوالب | 📤 التصدير | 🌍 اللغة | 🧩 التشغيل |
|:---:|:---:|:---:|:---:|
| 5 قوالب قابلة للتخصيص | HTML · PDF · Word | عربي RTL كامل | محلي · Docker · سحابة |

---

<a id="features"></a>

## ✨ المميزات

### 🎨 التحرير والتخصيص

- **خمسة قوالب جاهزة** — عصري، كلاسيكي، متوافق مع ATS، رسمي، وأنيق بعمود جانبي، مع لون رئيسي قابل للتخصيص.
- **تعدد السير الذاتية** — إنشاء، نسخ، إعادة تسمية، حذف، والتبديل بين أكثر من سيرة محفوظة.
- **معاينة حية** — تتحدّث أثناء الكتابة، مع حفظ تلقائي للمسودة في المتصفح واستعادتها لاحقاً.
- **صورة شخصية ذكية** — رفع من الجهاز مع قصّ تلقائي إلى مربع، أو استخدام رابط `http/https` آمن (بدون SVG).
- **أقسام ديناميكية** — الخبرات، المشاريع، التعليم، الشهادات، اللغات، والروابط، مع ترتيب بالسحب أو بالأسهم وإظهار/إخفاء أي قسم.

### 🎯 المطابقة والتصدير

- **تحليل مطابقة الوظيفة** — يعمل محلياً بالكامل: نسبة التغطية، الكلمات المطابقة والناقصة، و**درجة تغطية لكل قسم**.
- **تصدير احترافي** — HTML و PDF بمقاس A4 مع قواعد طباعة مناسبة، و**Word (`.docx`)** بدعم RTL.
- **تخزين مؤقت ذكي** — بصمة SHA-256 تمنع إعادة توليد PDF ما لم تتغيّر البيانات.
- **نسخ احتياطي واستعادة** — عبر JSON مع تحقق كامل من صحة البيانات.

### 🔒 الأمان والتشغيل

- **حماية مدمجة** — CSRF، وتصفية Jinja2 autoescape، وتحقق من الروابط، وكلمة مرور اختيارية عبر `APP_PASSWORD`.
- **توليد PDF محلي** — عبر Edge/Chrome/Chromium المثبّت على النظام، دون أي خدمات خارجية.
- **جاهز للنشر** — صورة Docker مع Chromium وخطوط Noto، و`HEALTHCHECK`، ودعم Gunicorn.
- **اختبارات آلية** — pytest وتكامل مستمر عبر GitHub Actions.

---

<a id="quickstart"></a>

## 🚀 التشغيل السريع

### 1) المتطلبات

- **Python 3.10+** (تم الاختبار على 3.12 و 3.14).
- متصفح **Microsoft Edge** أو **Google Chrome** لتوليد PDF:
  - على ويندوز يتم اكتشافهما تلقائياً.
  - على لينكس ثبّت `chromium` أو اضبط `CV_BROWSER_BIN`.

### 2) التثبيت والتشغيل

```bash
python -m venv .venv

# ويندوز
.venv\Scripts\activate
# لينكس / ماك
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

افتح: **http://127.0.0.1:5000**

> [!NOTE]
> افتراضياً يستمع التطبيق على `127.0.0.1` فقط. للوصول من الشبكة المحلية استخدم `HOST=0.0.0.0`، ولا تفعل ذلك دون ضبط `APP_PASSWORD`.

### 3) توليد سريع من سطر الأوامر

```bash
# أول مرة: انسخ ملف المثال (أو استخدم الواجهة لحفظ بياناتك)
cp cv_data.example.json cv_data.json

python generator.py
python generator.py --data cv_data.json --html build/cv.html --pdf build/cv.pdf
python generator.py --no-pdf
```

> [!TIP]
> يمكنك التجربة مباشرة دون نسخ: `python generator.py --data cv_data.example.json`

---

<a id="usage"></a>

## 🖥️ طريقة الاستخدام

1. املأ البيانات الأساسية واختر القالب واللون؛ تتحدّث المعاينة تلقائياً.
2. أضف الخبرات والمشاريع والتعليم والشهادات واللغات والروابط، ورتّب الأقسام من لوحة «ترتيب الأقسام».
3. الصق وصفاً وظيفياً في «مطابقة السيرة مع وصف وظيفي» لمعرفة الكلمات المغطاة والناقصة (التحليل محلي بالكامل).
4. اضغط **حفظ وتوليد السيرة الذاتية** لإنشاء HTML و PDF، ثم حمّل Word من الزر أعلى الصفحة.
5. استخدم `Ctrl+S` للحفظ والتوليد؛ وتُحفظ مسودة تلقائياً في المتصفح لاستعادتها لاحقاً.

> [!IMPORTANT]
> زر Word يستخدم آخر بيانات محفوظة على الخادم — احفظ السيرة أولاً بعد أي تعديل.

---

<a id="env"></a>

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

<a id="docker"></a>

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

<a id="deploy"></a>

## ☁️ النشر السحابي

### 🤗 Hugging Face Spaces (Docker)

1. أنشئ Space من نوع **Docker**.
2. ارفع الملفات أو اربط مستودع GitHub.
3. HF يفتح المنفذ **7860** افتراضياً، وهو نفس منفذ الصورة.
4. اضبط `APP_PASSWORD` في إعدادات الـ Space.
5. بيانات الحاوية مؤقتة؛ استخدم زر تصدير JSON أو volume إن أمكن.

### 🟣 Render.com

- اختر **Web Service → Docker** أو استخدم `Procfile`.
- اضبط `APP_PASSWORD` و`SECRET_KEY`.
- اضبط `CV_PDF_ENABLED=1` (Chromium مثبّت داخل الصورة).
- نظام ملفات Render مؤقت؛ احتفظ بنسخة JSON دورياً.

---

<a id="security"></a>

## 🔐 ملاحظات الأمان

> [!WARNING]
> بدون `APP_PASSWORD` لا توجد مصادقة. لا تنشر التطبيق على الإنترنت بهذه الحالة.

- التطبيق **أحادي المستخدم**؛ كل البيانات في ملف واحد ومخرجات واحدة. لا تستخدمه لخدمة عدة أشخاص في نفس الوقت دون إعادة تصميم التخزين.
- جميع حقول النموذج تُفلتر عبر Jinja2 autoescape، والروابط تُتحقق قبل استخدامها.
- استيراد JSON يمر بتحقق صارم؛ الملفات التالفة تُنقل جانباً تلقائياً مع الاحتفاظ بنسخة `.bak` من آخر بيانات سليمة.
- عند التشغيل خلف reverse proxy استخدم HTTPS واضبط `COOKIE_SECURE=1`.

---

<a id="tests"></a>

## 🧪 الاختبارات

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

تغطي الاختبارات:

- التحقق من البيانات والأقسام الجديدة وترتيبها.
- منع XSS وCSRF والمصادقة.
- المعاينة الحية وتحليل الوظيفة.
- تصدير Word والتخزين المؤقت لـ PDF.
- الاستيراد التالف وتعقب القوالب.

> [!NOTE]
> توليد PDF الحقيقي يُختبر يدوياً لأن المتصفح غير متاح داخل CI.

---

<a id="structure"></a>

## 📂 هيكل المشروع

```text
cv-generator/
├── app.py                  # خادم Flask + المصادقة + CSRF + المعاينة والتحليل
├── cv_service.py           # التحقق والتوليد و PDF (منطق مشترك)
├── docx_export.py          # تصدير Word (.docx) بدعم RTL
├── generator.py            # سكربت سطر الأوامر
├── cv_data.example.json    # نموذج بيانات للتجربة السريعة
├── cv_template.html        # قالب احتياطي
├── templates/
│   ├── index.html          # الواجهة + المعاينة الحية + الحفظ التلقائي
│   ├── login.html          # تسجيل الدخول (اختياري)
│   ├── error.html          # صفحات الأخطاء
│   ├── classic.html        # قالب كلاسيكي
│   ├── modern.html         # قالب عصري
│   ├── ats.html            # قالب متوافق مع ATS
│   ├── formal.html         # قالب رسمي
│   └── elegant.html        # قالب أنيق (عمود جانبي)
├── tests/                  # اختبارات pytest
├── .github/workflows/      # CI
├── Dockerfile
├── Procfile
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

> [!NOTE]
> الملفات التالية تُنشأ وقت التشغيل وليست جزءاً من المستودع:
> `cv_data.json` · `my_cv.html` · `my_cv.pdf` · `my_cv.pdf.sha256` · `.secret_key` · `*.bak`

---

<a id="stack"></a>

## 🛠️ التقنيات

| الفئة | التقنيات |
|---|---|
| **الخادم** | Python 3.12+ · Flask 3.1 · Jinja2 3.1 · Gunicorn |
| **التصدير** | Chromium/Edge Headless · python-docx · طباعة CSS بمقاس A4 |
| **الواجهة** | HTML5 · CSS3 · دعم RTL كامل |
| **الجودة** | pytest · GitHub Actions |
| **الحاويات** | Docker · Chromium · خطوط Noto |

---

<a id="license"></a>

## 📝 الترخيص

هذا المشروع متاح للاستخدام الشخصي والتجاري. أضف ملف `LICENSE` بالمدة التي تختارها قبل إعادة النشر إن أردت.

<div align="center">

---

**صُنع بـ ❤️ باستخدام Python وFlask**

إذا أفادك المشروع، لا تنسَ ⭐ على المستودع

</div>
