# 🎯 مولد السيرة الذاتية الاحترافي (Professional CV Generator)

تطبيق ويب كامل ومتكامل لإنشاء وتخصيص السيرة الذاتية احترافياً، يدعم التصدير الفوري لـ **HTML** و **PDF** مع دعم كامل للغة العربية و RTL.

---

## ✨ المميزات الرئيسية

- 🎨 **قوالب متعددة**: تصميم عصري (Modern) وتصميم كلاسيكي (Classic).
- 🌈 **تخصيص الألوان**: اختر اللون الرئيسي للسيرة الذاتية من واجهة المستخدم.
- 📸 **دعم الصور الشخصية**: إضافة صورة في رأس السيرة الذاتية.
- ➕ **أقسام ديناميكية**: إضافة عدد غير محدود من الخبرات العملية والمشاريع.
- 📄 **تصدير متعدد التنسيقات**: توليد فوري لـ **HTML** و **PDF** بجودة طباعة عالية.
- 💾 **نسخ احتياطي واستعادة**: تصدير واستيراد بيانات السيرة الذاتية بصيغة **JSON**.
- 🌐 **جاهز للنشر**: يعمل محلياً أو على السحابة (Docker, Hugging Face, Render, PythonAnywhere).

---

## 🚀 التشغيل المحلي

### 1. تثبيت المتطلبات
```bash
pip install -r requirements.txt
```

### 2. تشغيل التطبيق
```bash
python app.py
```

### 3. فتح الواجهة
افتح المتصفح على: **http://127.0.0.1:5000**

---

## 🐳 التشغيل باستخدام Docker

```bash
# بناء الصورة
docker build -t cv-generator .

# تشغيل الحاوية
docker run -p 7860:7860 cv-generator
```
ثم افتح: **http://localhost:7860**

---

## ☁️ النشر على السحابة (مجاني)

### Hugging Face Spaces
1. أنشئ مستودع (Space) جديد على Hugging Face من نوع **Docker**.
2. ارفع ملفات المشروع (اضغط Add file → Upload files).
3. سيقوم HF Spaces ببناء وتشغيل التطبيق تلقائياً ويعطيك رابطاً دائماً.

### Render.com
1. اربط مستودع GitHub الخاص بك.
2. اختر **Web Service** → **Docker**.
3. سيتم النشر مجاناً على نطاق فرعي `.onrender.com`.

---

## 📂 هيكل المشروع

```
cv-generator/
├── app.py              # خادم Flask الرئيسي
├── generator.py        # سكربت سطر الأوامر للتوليد السريع
├── requirements.txt    # تبعيات بايثون
├── Procfile            # أمر التشغيل للمنصات (Heroku/Render)
├── Dockerfile          # إعدادات Docker
├── cv_data.json        # ملف بيانات السيرة الذاتية
├── cv_template.html    # القالب الافتراضي الاحتياطي
├── templates/
│   ├── index.html      # واجهة المستخدم (لوحة التحكم)
│   ├── classic.html    # قالب كلاسيكي
│   └── modern.html     # قالب عصري
├── .gitignore
└── README.md
```

---

## 🛠️ التقنيات المستخدمة

- **Backend**: Python 3.12, Flask
- **Templating**: Jinja2
- **PDF Generation**: Microsoft Edge Headless (عبر subprocess) — لضمان دعم RTL والعربية المثالي
- **Frontend**: HTML5, CSS3 (CSS Variables), Vanilla JS
- **Deployment**: Docker, Gunicorn-ready

---

## 📝 الترخيص

هذا المشروع مفتوح المصدر ومتاح للاستخدام الشخصي والتجاري.