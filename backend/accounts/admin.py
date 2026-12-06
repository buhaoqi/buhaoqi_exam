
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User, UserProfile


class UserProfileInline(admin.StackedInline):
    """在用户详情页面内管理个人资料"""

    model = UserProfile
    extra = 1
    max_num = 1
    can_delete = False


@admin.register(User)
class UserAdmin(BaseUserAdmin):

    list_display = (
        "username",
        "public_id",
        "email",
        "is_staff",
        "is_active",
        "date_joined",
    )

    list_filter = (
        "is_staff",
        "is_active",
        "date_joined",
    )

    readonly_fields = (
        "public_id",
        "last_login",
        "date_joined",
    )

    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "平台账户信息",
            {
                "fields": ("public_id",),
            },
        ),
    )

    inlines = (UserProfileInline,)
