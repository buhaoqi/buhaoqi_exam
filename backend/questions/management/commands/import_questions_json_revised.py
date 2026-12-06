import json  # 读取 JSON 文件
from decimal import Decimal, InvalidOperation  # 精确处理知识点权重
from pathlib import Path  # 处理文件路径

from django.core.management.base import BaseCommand, CommandError  # Django 命令基类
from django.db import IntegrityError, transaction  # 数据库事务和完整性错误

from catalog.models import (  # 导入考试目录模型
    ExamProduct,
    ExamSeason,
    Subject,
    Chapter,
    KnowledgePoint,
    QuestionType,
)
from questions.models import (  # 导入题库模型
    Question,
    QuestionOption,
    QuestionKnowledgePoint,
    Difficulty,
    QuestionStatus,
)


class Command(BaseCommand):  # 定义题库 JSON 导入命令

    help = "批量导入题库 JSON 文件"  # 命令说明

    OPTION_LABELS = {"A", "B", "C", "D"}  # 单选题和多选题固定使用的选项标签
    JUDGE_OPTIONS = {"A": "正确", "B": "错误"}  # 判断题固定选项及其内容
    MAX_IMPORT_CODE_LENGTH = 64  # 导入编号最大长度
    MAX_SOURCE_YEAR = 32767  # 与数据库 PositiveSmallIntegerField 的上限保持一致

    ROOT_FIELDS = {"schema_version", "exam", "questions"}  # JSON 根节点允许的字段
    EXAM_FIELDS = {"product_code", "subject_code", "year"}  # 考试信息允许的字段
    QUESTION_FIELDS = {  # 题目允许的字段
        "import_code",
        "question_type",
        "difficulty",
        "content",
        "analysis",
        "chapter_code",
        "options",
        "answer",
        "knowledge_points",
        "source",
    }
    OPTION_FIELDS = {"label", "content"}  # 选项允许的字段
    KNOWLEDGE_FIELDS = {"code", "is_primary", "weight"}  # 知识点关联允许的字段
    SOURCE_FIELDS = {"name", "year", "note"}  # 来源信息允许的字段

    def add_arguments(self, parser):  # 定义命令行参数
        parser.add_argument("file", type=str, help="JSON 文件路径")  # JSON 文件路径
        parser.add_argument("--dry-run", action="store_true", help="只检查，不写入数据库")  # 预检查开关

    def add_unknown_field_errors(self, value, allowed_fields, location, errors):  # 检查对象中的未知字段
        if not isinstance(value, dict):  # 只检查 JSON 对象
            return  # 非对象由对应结构校验处理

        unknown_fields = set(value) - allowed_fields  # 找出未定义字段

        for field in sorted(unknown_fields):  # 逐个处理未知字段
            errors.append(f"{location}：不允许出现未知字段：{field}")  # 记录错误

    def parse_integer(self, value, location, errors, minimum=None, maximum=None):  # 严格解析整数
        if isinstance(value, bool) or not isinstance(value, (int, str)):  # 拒绝布尔值和浮点数
            errors.append(f"{location}：必须填写整数。")  # 记录类型错误
            return None  # 返回空值

        try:  # 尝试转换整数
            if isinstance(value, str) and not value.strip():  # 拒绝空字符串
                raise ValueError  # 触发转换错误
            result = int(value)  # 转换整数
        except (ValueError, TypeError):  # 捕获转换错误
            errors.append(f"{location}：必须填写有效整数。")  # 记录错误
            return None  # 返回空值

        if minimum is not None and result < minimum:  # 检查最小值
            errors.append(f"{location}：不能小于 {minimum}。")  # 记录错误
            return None  # 返回空值

        if maximum is not None and result > maximum:  # 检查最大值
            errors.append(f"{location}：不能大于 {maximum}。")  # 记录错误
            return None  # 返回空值

        return result  # 返回有效整数

    def handle(self, *args, **options):  # 命令执行入口

        file_path = Path(options["file"])  # 获取 JSON 文件路径

        if not file_path.exists() or not file_path.is_file():  # 检查文件是否存在且为普通文件
            raise CommandError(f"文件不存在或不是有效文件：{file_path}")  # 文件错误

        try:  # 尝试读取 JSON
            with file_path.open("r", encoding="utf-8-sig") as file:  # 兼容 UTF-8 BOM
                data = json.load(file)  # 解析 JSON
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:  # 捕获文件和 JSON 错误
            raise CommandError(f"JSON 文件读取失败：{exc}") from exc  # 输出错误信息

        if not isinstance(data, dict):  # 检查 JSON 根节点
            raise CommandError("JSON 根节点必须是对象。")  # 根节点错误

        root_errors = []  # 保存根节点错误
        self.add_unknown_field_errors(data, self.ROOT_FIELDS, "JSON 根节点", root_errors)  # 检查根节点未知字段

        if data.get("schema_version") != "1.0":  # 检查数据格式版本
            root_errors.append("不支持的 JSON 格式版本，当前仅支持 1.0。")  # 记录版本错误

        exam = data.get("exam")  # 获取考试信息
        rows = data.get("questions")  # 获取题目列表

        if not isinstance(exam, dict):  # 检查考试信息结构
            root_errors.append("exam 必须是一个对象。")  # 记录结构错误
            exam = {}  # 使用空对象继续处理
        else:  # 考试信息结构正确
            self.add_unknown_field_errors(exam, self.EXAM_FIELDS, "exam", root_errors)  # 检查考试信息未知字段

        if not isinstance(rows, list) or not rows:  # 检查题目列表
            root_errors.append("questions 必须是非空数组。")  # 记录结构错误
            rows = []  # 使用空列表继续处理

        product_code = str(exam.get("product_code") or "").strip()  # 获取考试产品编号
        subject_code = str(exam.get("subject_code") or "").strip()  # 获取科目编号

        year = self.parse_integer(  # 检查考试年份
            exam.get("year"),
            "exam.year",
            root_errors,
            minimum=1,
            maximum=self.MAX_SOURCE_YEAR,
        )

        if not product_code or not subject_code:  # 检查必要编号
            root_errors.append("缺少考试产品编号或科目编号。")  # 记录编号错误

        if root_errors:  # 如果根节点存在错误
            for error in root_errors:  # 遍历错误
                self.stdout.write(self.style.ERROR(error))  # 输出错误详情
            raise CommandError("JSON 基本结构检查失败，没有写入任何数据。")  # 终止命令

        product = ExamProduct.objects.filter(code=product_code).first()  # 查询考试产品

        if not product:  # 检查考试产品是否存在
            raise CommandError(f"考试产品不存在：{product_code}")  # 产品错误

        if not product.is_active:  # 检查考试产品状态
            raise CommandError(f"考试产品当前未启用：{product_code}")  # 状态错误

        season = ExamSeason.objects.filter(product=product, year=year).first()  # 查询考试年度

        if not season:  # 检查考试年度是否存在
            raise CommandError(f"找不到 {product_code} 的 {year} 年考试年度。")  # 年度错误

        subject = Subject.objects.filter(  # 查询科目
            exam_season=season,
            code=subject_code,
        ).first()

        if not subject:  # 检查科目是否存在
            raise CommandError(f"科目不存在：{subject_code}")  # 科目错误

        if not subject.is_active:  # 检查科目是否启用
            raise CommandError(f"科目当前未启用：{subject_code}")  # 状态错误

        allowed_types = set(  # 获取考试年度允许的题型
            season.allowed_question_types.values_list("question_type", flat=True)  # 查询题型配置
        )

        valid_types = {value for value, label in QuestionType.choices}  # 获取系统支持的题型
        valid_difficulties = {value for value, label in Difficulty.choices}  # 获取系统支持的难度

        errors = []  # 保存所有数据错误
        normalized = []  # 保存检查通过的题目
        seen_codes = set()  # 记录当前文件中非空的导入编号

        for index, item in enumerate(rows, start=1):  # 遍历每一道题

            location = f"第 {index} 道题"  # 当前题目的错误定位信息
            row_error_count = len(errors)  # 记录当前题目检查前的错误数量

            if not isinstance(item, dict):  # 检查题目结构
                errors.append(f"{location}：题目必须是对象。")  # 记录错误
                continue  # 跳过当前题目

            self.add_unknown_field_errors(item, self.QUESTION_FIELDS, location, errors)  # 检查题目未知字段

            raw_import_code = item.get("import_code")  # 获取原始导入编号
            import_code = str(raw_import_code or "").strip() or None  # 空值和纯空白统一转换为 None

            if import_code is not None and len(import_code) > self.MAX_IMPORT_CODE_LENGTH:  # 检查导入编号长度
                errors.append(f"{location}：导入编号不能超过 64 个字符。")  # 记录长度错误
            elif import_code is not None and import_code in seen_codes:  # 检查文件内部重复
                errors.append(f"{location}：文件内导入编号重复：{import_code}")  # 记录重复错误
            elif import_code is not None:  # 只有非空编号才参与重复检查
                seen_codes.add(import_code)  # 记录编号

            question_type = str(item.get("question_type") or "").strip()  # 获取题型
            content = str(item.get("content") or "").strip()  # 获取题干
            analysis = str(item.get("analysis") or "").strip()  # 获取解析

            if not content:  # 检查题干
                errors.append(f"{location}：题干不能为空。")  # 记录错误

            if question_type not in valid_types:  # 检查系统题型
                errors.append(f"{location}：不支持的题型：{question_type}")  # 记录错误
            elif question_type not in allowed_types:  # 检查考试年度题型
                errors.append(f"{location}：该考试年度未配置题型：{question_type}")  # 记录错误

            difficulty = self.parse_integer(  # 检查难度
                item.get("difficulty", Difficulty.MEDIUM),
                f"{location} difficulty",
                errors,
                minimum=min(valid_difficulties),
                maximum=max(valid_difficulties),
            )

            if difficulty not in valid_difficulties:  # 检查难度是否为系统定义值
                errors.append(f"{location}：难度只能是 1、2 或 3。")  # 记录错误
                difficulty = Difficulty.MEDIUM  # 设置临时默认值以便继续检查

            chapter_code = str(item.get("chapter_code") or "").strip()  # 获取章节编号
            chapter = None  # 初始化章节对象

            if chapter_code:  # 如果填写了章节
                chapter = Chapter.objects.filter(  # 查询当前科目下的章节
                    subject=subject,
                    code=chapter_code,
                ).first()

                if not chapter:  # 检查章节是否存在
                    errors.append(f"{location}：章节不存在或不属于当前科目：{chapter_code}")  # 记录错误
                elif not chapter.is_active:  # 检查章节是否启用
                    errors.append(f"{location}：章节当前未启用：{chapter_code}")  # 记录状态错误

            options_data = item.get("options")  # 获取选项数据
            answer_data = item.get("answer")  # 获取正确答案

            if not isinstance(options_data, list):  # 检查选项是否为数组
                errors.append(f"{location}：options 必须是数组。")  # 记录错误
                options_data = []  # 使用空列表继续检查

            if not isinstance(answer_data, list) or not answer_data:  # 检查答案格式
                errors.append(f"{location}：answer 必须是非空数组。")  # 记录错误
                answer_data = []  # 使用空列表继续检查

            option_map = {}  # 保存选项映射

            for option_index, option in enumerate(options_data, start=1):  # 遍历选项
                option_location = f"{location} 选项 {option_index}"  # 当前选项定位信息

                if not isinstance(option, dict):  # 检查选项结构
                    errors.append(f"{option_location}：选项必须是对象。")  # 记录错误
                    continue  # 跳过无效选项

                self.add_unknown_field_errors(  # 检查选项未知字段
                    option,
                    self.OPTION_FIELDS,
                    option_location,
                    errors,
                )

                label = str(option.get("label") or "").strip().upper()  # 获取选项标识
                option_content = str(option.get("content") or "").strip()  # 获取选项内容

                if not label or not option_content:  # 检查选项字段
                    errors.append(f"{option_location}：选项标识和内容不能为空。")  # 记录错误
                    continue  # 跳过无效选项

                if label in option_map:  # 检查选项标识重复
                    errors.append(f"{option_location}：选项标识重复：{label}")  # 记录错误
                    continue  # 跳过重复选项

                option_map[label] = option_content  # 保存选项内容

            answer = [str(value).strip().upper() for value in answer_data]  # 统一答案格式

            if len(answer) != len(set(answer)):  # 检查答案是否重复
                errors.append(f"{location}：答案中存在重复选项。")  # 记录错误

            if not set(answer).issubset(set(option_map)):  # 检查答案是否引用有效选项
                errors.append(f"{location}：正确答案引用了不存在的选项。")  # 记录错误

            if question_type in {"single", "multiple"}:  # 检查单选题和多选题
                if set(option_map) != self.OPTION_LABELS or len(options_data) != 4:  # 必须恰好包含 A、B、C、D
                    errors.append(f"{location}：单选题和多选题必须且只能包含 A、B、C、D 四个选项。")  # 记录错误

            if question_type == "single" and len(answer) != 1:  # 检查单选题答案数量
                errors.append(f"{location}：单选题必须且只能有一个正确答案。")  # 记录错误

            if question_type == "multiple" and len(answer) < 2:  # 检查多选题答案数量
                errors.append(f"{location}：多选题至少需要两个正确答案。")  # 记录错误

            if question_type == "judge":  # 检查判断题
                if set(option_map) != set(self.JUDGE_OPTIONS) or len(options_data) != 2:  # 必须只有 A、B 两个选项
                    errors.append(f"{location}：判断题必须且只能包含 A、B 两个选项。")  # 记录错误
                else:  # 选项标签正确时继续检查选项内容
                    for label, expected_content in self.JUDGE_OPTIONS.items():  # 遍历固定判断选项
                        if option_map.get(label) != expected_content:  # 检查选项文字
                            errors.append(  # 记录选项内容错误
                                f"{location}：判断题选项 {label} 的内容必须为“{expected_content}”。"
                            )

                if len(answer) != 1:  # 判断题只能有一个正确答案
                    errors.append(f"{location}：判断题必须且只能有一个正确答案。")  # 记录错误

            knowledge_data = item.get("knowledge_points", [])  # 获取知识点列表，允许省略

            if knowledge_data is None:  # 不允许显式传入 null
                errors.append(f"{location}：knowledge_points 必须是数组，不能为 null。")  # 记录错误
                knowledge_data = []  # 使用空列表继续检查
            elif not isinstance(knowledge_data, list):  # 检查知识点结构
                errors.append(f"{location}：knowledge_points 必须是数组。")  # 记录错误
                knowledge_data = []  # 使用空列表继续检查

            knowledge_relations = []  # 保存知识点关联数据
            knowledge_codes = set()  # 检查知识点编号重复
            primary_count = 0  # 统计主要考点数量

            for point_index, point in enumerate(knowledge_data, start=1):  # 遍历知识点
                point_location = f"{location} 知识点 {point_index}"  # 当前知识点定位信息

                if not isinstance(point, dict):  # 检查知识点结构
                    errors.append(f"{point_location}：知识点必须是对象。")  # 记录错误
                    continue  # 跳过无效知识点

                self.add_unknown_field_errors(  # 检查知识点未知字段
                    point,
                    self.KNOWLEDGE_FIELDS,
                    point_location,
                    errors,
                )

                code = str(point.get("code") or "").strip()  # 获取知识点编号

                if not code:  # 检查编号是否为空
                    errors.append(f"{point_location}：知识点编号不能为空。")  # 记录错误
                    continue  # 跳过无效知识点

                if code in knowledge_codes:  # 检查编号重复
                    errors.append(f"{point_location}：知识点编号重复：{code}")  # 记录错误
                    continue  # 跳过重复知识点

                knowledge_codes.add(code)  # 记录知识点编号

                knowledge_point = KnowledgePoint.objects.filter(  # 查询当前科目下的知识点
                    subject=subject,
                    code=code,
                ).first()

                if not knowledge_point:  # 检查知识点是否存在
                    errors.append(f"{point_location}：知识点不存在或不属于当前科目：{code}")  # 记录错误
                    continue  # 跳过无效知识点

                if not knowledge_point.is_active:  # 检查知识点是否启用
                    errors.append(f"{point_location}：知识点当前未启用：{code}")  # 记录状态错误
                    continue  # 跳过未启用知识点

                is_primary = point.get("is_primary", False)  # 获取主要考点标记，默认 false

                if not isinstance(is_primary, bool):  # 检查布尔类型
                    errors.append(f"{point_location}：is_primary 必须是 true 或 false。")  # 记录错误
                    continue  # 跳过无效关联

                if is_primary:  # 统计主要考点
                    primary_count += 1  # 主要考点数量加一

                try:  # 检查关联权重
                    weight = Decimal(str(point.get("weight", "1.00")))  # 转换为 Decimal
                    if (  # 检查权重有效性
                        not weight.is_finite()
                        or weight <= Decimal("0.01")
                        or weight > Decimal("999.99")
                        or max(0, -weight.as_tuple().exponent) > 2
                    ):
                        raise ValueError  # 主动触发错误
                except (InvalidOperation, ValueError, TypeError):  # 处理权重错误
                    errors.append(  # 记录权重错误
                        f"{point_location}：权重必须大于 0.01、不超过 999.99，且最多保留两位小数。"
                    )
                    continue  # 跳过无效关联

                knowledge_relations.append({  # 保存有效关联
                    "knowledge_point": knowledge_point,  # 关联知识点对象
                    "is_primary": is_primary,  # 是否主要考点
                    "weight": weight,  # 关联权重
                })  # 完成关联数据

            if primary_count > 1:  # 最多只能有一个主要考点
                errors.append(f"{location}：主要考点最多只能设置一个。")  # 记录错误

            source = item.get("source", {})  # 获取题目来源，允许省略

            if source is None:  # 不允许显式传入 null
                errors.append(f"{location}：source 必须是对象，不能为 null。")  # 记录错误
                source = {}  # 使用空对象继续处理
            elif not isinstance(source, dict):  # 检查来源结构
                errors.append(f"{location}：source 必须是对象。")  # 记录错误
                source = {}  # 使用空对象继续处理
            else:  # 来源结构正确
                self.add_unknown_field_errors(  # 检查来源未知字段
                    source,
                    self.SOURCE_FIELDS,
                    f"{location} source",
                    errors,
                )

            source_name = str(source.get("name") or "").strip()  # 获取来源名称
            source_note = str(source.get("note") or "").strip()  # 获取来源备注

            if len(source_name) > 200:  # 检查来源名称长度
                errors.append(f"{location}：来源名称不能超过 200 个字符。")  # 记录错误

            if len(source_note) > 500:  # 检查来源备注长度
                errors.append(f"{location}：来源备注不能超过 500 个字符。")  # 记录错误

            source_year = source.get("year")  # 获取来源年份

            if source_year in (None, ""):  # 来源年份允许为空
                source_year = None  # 统一空值
            else:  # 来源年份不为空
                source_year = self.parse_integer(  # 严格转换来源年份
                    source_year,
                    f"{location} 来源年份",
                    errors,
                    minimum=1,
                    maximum=self.MAX_SOURCE_YEAR,
                )

            if len(errors) == row_error_count:  # 当前题目没有新增错误

                if import_code is not None and Question.objects.filter(  # 检查数据库重复编号
                    subject=subject,
                    import_code=import_code,
                ).exists():
                    errors.append(f"{location}：数据库中已经存在导入编号：{import_code}")  # 记录重复错误
                else:  # 当前编号未使用，或编号为空
                    normalized.append({  # 保存标准化数据
                        "import_code": import_code,  # 导入编号，允许为 None
                        "question_type": question_type,  # 题型
                        "difficulty": difficulty,  # 难度
                        "content": content,  # 题干
                        "analysis": analysis,  # 解析
                        "chapter": chapter,  # 章节对象
                        "options": [  # 选项数据
                            {
                                "label": label,
                                "content": value,
                                "is_correct": label in answer,
                            }
                            for label, value in option_map.items()
                        ],
                        "knowledge_relations": knowledge_relations,  # 知识点关联
                        "source_name": source_name,  # 来源名称
                        "source_year": source_year,  # 来源年份
                        "source_note": source_note,  # 来源备注
                    })  # 完成标准化数据

        if errors:  # 检查是否存在错误
            self.stdout.write(self.style.ERROR(f"发现 {len(errors)} 个错误："))  # 输出错误总数
            for error in errors:  # 遍历错误
                self.stdout.write(self.style.ERROR(error))  # 输出错误详情
            raise CommandError("预检查失败，没有写入任何数据。")  # 终止导入

        self.stdout.write(self.style.SUCCESS(  # 输出预检查成功信息
            f"预检查通过：共 {len(normalized)} 道题目。"  # 显示题目数量
        ))  # 完成输出

        if options["dry_run"]:  # 判断是否为预检查模式
            self.stdout.write(self.style.SUCCESS("预检查模式：未写入数据库。"))  # 提示未写入
            return  # 结束命令

        try:  # 开始正式导入
            with transaction.atomic():  # 开启整个批次的数据库事务

                option_objects = []  # 收集所有选项对象
                relation_objects = []  # 收集所有知识点关联对象

                for item in normalized:  # 遍历通过检查的题目

                    question = Question.objects.create(  # 创建题目
                        subject=subject,  # 所属科目
                        chapter=item["chapter"],  # 所属章节
                        import_code=item["import_code"],  # 导入编号
                        question_type=item["question_type"],  # 题型
                        difficulty=item["difficulty"],  # 难度
                        content=item["content"],  # 题干
                        analysis=item["analysis"],  # 解析
                        source_name=item["source_name"],  # 来源名称
                        source_year=item["source_year"],  # 来源年份
                        source_note=item["source_note"],  # 来源备注
                        status=QuestionStatus.DRAFT,  # 默认保存为草稿
                    )  # 完成题目创建

                    for option_index, option in enumerate(item["options"]):  # 遍历当前题目选项
                        option_objects.append(QuestionOption(  # 创建选项对象
                            question=question,  # 所属题目
                            label=option["label"],  # 选项标识
                            content=option["content"],  # 选项内容
                            is_correct=option["is_correct"],  # 是否正确答案
                            sort_order=option_index,  # 选项顺序
                        ))  # 加入批量创建列表

                    for relation in item["knowledge_relations"]:  # 遍历知识点关联
                        relation_objects.append(QuestionKnowledgePoint(  # 创建关联对象
                            question=question,  # 所属题目
                            knowledge_point=relation["knowledge_point"],  # 关联知识点
                            is_primary=relation["is_primary"],  # 是否主要考点
                            weight=relation["weight"],  # 关联权重
                        ))  # 加入批量创建列表

                QuestionOption.objects.bulk_create(option_objects)  # 批量写入选项
                if relation_objects:  # 只有存在知识点关联时才执行批量写入
                    QuestionKnowledgePoint.objects.bulk_create(relation_objects)  # 批量写入知识点关联

        except IntegrityError as exc:  # 捕获数据库唯一约束等完整性错误
            raise CommandError(  # 转换为 Django 命令错误
                "导入失败：数据库完整性约束冲突，可能存在并发重复导入；"
                "整个批次已回滚。请检查导入编号、选项和知识点关联。"
            ) from exc
        except Exception as exc:  # 捕获其他数据库写入错误
            raise CommandError(f"导入失败，数据库事务已回滚：{exc}") from exc  # 输出错误

        self.stdout.write(self.style.SUCCESS(  # 输出导入成功信息
            f"导入成功！新增题目 {len(normalized)} 道，"  # 显示题目数量
            f"选项 {len(option_objects)} 个，"  # 显示选项数量
            f"知识点关联 {len(relation_objects)} 条。"  # 显示关联数量
        ))  # 完成输出
