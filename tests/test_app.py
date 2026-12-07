import io
import json
import re
import zipfile
from pathlib import Path


def csrf_token(client, path="/"):
    response = client.get(path)
    assert response.status_code == 200
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))
    assert match, "CSRF token not found"
    return match.group(1)


def form_data(token, **overrides):
    data = {
        "csrf_token": token,
        "template": "modern",
        "primary_color": "#2b6cb0",
        "name": "أحمد محمد",
        "job_title": "مطور برمجيات",
        "email": "ahmed@example.com",
        "phone": "0501234567",
        "photo": "",
        "summary": "مطور ويب.",
        "skills": "Python, Flask",
        "exp_company[]": ["شركة التكنولوجيا"],
        "exp_role[]": ["مطور"],
        "exp_years[]": ["2022 - 2024"],
        "proj_title[]": ["منصة"],
        "proj_desc[]": ["وصف المشروع"],
    }
    data.update(overrides)
    return data

def saved_cv(app):
    raw = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("profiles"), dict):
        active = raw.get("active_profile") or next(iter(raw["profiles"]))
        return raw["profiles"][active]
    return raw


def full_form_data(token):
    data = form_data(token)
    data.update(
        {
            "exp_start[]": ["2022"],
            "exp_end[]": [""],
            "exp_current[]": ["1"],
            "exp_description[]": ["بناء الخدمات ومتابعة الإنتاج"],
            "proj_url[]": ["https://example.com/project"],
            "edu_institution[]": ["جامعة الملك"],
            "edu_degree[]": ["بكالوريوس"],
            "edu_field[]": ["علوم الحاسب"],
            "edu_years[]": ["2018 - 2022"],
            "cert_name[]": ["AWS"],
            "cert_issuer[]": ["Amazon"],
            "cert_year[]": ["2024"],
            "cert_url[]": ["https://example.com/cert"],
            "lang_name[]": ["الإنجليزية"],
            "lang_level[]": ["متقدم"],
            "link_label[]": ["GitHub"],
            "link_url[]": ["https://github.com/example"],
            "section_order": (
                "summary,skills,experience,education,certificates,languages,links"
            ),
        }
    )
    return data


def test_index_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "مولّد السيرة الذاتية" in response.get_data(as_text=True)


def test_post_without_csrf_is_rejected(client):
    response = client.post("/", data=form_data(""))
    assert response.status_code == 400


def test_post_with_non_ascii_csrf_is_rejected(client):
    # يجب أن يعالج الرمز غير الصالح كطلب مرفوض، لا أن يرفع استثناء 500.
    csrf_token(client)
    response = client.post("/", data=form_data("رمز-عربي"))
    assert response.status_code == 400


def test_post_saves_data_and_generates_html(app, client):
    token = csrf_token(client)
    response = client.post("/", data=form_data(token))
    assert response.status_code == 302

    saved = saved_cv(app)
    assert saved["name"] == "أحمد محمد"
    assert saved["skills"] == ["Python", "Flask"]

    html_path = Path(app.config["HTML_OUTPUT"])
    assert html_path.is_file()
    assert "أحمد محمد" in html_path.read_text(encoding="utf-8")


def test_generated_html_escapes_xss_payload(app, client):
    token = csrf_token(client)
    payload = "<script>alert(1)</script>"
    response = client.post(
        "/",
        data=form_data(token, name=payload, summary='<img src=x onerror="alert(2)">'),
    )
    assert response.status_code == 302

    html = Path(app.config["HTML_OUTPUT"]).read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<img src=x" not in html


def test_invalid_photo_blanked_and_warned(app, client):
    token = csrf_token(client)
    response = client.post("/", data=form_data(token, photo='x" onerror="alert(1)'), follow_redirects=True)
    assert response.status_code == 200
    assert "تم تجاهل رابط الصورة" in response.get_data(as_text=True)

    saved = saved_cv(app)
    assert saved["photo"] == ""
    html = Path(app.config["HTML_OUTPUT"]).read_text(encoding="utf-8")
    assert "onerror" not in html


