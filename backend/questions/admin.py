from django.contrib import admin

# Register your models here.
from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils import timezone

from .models import (
    Question,
    QuestionOption,
    QuestionKnowledgePoint,
    QuestionStatus,
    Difficulty,
)

class QuestionOptionInlineFormSet(BaseInlineFormSet):
    """发布试题时校验选项和正确答案"""

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        # 草稿允许不完整，发布时再进行严格校验
        if self.instance.status != QuestionStatus.PUBLISHED:
            return

        options = []

        for form in self.forms:
            if form in self.deleted_forms:
                continue

            data = getattr(form, "cleaned_data", None)

            if not data or data.get("DELETE"):
                continue

            if data.get("content"):
                options.append(data)

        if len(options) < 2:
            raise ValidationError("发布题目至少需要两个选项。")

        correct_count = sum(
            1 for item in options
            if item.get("is_correct")
        )

        question_type = self.instance.question_type

        if question_type == "single" and correct_count != 1:
            raise ValidationError("单选题必须且只能有一个正确答案。")

        if question_type == "multiple" and correct_count < 2:
            raise ValidationError("多选题至少需要两个正确选项。")

        if question_type == "judge":
            if len(options) != 2 or correct_count != 1:
                raise ValidationError(
                    "判断题必须设置两个选项，并且只有一个正确答案。"
                )


class QuestionKnowledgePointInlineFormSet(BaseInlineFormSet):
    """发布题目时，要求至少关联一个主要知识点"""

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        if self.instance.status != QuestionStatus.PUBLISHED:
            return

        items = []

        for form in self.forms:
            if form in self.deleted_forms:
                continue

            data = getattr(form, "cleaned_data", None)

            if not data or data.get("DELETE"):
                continue

            if data.get("knowledge_point"):
                items.append(data)

        primary_count = sum(
            1 for item in items
            if item.get("is_primary")
        )

        if not items:
            raise ValidationError("发布题目必须关联知识点。")

        if primary_count != 1:
            raise ValidationError("发布题目必须且只能设置一个主要考点。")

class QuestionOptionInline(admin.TabularInline):
    model = QuestionOption
    formset = QuestionOptionInlineFormSet

    extra = 4

    fields = (
        "label",
        "content",
        "is_correct",
        "sort_order",
    )


class QuestionKnowledgePointInline(admin.TabularInline):
    model = QuestionKnowledgePoint
    formset = QuestionKnowledgePointInlineFormSet

    extra = 1

    autocomplete_fields = ("knowledge_point",)

    fields = (
        "knowledge_point",
        "is_primary",
        "weight",
    )


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "subject",
        "question_type",
        "difficulty",
        "status",
        "created_at",
    )

    list_filter = (
        "subject",
        "question_type",
        "difficulty",
        "status",
    )

    search_fields = (
        "content",
        "analysis",
        "subject__name",
        "chapter__name",
    )

    autocomplete_fields = (
        "subject",
        "chapter",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
        "published_at",
    )

    inlines = (
        QuestionOptionInline,
        QuestionKnowledgePointInline,
    )

    list_select_related = (
        "subject",
        "chapter",
    )

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user

        obj.updated_by = request.user

        if (
            obj.status == QuestionStatus.PUBLISHED
            and not obj.published_at
        ):
            obj.published_at = timezone.now()

        super().save_model(request, obj, form, change)


@admin.register(QuestionOption)
class QuestionOptionAdmin(admin.ModelAdmin):
    list_display = (
        "question",
        "label",
        "content",
        "is_correct",
        "sort_order",
    )

    list_filter = ("is_correct",)


@admin.register(QuestionKnowledgePoint)
class QuestionKnowledgePointAdmin(admin.ModelAdmin):
    list_display = (
        "question",
        "knowledge_point",
        "is_primary",
        "weight",
    )

    list_filter = ("is_primary",)