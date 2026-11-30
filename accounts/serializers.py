from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core import exceptions as django_exceptions
from rest_framework import serializers

from accounts.models import Role, User

# Roles an administrator may hand out through the API. Admin accounts are
# provisioned only by the seed command, which rules out privilege escalation
# and the "last administrator locked themselves out" failure mode.
ASSIGNABLE_ROLES = [(Role.AUDITOR, Role.AUDITOR.label), (Role.TECHNICIAN, Role.TECHNICIAN.label)]


def _check_password(password: str, user: User) -> None:
    try:
        validate_password(password, user=user)
    except django_exceptions.ValidationError as exc:
        raise serializers.ValidationError({"password": list(exc.messages)}) from exc


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(trim_whitespace=True)
    password = serializers.CharField(trim_whitespace=False, write_only=True)

    def validate(self, attrs):
        user = authenticate(self.context.get("request"), username=attrs["username"], password=attrs["password"])
        # One generic message for unknown user, wrong password and disabled
        # account, so the endpoint does not reveal which usernames exist.
        if user is None:
            raise serializers.ValidationError("Invalid username or password.")
        attrs["user"] = user
        return attrs


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "role", "is_active", "last_login", "date_joined"]
        read_only_fields = fields


class UserCreateSerializer(serializers.ModelSerializer):
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "role", "password"]

    def validate_username(self, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError("Use at least 3 characters.")
        # Django usernames are case-sensitive; "Bob" and "bob" would confuse people.
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return value

    def validate(self, attrs):
        candidate = User(username=attrs["username"], first_name=attrs.get("first_name", ""),
                         last_name=attrs.get("last_name", ""))
        _check_password(attrs["password"], candidate)
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES, required=False)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "role", "is_active"]


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    def validate_password(self, value: str) -> str:
        _check_password(value, self.context["user"])
        return value
