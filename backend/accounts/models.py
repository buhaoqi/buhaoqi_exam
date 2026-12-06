
import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    平台用户模型。

    继承 Django 自带的 AbstractUser，
    保留 Django 完整的用户认证和权限体系。
    """

    # 用户公开编号，不使用数据库自增 ID 作为公开身份
    public_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        verbose_name="用户公开编号",
    )

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = "用户管理"
        ordering = ["-date_joined"]

    def __str__(self):
        return self.username


class UserProfile(models.Model):
    """
    用户个人资料。

    与 User 建立一对一关系。
    """

    user = models.OneToOneField(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name="所属用户",
    )

    # 基本资料
    nickname = models.CharField(
        max_length=32,
        blank=True,
        default="",
        verbose_name="用户昵称",
    )

    avatar_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
        verbose_name="头像地址",
    )

    bio = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="个性签名",
    )

    # 个人主页隐私设置
    is_public = models.BooleanField(
        default=False,
        verbose_name="是否公开个人主页",
    )

    show_learning_level = models.BooleanField(
        default=False,
        verbose_name="公开学习等级",
    )

    show_accuracy = models.BooleanField(
        default=False,
        verbose_name="公开答题正确率",
    )

    show_total_points = models.BooleanField(
        default=False,
        verbose_name="公开学习积分",
    )

    show_rank = models.BooleanField(
        default=False,
        verbose_name="公开考试排名",
    )

    show_target_schools = models.BooleanField(
        default=False,
        verbose_name="公开目标院校",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="创建时间",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="更新时间",
    )

    class Meta:
        verbose_name = "用户个人资料"
        verbose_name_plural = "用户个人资料管理"

    def __str__(self):
        return self.nickname or self.user.username
