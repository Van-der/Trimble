"""Identity and authorization.

Spec 6 waives a login system, so **authentication is a deliberate stub**:
``X-User-Id`` stands in for a bearer token. **Authorization is real.**

The distinction matters. A client-supplied role is not enforcement -- if
``X-Role: ADMIN`` were simply trusted, any customer could rewrite catalog
stock, violating spec 3. So the role is *looked up* in a server-side registry
and the claimed header must match it. The header can never grant a privilege;
at most it can agree with one.

``X-Role`` is kept alongside ``X-User-Id`` because it makes each curl in the
walkthrough self-describing, and because a mismatch is itself a demonstrable
rejection (see the spoof-attempt line in scripts/demo.sh).
"""
from dataclasses import dataclass
from enum import Enum

from fastapi import Depends, Header

from app.domain.errors import Forbidden, RoleMismatch, UnknownUser


class Role(str, Enum):
    ADMIN = "ADMIN"
    CUSTOMER = "CUSTOMER"


@dataclass(frozen=True)
class Caller:
    user_id: str
    role: Role


# Seeded registry -- the authority on who anyone is.
USERS: dict[str, Role] = {
    "admin1": Role.ADMIN,
    "c1": Role.CUSTOMER,
    "c2": Role.CUSTOMER,
    "c3": Role.CUSTOMER,
}


def get_caller(
    x_user_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
) -> Caller:
    if not x_user_id:
        raise UnknownUser("Missing X-User-Id header.")
    actual = USERS.get(x_user_id)
    if actual is None:
        raise UnknownUser(f"Unknown user '{x_user_id}'.")
    if not x_role:
        raise UnknownUser("Missing X-Role header.")
    if actual.value != x_role.strip().upper():
        raise RoleMismatch(
            f"User '{x_user_id}' claimed role '{x_role}' but is registered as "
            f"'{actual.value}'."
        )
    return Caller(user_id=x_user_id, role=actual)


def require_role(required: Role):
    def dependency(caller: Caller = Depends(get_caller)) -> Caller:
        if caller.role is not required:
            raise Forbidden(
                f"This endpoint requires role {required.value}; "
                f"'{caller.user_id}' is {caller.role.value}."
            )
        return caller

    return dependency
