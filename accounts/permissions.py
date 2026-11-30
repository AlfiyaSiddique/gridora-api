"""Role-based permissions: the backend half of access control.

The UI hides actions a role cannot perform, but these classes are what
actually enforce the rules. Each permission is just a list of allowed roles,
so the access matrix reads directly from the class definitions:

=================  =====  =======  ==========
Capability         Admin  Auditor  Technician
=================  =====  =======  ==========
View map/shuttle     x       x         x       (plain IsAuthenticated)
Stock operations     x                 x
Auditor dashboard    x       x
User administration  x
=================  =====  =======  ==========
"""
from rest_framework.permissions import BasePermission

from accounts.models import Role


class RolePermission(BasePermission):
    allowed_roles: tuple[str, ...] = ()
    message = "Your role does not allow this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.allowed_roles)


class IsAdmin(RolePermission):
    allowed_roles = (Role.ADMIN,)
    message = "Only administrators can manage users."


class CanOperateStock(RolePermission):
    allowed_roles = (Role.ADMIN, Role.TECHNICIAN)
    message = "Only technicians and administrators can load or unload pallets."


class CanAudit(RolePermission):
    allowed_roles = (Role.ADMIN, Role.AUDITOR)
    message = "Only auditors and administrators can view the audit dashboard."
