from django.contrib.auth.models import update_last_login
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import (
    action,
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.authentication import token_is_expired
from accounts.models import User
from accounts.permissions import IsAdmin
from accounts.serializers import (
    LoginSerializer,
    SetPasswordSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


class LoginThrottle(ScopedRateThrottle):
    scope = "login"

    def get_cache_key(self, request, view):
        # Throttle per client IP; ScopedRateThrottle needs a view-level scope otherwise.
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@api_view(["POST"])
@authentication_classes([])  # a stale/expired token header must not block signing in
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login(request):
    """Exchange username/password for an API token.

    A user has a single token, so all of their browser sessions share it.
    An expired token is replaced rather than handed out again.
    """
    serializer = LoginSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    user = serializer.validated_data["user"]

    token, created = Token.objects.get_or_create(user=user)
    if not created and token_is_expired(token):
        token.delete()
        token = Token.objects.create(user=user)
    update_last_login(None, user)
    return Response({"token": token.key, "user": UserSerializer(user).data})


@api_view(["POST"])
def logout(request):
    """Revoke the caller's token (ends every session of this user)."""
    Token.objects.filter(user=request.user).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
def me(request):
    return Response(UserSerializer(request.user).data)


def revoke_sessions(user: User) -> None:
    Token.objects.filter(user=user).delete()


class UserViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin,
                  mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """User administration (admins only).

    There is deliberately no DELETE: removing access means ``is_active=False``,
    which immediately revokes the user's tokens and blocks future logins while
    keeping their name on historical pallet movements.
    """

    queryset = User.objects.all()
    permission_classes = [IsAdmin]
    http_method_names = ["get", "post", "patch"]

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        if self.action == "partial_update":
            return UserUpdateSerializer
        return UserSerializer

    def _get_manageable_user(self) -> User:
        user = self.get_object()
        if user.is_admin:
            raise PermissionDenied("Administrator accounts are managed by the deployment setup, not in the app.")
        return user

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        user = self._get_manageable_user()
        serializer = UserUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        # A role change needs no token handling: permissions read the role from
        # the database on every request. Deactivation must end open sessions.
        if not user.is_active:
            revoke_sessions(user)
        return Response(UserSerializer(user).data)

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        user = self._get_manageable_user()
        serializer = SetPasswordSerializer(data=request.data, context={"user": user})
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data["password"])
        user.save(update_fields=["password"])
        revoke_sessions(user)  # A reset password should sign the user out everywhere.
        return Response(status=status.HTTP_204_NO_CONTENT)
