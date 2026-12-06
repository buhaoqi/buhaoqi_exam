# 导入 Decimal，用于精确处理知识点关联权重。
from decimal import Decimal

# 导入 IntegrityError，用于处理数据库唯一约束的并发冲突。
from django.db import IntegrityError, transaction

# 导入 Django REST Framework 的序列化工具。
from rest_framework import serializers

# 导入科目、章节、知识点和题型定义。
from catalog.models import (
    Subject,
    Chapter,
    KnowledgePoint,
    QuestionType,
)

# 导入题目、选项、知识点关联及难度、状态定义。
from .models import (
    Question,
    QuestionOption,
    QuestionKnowledgePoint,
    Difficulty,
    QuestionStatus,
)


# ============================================================
# 一、严格字段检查基类
# ============================================================

class StrictSerializerMixin:
    """拒绝请求中未定义的字段，避免客户端误以为额外字段已生效。"""

    def to_internal_value(self, data):
        # 只对字典类型的 JSON 对象执行未知字段检查。
        if isinstance(data, dict):
            # 获取当前序列化器允许写入的字段名称。
            allowed_fields = set(self.fields.keys())

            # 找出请求中出现、但序列化器没有定义的字段。
            unknown_fields = set(data.keys()) - allowed_fields

            # 发现未知字段时，返回明确的字段级错误。
            if unknown_fields:
                raise serializers.ValidationError({
                    field: "不支持此字段。"
                    for field in sorted(unknown_fields)
                })

        # 未发现未知字段时，继续执行 DRF 原有的数据转换和字段校验。
        return super().to_internal_value(data)


# ============================================================
# 二、题目列表 Serializer（保留原有接口）
# ============================================================

class QuestionListSerializer(serializers.ModelSerializer):
    # 返回科目名称，而不是只返回科目 ID。
    subject_name = serializers.CharField(
        source="subject.name",
        read_only=True,
    )

    # 返回章节名称；题目没有章节时返回 null。
    chapter_name = serializers.CharField(
        source="chapter.name",
        read_only=True,
        allow_null=True,
    )

    # 返回题型对应的中文显示名称。
    question_type_display = serializers.CharField(
        source="get_question_type_display",
        read_only=True,
    )

    # 返回难度对应的中文显示名称。
    difficulty_display = serializers.CharField(
        source="get_difficulty_display",
        read_only=True,
    )

    # 返回题目状态对应的中文显示名称。
    status_display = serializers.CharField(
        source="get_status_display",
        read_only=True,
    )

    class Meta:
        # 指定列表 Serializer 对应的题目模型。
        model = Question

        # 保留原有列表接口的字段结构。
        fields = [
            "id",
            "subject",
            "subject_name",
            "chapter",
            "chapter_name",
            "question_type",
            "question_type_display",
            "difficulty",
            "difficulty_display",
            "content",
            "status",
            "status_display",
            "source_name",
            "source_year",
            "created_at",
            "updated_at",
        ]


# ============================================================
# 三、题目详情 Serializer（保留原有接口）
# ============================================================

class QuestionOptionSerializer(serializers.ModelSerializer):
    # 指定选项 Serializer 对应的模型。
    class Meta:
        model = QuestionOption

        # 保留详情接口中的选项字段。
        fields = [
            "id",
            "label",
            "content",
            "is_correct",
            "sort_order",
        ]


class QuestionKnowledgePointSerializer(serializers.ModelSerializer):
    # 只读返回关联知识点的 ID。
    knowledge_point_id = serializers.IntegerField(
        source="knowledge_point.id",
        read_only=True,
    )

    # 只读返回关联知识点的名称。
    name = serializers.CharField(
        source="knowledge_point.name",
        read_only=True,
    )

    class Meta:
        # 指定知识点关联 Serializer 对应的模型。
        model = QuestionKnowledgePoint

        # 保留详情接口中的知识点字段。
        fields = [
            "knowledge_point_id",
            "name",
            "is_primary",
            "weight",
        ]


