from django.urls import path
from .views import ExamCatalogView

urlpatterns = [
    path("", ExamCatalogView.as_view(), name="exam-catalog"),
]
