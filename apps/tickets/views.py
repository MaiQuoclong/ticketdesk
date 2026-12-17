import uuid
from functools import wraps
from typing import TypeGuard, cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Count, IntegerField, OuterRef, ProtectedError, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.models import User

from . import selectors
from .forms import AttachmentUploadForm, CommentForm, TicketCreateForm, TicketForm
from .models import Attachment, Category, Comment, Ticket, TicketHistory
from .services import (
    TicketServiceError,
    add_comment,
    assign_ticket,
    change_ticket_status,
    record_ticket_edit,
    snapshot_ticket,
)
from .validators import MAX_FILES_PER_TICKET, safe_original_name

OVERDUE_LIST_LIMIT = 20
PRIORITY_VALUES = {str(value) for value in Ticket.Priority.values}
CATEGORY_NAME_MAX = Category._meta.get_field("name").max_length or 100
CATEGORY_NAME_TOO_LONG = f"Tên danh mục tối đa {CATEGORY_NAME_MAX} ký tự."
USERNAME_MAX = User._meta.get_field("username").max_length or 150
EMAIL_MAX = User._meta.get_field("email").max_length or 254


def _is_customer(user) -> TypeGuard[User]:
    return (
        isinstance(user, User)
        and user.is_authenticated
        and user.role == User.Role.CUSTOMER
        and not user.is_superuser
    )


def _clean_text(value: str | None) -> str:
    return (value or "").replace("\x00", "").strip()


def _parse_uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


class TicketQuerysetMixin:
    """Phân quyền dữ liệu trong get_queryset: Khách hàng chỉ thấy ticket của mình."""

    request: HttpRequest

    def get_queryset(self):
        qs = Ticket.objects.select_related("category", "assignee", "created_by")
        user = self.request.user
        if _is_customer(user):
            qs = qs.filter(created_by=user)
        return qs


class TicketListView(LoginRequiredMixin, TicketQuerysetMixin, ListView):
    model = Ticket
    template_name = "tickets/ticket_list.html"
    partial_template_name = "tickets/_table.html"
    context_object_name = "tickets"
    paginate_by = 20

    def is_htmx_partial(self) -> bool:
        headers = self.request.headers
        return headers.get("HX-Request") == "true" and not headers.get("HX-History-Restore-Request")

    def handle_no_permission(self):
        response = super().handle_no_permission()
        if self.request.headers.get("HX-Request") == "true" and response.status_code == 302:
            return HttpResponse(status=204, headers={"HX-Redirect": response["Location"]})
        return response

    def get_template_names(self):
        if self.is_htmx_partial():
            return [self.partial_template_name]
        return super().get_template_names()

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        patch_vary_headers(response, ["HX-Request"])
        return response

    def get_queryset(self):
        qs = super().get_queryset()
        status = self.request.GET.get("status")
        priority = self.request.GET.get("priority")
        category = self.request.GET.get("category")
        assignee = self.request.GET.get("assignee")
        q = _clean_text(self.request.GET.get("q"))

        if status in Ticket.Status.values:
            qs = qs.filter(status=status)
        if priority in PRIORITY_VALUES:
            qs = qs.filter(priority=int(priority))
        category_id = _parse_uuid(category)
        if category_id:
            qs = qs.filter(category_id=category_id)
        if self._can_filter_assignee():
            assignee_id = _parse_uuid(assignee)
            if assignee == "none":
                qs = qs.filter(assignee__isnull=True)
            elif assignee_id:
                qs = qs.filter(assignee_id=assignee_id)
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
        comments = Comment.objects.filter(ticket=OuterRef("pk"))
        user = self.request.user
        if _is_customer(user):
            comments = comments.filter(is_internal=False)
        comment_count = comments.order_by().values("ticket").annotate(n=Count("id")).values("n")
        return qs.annotate(
            comment_count=Coalesce(Subquery(comment_count, output_field=IntegerField()), 0)
        )

    def _can_filter_assignee(self) -> bool:
        user = self.request.user
        return isinstance(user, User) and not _is_customer(user)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        base_qs = super().get_queryset()
        counts = dict(
            base_qs.values_list("status").annotate(total=Count("id")).values_list("status", "total")
        )
        total_all = sum(counts.values())
        resolved_count = counts.get(Ticket.Status.RESOLVED, 0) + counts.get(Ticket.Status.CLOSED, 0)
        ctx["stats"] = {
            "total": total_all,
            "new": counts.get(Ticket.Status.NEW, 0),
            "in_progress": counts.get(Ticket.Status.IN_PROGRESS, 0),
            "resolved": resolved_count,
            "resolved_pct": int((resolved_count / total_all) * 100) if total_all else 0,
        }
        ctx["categories"] = Category.objects.all()
        ctx["status_choices"] = Ticket.Status.choices
        ctx["priority_choices"] = Ticket.Priority.choices
        ctx["current_status"] = self.request.GET.get("status", "")
        ctx["current_priority"] = self.request.GET.get("priority", "")
        ctx["current_q"] = self.request.GET.get("q", "")
        ctx["current_assignee"] = self.request.GET.get("assignee", "")
        ctx["is_htmx"] = self.is_htmx_partial()
        ctx["has_filter"] = any(
            self.request.GET.get(k) for k in ("q", "status", "priority", "assignee", "category")
        )
        ctx["can_filter_assignee"] = self._can_filter_assignee()
        if ctx["can_filter_assignee"]:
            ctx["assignee_choices"] = User.objects.filter(
                role=User.Role.AGENT, is_active=True
            ).order_by("username")
        ctx["agents"] = User.objects.filter(role=User.Role.AGENT, is_active=True)[:6]
        return ctx


