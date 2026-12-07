"""منطق مشترك لتحميل بيانات السيرة الذاتية والتحقق منها وتوليد ملفي HTML و PDF.

يُستخدم من تطبيق Flask (app.py) ومن سكربت سطر الأوامر (generator.py)،
حتى لا يتكرر المنطق في أكثر من مكان.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import (
    Environment,
    FileSystemLoader,
    TemplateError,
    TemplateNotFound,
    select_autoescape,
)

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
FALLBACK_TEMPLATE = BASE_DIR / "cv_template.html"

ALLOWED_TEMPLATES = ("classic", "modern")
DEFAULT_TEMPLATE = "modern"
DEFAULT_COLOR = "#2b6cb0"

MAX_NAME = 200
MAX_JOB_TITLE = 200
MAX_EMAIL = 254
MAX_PHONE = 50
MAX_SUMMARY = 5_000
MAX_SKILL = 100
MAX_SKILLS = 60
MAX_EXPERIENCE = 40
MAX_PROJECTS = 40
MAX_ITEM_TEXT = 500
MAX_DESCRIPTION = 2_000
MAX_PHOTO_URL = 1_500_000
MAX_IMPORT_BYTES = 2_000_000

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DATA_IMAGE_RE = re.compile(
    r"^data:image/(?:png|jpe?g|webp|gif);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE | re.DOTALL,
)

# قفل داخلي: التطبيق يعمل بعامل واحد (worker) وعدة خيوط،
# لذلك نمنع كتابة ملفات المخرجات في وقت واحد.
_generation_lock = threading.Lock()
_data_lock = threading.Lock()


class ValidationError(ValueError):
    """بيانات السيرة الذاتية غير صالحة."""


@dataclass
class GenerationResult:
    """نتيجة توليد الملفات."""

    html_ok: bool
    pdf_ok: bool
    message: str = ""


def default_data() -> dict:
    """قيم افتراضية فارغة لسيرة ذاتية جديدة."""
    return {
        "template": DEFAULT_TEMPLATE,
        "primary_color": DEFAULT_COLOR,
        "name": "",
        "job_title": "",
        "email": "",
        "phone": "",
        "photo": "",
        "summary": "",
        "skills": [],
        "experience": [],
        "projects": [],
    }


def is_safe_photo_url(value: str) -> bool:
    """يسمح فقط بروابط http/https أو صور data:image آمنة (بدون SVG)."""
    if not value:
        return True
    if len(value) > MAX_PHOTO_URL:
        return False
    if value.startswith("data:"):
        return bool(_DATA_IMAGE_RE.match(value))
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _clean_text(value, field: str, max_length: int, *, strict: bool) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        if strict:
            raise ValidationError(f"الحقل «{field}» يجب أن يكون نصاً.")
        value = str(value)
    value = value.replace("\x00", "").strip()
    if len(value) > max_length:
        if strict:
            raise ValidationError(
                f"الحقل «{field}» أطول من الحد المسموح ({max_length} حرفاً)."
            )
        value = value[:max_length].rstrip()
    return value


def _normalize_skills(raw, *, strict: bool) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [part for part in re.split(r"[,،\n]", raw)]
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قائمة المهارات يجب أن تكون قائمة نصية.")
        return []
    if len(raw) > MAX_SKILLS:
        if strict:
            raise ValidationError(f"عدد المهارات أكبر من الحد المسموح ({MAX_SKILLS}).")
        raw = raw[:MAX_SKILLS]

    skills: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = _clean_text(item, "skills", MAX_SKILL, strict=strict)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            skills.append(text)
    return skills


def _normalize_experience(raw, *, strict: bool) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قسم الخبرات يجب أن يكون قائمة.")
        return []
    if len(raw) > MAX_EXPERIENCE:
        if strict:
            raise ValidationError(
                f"عدد الخبرات أكبر من الحد المسموح ({MAX_EXPERIENCE})."
            )
        raw = raw[:MAX_EXPERIENCE]

    items: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            if strict:
                raise ValidationError(f"الخبرة رقم {index + 1} يجب أن تكون كائناً.")
            continue
        company = _clean_text(item.get("company"), "company", MAX_ITEM_TEXT, strict=strict)
        role = _clean_text(item.get("role"), "role", MAX_ITEM_TEXT, strict=strict)
        years = _clean_text(item.get("years"), "years", MAX_ITEM_TEXT, strict=strict)
        if company or role or years:
            items.append({"company": company, "role": role, "years": years})
    return items


def _normalize_projects(raw, *, strict: bool) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قسم المشاريع يجب أن يكون قائمة.")
        return []
    if len(raw) > MAX_PROJECTS:
        if strict:
            raise ValidationError(
                f"عدد المشاريع أكبر من الحد المسموح ({MAX_PROJECTS})."
            )
        raw = raw[:MAX_PROJECTS]

    items: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            if strict:
                raise ValidationError(f"المشروع رقم {index + 1} يجب أن يكون كائناً.")
            continue
        title = _clean_text(item.get("title"), "title", MAX_ITEM_TEXT, strict=strict)
        description = _clean_text(
            item.get("description"), "description", MAX_DESCRIPTION, strict=strict
        )
        if title or description:
            items.append({"title": title, "description": description})
    return items


def normalize_cv_data(raw, *, strict: bool = True) -> dict:
    """يتحقق من البيانات ويعيد نسخة منظفة وآمنة.

    strict=True: يرفض الأنواع الخاطئة والتجاوزات (يُستخدم عند استيراد JSON).
    strict=False: يتعافى ويستبدل القيم غير الصالحة (يُستخدم مع النموذج).
    """
    if not isinstance(raw, dict):
        if strict:
            raise ValidationError("الملف يجب أن يحتوي على كائن JSON (قاموس).")
        logger.warning("بيانات السيرة ليست كائناً؛ سيتم استخدام القيم الافتراضية.")
        return default_data()

    template = raw.get("template", DEFAULT_TEMPLATE)
    if template in (None, ""):
        template = DEFAULT_TEMPLATE
    if template not in ALLOWED_TEMPLATES:
        if strict:
            raise ValidationError(
                f"القالب «{template}» غير متاح. القوالب المتاحة: "
                + ", ".join(ALLOWED_TEMPLATES)
            )
        template = DEFAULT_TEMPLATE

    primary_color = raw.get("primary_color", DEFAULT_COLOR)
    if primary_color in (None, ""):
        primary_color = DEFAULT_COLOR
    if not isinstance(primary_color, str) or not _HEX_COLOR_RE.match(primary_color):
        if strict:
            raise ValidationError("اللون الرئيسي يجب أن يكون بصيغة #RRGGBB.")
        primary_color = DEFAULT_COLOR

    photo = _clean_text(raw.get("photo"), "photo", MAX_PHOTO_URL, strict=strict)
    if photo and not is_safe_photo_url(photo):
        if strict:
            raise ValidationError(
                "رابط الصورة غير صالح. استخدم رابط http/https أو صورة data:image "
                "(png/jpeg/webp/gif)."
            )
        photo = ""

    return {
        "template": template,
        "primary_color": primary_color,
        "name": _clean_text(raw.get("name"), "name", MAX_NAME, strict=strict),
        "job_title": _clean_text(
            raw.get("job_title"), "job_title", MAX_JOB_TITLE, strict=strict
        ),
        "email": _clean_text(raw.get("email"), "email", MAX_EMAIL, strict=strict),
        "phone": _clean_text(raw.get("phone"), "phone", MAX_PHONE, strict=strict),
        "photo": photo,
        "summary": _clean_text(
            raw.get("summary"), "summary", MAX_SUMMARY, strict=strict
        ),
        "skills": _normalize_skills(raw.get("skills"), strict=strict),
        "experience": _normalize_experience(raw.get("experience"), strict=strict),
        "projects": _normalize_projects(raw.get("projects"), strict=strict),
    }


def _safe_unlink(path: Path) -> bool:
    """يحذف ملفاً مؤقتاً دون أن يُفشل العملية إن كان مفتوحاً/مقفلاً."""
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError as exc:
        logger.warning("تعذر حذف الملف المؤقت %s: %s", path, exc)
        return False


def _quarantine_corrupt_file(path: Path) -> None:
    """ينقل ملف JSON التالف جانباً حتى لا يتعطل التطبيق في كل طلب."""
    backup = path.with_name(
        f"{path.stem}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}{path.suffix}"
    )
    try:
        path.replace(backup)
        logger.error("تم نقل ملف بيانات تالف إلى %s", backup)
    except OSError as exc:
        logger.error("تعذر نقل ملف البيانات التالف %s: %s", path, exc)


def load_data(path) -> dict:
    """يحمّل البيانات بأمان؛ يعيد قيماً افتراضية إذا كان الملف تالفاً أو غائباً."""
    path = Path(path)
    if not path.exists():
        return default_data()
    try:
        with path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("تعذر قراءة %s: %s", path, exc)
        _quarantine_corrupt_file(path)
        return default_data()

    if not isinstance(raw, dict):
        logger.warning("محتوى %s ليس كائناً؛ سيتم نقله جانباً.", path)
        _quarantine_corrupt_file(path)
        return default_data()
    return normalize_cv_data(raw, strict=False)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        _safe_unlink(tmp_path)
        raise


def save_data(path, data: dict) -> None:
    """كتابة ذرّية مع نسخة احتياطية .bak للحفاظ على البيانات."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with _data_lock:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())

            if path.exists():
                backup = path.with_name(f"{path.name}.bak")
                try:
                    shutil.copy2(path, backup)
                except OSError as exc:
                    logger.warning("تعذر إنشاء نسخة احتياطية %s: %s", backup, exc)

            os.replace(tmp_path, path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise


_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(
        enabled_extensions=("html", "htm", "xml"),
        default_for_string=True,
        default=True,
    ),
    trim_blocks=True,
    lstrip_blocks=True,
)


