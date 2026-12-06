# 导入 DRF 的响应对象和 HTTP 状态码。
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

# 导入 DRF 的通用列表、创建视图和详情视图。
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView

# 导入 DRF 的数据校验异常。
from rest_framework.exceptions import ValidationError

# 导入 DRF 管理员权限。
from rest_framework.permissions import IsAdminUser
from rest_framework.permissions import IsAuthenticated
from rest_framework.generics import CreateAPIView, ListAPIView
from rest_framework.generics import RetrieveAPIView
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models import Sum
from django.utils import timezone

# 导入题目模型。
from .models import Question

# 导入题目列表、详情和新增题目序列化器。
from .serializers import (
    QuestionListSerializer,
    QuestionDetailSerializer,
    QuestionCreateSerializer,
    PracticeQuestionSerializer,
)

# 导入题目分页类。
from .pagination import QuestionPagination
from .models import AnswerAttempt, QuestionBookmark
from catalog.models import KnowledgePoint
from .answer_serializers import AnswerAttemptSerializer, AnswerSubmitSerializer, QuestionBookmarkSerializer


# 定义题目列表和新增题目 API 视图。
class QuestionListView(ListCreateAPIView):
    # 指定题目列表接口使用的默认序列化器。
    serializer_class = QuestionListSerializer

    # 指定题目列表接口使用的分页类。
    pagination_class = QuestionPagination

    # 仅允许管理员访问列表和新增接口。
    permission_classes = [IsAdminUser]

    # 根据请求方法选择对应的序列化器。
    def get_serializer_class(self):
        # POST 请求使用新增题目序列化器，负责校验和创建。
        if self.request.method == "POST":
            return QuestionCreateSerializer

        # GET 请求继续使用原有列表序列化器。
        return QuestionListSerializer

    # 获取题目查询集，供 GET 列表接口使用。
    def get_queryset(self):
        # 查询题目，并提前关联科目和章节，减少数据库查询。
        queryset = Question.objects.select_related(
            "subject",
            "chapter",
        )

        # 获取前端传入的科目 ID。
        subject_id = self.request.query_params.get("subject")

        # 如果传入科目 ID，则先校验再筛选。
        if subject_id:
            # 科目 ID 必须是正整数字符串。
            if not subject_id.isdigit() or int(subject_id) <= 0:
                raise ValidationError({"subject": "科目 ID 必须是正整数。"})

            # 按科目 ID 筛选题目。
            queryset = queryset.filter(subject_id=int(subject_id))

        # 获取前端传入的章节 ID。
        chapter_id = self.request.query_params.get("chapter")

        # 如果传入章节 ID，则先校验再筛选。
        if chapter_id:
            # 章节 ID 必须是正整数字符串。
            if not chapter_id.isdigit() or int(chapter_id) <= 0:
                raise ValidationError({"chapter": "章节 ID 必须是正整数。"})

            # 按章节 ID 筛选题目。
            queryset = queryset.filter(chapter_id=int(chapter_id))

        # 获取前端传入的题型。
        question_type = self.request.query_params.get("question_type")

        # 如果传入题型，则校验题型是否合法。
        if question_type:
            # 从题目模型字段中读取允许的题型。
            allowed_types = dict(
                Question._meta.get_field("question_type").choices
            )

            # 不在允许范围内的题型直接报错。
            if question_type not in allowed_types:
                raise ValidationError({"question_type": "无效的题型。"})

            # 按题型筛选题目。
            queryset = queryset.filter(question_type=question_type)

        # 获取前端传入的难度。
        difficulty = self.request.query_params.get("difficulty")

        # 如果传入难度，则校验难度是否合法。
        if difficulty:
            # 难度必须是数字。
            if not difficulty.isdigit():
                raise ValidationError({"difficulty": "难度必须是有效数字。"})

            # 将难度转换为整数。
            difficulty = int(difficulty)

            # 从题目模型字段中读取允许的难度值。
            allowed_difficulties = dict(
                Question._meta.get_field("difficulty").choices
            )

            # 不在允许范围内的难度直接报错。
            if difficulty not in allowed_difficulties:
                raise ValidationError({"difficulty": "无效的难度值。"})

            # 按难度筛选题目。
            queryset = queryset.filter(difficulty=difficulty)

        # 获取前端传入的题目状态。
        question_status = self.request.query_params.get("status")

        # 如果传入状态，则校验状态是否合法。
        if question_status:
            # 从题目模型字段中读取允许的状态。
            allowed_statuses = dict(
                Question._meta.get_field("status").choices
            )

            # 不在允许范围内的状态直接报错。
            if question_status not in allowed_statuses:
                raise ValidationError({"status": "无效的题目状态。"})

            # 按状态筛选题目。
            queryset = queryset.filter(status=question_status)

        # 返回筛选后的题目查询集。
        return queryset

    # 重写创建响应，使 POST 成功后返回完整题目详情。
    def create(self, request, *args, **kwargs):
        # 使用新增题目序列化器解析并校验请求 JSON。
        serializer = self.get_serializer(data=request.data)

        # 校验失败时由 DRF 返回 HTTP 400 和具体错误信息。
        serializer.is_valid(raise_exception=True)

        # 保存题目、选项和知识点关联；创建逻辑由 Serializer 负责。
        question = serializer.save()

        # 重新查询刚创建的题目，并预加载详情所需的关联数据。
        question = Question.objects.select_related(
            "subject",
            "chapter",
        ).prefetch_related(
            "options",
            "knowledge_relations__knowledge_point",
        ).get(pk=question.pk)

        # 使用详情序列化器生成响应数据，而不是返回创建请求格式。
        response_serializer = QuestionDetailSerializer(
            question,
            context=self.get_serializer_context(),
        )

        # 返回 HTTP 201 Created 和新题目的完整详情。
        return Response(
            response_serializer.data,
            status=status.HTTP_201_CREATED,
        )


