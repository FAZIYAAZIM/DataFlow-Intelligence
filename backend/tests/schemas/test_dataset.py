
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import Dataset

from app.schemas import (
    DatasetCreate,
    DatasetUpdate,
    DatasetResponse,
    DatasetFilter,
    DatasetListResponse,
    PaginationMeta,
)


@pytest.fixture
def dataset_data():
    return {
        "data_source_id": uuid.uuid4(),
        "name": "Monthly Sales",
        "description": "Monthly sales observations",
        "schema_definition": {
            "fields": {
                "sales": "number",
                "month": "string",
            },
        },
        "metadata_info": {
            "department": "finance",
        },
    }


# ============================================================
# Dataset creation tests
# ============================================================


class TestDatasetCreate:

    def test_valid_creation(self, dataset_data):
        dataset = DatasetCreate(**dataset_data)

        assert dataset.name == "Monthly Sales"
        assert dataset.is_active is True

        assert dataset.data_source_id == (
            dataset_data["data_source_id"]
        )

    def test_default_values(self):
        dataset = DatasetCreate(
            data_source_id=uuid.uuid4(),
            name="Sales",
        )

        assert dataset.description is None
        assert dataset.schema_definition == {}
        assert dataset.metadata_info == {}
        assert dataset.is_active is True

    def test_name_whitespace_removed(self, dataset_data):
        dataset_data["name"] = "  Monthly Sales  "

        dataset = DatasetCreate(**dataset_data)

        assert dataset.name == "Monthly Sales"

    @pytest.mark.parametrize(
        "name",
        ["", " ", "   ", None, "A" * 151],
    )
    def test_invalid_name(self, dataset_data, name):
        dataset_data["name"] = name

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    def test_maximum_name_length(self, dataset_data):
        dataset_data["name"] = "A" * 150

        dataset = DatasetCreate(**dataset_data)

        assert len(dataset.name) == 150

    @pytest.mark.parametrize(
        "value",
        ["invalid", "", None, 123],
    )
    def test_invalid_source_id(
        self, dataset_data, value
    ):
        dataset_data["data_source_id"] = value

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    def test_uuid_string_conversion(self, dataset_data):
        source_id = dataset_data["data_source_id"]

        dataset_data["data_source_id"] = str(source_id)

        dataset = DatasetCreate(**dataset_data)

        assert dataset.data_source_id == source_id

    def test_schema_definition_preserved(
        self, dataset_data
    ):
        dataset = DatasetCreate(**dataset_data)

        assert dataset.schema_definition == (
            dataset_data["schema_definition"]
        )

    def test_metadata_preserved(self, dataset_data):
        dataset = DatasetCreate(**dataset_data)

        assert dataset.metadata_info == (
            dataset_data["metadata_info"]
        )

    @pytest.mark.parametrize(
        "field",
        ["schema_definition", "metadata_info"],
    )
    @pytest.mark.parametrize(
        "value",
        [None, [], "invalid", 123],
    )
    def test_invalid_json_objects(
        self, dataset_data, field, value
    ):
        dataset_data[field] = value

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    @pytest.mark.parametrize(
        "field",
        ["schema_definition", "metadata_info"],
    )
    def test_non_json_values(
        self, dataset_data, field
    ):
        dataset_data[field] = {
            "invalid": object(),
        }

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    def test_description_limit(self, dataset_data):
        dataset_data["description"] = "A" * 5000

        dataset = DatasetCreate(**dataset_data)

        assert len(dataset.description) == 5000

    def test_oversized_description(self, dataset_data):
        dataset_data["description"] = "A" * 5001

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    @pytest.mark.parametrize(
        "value",
        [True, False],
    )
    def test_valid_active_status(
        self, dataset_data, value
    ):
        dataset_data["is_active"] = value

        dataset = DatasetCreate(**dataset_data)

        assert dataset.is_active is value

    @pytest.mark.parametrize(
        "value",
        ["true", "false", 1, 0, None],
    )
    def test_invalid_active_status(
        self, dataset_data, value
    ):
        dataset_data["is_active"] = value

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    @pytest.mark.parametrize(
        "field",
        ["name", "data_source_id"],
    )
    def test_missing_required_field(
        self, dataset_data, field
    ):
        dataset_data.pop(field)

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("user_id", uuid.uuid4()),
            ("record_count", 1000),
            ("last_ingested_at", "2027-01-01T00:00:00Z"),
            ("created_at", "2027-01-01T00:00:00Z"),
            ("updated_at", "2027-01-01T00:00:00Z"),
        ],
    )
    def test_server_controlled_fields(
        self, dataset_data, field, value
    ):
        dataset_data[field] = value

        with pytest.raises(ValidationError):
            DatasetCreate(**dataset_data)

    def test_mutable_defaults_are_isolated(self):
        first = DatasetCreate(
            name="First",
            data_source_id=uuid.uuid4(),
        )

        second = DatasetCreate(
            name="Second",
            data_source_id=uuid.uuid4(),
        )

        first.schema_definition["test"] = True
        first.metadata_info["department"] = "finance"

        assert second.schema_definition == {}
        assert second.metadata_info == {}


