
# 导入 Django 路由工具。
from django.urls import path

# 导入题目列表/新增视图和题目详情视图。
from .views import QuestionListView, QuestionDetailView, AnswerSubmitView, AnswerHistoryView, MistakeListView, KnowledgeStatsView, PracticeQuestionListView, PracticeQuestionDetailView, ReviewRecommendationsView, BookmarkListCreateView, BookmarkDeleteView, LearningOverviewView


# 定义题目应用的全部 API 路由。
urlpatterns = [
    # GET：获取题目列表；POST：新增题目。
    path("", QuestionListView.as_view(), name="question-list"),

    # GET：根据题目 ID 获取题目详情。
    path("<int:pk>/", QuestionDetailView.as_view(), name="question-detail"),
    path("answers/", AnswerSubmitView.as_view(), name="answer-submit"),
    path("answers/history/", AnswerHistoryView.as_view(), name="answer-history"),
    path("mistakes/", MistakeListView.as_view(), name="mistake-list"),
    path("knowledge-stats/", KnowledgeStatsView.as_view(), name="knowledge-stats"),
    path("review-recommendations/", ReviewRecommendationsView.as_view(), name="review-recommendations"),
    path("bookmarks/", BookmarkListCreateView.as_view(), name="bookmark-list-create"),
    path("bookmarks/<int:pk>/", BookmarkDeleteView.as_view(), name="bookmark-delete"),
    path("learning-overview/", LearningOverviewView.as_view(), name="learning-overview"),
    path("practice/questions/", PracticeQuestionListView.as_view(), name="practice-question-list"),
    path("practice/questions/<int:pk>/", PracticeQuestionDetailView.as_view(), name="practice-question-detail"),
]
