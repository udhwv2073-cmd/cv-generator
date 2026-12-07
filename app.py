"""خادم Flask لمولّد السيرة الذاتية."""

from __future__ import annotations

import hmac
import io
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

import cv_service
import docx_export
from cv_service import ValidationError

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


def _load_secret_key() -> str:
    """مفتاح جلسات ثابت: من البيئة أو من ملف محلي غير متعقَّب."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key

    key_path = BASE_DIR / ".secret_key"
    try:
        if key_path.is_file():
            value = key_path.read_text(encoding="utf-8").strip()
            if len(value) >= 32:
                return value
        value = secrets.token_hex(32)
        key_path.write_text(value, encoding="utf-8")
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        return value
    except OSError as exc:
        logger.warning("تعذر حفظ مفتاح الجلسات في %s: %s", key_path, exc)
        return secrets.token_hex(32)


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        DATA_FILE=os.environ.get("CV_DATA_FILE", str(BASE_DIR / "cv_data.json")),
        HTML_OUTPUT=os.environ.get("CV_HTML_OUTPUT", str(BASE_DIR / "my_cv.html")),
        PDF_OUTPUT=os.environ.get("CV_PDF_OUTPUT", str(BASE_DIR / "my_cv.pdf")),
        APP_PASSWORD=os.environ.get("APP_PASSWORD", ""),
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        MAX_FORM_MEMORY_SIZE=8 * 1024 * 1024,
        MAX_IMPORT_BYTES=cv_service.MAX_IMPORT_BYTES,
        PDF_ENABLED=os.environ.get("CV_PDF_ENABLED", "1") != "0",
        PDF_TIMEOUT=_env_int("CV_PDF_TIMEOUT", 60),
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
        CSRF_ENABLED=True,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _load_secret_key()

    if not app.config["APP_PASSWORD"]:
        logger.warning(
            "APP_PASSWORD غير مضبوط: التطبيق بلا مصادقة. لا تنشره على الإنترنت "
            "بدون ضبط كلمة مرور."
        )

    # يجعل حفظ البيانات وتوليد المخرجات عملية واحدة متسلسلة،
    # حتى لا تتغلب مخرجات طلب قديم على بيانات طلب أحدث.
    update_lock = threading.Lock()

    # ------------------------------------------------------------------ CSRF
    def csrf_token() -> str:
        token = session.get("_csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def require_auth():
        password = app.config["APP_PASSWORD"]
        if not password:
            return None
        if request.endpoint in {"login", "healthz", "static"}:
            return None
        if session.get("authenticated"):
            return None
        if request.path.startswith("/import-json"):
            return (
                jsonify(success=False, error="يجب تسجيل الدخول أولاً."),
                401,
            )
        return redirect(url_for("login"))

    @app.before_request
    def protect_csrf():
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None
        expected = session.get("_csrf_token", "")
        supplied = request.form.get("csrf_token", "") or request.headers.get(
            "X-CSRF-Token", ""
        )
        if not expected or not supplied or not hmac.compare_digest(
            str(expected).encode("utf-8"), str(supplied).encode("utf-8")
        ):
            message = "رمز الحماية (CSRF) غير صالح أو منتهي. أعد تحميل الصفحة وحاول مجدداً."
            if request.path.startswith("/import-json"):
                return jsonify(success=False, error=message), 400
            abort(400, description=message)
        return None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "img-src 'self' data: http: https:; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; "
            "frame-src 'self' about: data: blob:; "
            "form-action 'self'; "
            "base-uri 'none'; "
            "frame-ancestors 'none'",
        )
        return response

    @app.context_processor
    def inject_layout_flags():
        return {
            "auth_enabled": bool(app.config["APP_PASSWORD"]),
            "authenticated": bool(session.get("authenticated")),
            "has_html": Path(app.config["HTML_OUTPUT"]).is_file(),
            "has_pdf": bool(app.config["PDF_ENABLED"])
            and Path(app.config["PDF_OUTPUT"]).is_file(),
            "section_labels": cv_service.SECTION_LABELS,
            "all_sections": list(cv_service.DEFAULT_SECTION_ORDER),
        }

    # --------------------------------------------------------------- الصفحات
    @app.route("/", methods=["GET", "POST"])
    def index():
        if request.method == "POST":
            data = _data_from_form(request.form)
            requested_profile = (request.form.get("profile_name") or "").strip()
            warnings: list[str] = []
            if request.form.get("photo", "").strip() and not cv_service.is_safe_photo_url(
                request.form.get("photo", "").strip()
            ):
                warnings.append(
                    "تم تجاهل رابط الصورة لأنه غير صالح. استخدم رابط http/https "
                    "أو صورة data:image آمنة."
                )

            try:
                with update_lock:
                    store = cv_service.load_store(app.config["DATA_FILE"])
                    profile_name = requested_profile or store["active_profile"]
                    data = cv_service.normalize_cv_data(data, strict=False)
                    store["active_profile"] = profile_name
                    store["profiles"][profile_name] = data
                    cv_service.save_store(app.config["DATA_FILE"], store)
                    result = cv_service.generate_cv_files(
                        data,
                        app.config["HTML_OUTPUT"],
                        app.config["PDF_OUTPUT"],
                        timeout=app.config["PDF_TIMEOUT"],
                        pdf_enabled=app.config["PDF_ENABLED"],
                    )
            except (OSError, ValidationError) as exc:
                logger.exception("تعذر حفظ بيانات السيرة: %s", exc)
                flash("تعذر حفظ البيانات. راجع سجل الخادم.", "error")
                return redirect(url_for("index"))

            for warning in warnings:
                flash(warning, "warning")

            if not result.html_ok:
                flash(
                    "تم حفظ البيانات، لكن تعذر توليد الملفات: "
                    + (result.message or "سبب غير معروف."),
                    "error",
                )
            elif not app.config["PDF_ENABLED"]:
                flash(
                    "تم تحديث السيرة الذاتية وتوليد ملف HTML (توليد PDF معطّل).",
                    "success",
                )
            elif result.pdf_ok:
                flash("تم تحديث السيرة الذاتية وتوليد ملفي HTML و PDF بنجاح.", "success")
            else:
                flash(
                    "تم حفظ السيرة وتوليد ملف HTML، لكن تعذر إنشاء PDF: "
                    + (result.message or "سبب غير معروف."),
                    "warning",
                )
            return redirect(url_for("index"))

        store = cv_service.load_store(app.config["DATA_FILE"])
        active = store["active_profile"]
        data = store["profiles"].get(active, cv_service.default_data())
        return render_template(
            "index.html",
            data=data,
            profiles=list(store["profiles"].keys()),
            active_profile=active,
        )

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not app.config["APP_PASSWORD"]:
            return redirect(url_for("index"))
        if session.get("authenticated"):
            return redirect(url_for("index"))

        if request.method == "POST":
            supplied = request.form.get("password", "")
            if hmac.compare_digest(
                supplied.encode("utf-8"), app.config["APP_PASSWORD"].encode("utf-8")
            ):
                session.clear()
                session["authenticated"] = True
                session["_csrf_token"] = secrets.token_urlsafe(32)
                return redirect(url_for("index"))
            time.sleep(0.3)
            flash("كلمة المرور غير صحيحة.", "error")
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        flash("تم تسجيل الخروج.", "success")
        return redirect(url_for("index"))

    @app.route("/preview", methods=["GET", "POST"])
    def preview():
        if request.method == "POST":
            data = cv_service.normalize_cv_data(
                _data_from_form(request.form), strict=False
            )
            response = app.response_class(
                cv_service.render_cv_html(data), mimetype="text/html"
            )
            response.headers["Cache-Control"] = "no-store"
            return response

        path = Path(app.config["HTML_OUTPUT"])
        if not path.is_file():
            abort(404, description="لم يتم توليد السيرة الذاتية بعد.")
        response = send_file(
            path,
            mimetype="text/html",
            download_name="cv.html",
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/download")
    def download():
        if not app.config["PDF_ENABLED"]:
            abort(404, description="توليد PDF معطّل حالياً.")
        path = Path(app.config["PDF_OUTPUT"])
        if not path.is_file():
            abort(404, description="ملف PDF غير موجود. أعد توليد السيرة أولاً.")
        data = cv_service.load_data(app.config["DATA_FILE"])
        response = send_file(
            path,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=cv_service.cv_download_name(data, "pdf"),
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/profiles")
    def manage_profiles():
        action = (request.form.get("action") or "").strip()
        target = (request.form.get("profile_name") or "").strip()
        new_name = (request.form.get("new_name") or "").strip()
        try:
            with update_lock:
                store = cv_service.load_store(app.config["DATA_FILE"])
                profiles = store["profiles"]
                active = store["active_profile"]

                if action == "switch":
                    name = cv_service._clean_profile_name(target, fallback=active)
                    if name not in profiles:
                        flash("السيرة المطلوبة غير موجودة.", "error")
                    else:
                        store["active_profile"] = name
                        cv_service.save_store(app.config["DATA_FILE"], store)
                        flash(f"تم فتح السيرة: {name}", "success")

                elif action == "new":
                    name = cv_service._clean_profile_name(new_name or "سيرة جديدة")
                    base = name
                    i = 2
                    while name in profiles and i < 200:
                        name = f"{base} ({i})"
                        i += 1
                    if name in profiles:
                        flash("تعذر إنشاء اسم فريد للسيرة.", "error")
                    elif len(profiles) >= cv_service.MAX_PROFILES:
                        flash("تم الوصول للحد الأقصى من السير.", "error")
                    else:
                        profiles[name] = cv_service.default_data()
                        store["active_profile"] = name
                        cv_service.save_store(app.config["DATA_FILE"], store)
                        flash(f"تم إنشاء سيرة جديدة: {name}", "success")

                elif action == "duplicate":
                    source = cv_service._clean_profile_name(target, fallback=active)
                    if source not in profiles:
                        source = active
                    name = cv_service._clean_profile_name(new_name or f"{source} نسخة")
                    base = name
                    i = 2
                    while name in profiles and i < 200:
                        name = f"{base} ({i})"
                        i += 1
                    if len(profiles) >= cv_service.MAX_PROFILES:
                        flash("تم الوصول للحد الأقصى من السير.", "error")
                    else:
                        profiles[name] = json.loads(json.dumps(profiles[source], ensure_ascii=False))
                        store["active_profile"] = name
                        cv_service.save_store(app.config["DATA_FILE"], store)
                        flash(f"تم نسخ السيرة إلى: {name}", "success")

                elif action == "rename":
                    source = cv_service._clean_profile_name(target, fallback=active)
                    name = cv_service._clean_profile_name(new_name)
                    if source not in profiles:
                        flash("السيرة المطلوبة غير موجودة.", "error")
                    elif not new_name.strip():
                        flash("اكتب اسمًا جديدًا للسيرة.", "error")
                    elif name in profiles and name != source:
                        flash("يوجد ملف بنفس الاسم.", "error")
                    else:
                        profiles[name] = profiles.pop(source)
                        if active == source:
                            store["active_profile"] = name
                        cv_service.save_store(app.config["DATA_FILE"], store)
                        flash("تمت إعادة تسمية السيرة.", "success")

                elif action == "delete":
                    source = cv_service._clean_profile_name(target, fallback=active)
                    if source not in profiles:
                        flash("السيرة المطلوبة غير موجودة.", "error")
                    elif len(profiles) <= 1:
                        flash("لا يمكن حذف السيرة الوحيدة.", "error")
                    else:
                        del profiles[source]
                        if active == source:
                            store["active_profile"] = next(iter(profiles))
                        cv_service.save_store(app.config["DATA_FILE"], store)
                        flash("تم حذف السيرة.", "success")
                else:
                    flash("إجراء غير معروف.", "error")
        except (OSError, ValidationError) as exc:
            logger.exception("تعذر تنفيذ إجراء الملفات: %s", exc)
            flash("تعذر تنفيذ الإجراء. راجع سجل الخادم.", "error")
        return redirect(url_for("index"))

    @app.get("/download-docx")
    def download_docx():
        data = cv_service.load_data(app.config["DATA_FILE"])
        try:
            payload = docx_export.build_docx(data)
        except Exception as exc:  # noqa: BLE001 - نحمي المستخدم من تفاصيل داخلية
            logger.exception("تعذر إنشاء ملف Word: %s", exc)
            abort(500, description="تعذر إنشاء ملف Word. راجع سجل الخادم.")

        response = send_file(
            io.BytesIO(payload),
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
            as_attachment=True,
            download_name=cv_service.cv_download_name(data, "docx"),
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/export-json")
    def export_json():
        path = Path(app.config["DATA_FILE"])
        if not path.is_file():
            abort(404, description="ملف البيانات غير موجود بعد.")
        # نصدّر نسخة منظفة من البيانات بدل الملف الخام، حتى لو كان تالفاً
        # (load_data ينقل الملف التالف جانباً، فلا يصح تمرير مساره إلى send_file).
        data = cv_service.load_data(app.config["DATA_FILE"])
        payload = (
            json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        response = send_file(
            io.BytesIO(payload),
            mimetype="application/json",
            as_attachment=True,
            download_name=cv_service.cv_download_name(data, "json"),
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/import-json")
    def import_json():
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return jsonify(success=False, error="لم يتم اختيار ملف JSON."), 400
        if not upload.filename.lower().endswith(".json"):
            return jsonify(success=False, error="الملف يجب أن يكون بصيغة .json."), 400

        limit = min(
            int(app.config.get("MAX_IMPORT_BYTES", cv_service.MAX_IMPORT_BYTES)),
            int(app.config["MAX_CONTENT_LENGTH"]),
        )
        raw_bytes = upload.read(limit + 1)
        if len(raw_bytes) > limit:
            return (
                jsonify(success=False, error="حجم ملف JSON أكبر من الحد المسموح."),
                413,
            )

        try:
            payload = json.loads(raw_bytes.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return jsonify(success=False, error="ملف JSON غير صالح."), 400

        try:
            data = cv_service.normalize_cv_data(payload, strict=True)
        except ValidationError as exc:
            return jsonify(success=False, error=str(exc)), 400

        try:
            with update_lock:
                cv_service.save_data(app.config["DATA_FILE"], data)
                result = cv_service.generate_cv_files(
                    data,
                    app.config["HTML_OUTPUT"],
                    app.config["PDF_OUTPUT"],
                    timeout=app.config["PDF_TIMEOUT"],
                    pdf_enabled=app.config["PDF_ENABLED"],
                )
        except OSError as exc:
            logger.exception("تعذر حفظ البيانات المستوردة: %s", exc)
            return jsonify(success=False, error="تعذر حفظ البيانات."), 500

        if not result.html_ok:
            return (
                jsonify(
                    success=False,
                    error="تم استيراد البيانات، لكن تعذر توليد ملف HTML: "
                    + (result.message or "سبب غير معروف."),
                ),
                500,
            )
        warning = None
        if app.config["PDF_ENABLED"] and not result.pdf_ok:
            warning = (
                "تم استيراد البيانات، لكن تعذر إنشاء PDF: "
                + (result.message or "سبب غير معروف.")
            )
        return jsonify(success=True, pdf=result.pdf_ok, warning=warning)

    @app.post("/analyze-job")
    def analyze_job():
        job_description = (request.form.get("job_description") or "").strip()
        if not job_description:
            return jsonify(success=False, error="الصق الوصف الوظيفي أولاً."), 400
        if len(job_description) > 20_000:
            return (
                jsonify(
                    success=False,
                    error="الوصف الوظيفي أطول من الحد المسموح (20000 حرف).",
                ),
                400,
            )

        data = cv_service.normalize_cv_data(
            _data_from_form(request.form), strict=False
        )
        result = cv_service.analyze_job_match(data, job_description)
        return jsonify(success=True, **result)

    @app.get("/healthz")
    def healthz():
        return jsonify(
            status="ok",
            auth_enabled=bool(app.config["APP_PASSWORD"]),
            pdf_enabled=bool(app.config["PDF_ENABLED"]),
            pdf_engine_available=cv_service.browser_available(),
            templates=list(cv_service.ALLOWED_TEMPLATES),
        )

    # --------------------------------------------------------- معالجة الأخطاء
    def _api_request() -> bool:
        return request.path.startswith("/import-json")

    @app.errorhandler(400)
    def bad_request(error):
        message = getattr(error, "description", "طلب غير صالح.")
        if _api_request():
            return jsonify(success=False, error=message), 400
        return render_template("error.html", code=400, message=message), 400

    @app.errorhandler(404)
    def not_found(error):
        message = getattr(error, "description", "الصفحة غير موجودة.")
        if _api_request():
            return jsonify(success=False, error=message), 404
        return render_template("error.html", code=404, message=message), 404

    @app.errorhandler(413)
    def too_large(error):
        message = "حجم الطلب أكبر من الحد المسموح."
        if _api_request():
            return jsonify(success=False, error=message), 413
        return render_template("error.html", code=413, message=message), 413

    @app.errorhandler(500)
    def server_error(error):
        logger.error("خطأ داخلي غير متوقع: %s", error)
        message = "حدث خطأ داخلي غير متوقع. راجع سجل الخادم."
        if _api_request():
            return jsonify(success=False, error=message), 500
        return render_template("error.html", code=500, message=message), 500

    return app


def _data_from_form(form) -> dict:
    """يحوّل بيانات النموذج إلى بنية السيرة الذاتية."""

    def text(name: str) -> str:
        return form.get(name, "")

    def values(name: str) -> list[str]:
        return [str(value) for value in form.getlist(name)]

    def at(items: list[str], index: int) -> str:
        return items[index] if index < len(items) else ""

    companies = values("exp_company[]")
    roles = values("exp_role[]")
    starts = values("exp_start[]")
    ends = values("exp_end[]")
    currents = values("exp_current[]")
    years = values("exp_years[]")
    exp_descriptions = values("exp_description[]")
    experience = []
    for index in range(
        max(
            len(companies),
            len(roles),
            len(starts),
            len(ends),
            len(years),
            len(exp_descriptions),
        )
    ):
        item = {
            "company": at(companies, index),
            "role": at(roles, index),
            "start": at(starts, index),
            "end": at(ends, index),
            "current": at(currents, index),
            "years": at(years, index),
            "description": at(exp_descriptions, index),
        }
        if any(item.values()):
            experience.append(item)

    titles = values("proj_title[]")
    descriptions = values("proj_desc[]")
    project_urls = values("proj_url[]")
    projects = []
    for index in range(max(len(titles), len(descriptions), len(project_urls))):
        item = {
            "title": at(titles, index),
            "description": at(descriptions, index),
            "url": at(project_urls, index),
        }
        if any(item.values()):
            projects.append(item)

    institutions = values("edu_institution[]")
    degrees = values("edu_degree[]")
    fields = values("edu_field[]")
    edu_years = values("edu_years[]")
    edu_descriptions = values("edu_description[]")
    education = []
    for index in range(
        max(
            len(institutions),
            len(degrees),
            len(fields),
            len(edu_years),
            len(edu_descriptions),
        )
    ):
        item = {
            "institution": at(institutions, index),
            "degree": at(degrees, index),
            "field": at(fields, index),
            "years": at(edu_years, index),
            "description": at(edu_descriptions, index),
        }
        if any(item.values()):
            education.append(item)

    cert_names = values("cert_name[]")
    cert_issuers = values("cert_issuer[]")
    cert_years = values("cert_year[]")
    cert_urls = values("cert_url[]")
    certificates = []
    for index in range(
        max(len(cert_names), len(cert_issuers), len(cert_years), len(cert_urls))
    ):
        item = {
            "name": at(cert_names, index),
            "issuer": at(cert_issuers, index),
            "year": at(cert_years, index),
            "url": at(cert_urls, index),
        }
        if any(item.values()):
            certificates.append(item)

    lang_names = values("lang_name[]")
    lang_levels = values("lang_level[]")
    languages = []
    for index in range(max(len(lang_names), len(lang_levels))):
        item = {
            "name": at(lang_names, index),
            "level": at(lang_levels, index),
        }
        if any(item.values()):
            languages.append(item)

    link_labels = values("link_label[]")
    link_urls = values("link_url[]")
    links = []
    for index in range(max(len(link_labels), len(link_urls))):
        item = {
            "label": at(link_labels, index),
            "url": at(link_urls, index),
        }
        if any(item.values()):
            links.append(item)

    skills_raw = text("skills").replace("،", ",")
    skills = [part.strip() for part in re.split(r"[,،\n]", skills_raw) if part.strip()]

    return {
        "template": text("template"),
        "primary_color": text("primary_color"),
        "name": text("name"),
        "job_title": text("job_title"),
        "email": text("email"),
        "phone": text("phone"),
        "photo": text("photo"),
        "summary": text("summary"),
        "skills": skills,
        "experience": experience,
        "projects": projects,
        "education": education,
        "certificates": certificates,
        "languages": languages,
        "links": links,
        "section_order": form.get("section_order"),
    }


app = create_app()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    port = _env_int("PORT", 5000)
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Server running at http://{host}:{port}")
    app.run(debug=False, host=host, port=port)
