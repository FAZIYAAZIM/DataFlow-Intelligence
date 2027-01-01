
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from pydantic import ValidationError

from app.models import Anomaly

from app.schemas import (
    AnomalyCreate,
    AnomalyUpdate,
    AnomalyStatusUpdate,
    AnomalyResponse,
    AnomalyFilter,
    AnomalyListResponse,
    AnomalySeverity,
    AnomalyStatus,
    PaginationMeta,
)


# ============================================================
# Shared fixtures
# ============================================================


@pytest.fixture
def anomaly_data():
    return {
        "dataset_id": uuid.uuid4(),
        "data_record_id": uuid.uuid4(),
        "anomaly_type": "statistical_outlier",
        "algorithm": "isolation_forest",
        "anomaly_score": 0.85,
        "severity": "high",
        "title": "Unusual sales activity",
        "description": "Sales exceed expected range",
        "details": {
            "observed_value": 50000,
            "expected_value": 15000,
        },
    }


# ============================================================
# Anomaly creation tests
# ============================================================


class TestAnomalyCreate:

    def test_valid_creation(self, anomaly_data):
        anomaly = AnomalyCreate(**anomaly_data)

        assert anomaly.anomaly_score == 0.85
        assert anomaly.severity == AnomalySeverity.HIGH
        assert anomaly.algorithm == "isolation_forest"

    def test_optional_record_id(self, anomaly_data):
        anomaly_data.pop("data_record_id")

        anomaly = AnomalyCreate(**anomaly_data)

        assert anomaly.data_record_id is None

    def test_optional_description(self, anomaly_data):
        anomaly_data.pop("description")

        anomaly = AnomalyCreate(**anomaly_data)

        assert anomaly.description is None

    def test_default_details(self, anomaly_data):
        anomaly_data.pop("details")

        anomaly = AnomalyCreate(**anomaly_data)

        assert anomaly.details == {}

    @pytest.mark.parametrize(
        "score",
        [0.0, 0.1, 0.25, 0.5, 0.75, 0.99, 1.0],
    )
    def test_valid_scores(self, anomaly_data, score):
        anomaly_data["anomaly_score"] = score

        anomaly = AnomalyCreate(**anomaly_data)

        assert anomaly.anomaly_score == score

    @pytest.mark.parametrize(
        "score",
        [
            -0.01,
            -1.0,
            1.01,
            2.0,
            float("nan"),
            float("inf"),
            float("-inf"),
            None,
            "invalid",
        ],
    )
    def test_invalid_scores(self, anomaly_data, score):
        anomaly_data["anomaly_score"] = score

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "severity",
        ["low", "medium", "high", "critical"],
    )
    def test_valid_severities(self, anomaly_data, severity):
        anomaly_data["severity"] = severity

        anomaly = AnomalyCreate(**anomaly_data)

        assert anomaly.severity == AnomalySeverity(severity)

    @pytest.mark.parametrize(
        "severity",
        ["unknown", "HIGH", "", None, "urgent"],
    )
    def test_invalid_severities(
        self, anomaly_data, severity
    ):
        anomaly_data["severity"] = severity

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "field, maximum",
        [
            ("anomaly_type", 50),
            ("algorithm", 100),
            ("title", 200),
        ],
    )
    def test_maximum_string_lengths(
        self, anomaly_data, field, maximum
    ):
        anomaly_data[field] = "A" * maximum

        anomaly = AnomalyCreate(**anomaly_data)

        assert len(getattr(anomaly, field)) == maximum

    @pytest.mark.parametrize(
        "field, maximum",
        [
            ("anomaly_type", 50),
            ("algorithm", 100),
            ("title", 200),
        ],
    )
    def test_oversized_strings(
        self, anomaly_data, field, maximum
    ):
        anomaly_data[field] = "A" * (maximum + 1)

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "field",
        ["anomaly_type", "algorithm", "title"],
    )
    @pytest.mark.parametrize(
        "value",
        ["", "   ", None],
    )
    def test_invalid_required_strings(
        self, anomaly_data, field, value
    ):
        anomaly_data[field] = value

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "field",
        ["anomaly_type", "algorithm", "title"],
    )
    def test_whitespace_removed(self, anomaly_data, field):
        anomaly_data[field] = "  Example  "

        anomaly = AnomalyCreate(**anomaly_data)

        assert getattr(anomaly, field) == "Example"

    def test_maximum_description_length(self, anomaly_data):
        anomaly_data["description"] = "A" * 5000

        anomaly = AnomalyCreate(**anomaly_data)

        assert len(anomaly.description) == 5000

    def test_oversized_description(self, anomaly_data):
        anomaly_data["description"] = "A" * 5001

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "field",
        ["dataset_id", "data_record_id"],
    )
    @pytest.mark.parametrize(
        "value",
        ["invalid", "", 123],
    )
    def test_invalid_uuid(
        self, anomaly_data, field, value
    ):
        anomaly_data[field] = value

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "details",
        [None, [], "invalid", {"value": object()}],
    )
    def test_invalid_details(self, anomaly_data, details):
        anomaly_data["details"] = details

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "field",
        [
            "dataset_id",
            "anomaly_type",
            "algorithm",
            "anomaly_score",
            "severity",
            "title",
        ],
    )
    def test_missing_required_field(
        self, anomaly_data, field
    ):
        anomaly_data.pop(field)

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)

    @pytest.mark.parametrize(
        "field, value",
        [
            ("id", uuid.uuid4()),
            ("status", "resolved"),
            ("detected_at", "2027-01-01T00:00:00Z"),
            ("acknowledged_at", None),
            ("resolved_at", None),
            ("created_at", "2027-01-01T00:00:00Z"),
            ("updated_at", "2027-01-01T00:00:00Z"),
        ],
    )
    def test_server_controlled_fields(
        self, anomaly_data, field, value
    ):
        anomaly_data[field] = value

        with pytest.raises(ValidationError):
            AnomalyCreate(**anomaly_data)


