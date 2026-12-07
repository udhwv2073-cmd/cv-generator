"""منطق مشترك لتحميل بيانات السيرة الذاتية والتحقق منها وتوليد ملفي HTML و PDF.

يُستخدم من تطبيق Flask (app.py) ومن سكربت سطر الأوامر (generator.py)،
حتى لا يتكرر المنطق في أكثر من مكان.
"""

from __future__ import annotations

import hashlib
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

ALLOWED_TEMPLATES = ("classic", "modern", "ats", "formal", "elegant")
DEFAULT_TEMPLATE = "modern"
DEFAULT_COLOR = "#2b6cb0"
DEFAULT_PROFILE_NAME = "الافتراضي"
MAX_PROFILE_NAME = 80
MAX_PROFILES = 20

DEFAULT_SECTION_ORDER = (
    "summary",
    "skills",
    "experience",
    "projects",
    "education",
    "certificates",
    "languages",
    "links",
)

SECTION_LABELS = {
    "summary": "الملخص المهني",
    "skills": "المهارات",
    "experience": "الخبرات العملية",
    "projects": "المشاريع",
    "education": "التعليم",
    "certificates": "الشهادات",
    "languages": "اللغات",
    "links": "الروابط",
}

MAX_NAME = 200
MAX_JOB_TITLE = 200
MAX_EMAIL = 254
MAX_PHONE = 50
MAX_SUMMARY = 5_000
MAX_SKILL = 100
MAX_SKILLS = 60
MAX_EXPERIENCE = 40
MAX_PROJECTS = 40
MAX_EDUCATION = 20
MAX_CERTIFICATES = 30
MAX_LANGUAGES = 20
MAX_LINKS = 20
MAX_ITEM_TEXT = 500
MAX_DESCRIPTION = 2_000
MAX_PERIOD = 100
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
        "education": [],
        "certificates": [],
        "languages": [],
        "links": [],
        "section_order": list(DEFAULT_SECTION_ORDER),
    }


def _clean_profile_name(value, *, fallback: str = DEFAULT_PROFILE_NAME) -> str:
    name = str(value or "").strip()
    if not name:
        name = fallback
    name = re.sub(r"\s+", " ", name)[:MAX_PROFILE_NAME].strip()
    return name or fallback


def default_store() -> dict:
    return {
        "version": 2,
        "active_profile": DEFAULT_PROFILE_NAME,
        "profiles": {DEFAULT_PROFILE_NAME: default_data()},
    }


def _is_store(raw) -> bool:
    return (
        isinstance(raw, dict)
        and isinstance(raw.get("profiles"), dict)
        and ("active_profile" in raw or "active" in raw)
    )


def normalize_store(raw, *, strict: bool = False) -> dict:
    """يدعم الصيغة القديمة (بيانات مسطحة) والجديدة (ملفات متعددة)."""
    if not isinstance(raw, dict):
        return default_store()

    if not _is_store(raw):
        # صيغة قديمة: ملف سيرة واحد.
        return {
            "version": 2,
            "active_profile": DEFAULT_PROFILE_NAME,
            "profiles": {
                DEFAULT_PROFILE_NAME: normalize_cv_data(raw, strict=strict)
            },
        }

    profiles_raw = raw.get("profiles") or {}
    profiles: dict[str, dict] = {}
    for key, value in profiles_raw.items():
        if not isinstance(value, dict):
            if strict:
                raise ValidationError("بيانات الملف الشخصي يجب أن تكون كائناً.")
            continue
        name = _clean_profile_name(key)
        if not name or name in profiles:
            # تجنب التصادم بصمت عند التطبيع غير الصارم.
            suffix = 2
            base = name
            while name in profiles and suffix < 200:
                name = f"{base} ({suffix})"
                suffix += 1
        try:
            profiles[name] = normalize_cv_data(value, strict=strict)
        except ValidationError:
            if strict:
                raise
            continue
        if len(profiles) >= MAX_PROFILES:
            break

    if not profiles:
        profiles = {DEFAULT_PROFILE_NAME: default_data()}

    active = _clean_profile_name(
        raw.get("active_profile") or raw.get("active"), fallback=next(iter(profiles))
    )
    if active not in profiles:
        # لا نخترع ملفًا جديدًا عند تحميل بيانات غير صارمة.
        active = next(iter(profiles))
    return {"version": 2, "active_profile": active, "profiles": profiles}


