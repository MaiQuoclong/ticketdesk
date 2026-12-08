from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.accounts.models import User

from .models import Attachment, Category, Comment, Ticket, TicketHistory


@admin.register(Category)
class CategoryAdmin(ModelAdmin):
    list_display = ["name", "description"]
    search_fields = ["name"]


class UserChoicesMixin:
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "assignee":
            kwargs["queryset"] = User.objects.filter(role=User.Role.AGENT, is_active=True)
        elif db_field.name in ("created_by", "author"):
            kwargs["queryset"] = User.objects.all()
        if "queryset" in kwargs:
            kwargs["queryset"] = kwargs["queryset"].order_by("username")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)  # type: ignore[misc]


class CommentInline(UserChoicesMixin, TabularInline):
    model = Comment
    extra = 0
    fields = ["author", "content", "is_internal", "created_at"]
    readonly_fields = ["created_at"]


@admin.register(Ticket)
class TicketAdmin(UserChoicesMixin, ModelAdmin):
    list_display = [
        "short_id",
        "title",
        "status",
        "priority",
        "category",
        "created_by",
        "assignee",
        "created_at",
    ]
    list_filter = ["status", "priority", "category"]
    search_fields = ["title", "description"]
    autocomplete_fields = ["category"]
    list_select_related = ["category", "created_by", "assignee"]
    list_filter_submit = True
    inlines = [CommentInline]


@admin.register(Comment)
class CommentAdmin(UserChoicesMixin, ModelAdmin):
    list_display = ["ticket", "author", "is_internal", "created_at"]
    list_filter = ["is_internal", "created_at"]
    search_fields = ["content"]
    list_select_related = ["ticket", "author"]
    autocomplete_fields = ["ticket"]


@admin.register(Attachment)
class AttachmentAdmin(ModelAdmin):
    list_display = ["original_name", "ticket", "uploaded_by", "size", "created_at"]
    list_select_related = ["ticket", "uploaded_by"]


@admin.register(TicketHistory)
class TicketHistoryAdmin(ModelAdmin):
    list_display = ["ticket", "actor", "field", "old_value", "new_value", "created_at"]
    readonly_fields = ["ticket", "actor", "field", "old_value", "new_value", "created_at"]
    list_select_related = ["ticket", "actor"]
