from django.urls import path
from .views import ExamCatalogView
from .exam_views import ExamSessionStartView, ExamSessionDetailView, ExamSessionAnswerView, ExamSessionSubmitView, ExamPaperListView

urlpatterns = [
    path("", ExamCatalogView.as_view(), name="exam-catalog"),
    path("exam-sessions/", ExamSessionStartView.as_view(), name="exam-session-start"),
    path("exam-papers/", ExamPaperListView.as_view(), name="exam-paper-list"),
    path("exam-sessions/<int:pk>/", ExamSessionDetailView.as_view(), name="exam-session-detail"),
    path("exam-sessions/<int:pk>/answers/", ExamSessionAnswerView.as_view(), name="exam-session-answer"),
    path("exam-sessions/<int:pk>/submit/", ExamSessionSubmitView.as_view(), name="exam-session-submit"),
]
