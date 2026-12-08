from django.contrib.auth.models import Group, Permission
from django.db.models.signals import post_migrate, post_save, pre_save
from django.dispatch import receiver

from .groups import MANAGER_GROUP, permission_codenames
from .models import RefreshToken, User


@receiver(pre_save, sender=User)
def detect_password_change(sender, instance: User, raw: bool = False, update_fields=None, **kwargs):
    instance._should_revoke_tokens = False
    if raw or instance._state.adding:
        return
    tracked = {"password", "is_active", "role"}
    if update_fields is not None and not (tracked & set(update_fields)):
        return
    old = User.objects.filter(pk=instance.pk).values_list("password", "is_active", "role").first()
    if old is None:
        return
    old_password, old_active, old_role = old
    password_changed = old_password != instance.password
    deactivated = old_active and not instance.is_active
    role_changed = old_role != instance.role
    instance._should_revoke_tokens = password_changed or deactivated or role_changed


@receiver(post_save, sender=User)
def revoke_tokens_on_password_change(sender, instance: User, raw: bool = False, **kwargs):
    """Đổi mật khẩu, khoá tài khoản hoặc đổi vai trò thì thu hồi toàn bộ refresh token cũ."""
    if raw or not getattr(instance, "_should_revoke_tokens", False):
        return
    RefreshToken.objects.filter(user=instance, is_revoked=False).update(is_revoked=True)


@receiver(post_save, sender=User)
def sync_manager_group(sender, instance: User, raw: bool = False, **kwargs):
    if raw:
        return
    group = Group.objects.filter(name=MANAGER_GROUP).first()
    if group is None:
        return
    if instance.role == User.Role.MANAGER:
        instance.groups.add(group)
    else:
        instance.groups.remove(group)


@receiver(post_migrate)
def ensure_manager_group(sender, using: str = "default", **kwargs):
    group, _ = Group.objects.using(using).get_or_create(name=MANAGER_GROUP)
    perms = Permission.objects.using(using).none()
    for app_label, codename in permission_codenames():
        perms |= Permission.objects.using(using).filter(
            content_type__app_label=app_label, codename=codename
        )
    group.permissions.set(perms)
    for user in User.objects.using(using).filter(role=User.Role.MANAGER):
        user.groups.add(group)
