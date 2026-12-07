"""سكربت سطر الأوامر لتوليد السيرة الذاتية بسرعة.

مثال:
    python generator.py
    python generator.py --data cv_data.json --html build/cv.html --pdf build/cv.pdf
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import cv_service


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="توليد السيرة الذاتية بصيغة HTML و PDF."
    )
    parser.add_argument("--data", default="cv_data.json", help="ملف بيانات JSON")
    parser.add_argument("--html", default="my_cv.html", help="مسار ملف HTML الناتج")
    parser.add_argument("--pdf", default="my_cv.pdf", help="مسار ملف PDF الناتج")
    parser.add_argument(
        "--no-pdf", action="store_true", help="توليد HTML فقط دون PDF"
    )
    parser.add_argument(
        "--timeout", type=int, default=60, help="مهلة توليد PDF بالثواني"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    args = build_parser().parse_args(argv)

    data_path = Path(args.data)
    if not data_path.is_file():
        print(f"خطأ: ملف البيانات غير موجود: {data_path}")
        return 1

    try:
        raw = json.loads(data_path.read_text(encoding="utf-8-sig"))
        data = cv_service.normalize_cv_data(raw, strict=True)
    except (OSError, json.JSONDecodeError, cv_service.ValidationError) as exc:
        print(f"خطأ في بيانات السيرة: {exc}")
        return 1

    result = cv_service.generate_cv_files(
        data,
        args.html,
        args.pdf,
        timeout=args.timeout,
        pdf_enabled=not args.no_pdf,
    )

    if result.html_ok:
        print(f"تم إنشاء ملف HTML: {args.html}")
    else:
        print(f"تعذر إنشاء HTML: {result.message}")
        return 1

    if args.no_pdf:
        print("تم تخطي PDF بناءً على الخيار --no-pdf.")
        return 0

    if result.pdf_ok:
        print(f"تم إنشاء ملف PDF: {args.pdf}")
        return 0

    print(f"تعذر إنشاء PDF: {result.message}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
