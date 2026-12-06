
from django.contrib import admin

from .models import (
    ExamProduct,
    ExamSeason,
    Subject,
    Chapter,
    KnowledgePoint,
    ExamSeasonQuestionType,
    ExamPaper,
    ExamPaperSection,
)


@admin.register(ExamProduct)
class ExamProductAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "candidate_type",
        "is_active",
        "sort_order",
    )

    list_filter = ("candidate_type", "is_active")
    search_fields = ("code", "name")
    ordering = ("sort_order",)


@admin.register(ExamSeason)
class ExamSeasonAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "product",
        "year",
        "syllabus_version",
        "status",
        "exam_date",
    )

    list_filter = ("year", "status", "product")
    search_fields = ("name", "product__name")
    autocomplete_fields = ("product",)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "code",
        "exam_season",
        "full_score",
        "duration_minutes",
        "is_active",
    )

    list_filter = ("exam_season", "is_active")
    search_fields = ("name", "code")
    autocomplete_fields = ("exam_season",)


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "code",
        "subject",
        "parent",
        "sort_order",
        "is_active",
    )

    list_filter = ("subject", "is_active")
    search_fields = ("name", "code")
    autocomplete_fields = ("subject", "parent")


@admin.register(KnowledgePoint)
class KnowledgePointAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "code",
        "subject",
        "chapter",
        "parent",
        "is_active",
    )

    list_filter = ("subject", "is_active")
    search_fields = ("name", "code")
    autocomplete_fields = ("subject", "chapter", "parent")


@admin.register(ExamSeasonQuestionType)
class ExamSeasonQuestionTypeAdmin(admin.ModelAdmin):
    list_display = (
        "exam_season",
        "question_type",
    )

    list_filter = ("question_type",)
    autocomplete_fields = ("exam_season",)


class ExamPaperSectionInline(admin.TabularInline):
    model = ExamPaperSection
    extra = 3


@admin.register(ExamPaper)
class ExamPaperAdmin(admin.ModelAdmin):
    list_display = ("name", "exam_season", "duration_minutes", "status", "total_questions", "total_score")
    list_filter = ("status", "exam_season__product", "exam_season__year")
    search_fields = ("name", "exam_season__name", "exam_season__product__name")
    autocomplete_fields = ("exam_season",)
    inlines = (ExamPaperSectionInline,)
