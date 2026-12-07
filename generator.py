import json
import os
import subprocess
from jinja2 import Template

# 1. قراءة البيانات
with open('cv_data.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

# 2. تحديد وقراءة القالب المطلوب
template_name = data.get('template', 'classic')
template_path = os.path.join('templates', f'{template_name}.html')

if not os.path.exists(template_path):
    print(f"القالب '{template_name}' غير موجود، سيتم استخدام القالب الافتراضي.")
    template_path = 'cv_template.html'

with open(template_path, 'r', encoding='utf-8') as f:
    template_content = f.read()

# 3. دمج البيانات بالقالب
template = Template(template_content)
rendered_html = template.render(data)

# 4. حفظ ملف HTML النهائي
html_filename = 'my_cv.html'
pdf_filename = 'my_cv.pdf'

with open(html_filename, 'w', encoding='utf-8') as f:
    f.write(rendered_html)

print(f"تم إنشاء ملف my_cv.html بنجاح باستخدام القالب: '{template_name}'!")

# 5. تحويل HTML إلى PDF باستخدام متصفح Edge
def generate_pdf():
    abs_html = os.path.abspath(html_filename)
    abs_pdf = os.path.abspath(pdf_filename)
    
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    ]
    
    edge_bin = None
    for path in edge_paths:
        if os.path.exists(path):
            edge_bin = path
            break
            
    if edge_bin:
        cmd = [
            edge_bin,
            "--headless",
            "--no-sandbox",
            f"--print-to-pdf={abs_pdf}",
            abs_html
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if os.path.exists(abs_pdf):
            print("تم إنشاء ملف my_cv.pdf بنجاح وبشكل احترافي!")
            return True
    print("تعذر العثور على متصفح Edge لتوليد PDF تلقائياً.")
    return False

generate_pdf()
