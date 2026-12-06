from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from catalog.models import QuestionType


class Difficulty(models.IntegerChoices):
    """题目难度"""

    EASY = 1, "简单"
    MEDIUM = 2, "中等"
    HARD = 3, "困难"


class QuestionStatus(models.TextChoices):
    """题目状态"""

    DRAFT = "draft", "草稿"
    PUBLISHED = "published", "已发布"
    ARCHIVED = "archived", "已下架"


class Question(models.Model):
    """题目主体"""

    # 所属考试科目
    subject = models.ForeignKey(
        "catalog.Subject",
        on_delete=models.PROTECT,
        related_name="questions",
        verbose_name="所属科目",
    )

    # 所属章节
    chapter = models.ForeignKey(
        "catalog.Chapter",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="questions",
        verbose_name="所属章节",
    )

    # 题型
    question_type = models.CharField(
        max_length=20,
        choices=QuestionType.choices,
        verbose_name="题目类型",
    )

    # 难度
    difficulty = models.PositiveSmallIntegerField(
        choices=Difficulty.choices,
        default=Difficulty.MEDIUM,
        verbose_name="题目难度",
    )

    # 题干
    content = models.TextField(
        verbose_name="题目内容",
    )

    # 外部导入编号，用于识别和管理批量导入的题目
    import_code = models.CharField(
        max_length=64,  # 编号最长允许 64 个字符
        null=True,  # 允许历史题目没有导入编号
        blank=True,  # 允许后台人工创建题目时不填写
        verbose_name="导入编号",  # Django 后台显示名称
    )

    

    # 答案解析
    analysis = models.TextField(
        blank=True,
        default="",
        verbose_name="答案解析",
    )

    # 来源信息
    source_name = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="题目来源",
    )

    source_year = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="来源年份",
    )

    source_note = models.CharField(
        max_length=500,
        blank=True,
        default="",
        verbose_name="来源备注及授权信息",
    )

    # 状态
    status = models.CharField(
        max_length=20,
        choices=QuestionStatus.choices,
        default=QuestionStatus.DRAFT,
        verbose_name="题目状态",
    )

    # 创建和修改人员
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_questions",
        verbose_name="创建人",
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_questions",
        verbose_name="最后修改人",
    )

    # 时间
    published_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="发布时间",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="创建时间",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="修改时间",
    )

    class Meta:
        verbose_name = "题目"
        verbose_name_plural = "题库管理"

        ordering = ["-created_at", "-id"]

        indexes = [
            models.Index(
                fields=["subject", "chapter"],
                name="question_subject_chapter_idx",
            ),
            models.Index(
                fields=["question_type", "difficulty", "status"],
                name="question_type_diff_status_idx",
            ),
            models.Index(
                fields=["status", "created_at"],
                name="question_status_created_idx",
            ),
        ]

        # 数据库约束
        constraints = [
            # 同一个科目内，导入编号不能重复
            models.UniqueConstraint(
                fields=["subject", "import_code"],
                name="unique_question_import_code_per_subject",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        # 检查章节是否属于当前科目
        if self.subject_id and self.chapter_id:
            if self.chapter.subject_id != self.subject_id:
                errors["chapter"] = "所选章节不属于当前考试科目。"

        # 检查当前考试年度是否允许使用这种题型
        if self.subject_id and self.question_type:
            exam_season = self.subject.exam_season

            allowed = exam_season.allowed_question_types.filter(
                question_type=self.question_type
            ).exists()

            if not allowed:
                errors["question_type"] = (
                    "该考试年度尚未配置此题型，"
                    "请先到考试题型配置中添加。"
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.get_question_type_display()} - {self.pk}"


class QuestionOption(models.Model):
    """题目选项"""

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="options",
        verbose_name="所属题目",
    )

    label = models.CharField(
        max_length=10,
        verbose_name="选项标识",
    )

    content = models.TextField(
        verbose_name="选项内容",
    )

    is_correct = models.BooleanField(
        default=False,
        verbose_name="是否正确答案",
    )

    sort_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="排序",
    )

    class Meta:
        verbose_name = "题目选项"
        verbose_name_plural = "题目选项管理"

        ordering = ["sort_order", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["question", "label"],
                name="unique_option_label_per_question",
            ),
        ]

    def __str__(self):
        return f"{self.question_id} - {self.label}"


class QuestionKnowledgePoint(models.Model):
    """题目与知识点的多对多关联"""

    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="knowledge_relations",
        verbose_name="所属题目",
    )

    knowledge_point = models.ForeignKey(
        "catalog.KnowledgePoint",
        on_delete=models.PROTECT,
        related_name="question_relations",
        verbose_name="关联知识点",
    )

    # 一个知识点可以作为主考点，其他知识点作为辅助考点
    is_primary = models.BooleanField(
        default=False,
        verbose_name="是否主要考点",
    )

    # 知识点关联权重，供后续学情分析使用
    weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=1.00,
        verbose_name="关联权重",
    )

    class Meta:
        verbose_name = "题目知识点关联"
        verbose_name_plural = "题目知识点关联管理"

        constraints = [
            models.UniqueConstraint(
                fields=["question", "knowledge_point"],
                name="unique_question_knowledge_point",
            ),
        ]

    def clean(self):
        super().clean()

        if self.question_id and self.knowledge_point_id:
            if (
                self.question.subject_id
                != self.knowledge_point.subject_id
            ):
                raise ValidationError(
                    "题目的知识点必须属于同一个考试科目。"
                )

        if self.weight is not None and self.weight <= 0:
            raise ValidationError("知识点关联权重必须大于 0。")

    def __str__(self):
        return (
            f"题目 {self.question_id} - "
            f"{self.knowledge_point.name}"
        )


class AnswerAttempt(models.Model):
    """学生每次提交答案的记录；正确性由服务端判定。"""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="answer_attempts", verbose_name="学生",
    )
    question = models.ForeignKey(
        Question, on_delete=models.PROTECT,
        related_name="answer_attempts", verbose_name="题目",
    )
    selected_labels = models.JSONField(default=list, verbose_name="所选选项")
    is_correct = models.BooleanField(verbose_name="是否答对")
    elapsed_seconds = models.PositiveIntegerField(default=0, verbose_name="作答秒数")
    answered_at = models.DateTimeField(auto_now_add=True, verbose_name="作答时间")

    class Meta:
        ordering = ["-answered_at", "-id"]
        indexes = [models.Index(fields=["user", "answered_at"])]

    def __str__(self):
        return f"{self.user_id} - {self.question_id} - {self.is_correct}"


class QuestionBookmark(models.Model):
    """学生收藏题目。"""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="question_bookmarks", verbose_name="学生",
    )
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE,
        related_name="bookmarks", verbose_name="题目",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="收藏时间")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(
            fields=["user", "question"], name="unique_question_bookmark_per_user"
        )]

    def __str__(self):
        return f"{self.user_id} 收藏题目 {self.question_id}"