class QuestionDetailSerializer(serializers.ModelSerializer):
    # 通过 Question.options 反向关系读取选项。
    options = QuestionOptionSerializer(
        many=True,
        read_only=True,
    )

    # 通过 Question.knowledge_relations 反向关系读取知识点关联。
    knowledge_points = QuestionKnowledgePointSerializer(
        source="knowledge_relations",
        many=True,
        read_only=True,
    )

    class Meta:
        # 指定详情 Serializer 对应的题目模型。
        model = Question

        # 保留原有详情接口返回字段。
        fields = [
            "id",
            "subject",
            "chapter",
            "question_type",
            "difficulty",
            "content",
            "analysis",
            "status",
            "options",
            "knowledge_points",
        ]


# ============================================================
# 四、题目来源 Serializer
# ============================================================

class QuestionSourceSerializer(
    StrictSerializerMixin,
    serializers.Serializer,
):
    # 来源名称，允许不填写，最多 200 个字符。
    name = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
    )

    # 来源年份，允许不填写或明确传入 null。
    year = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=32767,  # 与 Django PositiveSmallIntegerField 的范围保持一致。
    )

    # 来源备注及授权信息，最多 500 个字符。
    note = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
    )


# ============================================================
# 五、新增题目的选项 Serializer
# ============================================================

class QuestionOptionCreateSerializer(
    StrictSerializerMixin,
    serializers.Serializer,
):
    # 选项标签只能是 A、B、C、D。
    label = serializers.ChoiceField(
        choices=("A", "B", "C", "D"),
    )

    # 选项内容不能为空，并去除首尾空白。
    content = serializers.CharField(
        allow_blank=False,
        trim_whitespace=True,
    )

    # 标记该选项是否为正确答案。
    is_correct = serializers.BooleanField()


# ============================================================
# 六、新增题目的知识点关联 Serializer
# ============================================================

class QuestionKnowledgePointCreateSerializer(
    StrictSerializerMixin,
    serializers.Serializer,
):
    # 接收知识点数据库 ID。
    knowledge_point = serializers.IntegerField(
        min_value=1,
    )

    # 是否为主要考点，默认不是。
    is_primary = serializers.BooleanField(
        required=False,
        default=False,
    )

    # 知识点权重必须大于 0，最多两位小数。
    weight = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        default=Decimal("1.00"),
    )


# ============================================================
# 七、新增题目主 Serializer
# ============================================================

