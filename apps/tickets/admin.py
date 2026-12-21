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

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "author" and not request.user.is_superuser:
            kwargs["queryset"] = User.objects.filter(pk=request.user.pk)
            return super(UserChoicesMixin, self).formfield_for_foreignkey(
                db_field, request, **kwargs
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None) -> bool:
        if not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None) -> bool:
        if not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)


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

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if obj is not None and not request.user.is_superuser:
            if "created_by" not in readonly:
                readonly.append("created_by")
        return readonly

    def has_change_permission(self, request, obj=None) -> bool:
        if obj is not None and obj.status == Ticket.Status.CLOSED and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.is_superuser:
            actions.pop("delete_selected", None)
        return actions

    def delete_queryset(self, request, queryset) -> None:
        if not request.user.is_superuser:
            queryset = queryset.exclude(status=Ticket.Status.CLOSED)
        super().delete_queryset(request, queryset)

    def has_delete_permission(self, request, obj=None) -> bool:
        if obj is not None and obj.status == Ticket.Status.CLOSED and not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Comment)
class CommentAdmin(UserChoicesMixin, ModelAdmin):
    list_display = ["ticket", "author", "is_internal", "created_at"]
    list_filter = ["is_internal", "created_at"]
    search_fields = ["content"]
    list_select_related = ["ticket", "author"]
    autocomplete_fields = ["ticket"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "author" and not request.user.is_superuser:
            kwargs["queryset"] = User.objects.filter(pk=request.user.pk)
            return super(UserChoicesMixin, self).formfield_for_foreignkey(
                db_field, request, **kwargs
            )
        if db_field.name == "ticket" and not request.user.is_superuser:
            kwargs["queryset"] = Ticket.objects.exclude(status=Ticket.Status.CLOSED)
            return super(UserChoicesMixin, self).formfield_for_foreignkey(
                db_field, request, **kwargs
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None) -> bool:
        if not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None) -> bool:
        if not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Attachment)
class AttachmentAdmin(ModelAdmin):
    list_display = ["original_name", "ticket", "uploaded_by", "size", "created_at"]
    list_select_related = ["ticket", "uploaded_by"]


@admin.register(TicketHistory)
class TicketHistoryAdmin(ModelAdmin):
    list_display = ["ticket", "actor", "field", "old_value", "new_value", "created_at"]
    readonly_fields = ["ticket", "actor", "field", "old_value", "new_value", "created_at"]
    list_select_related = ["ticket", "actor"]
