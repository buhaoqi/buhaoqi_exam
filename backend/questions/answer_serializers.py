from rest_framework import serializers
from .models import AnswerAttempt, Question, QuestionBookmark, QuestionOption, QuestionStatus


class AnswerSubmitSerializer(serializers.Serializer):
    question = serializers.PrimaryKeyRelatedField(queryset=Question.objects.filter(status=QuestionStatus.PUBLISHED))
    selected_labels = serializers.ListField(
        child=serializers.ChoiceField(choices=("A", "B", "C", "D")),
        allow_empty=False, max_length=4,
    )
    elapsed_seconds = serializers.IntegerField(min_value=0, max_value=86400, default=0)

    def validate(self, attrs):
        labels = attrs["selected_labels"]
        if len(labels) != len(set(labels)):
            raise serializers.ValidationError({"selected_labels": "选项不能重复。"})
        question = attrs["question"]
        valid_labels = set(question.options.values_list("label", flat=True))
        if not set(labels).issubset(valid_labels):
            raise serializers.ValidationError({"selected_labels": "所选选项不属于该题。"})
        if question.question_type in ("single", "judge") and len(labels) != 1:
            raise serializers.ValidationError({"selected_labels": "该题只能选择一个选项。"})
        if question.question_type == "multiple" and len(labels) < 2:
            raise serializers.ValidationError({"selected_labels": "多选题至少选择两个选项。"})
        return attrs

    def create(self, validated_data):
        question = validated_data["question"]
        correct_labels = set(question.options.filter(is_correct=True).values_list("label", flat=True))
        selected = set(validated_data["selected_labels"])
        return AnswerAttempt.objects.create(
            user=self.context["request"].user,
            question=question,
            selected_labels=sorted(selected),
            is_correct=selected == correct_labels,
            elapsed_seconds=validated_data["elapsed_seconds"],
        )


class AnswerAttemptSerializer(serializers.ModelSerializer):
    correct_labels = serializers.SerializerMethodField()
    analysis = serializers.CharField(source="question.analysis", read_only=True)

    class Meta:
        model = AnswerAttempt
        fields = ["id", "question", "selected_labels", "is_correct", "correct_labels", "analysis", "elapsed_seconds", "answered_at"]
        read_only_fields = fields

    def get_correct_labels(self, obj):
        return list(obj.question.options.filter(is_correct=True).order_by("label").values_list("label", flat=True))


class QuestionBookmarkSerializer(serializers.ModelSerializer):
    question_detail = serializers.SerializerMethodField()

    class Meta:
        model = QuestionBookmark
        fields = ["id", "question", "question_detail", "created_at"]

    def get_question_detail(self, obj):
        from .serializers import PracticeQuestionSerializer
        return PracticeQuestionSerializer(obj.question, context=self.context).data