# ============================================================
# Anomaly update tests
# ============================================================


class TestAnomalyUpdate:

    def test_title_update(self):
        update = AnomalyUpdate(title="Updated title")

        assert update.model_dump(exclude_unset=True) == {
            "title": "Updated title",
        }

    def test_description_update(self):
        update = AnomalyUpdate(
            description="Updated description"
        )

        assert update.description == "Updated description"

    def test_clear_description(self):
        update = AnomalyUpdate(description=None)

        assert update.model_dump(exclude_unset=True) == {
            "description": None,
        }

    def test_multiple_fields(self):
        update = AnomalyUpdate(
            title="Updated",
            description="New description",
        )

        assert len(update.model_dump(exclude_unset=True)) == 2

    @pytest.mark.parametrize(
        "data",
        [
            {},
            {"title": None},
            {"title": ""},
            {"title": "   "},
            {"title": "A" * 201},
            {"description": "A" * 5001},
            {"anomaly_score": 0.1},
            {"severity": "low"},
            {"status": "resolved"},
            {"algorithm": "other"},
            {"details": {}},
            {"dataset_id": uuid.uuid4()},
            {"data_record_id": uuid.uuid4()},
        ],
    )
    def test_invalid_updates(self, data):
        with pytest.raises(ValidationError):
            AnomalyUpdate(**data)


# ============================================================
# Status update tests
# ============================================================


class TestAnomalyStatusUpdate:

    @pytest.mark.parametrize(
        "status",
        ["acknowledged", "resolved", "dismissed"],
    )
    def test_valid_status_targets(self, status):
        update = AnomalyStatusUpdate(status=status)

        assert update.status == AnomalyStatus(status)

    @pytest.mark.parametrize(
        "status",
        ["open", "unknown", "", None, "RESOLVED"],
    )
    def test_invalid_status_targets(self, status):
        with pytest.raises(ValidationError):
            AnomalyStatusUpdate(status=status)

    def test_missing_status_rejected(self):
        with pytest.raises(ValidationError):
            AnomalyStatusUpdate()

    def test_extra_fields_rejected(self):
        with pytest.raises(ValidationError):
            AnomalyStatusUpdate(
                status="resolved",
                resolved_at="2027-01-01T00:00:00Z",
            )


# ============================================================
# ORM response fixture
# ============================================================


@pytest.fixture
def orm_anomaly():
    now = datetime.now(timezone.utc)

    return Anomaly(
        id=uuid.uuid4(),
        dataset_id=uuid.uuid4(),
        data_record_id=uuid.uuid4(),
        anomaly_type="statistical_outlier",
        algorithm="isolation_forest",
        anomaly_score=0.85,
        severity="high",
        title="Unusual sales activity",
        description="Unexpected sales value",
        details={"observed_value": 50000},
        status="open",
        detected_at=now,
        acknowledged_at=None,
        resolved_at=None,
        created_at=now,
        updated_at=now,
    )


# ============================================================
# Anomaly response tests
# ============================================================


