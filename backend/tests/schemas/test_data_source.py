
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import DataSource

from app.schemas import (
    DataSourceCreate,
    DataSourceUpdate,
    DataSourceResponse,
    DataSourceFilter,
    DataSourceListResponse,
    DataSourceType,
    PaginationMeta,
)


@pytest.fixture
def source_data():
    return {
        "name": "Sales API",
        "description": "Real-time sales data",
        "source_type": "rest_api",
        "configuration": {
            "url": "https://example.com/api",
            "api_key": "example-secret-key",
        },
    }


# ============================================================
# DataSource creation tests
# ============================================================


class TestDataSourceCreate:

    def test_valid_creation(self, source_data):
        source = DataSourceCreate(**source_data)

        assert source.name == "Sales API"
        assert source.source_type == DataSourceType.REST_API
        assert source.is_active is True

    def test_default_configuration(self):
        source = DataSourceCreate(
            name="Manual Source",
            source_type="manual",
        )

        assert source.configuration == {}
        assert source.description is None
        assert source.is_active is True

    @pytest.mark.parametrize(
        "source_type",
        [
            "rest_api",
            "database",
            "csv",
            "json",
            "webhook",
            "stream",
            "manual",
        ],
    )
    def test_supported_source_types(
        self, source_data, source_type
    ):
        source_data["source_type"] = source_type

        source = DataSourceCreate(**source_data)

        assert source.source_type.value == source_type

    @pytest.mark.parametrize(
        "source_type",
        ["", "unknown", "ftp", None],
    )
    def test_invalid_source_types(
        self, source_data, source_type
    ):
        source_data["source_type"] = source_type

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    def test_name_whitespace_removed(self, source_data):
        source_data["name"] = "  Sales API  "

        source = DataSourceCreate(**source_data)

        assert source.name == "Sales API"

    @pytest.mark.parametrize(
        "name",
        ["", " ", "   ", None, "A" * 151],
    )
    def test_invalid_name(self, source_data, name):
        source_data["name"] = name

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    def test_maximum_name_length(self, source_data):
        source_data["name"] = "A" * 150

        source = DataSourceCreate(**source_data)

        assert len(source.name) == 150

    def test_description_limit(self, source_data):
        source_data["description"] = "A" * 5000

        source = DataSourceCreate(**source_data)

        assert len(source.description) == 5000

    def test_oversized_description(self, source_data):
        source_data["description"] = "A" * 5001

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    @pytest.mark.parametrize(
        "configuration",
        [None, [], "invalid", 123],
    )
    def test_invalid_configuration(
        self, source_data, configuration
    ):
        source_data["configuration"] = configuration

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    def test_nested_configuration(self, source_data):
        source_data["configuration"] = {
            "headers": {
                "Authorization": "example-token",
            },
            "timeout": 30,
            "enabled": True,
            "fields": ["sales", "revenue"],
            "optional": None,
        }

        source = DataSourceCreate(**source_data)

        assert source.configuration == (
            source_data["configuration"]
        )

    def test_non_json_configuration(self, source_data):
        source_data["configuration"] = {
            "invalid": object(),
        }

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    @pytest.mark.parametrize(
        "value",
        [True, False],
    )
    def test_valid_active_status(
        self, source_data, value
    ):
        source_data["is_active"] = value

        source = DataSourceCreate(**source_data)

        assert source.is_active is value

    @pytest.mark.parametrize(
        "value",
        ["true", "false", 1, 0, None],
    )
    def test_invalid_active_status(
        self, source_data, value
    ):
        source_data["is_active"] = value

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    @pytest.mark.parametrize(
        "field",
        ["name", "source_type"],
    )
    def test_missing_required_field(
        self, source_data, field
    ):
        source_data.pop(field)

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("user_id", uuid.uuid4()),
            ("created_at", "2027-01-01T00:00:00Z"),
            ("updated_at", "2027-01-01T00:00:00Z"),
        ],
    )
    def test_server_controlled_fields(
        self, source_data, field, value
    ):
        source_data[field] = value

        with pytest.raises(ValidationError):
            DataSourceCreate(**source_data)

    def test_configuration_excluded_from_repr(
        self, source_data
    ):
        source = DataSourceCreate(**source_data)

        assert "example-secret-key" not in repr(source)

    def test_configuration_preserved_for_service(
        self, source_data
    ):
        source = DataSourceCreate(**source_data)

        assert source.model_dump()["configuration"] == (
            source_data["configuration"]
        )

    def test_configuration_default_isolation(self):
        first = DataSourceCreate(
            name="First",
            source_type="manual",
        )

        second = DataSourceCreate(
            name="Second",
            source_type="manual",
        )

        first.configuration["test"] = True

        assert second.configuration == {}


