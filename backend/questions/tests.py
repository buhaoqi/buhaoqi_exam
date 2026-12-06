from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from catalog.models import (
    ExamProduct,
    ExamSeason,
    ExamSeasonQuestionType,
    Subject,
    Chapter,
    KnowledgePoint,
    QuestionType,
)
from .models import Question, QuestionOption, QuestionKnowledgePoint
from .services import validate_question_options, validate_published_question
from django.core.exceptions import ValidationError
from django.forms.models import inlineformset_factory
from .admin import QuestionOptionInlineFormSet, QuestionKnowledgePointInlineFormSet


class QuestionCreateAPITests(TestCase):
    """回归覆盖新增题目 API 的权限、校验、事务和返回结构。"""

    @classmethod
    def setUpTestData(cls):
        product = ExamProduct.objects.create(
            code="test", name="测试考试", candidate_type="secondary"
        )
        season = ExamSeason.objects.create(
            product=product, year=2026, name="测试考季"
        )
        cls.subject = Subject.objects.create(
            exam_season=season, code="CS", name="计算机"
        )
        cls.chapter = Chapter.objects.create(
            subject=cls.subject, code="C1", name="第一章"
        )
        cls.point = KnowledgePoint.objects.create(
            subject=cls.subject, chapter=cls.chapter,
            code="K1", name="知识点一"
        )
        for question_type in QuestionType.values:
            ExamSeasonQuestionType.objects.create(
                exam_season=season, question_type=question_type
            )

    def setUp(self):
        self.client = APIClient()
        self.admin = get_user_model().objects.create_superuser(
            username="admin", email="admin@example.test", password="test-password"
        )
        self.client.force_authenticate(self.admin)

    def payload(self, **changes):
        data = {
            "subject": self.subject.pk,
            "chapter": self.chapter.pk,
            "question_type": "single",
            "content": "以下哪项正确？",
            "import_code": "Q-001",
            "options": [
                {"label": "A", "content": "正确", "is_correct": True},
                {"label": "B", "content": "错误一", "is_correct": False},
                {"label": "C", "content": "错误二", "is_correct": False},
                {"label": "D", "content": "错误三", "is_correct": False},
            ],
            "knowledge_points": [
                {"knowledge_point": self.point.pk, "is_primary": True}
            ],
        }
        data.update(changes)
        return data

    def test_requires_admin_permission(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post("/api/questions/", self.payload(), format="json").status_code, 403)

    def test_create_returns_complete_detail(self):
        response = self.client.post("/api/questions/", self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["options"]), 4)
        self.assertEqual(response.data["knowledge_points"][0]["knowledge_point_id"], self.point.pk)
        self.assertEqual(Question.objects.count(), 1)
        self.assertEqual(QuestionOption.objects.count(), 4)
        self.assertEqual(QuestionKnowledgePoint.objects.count(), 1)

    def test_rejects_unknown_field_and_bad_option_count(self):
        unknown = self.client.post("/api/questions/", self.payload(extra="ignored"), format="json")
        self.assertEqual(unknown.status_code, 400)
        invalid = self.client.post("/api/questions/", self.payload(options=[]), format="json")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(Question.objects.count(), 0)

    def test_rejects_cross_subject_knowledge_point(self):
        other = Subject.objects.create(
            exam_season=self.subject.exam_season, code="OTHER", name="其他科目"
        )
        foreign_point = KnowledgePoint.objects.create(
            subject=other, code="K2", name="异科知识点"
        )
        response = self.client.post(
            "/api/questions/",
            self.payload(knowledge_points=[{"knowledge_point": foreign_point.pk}]),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Question.objects.count(), 0)

    def test_rejects_duplicate_import_code(self):
        self.assertEqual(self.client.post("/api/questions/", self.payload(), format="json").status_code, 201)
        response = self.client.post("/api/questions/", self.payload(content="重复题目"), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Question.objects.count(), 1)

    def test_shared_publishing_rules_reject_wrong_judge_labels(self):
        with self.assertRaises(ValidationError):
            validate_question_options("judge", [
                {"label": "A", "content": "是", "is_correct": True},
                {"label": "B", "content": "否", "is_correct": False},
            ])

    def test_shared_publishing_rules_require_four_choice_labels(self):
        with self.assertRaises(ValidationError):
            validate_question_options("single", [
                {"label": "A", "content": "甲", "is_correct": True},
                {"label": "B", "content": "乙", "is_correct": False},
            ])

    def test_publishing_requires_exactly_one_primary_knowledge_point(self):
        question = Question(
            subject=self.subject, chapter=self.chapter,
            question_type="single", content="题干",
        )
        options = self.payload()["options"]
        with self.assertRaises(ValidationError):
            validate_published_question(question, options, [])

    def test_publishing_rejects_disabled_knowledge_point(self):
        question = Question(
            subject=self.subject, chapter=self.chapter,
            question_type="single", content="题干",
        )
        self.point.is_active = False
        self.point.save(update_fields=["is_active"])
        with self.assertRaises(ValidationError):
            validate_published_question(
                question,
                self.payload()["options"],
                [{"knowledge_point": self.point, "is_primary": True}],
            )

    def test_admin_option_inline_rejects_invalid_published_judge(self):
        question = Question.objects.create(
            subject=self.subject, chapter=self.chapter,
            question_type="judge", content="判断题", status="published",
        )
        FormSet = inlineformset_factory(
            Question, QuestionOption, formset=QuestionOptionInlineFormSet,
            fields=("label", "content", "is_correct", "sort_order"), extra=0,
        )
        data = {
            "options-TOTAL_FORMS": "2", "options-INITIAL_FORMS": "0",
            "options-MIN_NUM_FORMS": "0", "options-MAX_NUM_FORMS": "1000",
            "options-0-label": "A", "options-0-content": "是",
            "options-0-is_correct": "on", "options-0-sort_order": "0",
            "options-1-label": "B", "options-1-content": "否",
            "options-1-sort_order": "1",
        }
        formset = FormSet(data, instance=question, prefix="options")
        self.assertFalse(formset.is_valid())

    def test_admin_knowledge_inline_rejects_foreign_subject_point(self):
        question = Question.objects.create(
            subject=self.subject, chapter=self.chapter,
            question_type="single", content="单选题", status="published",
        )
        foreign_subject = Subject.objects.create(
            exam_season=self.subject.exam_season, code="OTHER2", name="另一科目"
        )
        foreign_point = KnowledgePoint.objects.create(
            subject=foreign_subject, code="K3", name="异科知识点"
        )
        FormSet = inlineformset_factory(
            Question, QuestionKnowledgePoint,
            formset=QuestionKnowledgePointInlineFormSet,
            fields=("knowledge_point", "is_primary", "weight"), extra=0,
        )
        data = {
            "knowledge_relations-TOTAL_FORMS": "1",
            "knowledge_relations-INITIAL_FORMS": "0",
            "knowledge_relations-MIN_NUM_FORMS": "0",
            "knowledge_relations-MAX_NUM_FORMS": "1000",
            "knowledge_relations-0-knowledge_point": str(foreign_point.pk),
            "knowledge_relations-0-is_primary": "on",
            "knowledge_relations-0-weight": "1.00",
        }
        formset = FormSet(data, instance=question, prefix="knowledge_relations")
        self.assertFalse(formset.is_valid())

