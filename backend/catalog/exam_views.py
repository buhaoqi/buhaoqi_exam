import random
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from questions.models import Question, QuestionStatus
from .models import ExamPaper, ExamSession, ExamSessionQuestion


def submit_session(session):
    score = 0
    for item in session.items.select_related("question").prefetch_related("question__options"):
        correct = set(item.question.options.filter(is_correct=True).values_list("label", flat=True))
        item.is_correct = bool(item.selected_labels) and set(item.selected_labels) == correct
        item.earned_points = item.points if item.is_correct else 0
        score += item.earned_points
        item.save(update_fields=["is_correct", "earned_points"])
    session.status = ExamSession.Status.SUBMITTED
    session.submitted_at = timezone.now()
    session.score = score
    session.save(update_fields=["status", "submitted_at", "score"])
    return session


def expire_session_if_needed(session):
    deadline = session.started_at + timedelta(minutes=session.paper.duration_minutes)
    if session.status == ExamSession.Status.IN_PROGRESS and timezone.now() >= deadline:
        submit_session(session)
        return True
    return False


class ExamPaperListView(APIView):
    """列出学生可参加的模拟试卷及其分值结构。"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        papers = ExamPaper.objects.filter(
            status=ExamPaper.Status.PUBLISHED,
            exam_season__status="published",
            exam_season__product__is_active=True,
        ).select_related("exam_season", "exam_season__product").prefetch_related("sections")
        for param, field in (
            ("product", "exam_season__product_id"),
            ("year", "exam_season__year"),
        ):
            value = request.query_params.get(param)
            if value:
                if not value.isdigit() or int(value) < 1:
                    raise ValidationError({param: "必须是正整数。"})
                papers = papers.filter(**{field: int(value)})
        data = [{
            "id": paper.pk,
            "name": paper.name,
            "product_id": paper.exam_season.product_id,
            "product_name": paper.exam_season.product.name,
            "year": paper.exam_season.year,
            "season_id": paper.exam_season_id,
            "duration_minutes": paper.duration_minutes,
            "total_questions": paper.total_questions,
            "total_score": paper.total_score,
            "sections": [{
                "question_type": section.question_type,
                "question_type_display": section.get_question_type_display(),
                "question_count": section.question_count,
                "points_per_question": section.points_per_question,
            } for section in paper.sections.all()],
        } for paper in papers.order_by("-exam_season__year", "id")]
        return Response(data)


def session_payload(session, reveal=False):
    items = []
    for item in session.items.select_related("question").prefetch_related("question__options"):
        question = item.question
        row = {
            "id": item.pk,
            "question_id": question.pk,
            "sort_order": item.sort_order,
            "points": item.points,
            "question_type": question.question_type,
            "content": question.content,
            "options": [
                {"label": option.label, "content": option.content, "sort_order": option.sort_order}
                for option in question.options.all()
            ],
            "selected_labels": item.selected_labels,
        }
        if reveal:
            row.update({
                "is_correct": item.is_correct,
                "earned_points": item.earned_points,
                "correct_labels": list(question.options.filter(is_correct=True).order_by("label").values_list("label", flat=True)),
                "analysis": question.analysis,
            })
        items.append(row)
    return {
        "id": session.pk,
        "paper": session.paper.name,
        "status": session.status,
        "started_at": session.started_at,
        "submitted_at": session.submitted_at,
        "duration_minutes": session.paper.duration_minutes,
        "score": session.score,
        "total_score": session.paper.total_score,
        "items": items,
    }


class ExamSessionStartView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sessions = ExamSession.objects.filter(user=request.user).select_related("paper").order_by("-started_at", "-id")[:50]
        return Response([{
            "id": session.pk,
            "paper": session.paper.name,
            "status": session.status,
            "started_at": session.started_at,
            "submitted_at": session.submitted_at,
            "score": session.score,
            "total_score": session.paper.total_score,
        } for session in sessions])

    @transaction.atomic
    def post(self, request):
        paper_id = request.data.get("paper")
        try:
            paper = ExamPaper.objects.prefetch_related("sections").get(pk=paper_id, status=ExamPaper.Status.PUBLISHED)
        except (ExamPaper.DoesNotExist, ValueError, TypeError):
            raise ValidationError({"paper": "试卷不存在或未发布。"})
        if paper.exam_season.status != "published" or not paper.exam_season.product.is_active:
            raise ValidationError({"paper": "该试卷所属考季当前不可用。"})
        sections = list(paper.sections.all())
        if not sections:
            raise ValidationError({"paper": "试卷尚未配置题型。"})
        selected = []
        for section in sections:
            candidates = list(Question.objects.filter(
                subject__exam_season=paper.exam_season,
                subject__is_active=True,
                status=QuestionStatus.PUBLISHED,
                question_type=section.question_type,
            ))
            if len(candidates) < section.question_count:
                raise ValidationError({"paper": f"{section.get_question_type_display()}题库数量不足，无法开始考试。"})
            selected.extend((q, section.points_per_question) for q in random.sample(candidates, section.question_count))
        session = ExamSession.objects.create(user=request.user, paper=paper)
        ExamSessionQuestion.objects.bulk_create([
            ExamSessionQuestion(session=session, question=q, points=points, sort_order=index)
            for index, (q, points) in enumerate(selected, 1)
        ])
        return Response(session_payload(session), status=status.HTTP_201_CREATED)


class ExamSessionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, pk):
        try:
            return ExamSession.objects.select_related("paper").get(pk=pk, user=request.user)
        except ExamSession.DoesNotExist:
            raise NotFound("考试记录不存在。")

    def get(self, request, pk):
        session = self.get_object(request, pk)
        expire_session_if_needed(session)
        return Response(session_payload(session, reveal=session.status == ExamSession.Status.SUBMITTED))


class ExamSessionAnswerView(ExamSessionDetailView):
    @transaction.atomic
    def post(self, request, pk):
        session = self.get_object(request, pk)
        if expire_session_if_needed(session):
            return Response({
                "detail": "考试时间已到，系统已自动交卷。",
                "result": session_payload(session, reveal=True),
            }, status= status.HTTP_409_CONFLICT)
        if session.status != ExamSession.Status.IN_PROGRESS:
            raise ValidationError({"session": "考试已交卷，不能再修改答案。"})
        question_id = request.data.get("question")
        labels = request.data.get("selected_labels")
        if not isinstance(labels, list) or not labels or any(label not in ("A", "B", "C", "D") for label in labels) or len(labels) != len(set(labels)):
            raise ValidationError({"selected_labels": "请提交不重复的选项标签数组。"})
        try:
            item = session.items.select_related("question").get(question_id=question_id)
        except ExamSessionQuestion.DoesNotExist:
            raise ValidationError({"question": "题目不属于本次考试。"})
        valid_labels = set(item.question.options.values_list("label", flat=True))
        if not set(labels).issubset(valid_labels):
            raise ValidationError({"selected_labels": "所选选项不属于该题。"})
        if item.question.question_type in ("single", "judge") and len(labels) != 1:
            raise ValidationError({"selected_labels": "该题只能选择一个选项。"})
        if item.question.question_type == "multiple" and len(labels) < 2:
            raise ValidationError({"selected_labels": "多选题至少选择两个选项。"})
        item.selected_labels = sorted(labels)
        item.save(update_fields=["selected_labels"])
        return Response({"question": item.question_id, "saved": True})


class ExamSessionSubmitView(ExamSessionDetailView):
    @transaction.atomic
    def post(self, request, pk):
        session = self.get_object(request, pk)
        if session.status == ExamSession.Status.SUBMITTED:
            return Response(session_payload(session, reveal=True))
        submit_session(session)
        return Response(session_payload(session, reveal=True))