# ============================================================
# DataSource update tests
# ============================================================


class TestDataSourceUpdate:

    def test_name_update(self):
        update = DataSourceUpdate(name="Updated Source")

        assert update.model_dump(exclude_unset=True) == {
            "name": "Updated Source",
        }

    def test_configuration_update(self):
        update = DataSourceUpdate(
            configuration={"timeout": 60}
        )

        assert update.configuration == {"timeout": 60}

    def test_clear_description(self):
        update = DataSourceUpdate(description=None)

        assert update.model_dump(exclude_unset=True) == {
            "description": None,
        }

    def test_deactivate_source(self):
        update = DataSourceUpdate(is_active=False)

        assert update.is_active is False

    def test_multiple_fields(self):
        update = DataSourceUpdate(
            name="Updated",
            description="New description",
            is_active=False,
        )

        assert len(
            update.model_dump(exclude_unset=True)
        ) == 3

    @pytest.mark.parametrize(
        "data",
        [
            {},
            {"name": None},
            {"name": ""},
            {"name": "   "},
            {"configuration": None},
            {"configuration": []},
            {"is_active": None},
            {"is_active": "false"},
            {"source_type": "database"},
            {"user_id": uuid.uuid4()},
            {"id": uuid.uuid4()},
        ],
    )
    def test_invalid_updates(self, data):
        with pytest.raises(ValidationError):
            DataSourceUpdate(**data)


# ============================================================
# DataSource response tests
# ============================================================


@pytest.fixture
def orm_source():
    now = datetime.now(timezone.utc)

    return DataSource(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        name="Sales API",
        description="Sales data",
        source_type="rest_api",
        configuration={
            "api_key": "example-secret-key",
            "password": "example-password",
        },
        is_active=True,
        created_at=now,
        updated_at=now,
    )


class TestDataSourceResponse:

    def test_orm_serialization(self, orm_source):
        response = DataSourceResponse.model_validate(
            orm_source
        )

        assert response.id == orm_source.id
        assert response.user_id == orm_source.user_id
        assert response.name == orm_source.name

    def test_response_fields(self, orm_source):
        response = DataSourceResponse.model_validate(
            orm_source
        )

        assert set(response.model_dump()) == {
            "id",
            "user_id",
            "name",
            "description",
            "source_type",
            "is_active",
            "created_at",
            "updated_at",
        }

    def test_configuration_excluded(self, orm_source):
        response = DataSourceResponse.model_validate(
            orm_source
        )

        assert "configuration" not in response.model_dump()

    def test_sensitive_values_excluded(self, orm_source):
        response = DataSourceResponse.model_validate(
            orm_source
        )

        serialized = response.model_dump_json()

        assert "example-secret-key" not in serialized
        assert "example-password" not in serialized

    def test_timezone_aware_timestamps(self, orm_source):
        response = DataSourceResponse.model_validate(
            orm_source
        )

        assert response.created_at.utcoffset() is not None
        assert response.updated_at.utcoffset() is not None


# ============================================================
# Filtering tests
# ============================================================


class TestDataSourceFilter:

    def test_default_filters(self):
        filters = DataSourceFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "created_at"

    def test_combined_filters(self):
        filters = DataSourceFilter(
            search="Sales",
            source_type="rest_api",
            is_active=True,
            limit=50,
        )

        assert filters.search == "Sales"
        assert filters.is_active is True
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "field",
        [
            "name",
            "source_type",
            "is_active",
            "created_at",
            "updated_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = DataSourceFilter(sort_by=field)

        assert filters.sort_by == field

    @pytest.mark.parametrize(
        "data",
        [
            {"source_type": "unknown"},
            {"search": ""},
            {"search": "   "},
            {"search": "A" * 151},
            {"sort_by": "configuration"},
            {"sort_by": "password"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            DataSourceFilter(**data)


# ============================================================
# Pagination tests
# ============================================================


class TestDataSourceListResponse:

    def test_empty_response(self):
        response = DataSourceListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_populated_response(self, orm_source):
        source = DataSourceResponse.model_validate(
            orm_source
        )

        response = DataSourceListResponse(
            items=[source],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1
        assert response.items[0].id == orm_source.id
        assert response.pagination.total_pages == 1

        assert "example-secret-key" not in (
            response.model_dump_json()
        )