class QuestionCreateSerializer(
    StrictSerializerMixin,
    serializers.Serializer,
):
    # 题目所属科目，使用科目数据库 ID。
    subject = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(),
    )

    # 题目所属章节，可以不填写或传入 null。
    chapter = serializers.PrimaryKeyRelatedField(
        queryset=Chapter.objects.all(),
        required=False,
        allow_null=True,
    )

    # 外部导入编号，允许不填写、空字符串或 null。
    import_code = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
        trim_whitespace=True,
    )

    # 题型只能使用项目中定义的 single、multiple、judge。
    question_type = serializers.ChoiceField(
        choices=QuestionType.choices,
    )

    # 难度使用 Difficulty 定义的整数选项，默认中等难度 2。
    difficulty = serializers.ChoiceField(
        choices=Difficulty.choices,
        required=False,
        default=Difficulty.MEDIUM,
    )

    # 题干必填，并去除首尾空白。
    content = serializers.CharField(
        allow_blank=False,
        trim_whitespace=True,
    )

    # 答案解析允许不填写。
    analysis = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )

    # 来源信息使用嵌套 Serializer。
    source = QuestionSourceSerializer(
        required=False,
        default=dict,
    )

    # 选项必须是数组，且至少提交一个选项；具体数量由题型校验决定。
    options = QuestionOptionCreateSerializer(
        many=True,
        allow_empty=False,
    )

    # 知识点关联可以不填写，草稿允许暂时没有知识点。
    knowledge_points = QuestionKnowledgePointCreateSerializer(
        many=True,
        required=False,
        default=list,
    )

    def validate(self, attrs):
        """执行跨字段、跨模型的题目业务校验。"""

        # 读取已经通过字段级校验的科目对象。
        subject = attrs["subject"]

        # 读取章节对象；没有提交时为 None。
        chapter = attrs.get("chapter")

        # 读取题型代码。
        question_type = attrs["question_type"]

        # 读取选项列表。
        options = attrs["options"]

        # 读取知识点关联列表。
        knowledge_points = attrs["knowledge_points"]

        # 用于集中收集业务校验错误。
        errors = {}

        # 统一规范化导入编号，空字符串和纯空白转换为 None。
        import_code = attrs.get("import_code")
        if import_code is not None:
            import_code = import_code.strip() or None
            attrs["import_code"] = import_code

        # 检查科目是否处于启用状态。
        if not subject.is_active:
            errors["subject"] = "当前考试科目已停用。"

        # 检查章节是否属于当前科目，并且处于启用状态。
        if chapter is not None:
            if chapter.subject_id != subject.id:
                errors["chapter"] = "所选章节不属于当前考试科目。"
            elif not chapter.is_active:
                errors["chapter"] = "所选章节已停用。"

        # 检查当前考试年度是否允许使用该题型。
        allowed = subject.exam_season.allowed_question_types.filter(
            question_type=question_type,
        ).exists()

        # 未配置的题型不能创建。
        if not allowed:
            errors["question_type"] = "当前考试年度尚未配置该题型。"

        # 提取所有选项标签。
        labels = [item["label"] for item in options]

        # 检查选项标签是否重复。
        labels_are_unique = len(labels) == len(set(labels))
        if not labels_are_unique:
            errors["options"] = "选项标签不能重复。"

        # 单选题和多选题必须恰好包含 A、B、C、D 四个选项。
        if question_type in ("single", "multiple"):
            if len(options) != 4 or set(labels) != {"A", "B", "C", "D"}:
                errors["options"] = (
                    "单选题和多选题必须且只能包含 A、B、C、D 四个选项。"
                )

        # 判断题必须恰好包含 A=正确、B=错误。
        elif question_type == "judge":
            expected = {
                "A": "正确",
                "B": "错误",
            }

            # 只有标签不重复且数量正确时，才进一步比较标签和内容。
            if len(options) != 2 or not labels_are_unique:
                errors["options"] = "判断题必须且只能包含 A、B 两个选项。"
            else:
                actual = {
                    item["label"]: item["content"]
                    for item in options
                }

                if actual != expected:
                    errors["options"] = (
                        "判断题必须使用 A=正确、B=错误两个选项。"
                    )

        # 统计正确答案数量。
        correct_count = sum(
            1 for item in options if item["is_correct"]
        )

        # 单选题必须且只能有一个正确答案。
        if question_type == "single" and correct_count != 1:
            errors["options"] = "单选题必须且只能有一个正确答案。"

        # 多选题至少需要两个正确答案。
        elif question_type == "multiple" and correct_count < 2:
            errors["options"] = "多选题至少需要两个正确答案。"

        # 判断题必须且只能有一个正确答案。
        elif question_type == "judge" and correct_count != 1:
            errors["options"] = "判断题必须且只能有一个正确答案。"

        # 提取知识点 ID 列表。
        knowledge_ids = [
            item["knowledge_point"]
            for item in knowledge_points
        ]

        # 检查同一道题是否重复关联同一个知识点。
        if len(knowledge_ids) != len(set(knowledge_ids)):
            errors["knowledge_points"] = (
                "同一道题不能重复关联同一个知识点。"
            )

        # 统计主要考点数量。
        primary_count = sum(
            1 for item in knowledge_points if item["is_primary"]
        )

        # 草稿允许没有主要考点，但最多只能有一个。
        if primary_count > 1:
            errors["knowledge_points"] = (
                "一道题最多只能设置一个主要考点。"
            )

        # 一次性查询当前科目下启用的知识点，避免逐条查询。
        knowledge_map = {
            point.id: point
            for point in KnowledgePoint.objects.filter(
                id__in=knowledge_ids,
                subject_id=subject.id,
                is_active=True,
            )
        }

        # 找出不存在、已停用或不属于当前科目的知识点 ID。
        invalid_ids = [
            point_id
            for point_id in knowledge_ids
            if point_id not in knowledge_map
        ]

        # 存在无效知识点时返回错误。
        if invalid_ids:
            errors["knowledge_points"] = (
                "以下知识点不存在、已停用或不属于当前考试科目："
                f"{invalid_ids}"
            )

        # 注意：不强制知识点所属章节必须与题目章节直接相等。
        # 知识点可以属于上级章节，题目可以属于下级章节。

        # 检查同一科目内的导入编号是否已经存在。
        if import_code:
            duplicated = Question.objects.filter(
                subject=subject,
                import_code=import_code,
            ).exists()

            if duplicated:
                errors["import_code"] = "当前科目已经存在该导入编号。"

        # 有任何业务错误时统一返回。
        if errors:
            raise serializers.ValidationError(errors)

        # 保存已经查询到的知识点对象，供 create 方法使用。
        attrs["_knowledge_map"] = knowledge_map

        # 返回通过全部校验的数据。
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        """在一个数据库事务中创建题目、选项和知识点关联。"""

        # 提取选项列表，避免将其传给 Question.objects.create。
        options = validated_data.pop("options")

        # 提取知识点关联列表。
        knowledge_points = validated_data.pop("knowledge_points")

        # 提取答案解析。
        analysis = validated_data.pop("analysis", "")

        # 提取来源对象。
        source = validated_data.pop("source", {})

        # 提取校验阶段查询出的知识点对象映射。
        knowledge_map = validated_data.pop("_knowledge_map")

        # 从请求上下文获取当前登录用户。
        request = self.context.get("request")

        # 未认证时不设置创建人；实际接口仍应配置登录权限。
        user = getattr(request, "user", None)
        if user is not None and not user.is_authenticated:
            user = None

        try:
            # 使用嵌套事务保存题目主体，便于处理唯一约束并发冲突。
            with transaction.atomic():
                # 创建题目主体；状态固定为草稿，不接受客户端指定。
                question = Question.objects.create(
                    **validated_data,
                    analysis=analysis,
                    source_name=source.get("name", ""),
                    source_year=source.get("year"),
                    source_note=source.get("note", ""),
                    status=QuestionStatus.DRAFT,
                    created_by=user,
                    updated_by=user,
                )

        except IntegrityError:
            # 唯一约束冲突后，检查是否由导入编号并发重复造成。
            import_code = validated_data.get("import_code")
            subject = validated_data.get("subject")

            if import_code and Question.objects.filter(
                subject=subject,
                import_code=import_code,
            ).exists():
                raise serializers.ValidationError({
                    "import_code": "当前科目已经存在该导入编号。"
                })

            # 其他数据库完整性错误不应伪装成导入编号错误。
            raise

        # 按 A、B、C、D 的顺序批量创建选项。
        QuestionOption.objects.bulk_create([
            QuestionOption(
                question=question,
                label=item["label"],
                content=item["content"],
                is_correct=item["is_correct"],
                sort_order=index,
            )
            for index, item in enumerate(
                sorted(options, key=lambda item: item["label"])
            )
        ])

        # 批量创建题目与知识点关联。
        QuestionKnowledgePoint.objects.bulk_create([
            QuestionKnowledgePoint(
                question=question,
                knowledge_point=knowledge_map[item["knowledge_point"]],
                is_primary=item["is_primary"],
                weight=item["weight"],
            )
            for item in knowledge_points
        ])

        # 返回新建题目对象，供视图层使用详情 Serializer 返回。
        return question
