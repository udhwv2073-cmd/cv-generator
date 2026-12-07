import json
from pathlib import Path

import pytest

import cv_service


def sample_data(**overrides):
    data = {
        "template": "modern",
        "primary_color": "#2b6cb0",
        "name": "أحمد محمد",
        "job_title": "مطور برمجيات",
        "email": "ahmed@example.com",
        "phone": "0501234567",
        "photo": "",
        "summary": "مطور ويب.",
        "skills": ["Python", "Flask"],
        "experience": [{"company": "شركة", "role": "مطور", "years": "2022-2024"}],
        "projects": [{"title": "مشروع", "description": "وصف"}],
    }
    data.update(overrides)
    return data


def test_normalize_strict_rejects_invalid_types():
    with pytest.raises(cv_service.ValidationError):
        cv_service.normalize_cv_data({"skills": 5}, strict=True)
    with pytest.raises(cv_service.ValidationError):
        cv_service.normalize_cv_data({"experience": "bad"}, strict=True)
    with pytest.raises(cv_service.ValidationError):
        cv_service.normalize_cv_data({"template": "../etc/passwd"}, strict=True)


def test_normalize_lenient_recovers_and_defaults():
    data = cv_service.normalize_cv_data(
        {
            "template": "unknown",
            "primary_color": "red",
            "photo": 'x" onerror="alert(1)',
            "skills": "Python، Flask, Python",
            "experience": "bad",
        },
        strict=False,
    )
    assert data["template"] == cv_service.DEFAULT_TEMPLATE
    assert data["primary_color"] == cv_service.DEFAULT_COLOR
    assert data["photo"] == ""
    assert data["skills"] == ["Python", "Flask"]
    assert data["experience"] == []


def test_photo_url_validation():
    assert cv_service.is_safe_photo_url("https://example.com/a.png")
    assert cv_service.is_safe_photo_url("data:image/png;base64,iVBORw0KGgo=")
    assert not cv_service.is_safe_photo_url("javascript:alert(1)")
    assert not cv_service.is_safe_photo_url("file:///etc/passwd")
    assert not cv_service.is_safe_photo_url("data:image/svg+xml;base64,PHN2Zz4=")
    assert not cv_service.is_safe_photo_url('x" onerror="alert(1)')


def test_render_escapes_html_and_script_payloads():
    data = cv_service.normalize_cv_data(
        sample_data(
            name="<script>alert(1)</script>",
            summary='<img src=x onerror="alert(2)">',
            skills=["<b>bold</b>"],
        ),
        strict=True,
    )
    html = cv_service.render_cv_html(data)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<img src=x" not in html
    assert "&lt;b&gt;bold&lt;/b&gt;" in html


def test_load_data_quarantines_corrupt_file(tmp_path):
    path = tmp_path / "cv_data.json"
    path.write_text("{not valid json", encoding="utf-8")
    data = cv_service.load_data(path)
    assert data == cv_service.default_data()
    quarantined = list(tmp_path.glob("cv_data.corrupt-*.json"))
    assert len(quarantined) == 1
    assert quarantined[0].read_text(encoding="utf-8") == "{not valid json"


def test_save_data_creates_backup_and_is_valid_json(tmp_path):
    path = tmp_path / "cv_data.json"
    first = sample_data(name="الأول")
    second = sample_data(name="الثاني")
    cv_service.save_data(path, first)
    cv_service.save_data(path, second)

    raw = json.loads(path.read_text(encoding="utf-8"))
    active = raw.get("active_profile")
    name = raw["profiles"][active]["name"] if isinstance(raw.get("profiles"), dict) else raw["name"]
    assert name == "الثاني"
    backup = path.with_name("cv_data.json.bak")
    assert backup.is_file()
    raw_b = json.loads(backup.read_text(encoding="utf-8"))
    if isinstance(raw_b.get("profiles"), dict):
        name_b = raw_b["profiles"][raw_b.get("active_profile")]["name"]
    else:
        name_b = raw_b["name"]
    assert name_b == "الأول"


def test_generate_html_only(tmp_path):
    data = cv_service.normalize_cv_data(sample_data(), strict=True)
    html_path = tmp_path / "cv.html"
    result = cv_service.generate_cv_files(
        data,
        html_path,
        tmp_path / "cv.pdf",
        pdf_enabled=False,
    )
    assert result.html_ok is True
    assert result.pdf_ok is False
    assert "أحمد محمد" in html_path.read_text(encoding="utf-8")


def test_generate_with_pdf_disabled_removes_stale_pdf(tmp_path):
    data = cv_service.normalize_cv_data(sample_data(), strict=True)
    pdf_path = tmp_path / "cv.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    result = cv_service.generate_cv_files(
        data,
        tmp_path / "cv.html",
        pdf_path,
        pdf_enabled=False,
    )
    assert result.html_ok is True
    assert not pdf_path.exists()


def test_generate_pdf_without_browser_reports_error(tmp_path, monkeypatch):
    monkeypatch.setattr(cv_service, "find_browser", lambda: None)
    html_path = tmp_path / "cv.html"
    html_path.write_text("<html></html>", encoding="utf-8")
    ok, message = cv_service.generate_pdf(html_path, tmp_path / "cv.pdf")
    assert ok is False
    assert "Chromium" in message


def test_download_name_is_path_safe():
    name = cv_service.cv_download_name({"name": "../../etc/passwd"}, "pdf")
    assert "/" not in name
    assert not name.startswith(".")
    assert name.endswith(".pdf")
    assert cv_service.cv_download_name({}, "pdf") == "cv.pdf"