# ============================================================
# Dataset update tests
# ============================================================


class TestDatasetUpdate:

    def test_name_update(self):
        update = DatasetUpdate(name="Updated Dataset")

        assert update.model_dump(exclude_unset=True) == {
            "name": "Updated Dataset",
        }

    def test_description_update(self):
        update = DatasetUpdate(
            description="Updated description"
        )

        assert update.description == "Updated description"

    def test_clear_description(self):
        update = DatasetUpdate(description=None)

        assert update.model_dump(exclude_unset=True) == {
            "description": None,
        }

    def test_schema_definition_update(self):
        update = DatasetUpdate(
            schema_definition={
                "fields": {"revenue": "number"},
            },
        )

        assert update.schema_definition["fields"] == {
            "revenue": "number",
        }

    def test_metadata_update(self):
        update = DatasetUpdate(
            metadata_info={"version": 2}
        )

        assert update.metadata_info == {"version": 2}

    def test_clear_metadata(self):
        update = DatasetUpdate(metadata_info={})

        assert update.model_dump(exclude_unset=True) == {
            "metadata_info": {},
        }

    def test_deactivate_dataset(self):
        update = DatasetUpdate(is_active=False)

        assert update.is_active is False

    def test_multiple_fields(self):
        update = DatasetUpdate(
            name="Updated",
            metadata_info={"version": 2},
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
            {"schema_definition": None},
            {"schema_definition": []},
            {"metadata_info": None},
            {"metadata_info": []},
            {"is_active": None},
            {"is_active": "false"},
            {"record_count": 100},
            {"data_source_id": uuid.uuid4()},
            {"last_ingested_at": None},
            {"id": uuid.uuid4()},
        ],
    )
    def test_invalid_updates(self, data):
        with pytest.raises(ValidationError):
            DatasetUpdate(**data)


# ============================================================
# Dataset response tests
# ============================================================


@pytest.fixture
def orm_dataset():
    now = datetime.now(timezone.utc)

    return Dataset(
        id=uuid.uuid4(),
        data_source_id=uuid.uuid4(),
        name="Monthly Sales",
        description="Sales data",
        schema_definition={
            "fields": {"sales": "number"},
        },
        metadata_info={"version": 1},
        record_count=150,
        is_active=True,
        last_ingested_at=now,
        created_at=now,
        updated_at=now,
    )