def render_cv_html(data: dict) -> str:
    """يرندر السيرة الذاتية مع تفعيل autoescape لمنع حقن HTML/JS."""
    template_name = data.get("template", DEFAULT_TEMPLATE)
    if template_name not in ALLOWED_TEMPLATES:
        template_name = DEFAULT_TEMPLATE

    try:
        template = _env.get_template(f"{template_name}.html")
    except TemplateNotFound:
        logger.warning("القالب %s غير موجود؛ سيتم استخدام القالب الاحتياطي.", template_name)
        template = _env.from_string(FALLBACK_TEMPLATE.read_text(encoding="utf-8"))
    return template.render(**data)


def find_browser() -> str | None:
    """يبحث عن Edge/Chrome/Chromium لتوليد PDF من HTML."""
    env_browser = os.environ.get("CV_BROWSER_BIN", "").strip()
    if env_browser:
        candidate = Path(env_browser)
        if candidate.is_file():
            return str(candidate)
        # يسمح أيضاً باسم أمر موجود في PATH مثل "chromium".
        return shutil.which(env_browser)

    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("PROGRAMFILES(X86)", ""))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", ""))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", ""))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", ""))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Google/Chrome/Application/chrome.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return None

    for name in (
        "chromium",
        "chromium-browser",
        "google-chrome",
        "google-chrome-stable",
        "microsoft-edge",
        "microsoft-edge-stable",
        "msedge",
    ):
        found = shutil.which(name)
        if found:
            return found

    if sys.platform == "darwin":
        for candidate in (
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ):
            if candidate.is_file():
                return str(candidate)
    return None


