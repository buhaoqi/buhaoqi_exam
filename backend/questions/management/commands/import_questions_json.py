
import json  # 读取 JSON 文件
from pathlib import Path  # 处理文件路径
from decimal import Decimal, InvalidOperation  # 精确处理知识点权重

from django.core.management.base import BaseCommand, CommandError  # Django 命令基类
from django.db import transaction  # 数据库事务

from catalog.models import ExamProduct, ExamSeason, Subject, Chapter, KnowledgePoint  # 导入目录模型
from catalog.models import QuestionType  # 导入考试题型配置
from questions.models import Question, QuestionOption, QuestionKnowledgePoint  # 导入题库模型
from questions.models import Difficulty, QuestionStatus  # 导入难度和题目状态


class Command(BaseCommand):  # 定义题库 JSON 导入命令

    help = "批量导入题库 JSON 文件"  # 命令说明

    def add_arguments(self, parser):  # 定义命令行参数
        parser.add_argument("file", type=str, help="JSON 文件路径")  # JSON 文件路径
        parser.add_argument("--dry-run", action="store_true", help="只检查，不写入数据库")  # 预检查开关

    def handle(self, *args, **options):  # 命令执行入口

        file_path = Path(options["file"])  # 获取 JSON 文件路径

        if not file_path.exists():  # 检查文件是否存在
            raise CommandError(f"文件不存在：{file_path}")  # 文件不存在时报错

        try:  # 尝试读取 JSON
            with file_path.open("r", encoding="utf-8-sig") as file:  # 兼容 UTF-8 BOM
                data = json.load(file)  # 解析 JSON
        except Exception as exc:  # 捕获文件读取和 JSON 解析错误
            raise CommandError(f"JSON 文件读取失败：{exc}")  # 输出错误信息

        if not isinstance(data, dict):  # 检查 JSON 根节点
            raise CommandError("JSON 根节点必须是对象。")  # 根节点错误

        if data.get("schema_version") != "1.0":  # 检查数据格式版本
            raise CommandError("不支持的 JSON 格式版本。")  # 版本错误

        exam = data.get("exam")  # 获取考试信息
        rows = data.get("questions")  # 获取题目列表

        if not isinstance(exam, dict):  # 检查考试信息
            raise CommandError("exam 必须是一个对象。")  # 考试信息错误

        if not isinstance(rows, list) or not rows:  # 检查题目列表
            raise CommandError("questions 必须是非空数组。")  # 题目列表错误

        product_code = str(exam.get("product_code") or "").strip()  # 获取考试产品编号
        subject_code = str(exam.get("subject_code") or "").strip()  # 获取科目编号

        try:  # 检查考试年份
            year = int(exam.get("year"))  # 转换考试年份
        except (ValueError, TypeError):  # 处理无效年份
            raise CommandError("exam.year 必须是有效整数。")  # 年份错误

        if not product_code or not subject_code:  # 检查必要编号
            raise CommandError("缺少考试产品编号或科目编号。")  # 编号错误

        product = ExamProduct.objects.filter(code=product_code).first()  # 查询考试产品

        if not product:  # 检查考试产品
            raise CommandError(f"考试产品不存在：{product_code}")  # 产品错误

        season = ExamSeason.objects.filter(product=product, year=year).first()  # 查询考试年度

        if not season:  # 检查考试年度
            raise CommandError(f"找不到 {product_code} 的 {year} 年考试年度。")  # 年度错误

        subject = Subject.objects.filter(exam_season=season, code=subject_code).first()  # 查询科目

        if not subject:  # 检查科目
            raise CommandError(f"科目不存在：{subject_code}")  # 科目错误

        allowed_types = set(  # 获取考试年度允许的题型
            season.allowed_question_types.values_list("question_type", flat=True)  # 查询题型配置
        )  # 完成集合转换

        valid_types = {value for value, label in QuestionType.choices}  # 获取系统支持的题型
        valid_difficulties = {value for value, label in Difficulty.choices}  # 获取系统支持的难度

        errors = []  # 保存所有数据错误
        normalized = []  # 保存检查通过的题目
        seen_codes = set()  # 记录当前文件中的导入编号

        for index, item in enumerate(rows, start=1):  # 遍历每一道题

            row_error_count = len(errors)  # 记录当前题目检查前的错误数量

            if not isinstance(item, dict):  # 检查题目结构
                errors.append(f"第 {index} 道题：题目必须是对象。")  # 记录错误
                continue  # 跳过当前题目

            import_code = str(item.get("import_code") or "").strip()  # 获取导入编号
            question_type = str(item.get("question_type") or "").strip()  # 获取题型
            content = str(item.get("content") or "").strip()  # 获取题干
            analysis = str(item.get("analysis") or "").strip()  # 获取解析

            if not import_code or len(import_code) > 64:  # 检查导入编号
                errors.append(f"第 {index} 道题：导入编号不能为空且不能超过64个字符。")  # 记录错误
            elif import_code in seen_codes:  # 检查文件内部重复
                errors.append(f"第 {index} 道题：文件内导入编号重复：{import_code}")  # 记录错误
            else:  # 编号有效
                seen_codes.add(import_code)  # 记录编号

            if not content:  # 检查题干
                errors.append(f"第 {index} 道题：题干不能为空。")  # 记录错误

            if question_type not in valid_types:  # 检查系统题型
                errors.append(f"第 {index} 道题：不支持的题型：{question_type}")  # 记录错误
            elif question_type not in allowed_types:  # 检查考试年度题型
                errors.append(f"第 {index} 道题：该考试年度未配置题型：{question_type}")  # 记录错误

            try:  # 检查难度
                difficulty = int(item.get("difficulty"))  # 转换难度
                if difficulty not in valid_difficulties:  # 检查难度范围
                    raise ValueError  # 主动触发错误
            except (ValueError, TypeError):  # 处理无效难度
                difficulty = Difficulty.MEDIUM  # 设置临时默认值
                errors.append(f"第 {index} 道题：难度必须是 1、2 或 3。")  # 记录错误

            chapter_code = str(item.get("chapter_code") or "").strip()  # 获取章节编号
            chapter = None  # 初始化章节对象

            if chapter_code:  # 如果填写了章节
                chapter = Chapter.objects.filter(subject=subject, code=chapter_code).first()  # 查询章节
                if not chapter:  # 检查章节是否存在
                    errors.append(f"第 {index} 道题：章节不存在：{chapter_code}")  # 记录错误

            options_data = item.get("options")  # 获取选项
            answer = item.get("answer")  # 获取正确答案

            if not isinstance(options_data, list) or len(options_data) < 2:  # 检查选项数量
                errors.append(f"第 {index} 道题：至少需要两个选项。")  # 记录错误
                options_data = []  # 使用空列表继续检查
            if not isinstance(answer, list) or not answer:  # 检查答案格式
                errors.append(f"第 {index} 道题：answer 必须是非空数组。")  # 记录错误
                answer = []  # 使用空列表继续检查

            option_map = {}  # 保存选项映射

            for option in options_data:  # 遍历选项
                if not isinstance(option, dict):  # 检查选项结构
                    errors.append(f"第 {index} 道题：选项必须是对象。")  # 记录错误
                    continue  # 跳过无效选项

                label = str(option.get("label") or "").strip().upper()  # 获取选项标识
                option_content = str(option.get("content") or "").strip()  # 获取选项内容

                if not label or not option_content:  # 检查选项字段
                    errors.append(f"第 {index} 道题：选项标识和内容不能为空。")  # 记录错误
                    continue  # 跳过无效选项

                if label in option_map:  # 检查选项标识重复
                    errors.append(f"第 {index} 道题：选项标识重复：{label}")  # 记录错误
                    continue  # 跳过重复选项

                option_map[label] = option_content  # 保存选项内容

            answer = [str(value).strip().upper() for value in answer]  # 统一答案格式

            if len(answer) != len(set(answer)):  # 检查答案是否重复
                errors.append(f"第 {index} 道题：答案中存在重复选项。")  # 记录错误

            if not set(answer).issubset(set(option_map)):  # 检查答案是否存在于选项中
                errors.append(f"第 {index} 道题：正确答案引用了不存在的选项。")  # 记录错误

            if question_type == "single" and len(answer) != 1:  # 检查单选题
                errors.append(f"第 {index} 道题：单选题必须且只能有一个正确答案。")  # 记录错误

            if question_type == "multiple" and len(answer) < 2:  # 检查多选题
                errors.append(f"第 {index} 道题：多选题至少需要两个正确答案。")  # 记录错误

            if question_type == "judge":  # 检查判断题
                if len(option_map) != 2 or len(answer) != 1:  # 判断题必须有两个选项和一个答案
                    errors.append(f"第 {index} 道题：判断题必须有两个选项且只有一个正确答案。")  # 记录错误

            knowledge_data = item.get("knowledge_points")  # 获取知识点列表

            if not isinstance(knowledge_data, list) or not knowledge_data:  # 检查知识点
                errors.append(f"第 {index} 道题：至少需要关联一个知识点。")  # 记录错误
                knowledge_data = []  # 使用空列表继续检查

            knowledge_relations = []  # 保存知识点关联数据
            knowledge_codes = set()  # 检查知识点编号重复
            primary_count = 0  # 统计主要考点数量

            for point in knowledge_data:  # 遍历知识点
                if not isinstance(point, dict):  # 检查知识点结构
                    errors.append(f"第 {index} 道题：知识点必须是对象。")  # 记录错误
                    continue  # 跳过无效知识点

                code = str(point.get("code") or "").strip()  # 获取知识点编号

                if not code or code in knowledge_codes:  # 检查编号
                    errors.append(f"第 {index} 道题：知识点编号为空或重复：{code}")  # 记录错误
                    continue  # 跳过无效知识点

                knowledge_codes.add(code)  # 记录知识点编号

                knowledge_point = KnowledgePoint.objects.filter(subject=subject, code=code).first()  # 查询知识点

                if not knowledge_point:  # 检查知识点是否存在
                    errors.append(f"第 {index} 道题：知识点不存在：{code}")  # 记录错误
                    continue  # 跳过无效知识点

                is_primary = point.get("is_primary")  # 获取主要考点标记

                if not isinstance(is_primary, bool):  # 检查布尔类型
                    errors.append(f"第 {index} 道题：is_primary 必须是 true 或 false。")  # 记录错误
                    continue  # 跳过无效关联

                if is_primary:  # 统计主要考点
                    primary_count += 1  # 主要考点数量加一

                try:  # 检查关联权重
                    weight = Decimal(str(point.get("weight", 1.0)))  # 转换权重
                    if not weight.is_finite() or weight <= 0 or weight > Decimal("999.99"):  # 检查权重范围
                        raise ValueError  # 主动触发错误
                except (InvalidOperation, ValueError, TypeError):  # 处理权重错误
                    errors.append(f"第 {index} 道题：知识点权重必须大于0且不超过999.99。")  # 记录错误
                    continue  # 跳过无效关联

                knowledge_relations.append({  # 保存有效关联
                    "knowledge_point": knowledge_point,  # 关联知识点对象
                    "is_primary": is_primary,  # 是否主要考点
                    "weight": weight,  # 关联权重
                })  # 完成关联数据

            if primary_count != 1:  # 检查主要考点数量
                errors.append(f"第 {index} 道题：必须且只能设置一个主要考点。")  # 记录错误

            source = item.get("source") or {}  # 获取题目来源

            if not isinstance(source, dict):  # 检查来源结构
                errors.append(f"第 {index} 道题：source 必须是对象。")  # 记录错误
                source = {}  # 使用空对象继续处理

            source_year = source.get("year")  # 获取来源年份

            if source_year not in (None, ""):  # 检查来源年份
                try:  # 尝试转换
                    source_year = int(source_year)  # 转换年份
                except (ValueError, TypeError):  # 处理无效年份
                    errors.append(f"第 {index} 道题：来源年份必须是整数。")  # 记录错误
                    source_year = None  # 设置为空

            if len(errors) == row_error_count:  # 当前题目没有新增错误

                if Question.objects.filter(subject=subject, import_code=import_code).exists():  # 检查数据库重复
                    errors.append(f"第 {index} 道题：数据库中已经存在导入编号：{import_code}")  # 记录错误
                else:  # 当前编号尚未使用
                    normalized.append({  # 保存标准化数据
                        "import_code": import_code,  # 导入编号
                        "question_type": question_type,  # 题型
                        "difficulty": difficulty,  # 难度
                        "content": content,  # 题干
                        "analysis": analysis,  # 解析
                        "chapter": chapter,  # 章节对象
                        "options": [  # 选项数据
                            {"label": label, "content": value, "is_correct": label in answer}
                            for label, value in option_map.items()
                        ],
                        "knowledge_relations": knowledge_relations,  # 知识点关联
                        "source_name": str(source.get("name") or "").strip(),  # 来源名称
                        "source_year": source_year,  # 来源年份
                        "source_note": str(source.get("note") or "").strip(),  # 来源备注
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
            with transaction.atomic():  # 开启数据库事务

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

                    for index, option in enumerate(item["options"]):  # 遍历当前题目选项
                        option_objects.append(QuestionOption(  # 创建选项对象
                            question=question,  # 所属题目
                            label=option["label"],  # 选项标识
                            content=option["content"],  # 选项内容
                            is_correct=option["is_correct"],  # 是否正确
                            sort_order=index,  # 选项顺序
                        ))  # 加入批量创建列表

                    for relation in item["knowledge_relations"]:  # 遍历知识点关联
                        relation_objects.append(QuestionKnowledgePoint(  # 创建关联对象
                            question=question,  # 所属题目
                            knowledge_point=relation["knowledge_point"],  # 关联知识点
                            is_primary=relation["is_primary"],  # 是否主要考点
                            weight=relation["weight"],  # 关联权重
                        ))  # 加入批量创建列表

                QuestionOption.objects.bulk_create(option_objects)  # 批量写入选项
                QuestionKnowledgePoint.objects.bulk_create(relation_objects)  # 批量写入知识点关联

        except Exception as exc:  # 捕获数据库写入错误
            raise CommandError(f"导入失败，数据库事务已回滚：{exc}")  # 输出错误

        self.stdout.write(self.style.SUCCESS(  # 输出导入成功信息
            f"导入成功！新增题目 {len(normalized)} 道，"  # 显示题目数量
            f"选项 {len(option_objects)} 个，"  # 显示选项数量
            f"知识点关联 {len(relation_objects)} 条。"  # 显示关联数量
        ))  # 完成输出
