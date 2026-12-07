import io
import json
import re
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

    saved = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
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

    saved = json.loads(Path(app.config["DATA_FILE"]).read_text(encoding="utf-8"))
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
