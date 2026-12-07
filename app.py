import json
import os
import subprocess
from flask import Flask, render_template, request, send_file, jsonify

app = Flask(__name__)

DATA_FILE = 'cv_data.json'
HTML_OUTPUT = 'my_cv.html'
PDF_OUTPUT = 'my_cv.pdf'

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_data(data):
    with open(DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def generate_cv_files(data):
    template_name = data.get('template', 'classic')
    template_path = os.path.join('templates', f'{template_name}.html')
    
    if not os.path.exists(template_path):
        template_path = 'cv_template.html'

    with open(template_path, 'r', encoding='utf-8') as f:
        template_content = f.read()

    from jinja2 import Template
    template = Template(template_content)
    rendered_html = template.render(data)

    with open(HTML_OUTPUT, 'w', encoding='utf-8') as f:
        f.write(rendered_html)

    # توليد PDF باستخدام Edge
    abs_html = os.path.abspath(HTML_OUTPUT)
    abs_pdf = os.path.abspath(PDF_OUTPUT)
    
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    ]
    
    edge_bin = next((p for p in edge_paths if os.path.exists(p)), None)
    if edge_bin:
        cmd = [edge_bin, "--headless", "--no-sandbox", f"--print-to-pdf={abs_pdf}", abs_html]
        subprocess.run(cmd, capture_output=True, text=True)

@app.route('/', methods=['GET', 'POST'])
def index():
    data = load_data()
    message = None
    
    if request.method == 'POST':
        # استقبال المهارات
        skills_raw = request.form.get('skills', '')
        skills_list = [s.strip() for s in skills_raw.split(',') if s.strip()]
        
        # استقبال الخبرات الديناميكية
        companies = request.form.getlist('exp_company[]')
        roles = request.form.getlist('exp_role[]')
        years = request.form.getlist('exp_years[]')
        
        experience_list = []
        for i in range(len(companies)):
            if companies[i].strip():
                experience_list.append({
                    "company": companies[i],
                    "role": roles[i] if i < len(roles) else "",
                    "years": years[i] if i < len(years) else ""
                })

        # استقبال المشاريع الديناميكية
        proj_titles = request.form.getlist('proj_title[]')
        proj_descs = request.form.getlist('proj_desc[]')
        
        projects_list = []
        for i in range(len(proj_titles)):
            if proj_titles[i].strip():
                projects_list.append({
                    "title": proj_titles[i],
                    "description": proj_descs[i] if i < len(proj_descs) else ""
                })

        updated_data = {
            "template": request.form.get('template'),
            "primary_color": request.form.get('primary_color', '#2b6cb0'),
            "name": request.form.get('name'),
            "job_title": request.form.get('job_title'),
            "email": request.form.get('email'),
            "phone": request.form.get('phone'),
            "photo": request.form.get('photo'),
            "summary": request.form.get('summary'),
            "skills": skills_list,
            "experience": experience_list,
            "projects": projects_list
        }
        
        save_data(updated_data)
        generate_cv_files(updated_data)
        data = updated_data
        message = "تم تحديث السيرة الذاتية وتوليد ملفات PDF و HTML بنجاح!"
        
    return render_template('index.html', data=data, message=message)

@app.route('/preview')
def preview():
    if os.path.exists(HTML_OUTPUT):
        with open(HTML_OUTPUT, 'r', encoding='utf-8') as f:
            return f.read()
    return "لا توجد سيرة ذاتية مولدة بعد."

@app.route('/download')
def download():
    if os.path.exists(PDF_OUTPUT):
        return send_file(PDF_OUTPUT, as_attachment=True)
    return "ملف PDF غير موجود."

@app.route('/export-json')
def export_json():
    if os.path.exists(DATA_FILE):
        return send_file(DATA_FILE, as_attachment=True)
    return "ملف البيانات غير موجود."

@app.route('/import-json', methods=['POST'])
def import_json():
    if 'file' in request.files:
        file = request.files['file']
        if file.filename.endswith('.json'):
            file.save(DATA_FILE)
            data = load_data()
            generate_cv_files(data)
            return jsonify({"success": True})
    return jsonify({"success": False})

import os

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"Server running at port {port}")
    app.run(debug=False, host='0.0.0.0', port=port)
