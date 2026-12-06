from rest_framework import serializers
from .models import Chapter, ExamProduct, ExamSeason, KnowledgePoint, Subject


class KnowledgePointReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = KnowledgePoint
        fields = ["id", "code", "name", "description", "parent", "sort_order"]


class ChapterReadSerializer(serializers.ModelSerializer):
    knowledge_points = serializers.SerializerMethodField()
    children = serializers.SerializerMethodField()

    class Meta:
        model = Chapter
        fields = ["id", "code", "name", "description", "sort_order", "knowledge_points", "children"]

    def get_knowledge_points(self, obj):
        points = obj.knowledge_points.filter(is_active=True).order_by("sort_order", "id")
        return KnowledgePointReadSerializer(points, many=True).data

    def get_children(self, obj):
        children = obj.children.filter(is_active=True).order_by("sort_order", "id")
        return ChapterReadSerializer(children, many=True, context=self.context).data


class SubjectReadSerializer(serializers.ModelSerializer):
    chapters = serializers.SerializerMethodField()

    class Meta:
        model = Subject
        fields = ["id", "code", "name", "description", "full_score", "duration_minutes", "chapters"]

    def get_chapters(self, obj):
        chapters = obj.chapters.filter(is_active=True, parent__isnull=True).order_by("sort_order", "id")
        return ChapterReadSerializer(chapters, many=True, context=self.context).data


class ExamSeasonReadSerializer(serializers.ModelSerializer):
    subjects = serializers.SerializerMethodField()

    class Meta:
        model = ExamSeason
        fields = ["id", "year", "name", "syllabus_version", "exam_date", "subjects"]

    def get_subjects(self, obj):
        subjects = obj.subjects.filter(is_active=True).order_by("sort_order", "id")
        return SubjectReadSerializer(subjects, many=True, context=self.context).data


class ExamProductReadSerializer(serializers.ModelSerializer):
    seasons = serializers.SerializerMethodField()

    class Meta:
        model = ExamProduct
        fields = ["id", "code", "name", "candidate_type", "description", "seasons"]

    def get_seasons(self, obj):
        seasons = obj.seasons.filter(status=ExamSeason.Status.PUBLISHED).order_by("-year")
        return ExamSeasonReadSerializer(seasons, many=True, context=self.context).data