def active_profile_name(store: dict) -> str:
    store = normalize_store(store, strict=False)
    return store["active_profile"]


def get_profile_data(store: dict, name: str | None = None) -> dict:
    store = normalize_store(store, strict=False)
    chosen = _clean_profile_name(name, fallback=store["active_profile"])
    if chosen not in store["profiles"]:
        chosen = store["active_profile"]
    return store["profiles"][chosen]


def list_profiles(store: dict) -> list[str]:
    store = normalize_store(store, strict=False)
    return list(store["profiles"].keys())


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


def is_safe_link_url(value: str) -> bool:
    """روابط قابلة للنقر: http/https أو mailto فقط."""
    if not value:
        return False
    if len(value) > MAX_ITEM_TEXT:
        return False
    parsed = urlparse(value)
    if parsed.scheme in {"http", "https"}:
        return bool(parsed.netloc)
    if parsed.scheme == "mailto":
        return bool(parsed.path and "@" in parsed.path)
    return False


def is_safe_web_url(value: str) -> bool:
    """روابط ويب فقط (للصور والمشاريع والشهادات)."""
    if not value or len(value) > MAX_ITEM_TEXT:
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def format_period(start: str, end: str, current: bool) -> str:
    """يبني نص الفترة الزمنية من البداية والنهاية."""
    start = (start or "").strip()
    end = (end or "").strip()
    if current:
        return f"{start} - حتى الآن" if start else "حتى الآن"
    if start and end:
        return f"{start} - {end}"
    return start or end


