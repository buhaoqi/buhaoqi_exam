from django.core.exceptions import ValidationError


def validate_question_options(question_type, options):
    """校验题型与选项的一致性，供 API 和管理后台共用。"""
    labels = [item.get("label") for item in options]
    if len(labels) != len(set(labels)):
        raise ValidationError("选项标签不能重复。")

    if question_type in ("single", "multiple"):
        if len(options) != 4 or set(labels) != {"A", "B", "C", "D"}:
            raise ValidationError("单选题和多选题必须且只能包含 A、B、C、D 四个选项。")
    elif question_type == "judge":
        actual = {item.get("label"): item.get("content", "").strip() for item in options}
        if len(options) != 2 or actual != {"A": "正确", "B": "错误"}:
            raise ValidationError("判断题必须使用 A=正确、B=错误两个选项。")

    correct_count = sum(bool(item.get("is_correct")) for item in options)
    if question_type in ("single", "judge") and correct_count != 1:
        raise ValidationError("单选题和判断题必须且只能有一个正确答案。")
    if question_type == "multiple" and correct_count < 2:
        raise ValidationError("多选题至少需要两个正确答案。")


def validate_published_question(question, options, knowledge_points):
    """发布题目的完整规则，由所有管理写入路径调用。"""
    validate_question_options(question.question_type, options)
    if not question.content.strip():
        raise ValidationError({"content": "题干不能为空。"})
    if question.chapter_id and question.chapter.subject_id != question.subject_id:
        raise ValidationError({"chapter": "所选章节不属于当前考试科目。"})
    if not knowledge_points:
        raise ValidationError({"knowledge_points": "发布题目必须关联知识点。"})
    if sum(bool(item.get("is_primary")) for item in knowledge_points) != 1:
        raise ValidationError({"knowledge_points": "发布题目必须且只能设置一个主要考点。"})
    if any(item["knowledge_point"].subject_id != question.subject_id for item in knowledge_points):
        raise ValidationError({"knowledge_points": "知识点必须属于题目所属科目。"})
