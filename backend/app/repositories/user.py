
"""User-specific database repository."""

from typing import Literal
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.user import User
from app.repositories.base import BaseRepository
from app.repositories.pagination import PageResult


class UserRepository(BaseRepository[User]):
    """
    Database operations for user accounts.

    Transaction ownership belongs to the caller.

    Authentication, password hashing and authorization
    must be handled by the service layer.
    """

    updatable_fields = frozenset({
        "full_name",
        "email",
    })

    sortable_fields = frozenset({
        "id",
        "full_name",
        "email",
        "is_active",
        "is_superuser",
        "created_at",
        "updated_at",
    })

    def __init__(self, session: Session) -> None:

        super().__init__(session, User)

    # ========================================================
    # Email lookup
    # ========================================================

    def get_by_email(
        self,
        email: str,
    ) -> User | None:

        return self.find_one(
            User.email == email
        )

    def email_exists(
        self,
        email: str,
        *,
        exclude_user_id: UUID | None = None,
    ) -> bool:

        conditions = [
            User.email == email
        ]

        if exclude_user_id is not None:

            conditions.append(
                User.id != exclude_user_id
            )

        return self.exists_where(
            *conditions
        )

    # ========================================================
    # Active account lookup
    # ========================================================

    def get_active_by_id(
        self,
        user_id: UUID,
    ) -> User | None:

        return self.find_one(
            User.id == user_id,
            User.is_active.is_(True),
        )

    def get_active_by_email(
        self,
        email: str,
    ) -> User | None:

        return self.find_one(
            User.email == email,
            User.is_active.is_(True),
        )

    # ========================================================
    # Search
    # ========================================================

    def search_users(
        self,
        search: str,
        *,
        is_active: bool | None = None,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> PageResult[User]:

        return self.list_users(
            search=search,
            is_active=is_active,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    # ========================================================
    # Filtering and pagination
    # ========================================================

    def list_users(
        self,
        *,
        search: str | None = None,
        is_active: bool | None = None,
        is_superuser: bool | None = None,
        limit: int = 20,
        offset: int = 0,
        sort_by: str = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
    ) -> PageResult[User]:

        conditions = []

        if search is not None:

            if not isinstance(search, str):
                raise ValueError(
                    "Search must be a string."
                )

            search = search.strip()

            if not 1 <= len(search) <= 255:
                raise ValueError(
                    "Search must contain between "
                    "1 and 255 characters."
                )

            conditions.append(
                or_(
                    User.full_name.icontains(
                        search,
                        autoescape=True,
                    ),
                    User.email.icontains(
                        search,
                        autoescape=True,
                    ),
                )
            )

        if is_active is not None:

            if type(is_active) is not bool:
                raise ValueError(
                    "is_active must be a boolean."
                )

            conditions.append(
                User.is_active.is_(is_active)
            )

        if is_superuser is not None:

            if type(is_superuser) is not bool:
                raise ValueError(
                    "is_superuser must be a boolean."
                )

            conditions.append(
                User.is_superuser.is_(is_superuser)
            )

        return self.get_page(
            *conditions,
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    # ========================================================
    # Account activation
    # ========================================================

    def activate(
        self,
        user: User,
    ) -> User:

        self._validate_instance(user)

        user.is_active = True

        self.session.flush()
        self.session.refresh(user)

        return user

    def deactivate(
        self,
        user: User,
    ) -> User:

        self._validate_instance(user)

        user.is_active = False

        self.session.flush()
        self.session.refresh(user)

        return user

    # ========================================================
    # Password hash management
    # ========================================================

    def update_password_hash(
        self,
        user: User,
        hashed_password: str,
    ) -> User:

        self._validate_instance(user)

        if not isinstance(hashed_password, str):
            raise ValueError(
                "Password hash must be a string."
            )

        if (
            not hashed_password.strip()
            or len(hashed_password) > 255
        ):
            raise ValueError(
                "Invalid password hash."
            )

        if "\x00" in hashed_password:
            raise ValueError(
                "Invalid password hash."
            )

        try:
            hashed_password.encode("utf-8")

        except UnicodeEncodeError:
            raise ValueError(
                "Invalid password hash."
            ) from None

        user.hashed_password = hashed_password

        self.session.flush()
        self.session.refresh(user)

        return user