# 定义题目详情 API 视图。
class QuestionDetailView(RetrieveAPIView):
    # 指定详情接口使用的序列化器。
    serializer_class = QuestionDetailSerializer

    # 仅允许管理员访问题目详情。
    permission_classes = [IsAdminUser]

    # 获取题目详情查询集。
    def get_queryset(self):
        # 关联科目、章节，并预加载选项和知识点关联。
        return Question.objects.select_related(
            "subject",
            "chapter",
        ).prefetch_related(
            "options",
            "knowledge_relations__knowledge_point",
        )


class AnswerSubmitView(CreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AnswerSubmitSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        attempt = serializer.save()
        return Response(AnswerAttemptSerializer(attempt).data, status=status.HTTP_201_CREATED)


class AnswerHistoryView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AnswerAttemptSerializer
    pagination_class = QuestionPagination

    def get_queryset(self):
        return AnswerAttempt.objects.filter(user=self.request.user).select_related("question").prefetch_related("question__options")


class MistakeListView(ListAPIView):
    """每题仅显示最近一次作答仍然错误的错题。"""
    permission_classes = [IsAuthenticated]
    serializer_class = AnswerAttemptSerializer
    pagination_class = QuestionPagination

    def get_queryset(self):
        latest_for_question = AnswerAttempt.objects.filter(
            user=self.request.user, question_id=OuterRef("question_id")
        ).order_by("-answered_at", "-id")
        return AnswerAttempt.objects.filter(
            user=self.request.user,
            pk=Subquery(latest_for_question.values("pk")[:1]),
            is_correct=False,
        ).select_related("question").prefetch_related("question__options")


class KnowledgeStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        points = KnowledgePoint.objects.filter(
            question_relations__question__answer_attempts__user=request.user,
            is_active=True,
        ).annotate(
            answered_count=Count(
                "question_relations__question__answer_attempts",
                filter=Q(question_relations__question__answer_attempts__user=request.user),
                distinct=True,
            ),
            correct_count=Count(
                "question_relations__question__answer_attempts",
                filter=Q(
                    question_relations__question__answer_attempts__user=request.user,
                    question_relations__question__answer_attempts__is_correct=True,
                ),
                distinct=True,
            ),
        ).select_related("subject").order_by("subject_id", "sort_order", "id")
        results = []
        for point in points:
            count = point.answered_count
            results.append({
                "knowledge_point_id": point.pk,
                "name": point.name,
                "subject_id": point.subject_id,
                "answered_count": count,
                "correct_count": point.correct_count,
                "accuracy_percent": round(point.correct_count * 100 / count, 1) if count else 0,
            })
        return Response(results)


class ReviewRecommendationsView(APIView):
    """透明的规则型复习建议：低正确率知识点与仍未订正错题。"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        stats_response = KnowledgeStatsView().get(request)
        weakest_points = sorted(
            stats_response.data,
            key=lambda item: (item["accuracy_percent"], -item["answered_count"], item["knowledge_point_id"]),
        )[:3]
        weak_ids = [item["knowledge_point_id"] for item in weakest_points]
        suggested_questions = Question.objects.filter(
            status="published",
            subject__is_active=True,
            subject__exam_season__status="published",
            subject__exam_season__product__is_active=True,
            knowledge_relations__knowledge_point_id__in=weak_ids,
        ).exclude(
            answer_attempts__user=request.user,
            answer_attempts__is_correct=True,
        ).distinct().select_related(
            "subject", "chapter"
        ).prefetch_related("options").order_by("difficulty", "id")[:5]
        latest_for_question = AnswerAttempt.objects.filter(
            user=request.user, question_id=OuterRef("question_id")
        ).order_by("-answered_at", "-id")
        queryset = AnswerAttempt.objects.filter(
            user=request.user,
            pk=Subquery(latest_for_question.values("pk")[:1]),
            is_correct=False,
        ).select_related("question").order_by("-answered_at")[:5]
        return Response({
            "weak_knowledge_points": weakest_points,
            "unresolved_mistakes": AnswerAttemptSerializer(queryset, many=True).data,
            "suggested_questions": PracticeQuestionSerializer(
                suggested_questions, many=True, context={"request": request}
            ).data,
            "basis": "根据本人历史答题正确率和最近一次仍答错的题目生成。",
        })


class BookmarkListCreateView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = QuestionBookmarkSerializer
    pagination_class = QuestionPagination

    def get_queryset(self):
        return QuestionBookmark.objects.filter(
            user=self.request.user,
            question__status="published",
        ).select_related("question", "question__subject", "question__chapter").prefetch_related("question__options")

    def post(self, request, *args, **kwargs):
        question_id = request.data.get("question")
        if not str(question_id or "").isdigit() or int(question_id) < 1:
            raise ValidationError({"question": "请提供有效题目 ID。"})
        question = Question.objects.filter(pk=question_id, status="published").first()
        if question is None:
            raise ValidationError({"question": "题目不存在或未发布。"})
        bookmark, _ = QuestionBookmark.objects.get_or_create(user=request.user, question=question)
        return Response(QuestionBookmarkSerializer(bookmark, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)


class BookmarkDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        deleted, _ = QuestionBookmark.objects.filter(user=request.user, pk=pk).delete()
        if not deleted:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LearningOverviewView(APIView):
    """首页需要的轻量学习概览。"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        attempts = AnswerAttempt.objects.filter(user=request.user)
        today = timezone.localdate()
        today_attempts = attempts.filter(answered_at__date=today)
        total = attempts.count()
        correct = attempts.filter(is_correct=True).count()

        latest_for_question = AnswerAttempt.objects.filter(
            user=request.user, question_id=OuterRef("question_id")
        ).order_by("-answered_at", "-id")
        unresolved_count = AnswerAttempt.objects.filter(
            user=request.user,
            pk=Subquery(latest_for_question.values("pk")[:1]),
            is_correct=False,
        ).count()

        return Response({
            "today_answered_count": today_attempts.count(),
            "today_correct_count": today_attempts.filter(is_correct=True).count(),
            "total_answered_count": total,
            "total_correct_count": correct,
            "accuracy_percent": round(correct * 100 / total, 1) if total else 0,
            "unresolved_mistake_count": unresolved_count,
            "total_study_seconds": attempts.aggregate(total=Sum("elapsed_seconds"))["total"] or 0,
        })


class PracticeQuestionListView(ListAPIView):
    """学生可见的已发布题目列表，不返回答案和解析。"""
    permission_classes = [IsAuthenticated]
    serializer_class = PracticeQuestionSerializer
    pagination_class = QuestionPagination

    def get_queryset(self):
        queryset = Question.objects.filter(
            status="published",
            subject__is_active=True,
            subject__exam_season__status="published",
            subject__exam_season__product__is_active=True,
        ).select_related("subject", "chapter").prefetch_related("options")
        filters = {
            "product": "subject__exam_season__product_id",
            "year": "subject__exam_season__year",
            "subject": "subject_id",
            "chapter": "chapter_id",
            "knowledge_point": "knowledge_relations__knowledge_point_id",
        }
        for parameter, field in filters.items():
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdigit() or int(value) < 1:
                    raise ValidationError({parameter: "必须是正整数。"})
                queryset = queryset.filter(**{field: int(value)})
        return queryset.distinct()


class PracticeQuestionDetailView(RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PracticeQuestionSerializer
    queryset = Question.objects.filter(
        status="published",
        subject__is_active=True,
        subject__exam_season__status="published",
        subject__exam_season__product__is_active=True,
    ).select_related("subject", "chapter").prefetch_related("options")