class TestAnomalyResponse:

    def test_orm_serialization(self, orm_anomaly):
        response = AnomalyResponse.model_validate(
            orm_anomaly
        )

        assert response.id == orm_anomaly.id
        assert response.anomaly_score == 0.85
        assert response.status == AnomalyStatus.OPEN

    def test_response_fields(self, orm_anomaly):
        response = AnomalyResponse.model_validate(
            orm_anomaly
        )

        assert set(response.model_dump()) == {
            "id",
            "dataset_id",
            "data_record_id",
            "anomaly_type",
            "algorithm",
            "anomaly_score",
            "severity",
            "title",
            "description",
            "details",
            "status",
            "detected_at",
            "acknowledged_at",
            "resolved_at",
            "created_at",
            "updated_at",
        }

    @pytest.mark.parametrize(
        "status",
        ["open", "acknowledged", "resolved", "dismissed"],
    )
    def test_valid_statuses(self, orm_anomaly, status):
        orm_anomaly.status = status

        if status in {"acknowledged", "resolved"}:
            orm_anomaly.acknowledged_at = (
                orm_anomaly.detected_at
            )

        if status == "resolved":
            orm_anomaly.resolved_at = (
                orm_anomaly.detected_at
            )

        response = AnomalyResponse.model_validate(
            orm_anomaly
        )

        assert response.status == AnomalyStatus(status)

    def test_invalid_status(self, orm_anomaly):
        orm_anomaly.status = "unknown"

        with pytest.raises(ValidationError):
            AnomalyResponse.model_validate(orm_anomaly)

    def test_null_record_reference(self, orm_anomaly):
        orm_anomaly.data_record_id = None

        response = AnomalyResponse.model_validate(
            orm_anomaly
        )

        assert response.data_record_id is None

    @pytest.mark.parametrize(
        "score",
        [-0.1, 1.1, float("nan"), float("inf")],
    )
    def test_invalid_response_scores(
        self, orm_anomaly, score
    ):
        orm_anomaly.anomaly_score = score

        with pytest.raises(ValidationError):
            AnomalyResponse.model_validate(orm_anomaly)

    @pytest.mark.parametrize(
        "field",
        [
            "detected_at",
            "acknowledged_at",
            "resolved_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_naive_timestamps_rejected(
        self, orm_anomaly, field
    ):
        setattr(orm_anomaly, field, datetime(2027, 1, 1))

        with pytest.raises(ValidationError):
            AnomalyResponse.model_validate(orm_anomaly)


# ============================================================
# Anomaly filtering tests
# ============================================================


class TestAnomalyFilter:

    def test_default_filters(self):
        filters = AnomalyFilter()

        assert filters.limit == 20
        assert filters.offset == 0
        assert filters.sort_by == "detected_at"

    def test_combined_filters(self):
        filters = AnomalyFilter(
            severity="high",
            status="open",
            algorithm="isolation_forest",
            min_score=0.8,
            max_score=1.0,
            limit=50,
        )

        assert filters.severity == AnomalySeverity.HIGH
        assert filters.status == AnomalyStatus.OPEN
        assert filters.min_score == 0.8
        assert filters.limit == 50

    @pytest.mark.parametrize(
        "minimum, maximum",
        [
            (0.0, 1.0),
            (0.5, 0.5),
            (0.8, 1.0),
            (None, 0.9),
            (0.5, None),
        ],
    )
    def test_valid_score_ranges(self, minimum, maximum):
        filters = AnomalyFilter(
            min_score=minimum,
            max_score=maximum,
        )

        assert filters.min_score == minimum
        assert filters.max_score == maximum

    @pytest.mark.parametrize(
        "field",
        [
            "anomaly_score",
            "severity",
            "status",
            "detected_at",
            "created_at",
            "updated_at",
        ],
    )
    def test_allowed_sort_fields(self, field):
        filters = AnomalyFilter(sort_by=field)

        assert filters.sort_by == field

    def test_valid_date_range(self):
        now = datetime.now(timezone.utc)

        filters = AnomalyFilter(
            detected_from=now,
            detected_to=now + timedelta(days=1),
        )

        assert filters.detected_from == now

    def test_reversed_date_range(self):
        now = datetime.now(timezone.utc)

        with pytest.raises(ValidationError):
            AnomalyFilter(
                detected_from=now,
                detected_to=now - timedelta(days=1),
            )

    @pytest.mark.parametrize(
        "data",
        [
            {"dataset_id": "invalid"},
            {"data_record_id": "invalid"},
            {"severity": "unknown"},
            {"status": "unknown"},
            {"min_score": -0.1},
            {"max_score": 1.1},
            {"min_score": 0.9, "max_score": 0.2},
            {"min_score": float("nan")},
            {"max_score": float("inf")},
            {"search": ""},
            {"search": "   "},
            {"anomaly_type": "A" * 51},
            {"algorithm": "A" * 101},
            {"sort_by": "details"},
            {"sort_order": "invalid"},
            {"limit": 0},
            {"limit": 101},
            {"offset": -1},
            {"detected_from": "2027-01-01T00:00:00"},
        ],
    )
    def test_invalid_filters(self, data):
        with pytest.raises(ValidationError):
            AnomalyFilter(**data)


# ============================================================
# Pagination tests
# ============================================================


class TestAnomalyListResponse:

    def test_empty_response(self):
        response = AnomalyListResponse(
            items=[],
            pagination=PaginationMeta(
                total=0,
                limit=20,
                offset=0,
            ),
        )

        assert response.items == []
        assert response.pagination.total_pages == 0

    def test_populated_response(self, orm_anomaly):
        anomaly = AnomalyResponse.model_validate(
            orm_anomaly
        )

        response = AnomalyListResponse(
            items=[anomaly],
            pagination=PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        )

        assert len(response.items) == 1
        assert response.items[0].id == orm_anomaly.id
        assert response.pagination.total_pages == 1