def test_normalize_new_sections_and_periods():
    data = cv_service.normalize_cv_data(
        sample_data(
            experience=[
                {
                    "company": "شركة",
                    "role": "مطور",
                    "start": "2022",
                    "current": "1",
                    "description": "بناء الخدمات",
                },
                {"company": "شركة قديمة", "years": "2019 - 2020"},
            ],
            education=[
                {
                    "institution": "جامعة الملك",
                    "degree": "بكالوريوس",
                    "field": "علوم الحاسب",
                    "years": "2018 - 2022",
                }
            ],
            certificates=[
                {
                    "name": "AWS",
                    "issuer": "Amazon",
                    "year": "2024",
                    "url": "https://example.com/cert",
                }
            ],
            languages=[{"name": "الإنجليزية", "level": "متقدم"}],
            links=[{"label": "GitHub", "url": "https://github.com/example"}],
            section_order=["summary", "skills", "summary", "experience", "غير معروف"],
        ),
        strict=True,
    )

    first = data["experience"][0]
    assert first["current"] is True
    assert first["period"] == "2022 - حتى الآن"
    assert data["experience"][1]["period"] == "2019 - 2020"
    assert data["education"][0]["field"] == "علوم الحاسب"
    assert data["certificates"][0]["url"] == "https://example.com/cert"
    assert data["languages"] == [{"name": "الإنجليزية", "level": "متقدم"}]
    assert data["links"] == [{"label": "GitHub", "url": "https://github.com/example"}]
    assert data["section_order"] == ["summary", "skills", "experience"]


def test_format_period_variants():
    assert cv_service.format_period("2022", "2024", False) == "2022 - 2024"
    assert cv_service.format_period("2022", "", True) == "2022 - حتى الآن"
    assert cv_service.format_period("", "", True) == "حتى الآن"
    assert cv_service.format_period("", "2024", False) == "2024"
    assert cv_service.format_period("", "", False) == ""


@pytest.mark.parametrize(
    "payload",
    [
        {"projects": [{"title": "x", "url": "javascript:alert(1)"}]},
        {"certificates": [{"name": "x", "url": "javascript:alert(1)"}]},
        {"links": [{"url": "javascript:alert(1)"}]},
    ],
)
def test_strict_rejects_unsafe_links(payload):
    with pytest.raises(cv_service.ValidationError):
        cv_service.normalize_cv_data(payload, strict=True)


def test_lenient_drops_unsafe_links():
    data = cv_service.normalize_cv_data(
        {
            "projects": [{"title": "x", "url": "javascript:alert(1)"}],
            "certificates": [{"name": "c", "url": "javascript:alert(1)"}],
            "links": [{"label": "bad", "url": "javascript:alert(1)"}],
        },
        strict=False,
    )
    assert data["projects"][0]["url"] == ""
    assert data["certificates"][0]["url"] == ""
    assert data["links"] == []


def test_render_new_sections_respects_custom_order():
    data = cv_service.normalize_cv_data(
        sample_data(
            education=[
                {
                    "institution": "جامعة الملك",
                    "degree": "بكالوريوس",
                    "field": "علوم الحاسب",
                    "years": "2018 - 2022",
                }
            ],
            certificates=[{"name": "AWS", "issuer": "Amazon", "year": "2024"}],
            languages=[{"name": "الإنجليزية", "level": "متقدم"}],
            links=[{"label": "GitHub", "url": "https://github.com/example"}],
            section_order=[
                "languages",
                "education",
                "certificates",
                "links",
                "summary",
            ],
        ),
        strict=True,
    )
    html = cv_service.render_cv_html(data)

    for value in ("الإنجليزية", "جامعة الملك", "AWS", "GitHub"):
        assert value in html
    assert (
        html.index("اللغات")
        < html.index("التعليم")
        < html.index("الشهادات")
        < html.index("الروابط")
        < html.index("نبذة عني")
    )
    assert "المهارات" not in html


def test_ats_template_renders():
    data = cv_service.normalize_cv_data(sample_data(template="ats"), strict=True)
    html = cv_service.render_cv_html(data)
    assert "أحمد محمد" in html
    assert "الخبرات العملية" in html


def test_analyze_job_match_is_local_and_reports_gaps():
    data = cv_service.normalize_cv_data(
        sample_data(
            summary="مطور Python و Flask",
            skills=["Python", "Flask", "Docker"],
        ),
        strict=True,
    )
    result = cv_service.analyze_job_match(
        data, "مطلوب مطور Python يجيد Flask و Kubernetes"
    )

    assert 0 <= result["score"] <= 100
    assert result["total"] > 0
    assert "Python" in result["matched"]
    assert "Kubernetes" in result["missing"]


def test_pdf_is_cached_until_html_changes(tmp_path, monkeypatch):
    calls = []

    def fake_generate_pdf(html_path, pdf_path, *, timeout=60):
        calls.append(1)
        Path(pdf_path).write_bytes(b"%PDF-1.4\n" + b"x" * 200 + b"\n%%EOF\n")
        return True, ""

    monkeypatch.setattr(cv_service, "generate_pdf", fake_generate_pdf)

    html_path = tmp_path / "cv.html"
    pdf_path = tmp_path / "cv.pdf"
    data = cv_service.normalize_cv_data(sample_data(), strict=True)

    first = cv_service.generate_cv_files(data, html_path, pdf_path)
    assert first.pdf_ok is True
    assert len(calls) == 1
    assert Path(str(pdf_path) + ".sha256").is_file()

    second = cv_service.generate_cv_files(data, html_path, pdf_path)
    assert second.pdf_ok is True
    assert len(calls) == 1

    changed = cv_service.normalize_cv_data(sample_data(name="اسم آخر"), strict=True)
    third = cv_service.generate_cv_files(changed, html_path, pdf_path)
    assert third.pdf_ok is True
    assert len(calls) == 2