class TestDatasetResponse:

    def test_orm_serialization(self, orm_dataset):
        response = DatasetResponse.model_validate(
            orm_dataset
        )

        assert response.id == orm_dataset.id
        assert response.record_count == 150

    def test_response_fields(self, orm_dataset):
        response = DatasetResponse.model_validate(
            orm_dataset
        )

        assert set(response.model_dump()) == {
            "id",
            "data_source_id",
            "name",
            "description",
            "schema_definition",
            "metadata_info",
            "record_count",
            "is_active",
            "last_ingested_at",
            "created_at",
            "updated_at",
        }

    def test_schema_and_metadata_serialization(
        self, orm_dataset
    ):
        response = DatasetResponse.model_validate(
            orm_dataset
        )

        assert response.schema_definition == (
            orm_dataset.schema_definition
        )

        assert response.metadata_info == (
            orm_dataset.metadata_info
        )

    @pytest.mark.parametrize(
        "count",
        [0, 1, 100, 1000000],
    )
    def test_valid_record_count(
        self, orm_dataset, count
    ):
        orm_dataset.record_count = count

        response = DatasetResponse.model_validate(
            orm_dataset
        )

        assert response.record_count == count

    def test_negative_record_count(self, orm_dataset):
        orm_dataset.record_count = -1

        with pytest.raises(ValidationError):
            DatasetResponse.model_validate(orm_dataset)

    def test_null_last_ingested_at(self, orm_dataset):
        orm_dataset.last_ingested_at = None

        response = DatasetResponse.model_validate(
            orm_dataset
        )

        assert response.last_ingested_at is None

    def test_timezone_aware_ingestion_timestamp(
        self, orm_dataset
    ):
        response = DatasetResponse.model_validate(
            orm_dataset
        )

        assert (
            response.last_ingested_at.utcoffset()
            is not None
        )

    def test_naive_ingestion_timestamp_rejected(
        self, orm_dataset
    ):
        orm_dataset.last_ingested_at = datetime(
            2027, 1, 1
        )

        with pytest.raises(ValidationError):
            DatasetResponse.model_validate(orm_dataset)


# ============================================================
# Dataset filtering tests
# ============================================================


class TestDatasetFilter:

    def test_default_filters(self):
        filters = DatasetFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "created_at"

    def test_source_filter(self):
        source_id = uuid.uuid4()

        filters = DatasetFilter(
            data_source_id=source_id
        )

        assert filters.data_source_id == source_id

    def test_combined_filters(self):
        filters = DatasetFilter(
            search="Sales",
            is_active=True,
            min_record_count=100,
            max_record_count=1000,
            sort_by="record_count",
            limit=50,
        )

        assert filters.search == "Sales"
        assert filters.min_record_count == 100
        assert filters.max_record_count == 1000
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (0, 0),
            (0, 100),
            (100, 100),
            (100, 1000),
            (None, 100),
            (100, None),
        ],
    )
    def test_valid_record_count_ranges(
        self, minimum, maximum
    ):
        filters = DatasetFilter(
            min_record_count=minimum,
            max_record_count=maximum,
        )

        assert filters.min_record_count == minimum
        assert filters.max_record_count == maximum

    @pytest.mark.parametrize(
        "field",
        [
            "name",
            "record_count",
            "is_active",
            "last_ingested_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = DatasetFilter(sort_by=field)

        assert filters.sort_by == field

    @pytest.mark.parametrize(
        "data",
        [
            {"data_source_id": "invalid"},
            {"search": ""},
            {"search": "   "},
            {"search": "A" * 151},
            {"min_record_count": -1},
            {"max_record_count": -1},
            {
                "min_record_count": 1000,
                "max_record_count": 100,
            },
            {"sort_by": "metadata_info"},
            {"sort_by": "schema_definition"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            DatasetFilter(**data)


# ============================================================
# Pagination tests
# ============================================================


class TestDatasetListResponse:

    def test_empty_response(self):
        response = DatasetListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_populated_response(self, orm_dataset):
        dataset = DatasetResponse.model_validate(
            orm_dataset
        )

        response = DatasetListResponse(
            items=[dataset],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1
        assert response.items[0].record_count == 150
        assert response.pagination.total_pages == 1

    def test_pagination_metadata(self, orm_dataset):
        dataset = DatasetResponse.model_validate(
            orm_dataset
        )

        response = DatasetListResponse(
            items=[dataset],
            pagination=PaginationMeta(
                total=101,
                limit=20,
                offset=20,
            ),
        )

        assert response.pagination.total_pages == 6
        assert response.pagination.has_next is True
        assert response.pagination.has_previous is True