def _as_bool(value, *, strict: bool, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {
            "1",
            "true",
            "on",
            "yes",
            "نعم",
            "حتى الآن",
        }
    if value in (None, ""):
        return False
    if strict:
        raise ValidationError(f"الحقل «{field}» يجب أن يكون قيمة منطقية.")
    return False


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
        start = _clean_text(item.get("start"), "start", MAX_PERIOD, strict=strict)
        end = _clean_text(item.get("end"), "end", MAX_PERIOD, strict=strict)
        current = _as_bool(item.get("current"), strict=strict, field="current")
        years = _clean_text(item.get("years"), "years", MAX_PERIOD, strict=strict)
        description = _clean_text(
            item.get("description"), "description", MAX_DESCRIPTION, strict=strict
        )
        period = format_period(start, end, current) or years
        if company or role or period or description:
            items.append(
                {
                    "company": company,
                    "role": role,
                    "start": start,
                    "end": end,
                    "current": current,
                    "years": period,
                    "period": period,
                    "description": description,
                }
            )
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
        url = _clean_text(item.get("url"), "url", MAX_ITEM_TEXT, strict=strict)
        if url and not is_safe_web_url(url):
            if strict:
                raise ValidationError("رابط المشروع يجب أن يبدأ بـ http أو https.")
            url = ""
        if title or description:
            items.append({"title": title, "description": description, "url": url})
    return items


def _normalize_education(raw, *, strict: bool) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قسم التعليم يجب أن يكون قائمة.")
        return []
    if len(raw) > MAX_EDUCATION:
        if strict:
            raise ValidationError(
                f"عدد المؤهلات أكبر من الحد المسموح ({MAX_EDUCATION})."
            )
        raw = raw[:MAX_EDUCATION]

    items: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            if strict:
                raise ValidationError(f"المؤهل رقم {index + 1} يجب أن يكون كائناً.")
            continue
        institution = _clean_text(
            item.get("institution"), "institution", MAX_ITEM_TEXT, strict=strict
        )
        degree = _clean_text(item.get("degree"), "degree", MAX_ITEM_TEXT, strict=strict)
        field = _clean_text(item.get("field"), "field", MAX_ITEM_TEXT, strict=strict)
        years = _clean_text(item.get("years"), "years", MAX_PERIOD, strict=strict)
        description = _clean_text(
            item.get("description"), "description", MAX_DESCRIPTION, strict=strict
        )
        if institution or degree or field or years or description:
            items.append(
                {
                    "institution": institution,
                    "degree": degree,
                    "field": field,
                    "years": years,
                    "description": description,
                }
            )
    return items


def _normalize_certificates(raw, *, strict: bool) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قسم الشهادات يجب أن يكون قائمة.")
        return []
    if len(raw) > MAX_CERTIFICATES:
        if strict:
            raise ValidationError(
                f"عدد الشهادات أكبر من الحد المسموح ({MAX_CERTIFICATES})."
            )
        raw = raw[:MAX_CERTIFICATES]

    items: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            if strict:
                raise ValidationError(f"الشهادة رقم {index + 1} يجب أن تكون كائناً.")
            continue
        name = _clean_text(item.get("name"), "name", MAX_ITEM_TEXT, strict=strict)
        issuer = _clean_text(item.get("issuer"), "issuer", MAX_ITEM_TEXT, strict=strict)
        year = _clean_text(item.get("year"), "year", MAX_PERIOD, strict=strict)
        url = _clean_text(item.get("url"), "url", MAX_ITEM_TEXT, strict=strict)
        if url and not is_safe_web_url(url):
            if strict:
                raise ValidationError("رابط الشهادة يجب أن يبدأ بـ http أو https.")
            url = ""
        if name or issuer or year:
            items.append(
                {"name": name, "issuer": issuer, "year": year, "url": url}
            )
    return items


def _normalize_languages(raw, *, strict: bool) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قسم اللغات يجب أن يكون قائمة.")
        return []
    if len(raw) > MAX_LANGUAGES:
        if strict:
            raise ValidationError(
                f"عدد اللغات أكبر من الحد المسموح ({MAX_LANGUAGES})."
            )
        raw = raw[:MAX_LANGUAGES]

    items: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            if strict:
                raise ValidationError(f"اللغة رقم {index + 1} يجب أن تكون كائناً.")
            continue
        name = _clean_text(item.get("name"), "name", MAX_ITEM_TEXT, strict=strict)
        level = _clean_text(item.get("level"), "level", MAX_ITEM_TEXT, strict=strict)
        if name:
            items.append({"name": name, "level": level})
    return items


def _normalize_links(raw, *, strict: bool) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("قسم الروابط يجب أن يكون قائمة.")
        return []
    if len(raw) > MAX_LINKS:
        if strict:
            raise ValidationError(f"عدد الروابط أكبر من الحد المسموح ({MAX_LINKS}).")
        raw = raw[:MAX_LINKS]

    items: list[dict] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            if strict:
                raise ValidationError(f"الرابط رقم {index + 1} يجب أن يكون كائناً.")
            continue
        label = _clean_text(item.get("label"), "label", MAX_ITEM_TEXT, strict=strict)
        url = _clean_text(item.get("url"), "url", MAX_ITEM_TEXT, strict=strict)
        if not url:
            continue
        if not is_safe_link_url(url):
            if strict:
                raise ValidationError(
                    "رابط التواصل يجب أن يبدأ بـ http، https، أو mailto."
                )
            continue
        items.append({"label": label or url, "url": url})
    return items


def _normalize_section_order(raw, *, strict: bool) -> list[str]:
    if raw is None:
        return list(DEFAULT_SECTION_ORDER)
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    if not isinstance(raw, list):
        if strict:
            raise ValidationError("ترتيب الأقسام يجب أن يكون قائمة.")
        return list(DEFAULT_SECTION_ORDER)

    order: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            if strict:
                raise ValidationError("عناصر ترتيب الأقسام يجب أن تكون نصوصاً.")
            continue
        key = item.strip()
        if key in SECTION_LABELS and key not in seen:
            seen.add(key)
            order.append(key)
    return order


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
        "education": _normalize_education(raw.get("education"), strict=strict),
        "certificates": _normalize_certificates(
            raw.get("certificates"), strict=strict
        ),
        "languages": _normalize_languages(raw.get("languages"), strict=strict),
        "links": _normalize_links(raw.get("links"), strict=strict),
        "section_order": _normalize_section_order(
            raw.get("section_order"), strict=strict
        ),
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


def load_store(path) -> dict:
    """يحمّل مخزن السير (متعدد الملفات) مع توافق للصيغة القديمة."""
    path = Path(path)
    if not path.exists():
        return default_store()
    try:
        with path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("تعذر قراءة %s: %s", path, exc)
        _quarantine_corrupt_file(path)
        return default_store()

    if not isinstance(raw, dict):
        logger.warning("محتوى %s ليس كائناً؛ سيتم نقله جانباً.", path)
        _quarantine_corrupt_file(path)
        return default_store()
    return normalize_store(raw, strict=False)


def save_store(path, store: dict) -> dict:
    """يحفظ مخزن السير بصيغة ذرّية ويعيد النسخة المُطبّعة."""
    normalized = normalize_store(store, strict=False)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with _data_lock:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                json.dump(normalized, handle, ensure_ascii=False, indent=2)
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
    return normalized


def load_data(path) -> dict:
    """توافق خلفي: يعيد بيانات السيرة النشطة فقط."""
    store = load_store(path)
    return get_profile_data(store)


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


def save_data(path, data: dict, profile_name: str | None = None) -> dict:
    """يحفظ بيانات سيرة ضمن المخزن (مع الحفاظ على بقية الملفات)."""
    path = Path(path)
    store = load_store(path)
    active = _clean_profile_name(profile_name, fallback=store["active_profile"])
    if active not in store["profiles"] and len(store["profiles"]) >= MAX_PROFILES:
        raise ValidationError(f"لا يمكن تجاوز {MAX_PROFILES} سيرة.")
    store["profiles"][active] = normalize_cv_data(data, strict=False)
    store["active_profile"] = active
    return save_store(path, store)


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

        digest_path = pdf_path.with_name(pdf_path.name + ".sha256")
        if not pdf_enabled:
            # لا نترك PDF قديماً يُقدَّم كأنه يطابق البيانات الجديدة.
            _safe_unlink(pdf_path)
            _safe_unlink(digest_path)
            return GenerationResult(
                html_ok=True, pdf_ok=False, message="توليد PDF معطّل."
            )

        digest = hashlib.sha256(html.encode("utf-8")).hexdigest()
        try:
            cached_digest = digest_path.read_text(encoding="utf-8").strip()
        except OSError:
            cached_digest = ""
        if cached_digest == digest and _pdf_ready(pdf_path):
            return GenerationResult(html_ok=True, pdf_ok=True)

        # لا نترك ملف PDF قديماً يُقدَّم للمستخدم إذا فشل التوليد الجديد.
        _safe_unlink(pdf_path)
        _safe_unlink(digest_path)
        pdf_ok, message = generate_pdf(html_path, pdf_path, timeout=timeout)
        if pdf_ok:
            try:
                _atomic_write_text(digest_path, digest + "\n")
            except OSError as exc:
                logger.warning("تعذر حفظ بصمة PDF المؤقتة: %s", exc)
        return GenerationResult(html_ok=True, pdf_ok=pdf_ok, message=message)


def cv_download_name(data: dict, extension: str) -> str:
    """اسم ملف آمن ومقروء للتنزيل (يدعم العربية)."""
    name = _clean_text(data.get("name"), "name", 100, strict=False)
    name = re.sub(r"[^\w\-. ]+", "", name, flags=re.UNICODE)
    name = re.sub(r"\s+", "-", name).strip("-.")
    return f"{name or 'cv'}.{extension.lstrip('.')}"


# --------------------------------------------------------------------- تحليل
# مطابقة محلية بسيطة بين السيرة والوصف الوظيفي، دون إرسال البيانات لأي خدمة.
_TOKEN_RE = re.compile(
    r"[A-Za-z][A-Za-z0-9+#.\-]{1,}|[\u0600-\u06FF][\u0600-\u06FF\u0640]{1,}"
)
_ARABIC_DIACRITICS_RE = re.compile(
    r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]"
)
_STOPWORDS = frozenset(
    """
    في من على إلى عن مع هذا هذه ذلك تلك التي الذي أن إن كان كانت يكون تكون هل ما
    لا لم لن قد كل أو و ثم بعد قبل بين خلال حيث كما لدى عند حتى إذا أي أيضا
    أيضاً تم يتم يمكن يجب ذات ذو ضمن نحن أنت أنا هو هي هم كنت لكن غير جميع بعض
    أكثر اقل أقل جدا جدًا على الى ان ال التي والى وفي ومن وعلى وهو وهي
    the and for with you your yours are was were will would can could should
    have has had from that this these those with without into over under about
    not but or as at by to of in on for a an is it its be been being we they
    """.split()
)

