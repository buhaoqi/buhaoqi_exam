from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from .models import ExamProduct
from .serializers import ExamProductReadSerializer


class ExamCatalogView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ExamProductReadSerializer
    pagination_class = None

    def get_queryset(self):
        return ExamProduct.objects.filter(
            is_active=True,
            seasons__status="published",
            seasons__subjects__is_active=True,
        ).distinct().order_by("sort_order", "id")