def browser_available() -> bool:
    return find_browser() is not None


def _terminate_process_tree(proc: subprocess.Popen) -> None:
    """ينهي المتصفح وأبناءه؛ بعض إصدارات Edge لا تخرج بعد كتابة PDF."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _pdf_ready(path: Path) -> bool:
    """يتأكد أن المتصفح أكمل كتابة PDF (بداية الملف ونهايته)."""
    try:
        size = path.stat().st_size
        if size < 100:
            return False
        with path.open("rb") as handle:
            if handle.read(5) != b"%PDF-":
                return False
            handle.seek(max(0, size - 2048))
            return b"%%EOF" in handle.read()
    except OSError:
        return False


def _tail_text(path: Path, limit: int = 800) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    return data[-limit:].decode("utf-8", "replace")


def generate_pdf(html_path, pdf_path, *, timeout: int = 60) -> tuple[bool, str]:
    """يحوّل HTML إلى PDF عبر متصفح Chromium/Edge في وضع headless."""
    browser = find_browser()
    if not browser:
        return (
            False,
            "لم يتم العثور على متصفح Chromium/Edge. ثبّت Google Chrome أو Edge، "
            "أو اضبط المتغير CV_BROWSER_BIN بمسار المتصفح.",
        )

    tmp_pdf: Path | None = None
    profile_dir: Path | None = None
    log_path: Path | None = None
    proc: subprocess.Popen | None = None
    try:
        html_path = Path(html_path).resolve()
        pdf_path = Path(pdf_path).resolve()
        pdf_path.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(
            dir=str(pdf_path.parent), prefix=f".{pdf_path.name}.", suffix=".tmp"
        )
        tmp_pdf = Path(tmp_name)
        os.close(fd)
        # المتصفح ينشئ الملف بنفسه؛ نمنع وجود ملف فارغ مسبقاً.
        tmp_pdf.unlink(missing_ok=True)
        profile_dir = Path(tempfile.mkdtemp(prefix="cv-browser-"))
        log_fd, log_name = tempfile.mkstemp(prefix="cv-browser-", suffix=".log")
        os.close(log_fd)
        log_path = Path(log_name)

        command = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            "--hide-scrollbars",
            "--run-all-compositor-stages-before-draw",
            "--no-pdf-header-footer",
            "--virtual-time-budget=3000",
            f"--user-data-dir={profile_dir}",
            f"--print-to-pdf={tmp_pdf}",
            html_path.as_uri(),
        ]
        if os.environ.get("CV_BROWSER_NO_SANDBOX") == "1" or (
            hasattr(os, "geteuid") and os.geteuid() == 0
        ):
            command.insert(1, "--no-sandbox")

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        with log_path.open("wb") as log_handle:
            proc = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=log_handle,
                creationflags=creationflags,
                start_new_session=os.name != "nt",
            )

        deadline = time.monotonic() + max(1, int(timeout))
        ready = False
        while time.monotonic() < deadline:
            if _pdf_ready(tmp_pdf):
                ready = True
                break
            if proc.poll() is not None:
                # فرصة أخيرة لكتابة الملف بعد خروج العملية.
                for _ in range(5):
                    time.sleep(0.1)
                    if _pdf_ready(tmp_pdf):
                        ready = True
                        break
                break
            time.sleep(0.15)

        if not ready:
            exit_code = proc.poll()
            _terminate_process_tree(proc)
            if exit_code is None:
                logger.error("انتهت مهلة توليد PDF بعد %s ثانية.", timeout)
                return False, "انتهت مهلة توليد PDF. حاول مرة أخرى."
            logger.error(
                "فشل توليد PDF (exit=%s): %s",
                exit_code,
                _tail_text(log_path),
            )
            return (
                False,
                "فشل المتصفح أثناء توليد PDF "
                f"(رمز الخروج {exit_code}). راجع سجل الخادم.",
            )

        # ننهي المتصفح بأنفسنا بعد اكتمال الملف (بعض إصدارات Edge تبقى معلّقة).
        _terminate_process_tree(proc)
        if not _pdf_ready(tmp_pdf):
            logger.error("ملف PDF غير مكتمل بعد توليده: %s", _tail_text(log_path))
            return False, "تعذر إنشاء ملف PDF مكتمل. حاول مرة أخرى."

        os.replace(tmp_pdf, pdf_path)
        return True, ""
    except subprocess.TimeoutExpired:
        logger.error("انتهت مهلة توليد PDF بعد %s ثانية.", timeout)
        return False, "انتهت مهلة توليد PDF. حاول مرة أخرى."
    except OSError as exc:
        logger.exception("تعذر تجهيز أو تشغيل المتصفح لتوليد PDF: %s", exc)
        return (
            False,
            "تعذر إنشاء ملف PDF أو استبداله. تأكد من أن الملف غير مفتوح "
            "في برنامج آخر ومن توفر صلاحية الكتابة.",
        )
    finally:
        if proc is not None:
            _terminate_process_tree(proc)
        if tmp_pdf is not None:
            _safe_unlink(tmp_pdf)
        if log_path is not None:
            _safe_unlink(log_path)
        if profile_dir is not None:
            shutil.rmtree(profile_dir, ignore_errors=True)


def generate_cv_files(
    data: dict,
    html_path,
    pdf_path,
    *,
    timeout: int = 60,
    pdf_enabled: bool = True,
) -> GenerationResult:
    """يولّد HTML ثم PDF (إن كان مفعّلاً) دون تعريض التطبيق لملفات جزئية."""
    html_path = Path(html_path)
    pdf_path = Path(pdf_path)

    with _generation_lock:
        try:
            html = render_cv_html(data)
            _atomic_write_text(html_path, html)
        except (OSError, ValueError, TemplateError) as exc:
            logger.exception("تعذر توليد ملف HTML: %s", exc)
            return GenerationResult(
                html_ok=False,
                pdf_ok=False,
                message="تعذر إنشاء ملف HTML. راجع سجل الخادم.",
            )

        if not pdf_enabled:
            # لا نترك PDF قديماً يُقدَّم كأنه يطابق البيانات الجديدة.
            _safe_unlink(pdf_path)
            return GenerationResult(
                html_ok=True, pdf_ok=False, message="توليد PDF معطّل."
            )

        # لا نترك ملف PDF قديماً يُقدَّم للمستخدم إذا فشل التوليد الجديد.
        _safe_unlink(pdf_path)
        pdf_ok, message = generate_pdf(html_path, pdf_path, timeout=timeout)
        return GenerationResult(html_ok=True, pdf_ok=pdf_ok, message=message)


def cv_download_name(data: dict, extension: str) -> str:
    """اسم ملف آمن ومقروء للتنزيل (يدعم العربية)."""
    name = _clean_text(data.get("name"), "name", 100, strict=False)
    name = re.sub(r"[^\w\-. ]+", "", name, flags=re.UNICODE)
    name = re.sub(r"\s+", "-", name).strip("-.")
    return f"{name or 'cv'}.{extension.lstrip('.')}"