def _is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"


def htmx_login_required(view):
    @wraps(view)
    def wrapper(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated and _is_htmx(request):
            login_url = f"{reverse(settings.LOGIN_URL)}?next={request.path}"
            return HttpResponse(status=204, headers={"HX-Redirect": login_url})
        return login_required(view)(request, *args, **kwargs)

    return wrapper


def _detail_context(request: HttpRequest, ticket: Ticket, comment_form=None) -> dict:
    user = cast(User, request.user)
    comments_qs = ticket.comments.select_related("author")
    if _is_customer(user):
        comments_qs = comments_qs.filter(is_internal=False)
    status_choices = (
        Ticket.Status.choices
        if user.is_manager
        else [choice for choice in Ticket.Status.choices if choice[0] != Ticket.Status.CLOSED]
    )
    ctx = {
        "ticket": ticket,
        "comments": comments_qs,
        "histories": ticket.histories.select_related("actor")[:20],
        "comment_form": comment_form or CommentForm(),
        "attachments": ticket.attachments.select_related("uploaded_by").order_by("-created_at"),
        "upload_form": AttachmentUploadForm(),
        "status_choices": status_choices,
    }
    if user.is_manager:
        ctx["agents"] = User.objects.filter(role=User.Role.AGENT, is_active=True)
    return ctx


def _ticket_action_response(request: HttpRequest, pk, comment_form=None) -> HttpResponse:
    if not _is_htmx(request):
        return redirect("tickets:detail", pk=pk)
    ticket = _get_accessible_ticket(request, pk)
    context = _detail_context(request, ticket, comment_form)
    response = render(request, "tickets/partials/_ticket_update.html", context)
    patch_vary_headers(response, ["HX-Request"])
    return response


class TicketDetailView(LoginRequiredMixin, TicketQuerysetMixin, DetailView):
    model = Ticket
    template_name = "tickets/ticket_detail.html"
    context_object_name = "ticket"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(_detail_context(self.request, self.object))
        return ctx


def _save_attachments(ticket: Ticket, user, files) -> list[Attachment]:
    return [
        Attachment.objects.create(
            ticket=ticket,
            uploaded_by=user,
            file=f,
            original_name=safe_original_name(f.name),
            size=f.size,
        )
        for f in files
    ]


class TicketCreateView(LoginRequiredMixin, CreateView):
    model = Ticket
    form_class = TicketCreateForm
    template_name = "tickets/ticket_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        with transaction.atomic():
            response = super().form_valid(form)
            ticket: Ticket = form.instance
            saved = _save_attachments(ticket, self.request.user, form.cleaned_data["attachments"])
        text = f"Đã tạo ticket {ticket.short_id}"
        if saved:
            text += f" kèm {len(saved)} tệp đính kèm"
        messages.success(self.request, text + ".")
        return response

    def get_success_url(self):
        ticket = cast(Ticket, self.object)
        return reverse_lazy("tickets:detail", kwargs={"pk": ticket.pk})


class TicketUpdateView(LoginRequiredMixin, TicketQuerysetMixin, UpdateView):
    model = Ticket
    form_class = TicketForm
    template_name = "tickets/ticket_form.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            ticket = self.get_object()
            if ticket.status == Ticket.Status.CLOSED:
                messages.error(request, "Ticket đã đóng, không thể chỉnh sửa.")
                return redirect("tickets:detail", pk=ticket.pk)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            locked = (
                Ticket.objects.select_for_update()
                .select_related("category")
                .get(pk=form.instance.pk)
            )
            if locked.status == Ticket.Status.CLOSED:
                messages.error(self.request, "Ticket đã đóng, không thể chỉnh sửa.")
                return redirect("tickets:detail", pk=locked.pk)
            before = snapshot_ticket(locked)
            for field in ("title", "category", "priority", "description"):
                setattr(locked, field, form.cleaned_data[field])
            locked.save(
                update_fields=["title", "category", "priority", "description", "updated_at"]
            )
            self.object = locked
            record_ticket_edit(ticket=locked, before=before, actor=cast(User, self.request.user))
        return redirect(self.get_success_url())

    def get_success_url(self):
        messages.success(self.request, "Đã cập nhật thông tin ticket.")
        ticket = cast(Ticket, self.object)
        return reverse_lazy("tickets:detail", kwargs={"pk": ticket.pk})


def _get_accessible_ticket(request: HttpRequest, pk) -> Ticket:
    qs = Ticket.objects.select_related("category", "assignee", "created_by")
    user = request.user
    if _is_customer(user):
        qs = qs.filter(created_by=user)
    ticket = qs.filter(pk=pk).first()
    if not ticket:
        raise Http404("Không tìm thấy ticket.")
    return ticket


@htmx_login_required
@require_POST
def ticket_upload_view(request: HttpRequest, pk) -> HttpResponse:
    ticket = _get_accessible_ticket(request, pk)
    form = AttachmentUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        for error in form.errors.get("attachments", []):
            messages.error(request, str(error))
        return redirect(f"{reverse('tickets:detail', kwargs={'pk': pk})}#tab-attachments")
    files = form.cleaned_data["attachments"]
    with transaction.atomic():
        locked = Ticket.objects.select_for_update().get(pk=ticket.pk)
        if locked.status == Ticket.Status.CLOSED:
            messages.error(request, "Ticket đã đóng, không thể tải tệp đính kèm.")
            return redirect("tickets:detail", pk=pk)
        current_count = locked.attachments.count()
        if current_count + len(files) > MAX_FILES_PER_TICKET:
            messages.error(
                request,
                f"Mỗi ticket chỉ được đính kèm tối đa {MAX_FILES_PER_TICKET} tệp.",
            )
            return redirect(f"{reverse('tickets:detail', kwargs={'pk': pk})}#tab-attachments")
        saved = _save_attachments(locked, request.user, files)
    messages.success(request, f"Đã tải lên {len(saved)} tệp.")
    return redirect(f"{reverse('tickets:detail', kwargs={'pk': pk})}#tab-attachments")


@login_required
def attachment_download_view(request: HttpRequest, pk) -> FileResponse:
    qs = Attachment.objects.select_related("ticket")
    user = request.user
    if _is_customer(user):
        qs = qs.filter(ticket__created_by=user)
    attachment = qs.filter(pk=pk).first()
    if not attachment or not attachment.file:
        raise Http404("Không tìm thấy tệp.")
    try:
        handle = attachment.file.open("rb")
    except FileNotFoundError as exc:
        raise Http404("Tệp không còn trên máy chủ.") from exc
    return FileResponse(handle, as_attachment=True, filename=attachment.original_name)


@htmx_login_required
@require_POST
def ticket_assign_view(request: HttpRequest, pk) -> HttpResponse:
    user = cast(User, request.user)
    if not user.is_manager:
        messages.error(request, "Chỉ Quản lý mới có quyền gán người xử lý.")
        return _ticket_action_response(request, pk)

    ticket = _get_accessible_ticket(request, pk)
    agent_id = _parse_uuid(request.POST.get("agent_id"))
    agents = User.objects.filter(role=User.Role.AGENT, is_active=True)
    agent = agents.filter(pk=agent_id).first() if agent_id else None
    if agent is None:
        messages.error(request, "Vui lòng chọn một nhân viên hỗ trợ hợp lệ.")
        return _ticket_action_response(request, pk)
    try:
        assign_ticket(ticket=ticket, agent=agent, actor=user)
        messages.success(request, f"Đã gán ticket cho nhân viên {agent.username}.")
    except TicketServiceError as exc:
        messages.error(request, str(exc))
    return _ticket_action_response(request, pk)


@htmx_login_required
@require_POST
def ticket_status_view(request: HttpRequest, pk) -> HttpResponse:
    user = cast(User, request.user)
    if _is_customer(user):
        messages.error(request, "Khách hàng không được tự đổi trạng thái xử lý.")
        return _ticket_action_response(request, pk)

    ticket = _get_accessible_ticket(request, pk)
    new_status = request.POST.get("status", "")
    if new_status == Ticket.Status.CLOSED and not user.is_manager:
        messages.error(request, "Chỉ Quản lý mới có quyền đóng ticket.")
        return _ticket_action_response(request, pk)
    try:
        change_ticket_status(ticket=ticket, new_status=new_status, actor=user)
        messages.success(request, f"Đã chuyển trạng thái sang {ticket.get_status_display()}.")
    except TicketServiceError as exc:
        messages.error(request, str(exc))
    return _ticket_action_response(request, pk)


@htmx_login_required
@require_POST
def ticket_comment_view(request: HttpRequest, pk) -> HttpResponse:
    user = cast(User, request.user)
    ticket = _get_accessible_ticket(request, pk)
    form = CommentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Nội dung bình luận không hợp lệ.")
        return _ticket_action_response(request, pk, comment_form=form)
    try:
        add_comment(
            ticket=ticket,
            author=user,
            content=form.cleaned_data["content"],
            is_internal=form.cleaned_data.get("is_internal", False),
        )
        messages.success(request, "Đã gửi bình luận.")
    except TicketServiceError as exc:
        messages.error(request, str(exc))
        return _ticket_action_response(request, pk, comment_form=form)
    return _ticket_action_response(request, pk)


def _username_error(username: str) -> str | None:
    if len(username) > USERNAME_MAX:
        return f"Tên đăng nhập tối đa {USERNAME_MAX} ký tự."
    try:
        User.username_validator(username)
    except ValidationError:
        return "Tên đăng nhập chỉ gồm chữ, số và các ký tự @ . + - _ (không có khoảng trắng)."
    return None


def _is_valid_email(email: str) -> bool:
    try:
        validate_email(email)
    except ValidationError:
        return False
    return True


def _check_manager(request: HttpRequest) -> bool:
    user = request.user
    return isinstance(user, User) and user.is_authenticated and user.is_manager


def _count_tickets_by(field: str) -> Coalesce:
    counts = (
        Ticket.objects.filter(**{field: OuterRef("pk")})
        .order_by()
        .values(field)
        .annotate(n=Count("id"))
        .values("n")
    )
    return Coalesce(Subquery(counts, output_field=IntegerField()), 0)


@login_required
def manage_users_view(request: HttpRequest) -> HttpResponse:
    if not _check_manager(request):
        messages.error(request, "Chỉ Quản lý hoặc Admin mới có quyền quản lý người dùng.")
        return redirect("tickets:list")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_user":
            username = _clean_text(request.POST.get("username"))
            email = _clean_text(request.POST.get("email"))
            password = request.POST.get("password") or ""
            role = request.POST.get("role") or User.Role.CUSTOMER
            username_error = _username_error(username)
            if not username or not password:
                messages.error(request, "Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.")
            elif len(password) > 256:
                messages.error(request, "Mật khẩu tối đa 256 ký tự.")
            elif username_error:
                messages.error(request, username_error)
            elif email and (len(email) > EMAIL_MAX or not _is_valid_email(email)):
                messages.error(request, f"Email '{email}' không hợp lệ.")
            elif User.objects.filter(username__iexact=username).exists():
                messages.error(request, f"Tài khoản '{username}' đã tồn tại.")
            else:
                role = role if role in User.Role.values else User.Role.CUSTOMER
                candidate = User(username=username, email=email, role=role)
                try:
                    validate_password(password, user=candidate)
                except ValidationError as exc:
                    for error in exc.messages:
                        messages.error(request, error)
                else:
                    try:
                        User.objects.create_user(
                            username=username,
                            email=email,
                            password=password,
                            role=role,
                            is_staff=(role == User.Role.MANAGER),
                        )
                    except IntegrityError:
                        messages.error(request, f"Tài khoản '{username}' đã tồn tại.")
                    else:
                        messages.success(request, f"Đã tạo tài khoản '{username}' thành công!")
        elif action == "update_user":
            user_id = _parse_uuid(request.POST.get("user_id"))
            target = get_object_or_404(User, pk=user_id)
            actor = cast(User, request.user)
            if target.is_superuser and not actor.is_superuser:
                messages.error(
                    request,
                    f"Chỉ Admin mới được thay đổi tài khoản Admin '{target.username}'.",
                )
                return redirect("tickets:manage_users")
            new_role = request.POST.get("role")
            is_active = request.POST.get("is_active") == "on"
            if target != request.user:
                if new_role in User.Role.values:
                    target.role = new_role
                target.is_active = is_active
            target.is_staff = target.role == User.Role.MANAGER or target.is_superuser
            target.save(update_fields=["role", "is_active", "is_staff"])
            messages.success(request, f"Đã cập nhật quyền cho tài khoản '{target.username}'.")
        return redirect("tickets:manage_users")

    users = User.objects.annotate(
        created_count=_count_tickets_by("created_by"),
        assigned_count=_count_tickets_by("assignee"),
    ).order_by("-date_joined")
    return render(
        request,
        "tickets/manage_users.html",
        {"users_list": users, "role_choices": User.Role.choices},
    )


@login_required
def manage_categories_view(request: HttpRequest) -> HttpResponse:
    if not _check_manager(request):
        messages.error(request, "Chỉ Quản lý hoặc Admin mới có quyền quản lý danh mục.")
        return redirect("tickets:list")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            name = _clean_text(request.POST.get("name"))
            description = _clean_text(request.POST.get("description"))
            if not name:
                messages.error(request, "Tên danh mục không được để trống.")
            elif len(name) > CATEGORY_NAME_MAX:
                messages.error(request, CATEGORY_NAME_TOO_LONG)
            elif Category.objects.filter(name__iexact=name).exists():
                messages.error(request, f"Danh mục '{name}' đã tồn tại.")
            else:
                try:
                    Category.objects.create(name=name, description=description)
                except IntegrityError:
                    messages.error(request, f"Danh mục '{name}' đã tồn tại.")
                else:
                    messages.success(request, f"Đã thêm danh mục '{name}'.")
        elif action == "update":
            cat = get_object_or_404(Category, pk=_parse_uuid(request.POST.get("category_id")))
            name = _clean_text(request.POST.get("name"))
            description = _clean_text(request.POST.get("description"))
            if not name:
                messages.error(request, "Tên danh mục không được để trống.")
            elif len(name) > CATEGORY_NAME_MAX:
                messages.error(request, CATEGORY_NAME_TOO_LONG)
            elif Category.objects.filter(name__iexact=name).exclude(pk=cat.pk).exists():
                messages.error(request, f"Danh mục '{name}' đã tồn tại.")
            else:
                cat.name = name
                cat.description = description
                try:
                    cat.save(update_fields=["name", "description"])
                except IntegrityError:
                    messages.error(request, f"Danh mục '{name}' đã tồn tại.")
                else:
                    messages.success(request, f"Đã cập nhật danh mục '{cat.name}'.")
        elif action == "delete":
            cat = get_object_or_404(Category, pk=_parse_uuid(request.POST.get("category_id")))
            try:
                cat_name = cat.name
                cat.delete()
                messages.success(request, f"Đã xóa danh mục '{cat_name}'.")
            except ProtectedError:
                messages.error(
                    request,
                    f"Không thể xóa danh mục '{cat.name}' vì đang có ticket "
                    "tham chiếu (ràng buộc PROTECT).",
                )
        return redirect("tickets:manage_categories")

    categories = Category.objects.annotate(ticket_count=Count("tickets")).order_by("name")
    return render(request, "tickets/manage_categories.html", {"categories": categories})


@login_required
def manage_stats_view(request: HttpRequest) -> HttpResponse:
    if not _check_manager(request):
        messages.error(request, "Chỉ Quản lý hoặc Admin mới có quyền xem thống kê.")
        return redirect("tickets:list")

    stats = selectors.dashboard_stats()
    today = timezone.localdate()
    context = {
        **stats,
        "sla_hours": selectors.SLA_HOURS,
        "chart_data": selectors.dashboard_chart_data(stats),
        "overdue_tickets": selectors.sla_overdue_tickets()[:OVERDUE_LIST_LIMIT],
        "export_from": today.replace(day=1).isoformat(),
        "export_to": today.isoformat(),
    }
    return render(request, "tickets/manage_stats.html", context)


@login_required
def manage_history_view(request: HttpRequest) -> HttpResponse:
    if not _check_manager(request):
        messages.error(request, "Chỉ Quản lý hoặc Admin mới có quyền tra cứu nhật ký hệ thống.")
        return redirect("tickets:list")

    q = _clean_text(request.GET.get("q"))
    histories = TicketHistory.objects.select_related("ticket", "actor").order_by("-created_at")
    if q:
        histories = histories.filter(
            Q(ticket__title__icontains=q)
            | Q(actor__username__icontains=q)
            | Q(field__icontains=q)
            | Q(new_value__icontains=q)
        )
    return render(
        request,
        "tickets/manage_history.html",
        {"histories": histories[:100], "current_q": q},
    )
