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
from .models import AnswerAttempt
from django.core.exceptions import ValidationError
from unittest.mock import patch
from django.db import IntegrityError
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
        self.assertEqual(self.client.post("/api/questions/", self.payload(), format="json").status_code, 401)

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

    @patch("questions.serializers.QuestionOption.objects.bulk_create", side_effect=IntegrityError("unique option conflict"))
    def test_option_constraint_conflict_returns_409_and_rolls_back(self, _mock_bulk_create):
        response = self.client.post("/api/questions/", self.payload(), format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Question.objects.count(), 0)
        self.assertEqual(QuestionOption.objects.count(), 0)
        self.assertEqual(QuestionKnowledgePoint.objects.count(), 0)

    @patch("questions.serializers.QuestionKnowledgePoint.objects.bulk_create", side_effect=IntegrityError("unique knowledge conflict"))
    def test_knowledge_constraint_conflict_rolls_back_question_and_options(self, _mock_bulk_create):
        response = self.client.post("/api/questions/", self.payload(), format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Question.objects.count(), 0)
        self.assertEqual(QuestionOption.objects.count(), 0)
        self.assertEqual(QuestionKnowledgePoint.objects.count(), 0)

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


class StudentAnswerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        QuestionCreateAPITests.setUpTestData.__func__(cls)

    def setUp(self):
        from rest_framework.authtoken.models import Token
        self.student = get_user_model().objects.create_user(
            username="student", password="StudentPass_928!"
        )
        self.token = Token.objects.create(user=self.student)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.token.key}")

    def create_published_question(self):
        question = Question.objects.create(
            subject=self.subject, chapter=self.chapter, question_type="single",
            content="题目", status="published",
        )
        for label, correct in [("A", True), ("B", False), ("C", False), ("D", False)]:
            QuestionOption.objects.create(question=question, label=label, content=label, is_correct=correct)
        QuestionKnowledgePoint.objects.create(
            question=question, knowledge_point=self.point, is_primary=True
        )
        return question

    def test_submit_answer_is_server_scored_and_history_is_private(self):
        from rest_framework.authtoken.models import Token
        question = self.create_published_question()
        response = self.client.post("/api/questions/answers/", {
            "question": question.pk, "selected_labels": ["A"], "elapsed_seconds": 9,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["is_correct"])
        self.assertEqual(AnswerAttempt.objects.get().user, self.student)

        other = get_user_model().objects.create_user(username="other", password="OtherPass_928!")
        token = Token.objects.create(user=other)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        history = self.client.get("/api/questions/answers/history/")
        self.assertEqual(history.data["count"], 0)

    def test_rejects_unpublished_question_and_invalid_answer_shape(self):
        question = Question.objects.create(
            subject=self.subject, chapter=self.chapter, question_type="single",
            content="草稿题",
        )
        response = self.client.post("/api/questions/answers/", {
            "question": question.pk, "selected_labels": ["A"],
        }, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(AnswerAttempt.objects.count(), 0)

    def test_mistakes_and_knowledge_stats_are_private_and_update_after_correct_retry(self):
        question = self.create_published_question()
        wrong = self.client.post("/api/questions/answers/", {
            "question": question.pk, "selected_labels": ["B"],
        }, format="json")
        self.assertEqual(wrong.status_code, 201)
        mistakes = self.client.get("/api/questions/mistakes/")
        self.assertEqual(mistakes.data["count"], 1)

        stats = self.client.get("/api/questions/knowledge-stats/")
        self.assertEqual(stats.data[0]["answered_count"], 1)
        self.assertEqual(stats.data[0]["accuracy_percent"], 0)

        self.client.post("/api/questions/answers/", {
            "question": question.pk, "selected_labels": ["A"],
        }, format="json")
        self.assertEqual(self.client.get("/api/questions/mistakes/").data["count"], 0)
        stats = self.client.get("/api/questions/knowledge-stats/")
        self.assertEqual(stats.data[0]["answered_count"], 2)
        self.assertEqual(stats.data[0]["correct_count"], 1)
        self.assertEqual(stats.data[0]["accuracy_percent"], 50)
        recommendations = self.client.get("/api/questions/review-recommendations/")
        self.assertEqual(recommendations.status_code, 200)
        self.assertEqual(recommendations.data["weak_knowledge_points"][0]["knowledge_point_id"], self.point.pk)
        self.assertEqual(recommendations.data["unresolved_mistakes"], [])
        self.assertEqual(recommendations.data["suggested_questions"], [])

        from rest_framework.authtoken.models import Token
        other = get_user_model().objects.create_user(username="learner_empty", password="OtherPass_928!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=other).key}")
        self.assertEqual(self.client.get("/api/questions/mistakes/").data["count"], 0)
        self.assertEqual(self.client.get("/api/questions/knowledge-stats/").data, [])

    def test_practice_browse_filters_published_questions_without_revealing_answers(self):
        self.subject.exam_season.status = "published"
        self.subject.exam_season.save(update_fields=["status"])
        question = self.create_published_question()
        listing = self.client.get("/api/questions/practice/questions/", {
            "subject": self.subject.pk, "knowledge_point": self.point.pk,
        })
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["count"], 1)
        item = listing.data["results"][0]
        self.assertNotIn("analysis", item)
        self.assertNotIn("is_correct", item["options"][0])

        detail = self.client.get(f"/api/questions/practice/questions/{question.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("analysis", detail.data)
        invalid = self.client.get("/api/questions/practice/questions/?chapter=abc")
        self.assertEqual(invalid.status_code, 400)

    def test_student_catalog_only_contains_published_active_exam_structure(self):
        self.subject.exam_season.status = "published"
        self.subject.exam_season.save(update_fields=["status"])
        response = self.client.get("/api/catalog/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        season = response.data[0]["seasons"][0]
        self.assertEqual(season["subjects"][0]["id"], self.subject.pk)
        self.assertEqual(season["subjects"][0]["chapters"][0]["knowledge_points"][0]["id"], self.point.pk)

        self.subject.exam_season.status = "draft"
        self.subject.exam_season.save(update_fields=["status"])
        self.assertEqual(self.client.get("/api/catalog/").data, [])

    def test_bookmarks_are_idempotent_private_and_removable(self):
        question = self.create_published_question()
        first = self.client.post("/api/questions/bookmarks/", {"question": question.pk}, format="json")
        again = self.client.post("/api/questions/bookmarks/", {"question": question.pk}, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(again.data["id"], first.data["id"])
        self.assertNotIn("analysis", first.data["question_detail"])
        self.assertEqual(self.client.get("/api/questions/bookmarks/").data["count"], 1)

        from rest_framework.authtoken.models import Token
        other = get_user_model().objects.create_user(username="bookmark_other", password="OtherPass_928!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=other).key}")
        self.assertEqual(self.client.get("/api/questions/bookmarks/").data["count"], 0)
        self.assertEqual(self.client.delete(f"/api/questions/bookmarks/{first.data['id']}/").status_code, 404)

    def test_learning_overview_aggregates_only_current_student(self):
        question = self.create_published_question()
        for selected in (["B"], ["A"]):
            response = self.client.post("/api/questions/answers/", {
                "question": question.pk, "selected_labels": selected, "elapsed_seconds": 12,
            }, format="json")
            self.assertEqual(response.status_code, 201)
        data = self.client.get("/api/questions/learning-overview/").data
        self.assertEqual(data["today_answered_count"], 2)
        self.assertEqual(data["total_correct_count"], 1)
        self.assertEqual(data["accuracy_percent"], 50)
        self.assertEqual(data["unresolved_mistake_count"], 0)
        self.assertEqual(data["total_study_seconds"], 24)