def test_import_invalid_json_does_not_overwrite(app, client):
    token = csrf_token(client)
    data_file = Path(app.config["DATA_FILE"])
    data_file.write_text("{}", encoding="utf-8")

    response = client.post(
        "/import-json",
        data={
            "csrf_token": token,
            "file": (io.BytesIO(b"{broken"), "cv.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert data_file.read_text(encoding="utf-8") == "{}"


def test_import_rejects_path_traversal_template(app, client):
    token = csrf_token(client)
    payload = {"template": "../cv_template", "name": "x"}
    response = client.post(
        "/import-json",
        data={
            "csrf_token": token,
            "file": (io.BytesIO(json.dumps(payload).encode("utf-8")), "cv.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "القالب" in response.get_json()["error"]


def test_import_valid_json_and_preview(app, client):
    token = csrf_token(client)
    payload = {
        "template": "classic",
        "primary_color": "#123456",
        "name": "سارة علي",
        "job_title": "مهندسة",
        "email": "sara@example.com",
        "phone": "0555555555",
        "summary": "مهندسة برمجيات.",
        "skills": ["Python"],
        "experience": [],
        "projects": [],
    }
    response = client.post(
        "/import-json",
        data={
            "csrf_token": token,
            "file": (io.BytesIO(json.dumps(payload).encode("utf-8")), "cv.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json()["success"] is True

    preview = client.get("/preview")
    assert preview.status_code == 200
    assert "سارة علي" in preview.get_data(as_text=True)

    exported = client.get("/export-json")
    assert exported.status_code == 200


def test_export_json_recovers_from_corrupt_file(app, client):
    data_file = Path(app.config["DATA_FILE"])
    data_file.write_text("{not valid", encoding="utf-8")

    response = client.get("/export-json")
    assert response.status_code == 200
    payload = json.loads(response.get_data(as_text=True))
    assert payload["name"] == ""
    assert not data_file.exists()
    assert list(data_file.parent.glob("cv_data.corrupt-*.json"))


def test_download_is_hidden_when_pdf_disabled(app, client):
    Path(app.config["PDF_OUTPUT"]).write_bytes(b"%PDF-1.4\n")
    assert client.get("/download").status_code == 404

    page = client.get("/").get_data(as_text=True)
    assert "تحميل PDF" not in page


def test_preview_and_download_missing(client):
    assert client.get("/preview").status_code == 404
    assert client.get("/download").status_code == 404


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert isinstance(payload["pdf_engine_available"], bool)
    assert isinstance(payload["pdf_enabled"], bool)


def test_auth_gate_and_login(auth_app):
    client = auth_app.test_client()
    response = client.get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    token = csrf_token(client, "/login")
    failed = client.post(
        "/login",
        data={"csrf_token": token, "password": "wrong"},
        follow_redirects=True,
    )
    assert "كلمة المرور غير صحيحة" in failed.get_data(as_text=True)

    token = csrf_token(client, "/login")
    success = client.post(
        "/login",
        data={"csrf_token": token, "password": "correct horse battery staple"},
        follow_redirects=True,
    )
    assert success.status_code == 200
    assert "مولّد السيرة الذاتية" in success.get_data(as_text=True)

    index_token = csrf_token(client)
    logout = client.post("/logout", data={"csrf_token": index_token})
    assert logout.status_code == 302
    assert client.get("/").status_code == 302


def test_import_requires_login_when_auth_enabled(auth_app):
    client = auth_app.test_client()
    response = client.post(
        "/import-json",
        data={"file": (io.BytesIO(b"{}"), "cv.json")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 401
    assert response.get_json()["success"] is False


def test_auth_supports_unicode_password(unicode_auth_app):
    client = unicode_auth_app.test_client()
    token = csrf_token(client, "/login")
    response = client.post(
        "/login",
        data={"csrf_token": token, "password": "كلمة-مرور-قوية"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "مولّد السيرة الذاتية" in response.get_data(as_text=True)

def test_post_saves_new_sections_and_periods(app, client):
    token = csrf_token(client)
    response = client.post("/", data=full_form_data(token))
    assert response.status_code == 302

    saved = saved_cv(app)
    assert saved["experience"][0]["period"] == "2022 - حتى الآن"
    assert saved["experience"][0]["description"] == "بناء الخدمات ومتابعة الإنتاج"
    assert saved["projects"][0]["url"] == "https://example.com/project"
    assert saved["education"][0]["institution"] == "جامعة الملك"
    assert saved["certificates"][0]["name"] == "AWS"
    assert saved["languages"][0]["name"] == "الإنجليزية"
    assert saved["links"][0]["url"] == "https://github.com/example"
    assert saved["section_order"][0] == "summary"
    assert "projects" not in saved["section_order"]

    html = Path(app.config["HTML_OUTPUT"]).read_text(encoding="utf-8")
    for value in ("جامعة الملك", "AWS", "الإنجليزية", "GitHub", "بناء الخدمات"):
        assert value in html


def test_preview_post_returns_live_html(client):
    token = csrf_token(client)
    response = client.post("/preview", data=full_form_data(token))
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"

    html = response.get_data(as_text=True)
    assert "أحمد محمد" in html
    assert "جامعة الملك" in html
    assert "الإنجليزية" in html


def test_preview_post_requires_csrf(client):
    response = client.post("/preview", data=full_form_data(""))
    assert response.status_code == 400


def test_analyze_job_endpoint(client):
    token = csrf_token(client)
    response = client.post(
        "/analyze-job",
        data={
            "csrf_token": token,
            "job_description": "مطلوب مطور Python يجيد Flask و Kubernetes",
            "name": "أحمد محمد",
            "job_title": "مطور برمجيات",
            "summary": "مطور Python",
            "skills": "Python, Flask",
        },
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert "Python" in payload["matched"]
    assert "Kubernetes" in payload["missing"]
    assert 0 <= payload["score"] <= 100

    empty = client.post(
        "/analyze-job", data={"csrf_token": token, "job_description": ""}
    )
    assert empty.status_code == 400
    assert empty.get_json()["success"] is False

    too_long = client.post(
        "/analyze-job",
        data={"csrf_token": token, "job_description": "س" * 20_001},
    )
    assert too_long.status_code == 400


def test_download_docx_contains_new_sections(app, client):
    token = csrf_token(client)
    client.post("/", data=full_form_data(token))

    response = client.get("/download-docx")
    assert response.status_code == 200
    assert "wordprocessingml.document" in response.mimetype
    assert response.data[:2] == b"PK"
    assert response.headers["Cache-Control"] == "no-store"

    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        document_xml = archive.read("word/document.xml").decode("utf-8")
    for value in ("أحمد محمد", "جامعة الملك", "AWS", "الإنجليزية"):
        assert value in document_xml


def test_download_docx_works_without_saved_data(client):
    response = client.get("/download-docx")
    assert response.status_code == 200
    assert response.data[:2] == b"PK"


def test_csp_allows_srcdoc_preview(client):
    csp = client.get("/").headers["Content-Security-Policy"]
    assert "frame-src" in csp
    assert "about:" in csp

def test_analyze_job_returns_section_scores(client):
    token = csrf_token(client)
    response = client.post(
        "/analyze-job",
        data={
            "csrf_token": token,
            "job_description": "مطلوب مطور Python يجيد Flask و Kubernetes",
            "summary": "مطور Python",
            "skills": "Python, Flask",
            "exp_company[]": [""],
            "exp_role[]": [""],
            "exp_years[]": [""],
            "proj_title[]": [""],
            "proj_desc[]": [""],
        },
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert "sections" in payload
    labels = {item["label"] for item in payload["sections"]}
    assert "المهارات" in labels
    skills = next(item for item in payload["sections"] if item["key"] == "skills")
    assert skills["score"] >= 0
    assert skills["total"] == payload["total"]


def test_profile_create_switch_duplicate_delete(app, client):
    token = csrf_token(client)
    # create
    r = client.post("/profiles", data={"csrf_token": token, "action": "new", "new_name": "سيرة مطور"})
    assert r.status_code == 302
    store = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
    assert "سيرة مطور" in store["profiles"]
    assert store["active_profile"] == "سيرة مطور"

    # save data into active profile
    token = csrf_token(client)
    client.post("/", data=form_data(token, name="اسم المطور"))
    store = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
    assert store["profiles"]["سيرة مطور"]["name"] == "اسم المطور"

    # duplicate
    token = csrf_token(client)
    r = client.post("/profiles", data={"csrf_token": token, "action": "duplicate", "profile_name": "سيرة مطور", "new_name": "نسخة"})
    assert r.status_code == 302
    store = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
    assert store["profiles"]["نسخة"]["name"] == "اسم المطور"

    # switch
    token = csrf_token(client)
    r = client.post("/profiles", data={"csrf_token": token, "action": "switch", "profile_name": "سيرة مطور"})
    assert r.status_code == 302
    store = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
    assert store["active_profile"] == "سيرة مطور"

    # delete
    token = csrf_token(client)
    r = client.post("/profiles", data={"csrf_token": token, "action": "delete", "profile_name": "نسخة"})
    assert r.status_code == 302
    store = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
    assert "نسخة" not in store["profiles"]


def test_new_templates_render(client):
    for template in ("formal", "elegant"):
        token = csrf_token(client)
        data = full_form_data(token)
        data["template"] = template
        resp = client.post("/preview", data=data)
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "أحمد محمد" in html
