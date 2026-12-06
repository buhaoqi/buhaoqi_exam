
from django.core.exceptions import ValidationError
from django.db import models


class CandidateType(models.TextChoices):
    SECONDARY = "secondary", "中职毕业生"
    HIGH_SCHOOL = "high_school", "普通高中毕业生"


class QuestionType(models.TextChoices):
    SINGLE = "single", "单选题"
    MULTIPLE = "multiple", "多选题"
    JUDGE = "judge", "判断题"


class ExamProduct(models.Model):
    """考试产品：三个独立的升学考试方向。"""

    code = models.CharField(
        max_length=20,
        unique=True,
        verbose_name="产品编号",
    )

    name = models.CharField(
        max_length=100,
        verbose_name="产品名称",
    )

    candidate_type = models.CharField(
        max_length=20,
        choices=CandidateType.choices,
        verbose_name="考生类型",
    )

    description = models.TextField(
        blank=True,
        default="",
        verbose_name="产品介绍",
    )

    sort_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="排序",
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="是否启用",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="创建时间",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="更新时间",
    )

    class Meta:
        verbose_name = "考试产品"
        verbose_name_plural = "考试产品管理"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class ExamSeason(models.Model):
    """考试年度：每个考试产品拥有自己的年度版本。"""

    class Status(models.TextChoices):
        DRAFT = "draft", "筹备中"
        PUBLISHED = "published", "已发布"
        ARCHIVED = "archived", "已归档"

    product = models.ForeignKey(
        ExamProduct,
        on_delete=models.PROTECT,
        related_name="seasons",
        verbose_name="所属考试产品",
    )

    year = models.PositiveSmallIntegerField(
        verbose_name="考试年度",
    )

    name = models.CharField(
        max_length=50,
        verbose_name="考季名称",
    )

    syllabus_version = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="考试大纲版本",
    )

    preparation_start_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="备考开始日期",
    )

    registration_start_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="报名开始日期",
    )

    registration_end_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="报名截止日期",
    )

    exam_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="考试日期",
    )

    season_end_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="考季结束日期",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name="考季状态",
    )

    notes = models.TextField(
        blank=True,
        default="",
        verbose_name="备注",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="创建时间",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="更新时间",
    )

    class Meta:
        verbose_name = "考试年度"
        verbose_name_plural = "考试年度管理"
        ordering = ["-year"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "year"],
                name="unique_product_exam_year",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.registration_start_date
            and self.registration_end_date
            and self.registration_end_date < self.registration_start_date
        ):
            raise ValidationError("报名截止日期不能早于报名开始日期。")

    def __str__(self):
        return f"{self.product.name} - {self.year}年"


class Subject(models.Model):
    """考试科目。"""

    exam_season = models.ForeignKey(
        ExamSeason,
        on_delete=models.PROTECT,
        related_name="subjects",
        verbose_name="所属考试年度",
    )

    code = models.CharField(
        max_length=30,
        verbose_name="科目编号",
    )

    name = models.CharField(
        max_length=100,
        verbose_name="科目名称",
    )

    description = models.TextField(
        blank=True,
        default="",
        verbose_name="科目介绍",
    )

    full_score = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="科目满分",
    )

    duration_minutes = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="考试时长（分钟）",
    )

    sort_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="排序",
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="是否启用",
    )

    class Meta:
        verbose_name = "考试科目"
        verbose_name_plural = "考试科目管理"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["exam_season", "code"],
                name="unique_subject_code_per_season",
            ),
            models.UniqueConstraint(
                fields=["exam_season", "name"],
                name="unique_subject_name_per_season",
            ),
        ]

    def __str__(self):
        return self.name


class Chapter(models.Model):
    """章节目录，支持多级章节。"""

    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name="chapters",
        verbose_name="所属科目",
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
        verbose_name="上级章节",
    )

    code = models.CharField(
        max_length=30,
        verbose_name="章节编号",
    )

    name = models.CharField(
        max_length=100,
        verbose_name="章节名称",
    )

    description = models.TextField(
        blank=True,
        default="",
        verbose_name="章节介绍",
    )

    sort_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="排序",
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="是否启用",
    )

    class Meta:
        verbose_name = "章节"
        verbose_name_plural = "章节管理"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["subject", "code"],
                name="unique_chapter_code_per_subject",
            ),
        ]

    def clean(self):
        super().clean()

        if self.parent_id:
            if self.parent_id == self.pk:
                raise ValidationError("章节不能将自己设置为上级章节。")

            if self.parent.subject_id != self.subject_id:
                raise ValidationError("上级章节必须属于同一个科目。")

    def __str__(self):
        return self.name


class KnowledgePoint(models.Model):
    """具体知识点，也支持父子层级。"""

    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name="knowledge_points",
        verbose_name="所属科目",
    )

    chapter = models.ForeignKey(
        Chapter,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="knowledge_points",
        verbose_name="所属章节",
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
        verbose_name="上级知识点",
    )

    code = models.CharField(
        max_length=30,
        verbose_name="知识点编号",
    )

    name = models.CharField(
        max_length=100,
        verbose_name="知识点名称",
    )

    description = models.TextField(
        blank=True,
        default="",
        verbose_name="知识点说明",
    )

    sort_order = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="排序",
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="是否启用",
    )

    class Meta:
        verbose_name = "知识点"
        verbose_name_plural = "知识点管理"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["subject", "code"],
                name="unique_knowledge_code_per_subject",
            ),
        ]

    def clean(self):
        super().clean()

        if self.chapter_id:
            if self.chapter.subject_id != self.subject_id:
                raise ValidationError("知识点所属章节必须属于同一个科目。")

        if self.parent_id:
            if self.parent_id == self.pk:
                raise ValidationError("知识点不能将自己设置为上级知识点。")

            if self.parent.subject_id != self.subject_id:
                raise ValidationError("上级知识点必须属于同一个科目。")

    def __str__(self):
        return self.name


class ExamSeasonQuestionType(models.Model):
    """配置每个考试年度允许使用的题型。"""

    exam_season = models.ForeignKey(
        ExamSeason,
        on_delete=models.CASCADE,
        related_name="allowed_question_types",
        verbose_name="考试年度",
    )

    question_type = models.CharField(
        max_length=20,
        choices=QuestionType.choices,
        verbose_name="允许的题型",
    )

    class Meta:
        verbose_name = "考试题型配置"
        verbose_name_plural = "考试题型配置"
        constraints = [
            models.UniqueConstraint(
                fields=["exam_season", "question_type"],
                name="unique_question_type_per_season",
            ),
        ]

    def __str__(self):
        return f"{self.exam_season} - {self.get_question_type_display()}"
