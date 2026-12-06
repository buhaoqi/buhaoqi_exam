from django.test import TestCase
from .models import ExamProduct, ExamSeason, ExamPaper, ExamPaperSection
from .models import ExamSession
from .models import Subject
from questions.models import Question, QuestionOption
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from django.utils import timezone
from datetime import timedelta


class ExamPaperConfigurationTests(TestCase):
    def test_three_exam_profiles_calculate_question_count_and_total_score(self):
        profiles = [
            ("duikou", "对口计算机", 150, [("single", 50, 2), ("multiple", 10, 3), ("judge", 10, 2)]),
            ("secondary", "中职单招计算机", 350, [("single", 50, 4), ("multiple", 15, 6), ("judge", 15, 4)]),
            ("high", "普高单招计算机", 210, [("single", 40, 2), ("multiple", 15, 6), ("judge", 20, 2)]),
        ]
        for index, (code, name, score, sections) in enumerate(profiles):
            with self.subTest(name=name):
                product = ExamProduct.objects.create(
                    code=code, name=name, candidate_type="secondary" if index < 2 else "high_school"
                )
                season = ExamSeason.objects.create(product=product, year=2026, name="模拟考季")
                paper = ExamPaper.objects.create(exam_season=season, name="模拟卷")
                ExamPaperSection.objects.bulk_create([
                    ExamPaperSection(
                        paper=paper, question_type=qtype,
                        question_count=count, points_per_question=points,
                    ) for qtype, count, points in sections
                ])
                self.assertEqual(paper.total_score, score)
                self.assertEqual(paper.total_questions, sum(row[1] for row in sections))


class ExamSessionFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        product = ExamProduct.objects.create(code="exam", name="模拟考试", candidate_type="secondary")
        season = ExamSeason.objects.create(product=product, year=2026, name="已发布考季", status="published")
        subject = Subject.objects.create(exam_season=season, code="CS", name="计算机")
        cls.paper = ExamPaper.objects.create(exam_season=season, name="测试卷", status="published")
        profiles = [
            ("single", 2, ["A", "B", "C", "D"], ["A"]),
            ("multiple", 3, ["A", "B", "C", "D"], ["A", "C"]),
            ("judge", 2, ["A", "B"], ["A"]),
        ]
        for order, (kind, points, labels, correct) in enumerate(profiles):
            ExamPaperSection.objects.create(paper=cls.paper, question_type=kind, question_count=1, points_per_question=points, sort_order=order)
            question = Question.objects.create(subject=subject, question_type=kind, content=f"{kind}题", status="published", analysis="解析")
            for label in labels:
                content = {"A": "正确", "B": "错误"}.get(label, label) if kind == "judge" else label
                QuestionOption.objects.create(question=question, label=label, content=content, is_correct=label in correct)

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="exam_student", password="TestPass_928!")
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=self.user).key}")

    def test_start_fixes_questions_save_answers_and_submit_scores(self):
        start = self.client.post("/api/catalog/exam-sessions/", {"paper": self.paper.pk}, format="json")
        self.assertEqual(start.status_code, 201, start.data)
        session_id = start.data["id"]
        self.assertEqual(len(start.data["items"]), 3)
        self.assertNotIn("correct_labels", start.data["items"][0])
        initial_ids = [item["question_id"] for item in start.data["items"]]
        for item in start.data["items"]:
            question = Question.objects.get(pk=item["question_id"])
            choice = ["B", "D"] if question.question_type == "multiple" else ["A"]
            response = self.client.post(f"/api/catalog/exam-sessions/{session_id}/answers/", {"question": question.pk, "selected_labels": choice}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
        result = self.client.post(f"/api/catalog/exam-sessions/{session_id}/submit/")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["score"], 4)
        self.assertEqual([item["question_id"] for item in result.data["items"]], initial_ids)
        self.assertEqual(result.data["status"], "submitted")
        self.assertEqual(self.client.post(f"/api/catalog/exam-sessions/{session_id}/submit/").data["score"], 4)
        locked = self.client.post(f"/api/catalog/exam-sessions/{session_id}/answers/", {
            "question": initial_ids[0], "selected_labels": ["B"],
        }, format="json")
        self.assertEqual(locked.status_code, 400)

    def test_start_rejects_when_question_pool_is_too_small(self):
        single = ExamPaperSection.objects.get(paper=self.paper, question_type="single")
        single.question_count = 5
        single.save(update_fields=["question_count"])
        response = self.client.post("/api/catalog/exam-sessions/", {"paper": self.paper.pk}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ExamSession.objects.filter(user=self.user).count(), 0)

    def test_cannot_access_another_students_exam(self):
        session = ExamSession.objects.create(user=self.user, paper=self.paper)
        other = get_user_model().objects.create_user(username="exam_other", password="TestPass_928!")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=other).key}")
        response = self.client.get(f"/api/catalog/exam-sessions/{session.pk}/")
        self.assertEqual(response.status_code, 404)

    def test_exam_history_only_lists_current_students_sessions(self):
        own = ExamSession.objects.create(user=self.user, paper=self.paper)
        other = get_user_model().objects.create_user(username="history_other", password="TestPass_928!")
        ExamSession.objects.create(user=other, paper=self.paper)
        response = self.client.get("/api/catalog/exam-sessions/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], own.pk)

    def test_student_paper_list_returns_only_available_papers_and_config(self):
        response = self.client.get("/api/catalog/exam-papers/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        paper = response.data[0]
        self.assertEqual(paper["total_score"], 7)
        self.assertEqual(paper["total_questions"], 3)
        self.assertEqual(len(paper["sections"]), 3)
        filtered = self.client.get(f"/api/catalog/exam-papers/?product={self.paper.exam_season.product_id}")
        self.assertEqual(len(filtered.data), 1)
        invalid = self.client.get("/api/catalog/exam-papers/?year=nope")
        self.assertEqual(invalid.status_code, 400)

    def test_timeout_auto_submits_and_locks_answers(self):
        start = self.client.post("/api/catalog/exam-sessions/", {"paper": self.paper.pk}, format="json")
        session = ExamSession.objects.get(pk=start.data["id"])
        session.paper.duration_minutes = 1
        session.paper.save(update_fields=["duration_minutes"])
        session.started_at = timezone.now() - timedelta(minutes=2)
        session.save(update_fields=["started_at"])

        response = self.client.post(f"/api/catalog/exam-sessions/{session.pk}/answers/", {
            "question": start.data["items"][0]["question_id"], "selected_labels": ["A"],
        }, format="json")
        self.assertEqual(response.status_code, 409)
        session.refresh_from_db()
        self.assertEqual(session.status, ExamSession.Status.SUBMITTED)
        self.assertEqual(session.score, 0)
        result = self.client.get(f"/api/catalog/exam-sessions/{session.pk}/")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["status"], "submitted")
        self.assertTrue(all("correct_labels" in item for item in result.data["items"]))

# Create your tests here.
