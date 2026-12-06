
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from openpyxl import load_workbook

from catalog.models import (
    ExamProduct,
    ExamSeason,
    Subject,
    Chapter,
    KnowledgePoint,
)


class Command(BaseCommand):
    help = "批量导入考试章节和知识点 Excel 文件"

    def add_arguments(self, parser):
        parser.add_argument("file", type=str, help="Excel 文件路径")
        parser.add_argument("--product", default="A01")
        parser.add_argument("--year", type=int, default=2027)
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="只检查，不保存数据库",
        )

    def handle(self, *args, **options):
        file_path = Path(options["file"])

        if not file_path.exists():
            raise CommandError(f"文件不存在：{file_path}")

        try:
            workbook = load_workbook(
                file_path,
                read_only=True,
                data_only=True,
            )
        except Exception as exc:
            raise CommandError(f"Excel 文件读取失败：{exc}")

        required_sheets = {"Chapters", "KnowledgePoints"}

        if not required_sheets.issubset(workbook.sheetnames):
            raise CommandError(
                "Excel 必须包含 Chapters 和 KnowledgePoints 两个工作表。"
            )

        product = ExamProduct.objects.filter(
            code=options["product"]
        ).first()

        if not product:
            raise CommandError(
                f"考试产品不存在：{options['product']}"
            )

        season = ExamSeason.objects.filter(
            product=product,
            year=options["year"],
        ).first()

        if not season:
            raise CommandError(
                f"找不到 {options['product']} 的 "
                f"{options['year']} 年考试年度。"
            )

        def read_rows(sheet_name, required_headers):
            sheet = workbook[sheet_name]
            rows = sheet.iter_rows(values_only=True)

            headers = next(rows, None)

            if not headers:
                raise CommandError(
                    f"{sheet_name} 工作表没有表头。"
                )

            headers = [
                str(value).strip() if value is not None else ""
                for value in headers
            ]

            if len(headers) != len(set(headers)):
                raise CommandError(
                    f"{sheet_name} 存在重复列名。"
                )

            missing = set(required_headers) - set(headers)

            if missing:
                raise CommandError(
                    f"{sheet_name} 缺少字段：{', '.join(sorted(missing))}"
                )

            result = []

            for row_number, values in enumerate(rows, start=2):
                data = dict(zip(headers, values))

                if all(
                    value is None or str(value).strip() == ""
                    for value in data.values()
                ):
                    continue

                data["_row"] = row_number
                result.append(data)

            return result

        try:
            chapter_rows = read_rows(
                "Chapters",
                [
                    "subject_code",
                    "chapter_code",
                    "name",
                    "parent_code",
                    "sort_order",
                ],
            )

            point_rows = read_rows(
                "KnowledgePoints",
                [
                    "subject_code",
                    "knowledge_code",
                    "name",
                    "chapter_code",
                    "parent_code",
                    "sort_order",
                ],
            )

            # 验证科目归属
            subject_codes = {
                str(row["subject_code"]).strip()
                for row in chapter_rows + point_rows
                if row.get("subject_code") is not None
            }

            subjects = {
                subject.code: subject
                for subject in Subject.objects.filter(
                    exam_season=season,
                    code__in=subject_codes,
                )
            }

            missing_subjects = subject_codes - set(subjects)

            if missing_subjects:
                raise CommandError(
                    f"以下科目不存在：{', '.join(sorted(missing_subjects))}"
                )

            def normalize_rows(rows, code_field, kind):
                normalized = {}
                names = {}

                for row in rows:
                    number = row["_row"]

                    code = row.get(code_field)
                    name = row.get("name")
                    subject_code = row.get("subject_code")

                    if not code or not str(code).strip():
                        raise CommandError(
                            f"{kind} 第 {number} 行缺少编号。"
                        )

                    if not name or not str(name).strip():
                        raise CommandError(
                            f"{kind} 第 {number} 行缺少名称。"
                        )

                    code = str(code).strip()
                    name = str(name).strip()
                    subject_code = str(subject_code).strip()

                    key = (subject_code, code)

                    if key in normalized:
                        raise CommandError(
                            f"{kind} 第 {number} 行编号重复：{code}"
                        )

                    try:
                        sort_order = int(row.get("sort_order") or 0)
                    except (ValueError, TypeError):
                        raise CommandError(
                            f"{kind} 第 {number} 行排序必须是整数。"
                        )

                    normalized[key] = {
                        "subject": subjects[subject_code],
                        "code": code,
                        "name": name,
                        "sort_order": sort_order,
                        "parent_code": (
                            str(row["parent_code"]).strip()
                            if row.get("parent_code") is not None
                            and str(row["parent_code"]).strip()
                            else None
                        ),
                        "chapter_code": (
                            str(row["chapter_code"]).strip()
                            if row.get("chapter_code") is not None
                            and str(row["chapter_code"]).strip()
                            else None
                        ),
                        "row": number,
                    }

                return normalized

            chapters = normalize_rows(
                chapter_rows,
                "chapter_code",
                "章节",
            )

            points = normalize_rows(
                point_rows,
                "knowledge_code",
                "知识点",
            )

            # 先检查章节父级引用
            for key, item in chapters.items():
                parent_code = item["parent_code"]

                if parent_code == item["code"]:
                    raise CommandError(
                        f"章节第 {item['row']} 行不能将自己设为父级。"
                    )

                if parent_code:
                    parent_key = (
                        item["subject"].code,
                        parent_code,
                    )

                    parent_exists = (
                        parent_key in chapters
                        or Chapter.objects.filter(
                            subject=item["subject"],
                            code=parent_code,
                        ).exists()
                    )

                    if not parent_exists:
                        raise CommandError(
                            f"章节第 {item['row']} 行找不到父级："
                            f"{parent_code}"
                        )

            # 先检查知识点章节和父级引用
            for key, item in points.items():
                chapter_code = item["chapter_code"]

                if chapter_code:
                    chapter_key = (
                        item["subject"].code,
                        chapter_code,
                    )

                    chapter_exists = (
                        chapter_key in chapters
                        or Chapter.objects.filter(
                            subject=item["subject"],
                            code=chapter_code,
                        ).exists()
                    )

                    if not chapter_exists:
                        raise CommandError(
                            f"知识点第 {item['row']} 行找不到章节："
                            f"{chapter_code}"
                        )

                parent_code = item["parent_code"]

                if parent_code == item["code"]:
                    raise CommandError(
                        f"知识点第 {item['row']} 行不能将自己设为父级。"
                    )

                if parent_code:
                    parent_key = (
                        item["subject"].code,
                        parent_code,
                    )

                    parent_exists = (
                        parent_key in points
                        or KnowledgePoint.objects.filter(
                            subject=item["subject"],
                            code=parent_code,
                        ).exists()
                    )

                    if not parent_exists:
                        raise CommandError(
                            f"知识点第 {item['row']} 行找不到父级："
                            f"{parent_code}"
                        )

            # 检查父级关系是否形成循环
            def check_cycles(items, kind):
                for start_key, start_item in items.items():
                    seen = set()
                    current = start_item

                    while current["parent_code"]:
                        parent_key = (
                            current["subject"].code,
                            current["parent_code"],
                        )

                        if parent_key in seen or parent_key == start_key:
                            raise CommandError(
                                f"{kind} 存在父子循环："
                                f"{start_item['code']}"
                            )

                        seen.add(parent_key)

                        current = items.get(parent_key)

                        if current is None:
                            break

            check_cycles(chapters, "章节")
            check_cycles(points, "知识点")

            # 检查知识点与所属章节是否同一科目
            self.stdout.write(
                f"预检查通过：{len(chapters)} 条章节，"
                f"{len(points)} 条知识点。"
            )

            if options["dry_run"]:
                self.stdout.write(
                    self.style.SUCCESS("预检查模式：未写入数据库。")
                )
                return

            chapter_map = {}

            with transaction.atomic():

                # 第一轮：创建或更新章节，不设置父级
                for key, item in chapters.items():
                    obj, created = Chapter.objects.update_or_create(
                        subject=item["subject"],
                        code=item["code"],
                        defaults={
                            "name": item["name"],
                            "parent": None,
                            "sort_order": item["sort_order"],
                            "is_active": True,
                            "description": "",
                        },
                    )

                    chapter_map[key] = obj

                # 第二轮：设置章节父级
                for key, item in chapters.items():
                    parent_code = item["parent_code"]

                    parent = None

                    if parent_code:
                        parent_key = (
                            item["subject"].code,
                            parent_code,
                        )

                        parent = chapter_map.get(parent_key)

                        if parent is None:
                            parent = Chapter.objects.get(
                                subject=item["subject"],
                                code=parent_code,
                            )

                    obj = chapter_map[key]

                    if obj.parent_id != (
                        parent.pk if parent else None
                    ):
                        obj.parent = parent
                        obj.save(update_fields=["parent"])

                point_map = {}

                # 第一轮：创建或更新知识点
                for key, item in points.items():
                    chapter = None

                    if item["chapter_code"]:
                        chapter_key = (
                            item["subject"].code,
                            item["chapter_code"],
                        )

                        chapter = chapter_map.get(chapter_key)

                        if chapter is None:
                            chapter = Chapter.objects.get(
                                subject=item["subject"],
                                code=item["chapter_code"],
                            )

                    obj, created = KnowledgePoint.objects.update_or_create(
                        subject=item["subject"],
                        code=item["code"],
                        defaults={
                            "name": item["name"],
                            "chapter": chapter,
                            "parent": None,
                            "sort_order": item["sort_order"],
                            "is_active": True,
                            "description": "",
                        },
                    )

                    point_map[key] = obj

                # 第二轮：设置知识点父级
                for key, item in points.items():
                    parent = None

                    if item["parent_code"]:
                        parent_key = (
                            item["subject"].code,
                            item["parent_code"],
                        )

                        parent = point_map.get(parent_key)

                        if parent is None:
                            parent = KnowledgePoint.objects.get(
                                subject=item["subject"],
                                code=item["parent_code"],
                            )

                    obj = point_map[key]

                    if obj.parent_id != (
                        parent.pk if parent else None
                    ):
                        obj.parent = parent
                        obj.save(update_fields=["parent"])

            self.stdout.write(
                self.style.SUCCESS(
                    f"导入成功！章节 {len(chapters)} 条，"
                    f"知识点 {len(points)} 条。"
                )
            )

        finally:
            workbook.close()