_LEVEL_LABELS = {
    "beginner": "مبتدئ",
    "intermediate": "متوسط",
    "advanced": "متقدم",
    "fluent": "إجادة تامة",
    "native": "لغة أم",
}


def _normalize_keyword(value: str) -> str:
    value = (value or "").casefold()
    value = _ARABIC_DIACRITICS_RE.sub("", value)
    value = (
        value.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    value = value.strip(".-_/")
    if len(value) > 4 and value.startswith("ال"):
        value = value[2:]
    return value


def extract_keywords(text: str, *, limit: int = 40) -> list[str]:
    """يستخرج كلمات مفتاحية عربية/إنجليزية من نص، مع تجاهل كلمات التوقف."""
    counts: dict[str, int] = {}
    originals: dict[str, str] = {}
    for match in _TOKEN_RE.finditer(text or ""):
        original = match.group(0).strip(".-_/")
        key = _normalize_keyword(original)
        if len(key) < 3 or key in _STOPWORDS or key.isdigit():
            continue
        counts[key] = counts.get(key, 0) + 1
        originals.setdefault(key, original)

    ranked = sorted(counts, key=lambda key: (-counts[key], key))
    return [originals[key] for key in ranked[: max(1, int(limit))]]


def cv_plain_text(data: dict) -> str:
    """نص السيرة كاملًا لأغراض التحليل والتصدير."""
    parts: list[str] = [
        str(data.get("name") or ""),
        str(data.get("job_title") or ""),
    ]
    for section in DEFAULT_SECTION_ORDER:
        parts.append(_section_plain_text(data, section))
    return "\n".join(part for part in parts if part)


def _section_plain_text(data: dict, section: str) -> str:
    parts: list[str] = []
    if section == "summary":
        parts.append(str(data.get("summary") or ""))
    elif section == "skills":
        parts.extend(str(item) for item in (data.get("skills") or []))
    elif section == "experience":
        for item in data.get("experience") or []:
            parts.extend(str(item.get(k) or "") for k in ("company", "role", "period", "years", "description"))
    elif section == "projects":
        for item in data.get("projects") or []:
            parts.extend(str(item.get(k) or "") for k in ("title", "description", "url"))
    elif section == "education":
        for item in data.get("education") or []:
            parts.extend(str(item.get(k) or "") for k in ("institution", "degree", "field", "description", "years"))
    elif section == "certificates":
        for item in data.get("certificates") or []:
            parts.extend(str(item.get(k) or "") for k in ("name", "issuer", "year"))
    elif section == "languages":
        for item in data.get("languages") or []:
            parts.extend(str(item.get(k) or "") for k in ("name", "level"))
    elif section == "links":
        for item in data.get("links") or []:
            parts.extend(str(item.get(k) or "") for k in ("label", "url"))
    return "\n".join(part for part in parts if part)


def analyze_job_match(
    data: dict, job_description: str, *, limit: int = 30
) -> dict:
    """يقارن كلمات الوصف الوظيفي بكلمات السيرة ويعيد نسبة تغطية."""
    keywords = extract_keywords(job_description, limit=limit)
    cv_keywords = {
        _normalize_keyword(item)
        for item in extract_keywords(cv_plain_text(data), limit=500)
    }
    matched: list[str] = []
    missing: list[str] = []
    for keyword in keywords:
        if _normalize_keyword(keyword) in cv_keywords:
            matched.append(keyword)
        else:
            missing.append(keyword)

    total = len(keywords)
    score = round(100 * len(matched) / total) if total else 0

    # درجة لكل قسم (لإظهار أين النقص).
    section_scores = []
    for section in DEFAULT_SECTION_ORDER:
        text = _section_plain_text(data, section)
        section_keywords = {
            _normalize_keyword(item)
            for item in extract_keywords(text, limit=500)
        }
        section_matched = [
            kw for kw in keywords if _normalize_keyword(kw) in section_keywords
        ]
        section_scores.append(
            {
                "key": section,
                "label": SECTION_LABELS.get(section, section),
                "matched": len(section_matched),
                "total": total,
                "score": round(100 * len(section_matched) / total) if total else 0,
            }
        )

    return {
        "score": score,
        "matched": matched,
        "missing": missing,
        "total": total,
        "sections": section_scores,
    }
