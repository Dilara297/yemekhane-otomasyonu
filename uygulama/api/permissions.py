from rest_framework.permissions import BasePermission


class YoneticiIzni(BasePermission):
    """Yalnızca kimliği doğrulanmış ve rolü 'yonetici' olan kullanıcılara izin verir."""

    message = 'Bu işlem için yönetici yetkisi gereklidir.'

    def has_permission(self, request, view):
        return bool(
            request.user
            and getattr(request.user, 'is_authenticated', False)
            and getattr(request.user, 'rol', None) == 'yonetici'
        )