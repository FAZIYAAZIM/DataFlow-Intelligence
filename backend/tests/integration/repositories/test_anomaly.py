"""Integration tests for AnomalyRepository."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.anomaly import Anomaly
from app.repositories import (
    AnomalyRepository,
    BaseRepository,
    DataRecordRepository,
    DataSourceRepository,
    DatasetRepository,
    PageResult,
    UserRepository,
)


@pytest.fixture
def repository(db_session):
    return AnomalyRepository(db_session)


@pytest.fixture
def owners(db_session):

    repository = UserRepository(db_session)

    return [
        repository.create({
            "full_name": f"Owner {index}",
            "email": f"{uuid4().hex}@example.com",
            "hashed_password": "test-only-hash",
        })
        for index in range(2)
    ]


@pytest.fixture
def datasets(db_session, owners):

    sources = DataSourceRepository(db_session)
    repository = DatasetRepository(db_session)

    results = []

    for owner in owners:

        source = sources.create({
            "user_id": owner.id,
            "name": "Test Source",
            "source_type": "manual",
            "configuration": {},
        })

        for index in range(2):

            results.append(
                repository.create_owned(
                    owner.id,
                    source.id,
                    {"name": f"Dataset {index}"},
                )
            )

    return results


def create_anomaly(
    repository,
    owner,
    dataset,
    **overrides,
):

    values = {
        "anomaly_type": "point",
        "algorithm": "z_score",
        "anomaly_score": 0.75,
        "severity": "high",
        "title": "Temperature anomaly",
        "description": "Unexpected sensor reading",
        "details": {},
    }

    values.update(overrides)

    return repository.create_owned(
        owner.id,
        dataset.id,
        values,
    )


@pytest.fixture
def anomalies(repository, owners, datasets):

    definitions = [
        (0, 0, "Alpha", "low", 0.1, "z_score"),
        (0, 0, "Beta", "medium", 0.3, "z_score"),
        (0, 1, "Gamma", "high", 0.6, "iqr"),
        (0, 1, "Delta", "critical", 0.9, "iqr"),
        (0, 1, "Epsilon", "high", 0.8, "z_score"),
        (1, 2, "Alpha", "critical", 1.0, "iqr"),
    ]

    results = []

    for owner, dataset, title, severity, score, algorithm in definitions:

        results.append(
            create_anomaly(
                repository,
                owners[owner],
                datasets[dataset],
                title=title,
                severity=severity,
                anomaly_score=score,
                algorithm=algorithm,
            )
        )

    repository.acknowledge(
        results[1].id,
        owners[0].id,
    )

    repository.resolve(
        results[2].id,
        owners[0].id,
    )

    repository.dismiss(
        results[3].id,
        owners[0].id,
    )

    return results


class TestArchitecture:

    def test_inheritance(self):
        assert issubclass(
            AnomalyRepository,
            BaseRepository,
        )

    def test_model(self, repository):
        assert repository.model is Anomaly

    def test_update_policy(self):
        assert AnomalyRepository.updatable_fields == {
            "title", "description"
        }

    def test_status_policy(self):
        assert AnomalyRepository.statuses == {
            "open", "acknowledged",
            "resolved", "dismissed",
        }

    def test_severity_policy(self):
        assert AnomalyRepository.severities == {
            "low", "medium", "high", "critical",
        }


class TestCreation:

    def test_create(self, repository, owners, datasets):

        result = create_anomaly(
            repository,
            owners[0],
            datasets[0],
        )

        assert result.status == "open"
        assert result.anomaly_score == 0.75
        assert result.acknowledged_at is None
        assert result.resolved_at is None
        assert result.detected_at is not None

    @pytest.mark.parametrize("severity", [
        "low", "medium", "high", "critical",
    ])
    def test_valid_severity(
        self, repository, owners, datasets, severity
    ):

        result = create_anomaly(
            repository,
            owners[0],
            datasets[0],
            severity=severity,
        )

        assert result.severity == severity

    @pytest.mark.parametrize("score", [
        0, 0.1, 0.5, 0.99, 1,
    ])
    def test_valid_score(
        self, repository, owners, datasets, score
    ):

        result = create_anomaly(
            repository,
            owners[0],
            datasets[0],
            anomaly_score=score,
        )

        assert result.anomaly_score == score

    @pytest.mark.parametrize("score", [
        -1, 1.01, True, False, None,
        "0.5", [], float("nan"),
        float("inf"), float("-inf"),
        10**1000,
    ])
    def test_invalid_score(
        self, repository, owners, datasets, score
    ):

        with pytest.raises(ValueError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                anomaly_score=score,
            )

    @pytest.mark.parametrize("severity", [
        "", "HIGH", "unknown", True, 123, None,
    ])
    def test_invalid_severity(
        self, repository, owners, datasets, severity
    ):

        with pytest.raises(ValueError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                severity=severity,
            )

    @pytest.mark.parametrize("field,maximum", [
        ("title", 200),
        ("algorithm", 100),
        ("anomaly_type", 50),
    ])
    @pytest.mark.parametrize("kind", [
        "empty", "whitespace", "null",
        "number", "oversized", "nul", "surrogate",
    ])
    def test_invalid_text(
        self, repository, owners, datasets,
        field, maximum, kind,
    ):

        values = {
            "empty": "",
            "whitespace": " ",
            "null": None,
            "number": 123,
            "oversized": "x" * (maximum + 1),
            "nul": "bad\x00text",
            "surrogate": "\ud800",
        }

        with pytest.raises(ValueError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                **{field: values[kind]},
            )

    @pytest.mark.parametrize("field", [
        "id", "dataset_id", "status",
        "acknowledged_at", "resolved_at",
        "detected_at", "created_at",
        "updated_at", "unknown_field",
    ])
    def test_protected_fields(
        self, repository, owners, datasets, field
    ):

        with pytest.raises(ValueError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                **{field: "forbidden"},
            )

    @pytest.mark.parametrize("details", [
        None, [], True, "invalid",
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": "bad\x00text"},
        {"value": "\ud800"},
        {123: "invalid"},
        {"value": object()},
    ])
    def test_invalid_details(
        self, repository, owners, datasets, details
    ):

        with pytest.raises(ValueError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                details=details,
            )

    def test_nested_details(
        self, repository, owners, datasets
    ):

        details = {
            "threshold": 3,
            "observations": [1, 2, 100],
            "metadata": {"sensor": "A"},
        }

        result = create_anomaly(
            repository,
            owners[0],
            datasets[0],
            details=details,
        )

        assert result.details == details


class TestRecordAssociation:

    def test_valid_record(
        self, repository, owners, datasets, db_session
    ):

        record = DataRecordRepository(
            db_session
        ).insert_owned(
            owners[0].id,
            datasets[0].id,
            {"payload": {"value": 100}},
        )

        anomaly = create_anomaly(
            repository,
            owners[0],
            datasets[0],
            data_record_id=record.id,
        )

        assert anomaly.data_record_id == record.id

        assert repository.count_anomalies(
            owners[0].id,
            data_record_id=record.id,
        ) == 1

    @pytest.mark.parametrize("index", [1, 2])
    def test_wrong_dataset_record(
        self, repository, owners, datasets,
        db_session, index,
    ):

        owner = owners[0] if index == 1 else owners[1]

        record = DataRecordRepository(
            db_session
        ).insert_owned(
            owner.id,
            datasets[index].id,
            {"payload": {}},
        )

        with pytest.raises(LookupError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                data_record_id=record.id,
            )

    def test_missing_record(
        self, repository, owners, datasets
    ):

        with pytest.raises(LookupError):

            create_anomaly(
                repository,
                owners[0],
                datasets[0],
                data_record_id=uuid4(),
            )

    def test_record_deletion_preserves_anomaly(
        self, repository, owners, datasets, db_session
    ):

        records = DataRecordRepository(db_session)

        record = records.insert_owned(
            owners[0].id,
            datasets[0].id,
            {"payload": {}},
        )

        anomaly = create_anomaly(
            repository,
            owners[0],
            datasets[0],
            data_record_id=record.id,
        )

        records.delete_owned(
            record.id,
            owners[0].id,
        )

        db_session.refresh(anomaly)

        assert anomaly.data_record_id is None
        assert anomaly.dataset_id == datasets[0].id


class TestOwnership:

    def test_owned_lookup(
        self, repository, owners, anomalies
    ):

        assert repository.get_owned_by_id(
            anomalies[0].id,
            owners[0].id,
        ) is anomalies[0]

    def test_cross_owner_lookup(
        self, repository, owners, anomalies
    ):

        assert repository.get_owned_by_id(
            anomalies[5].id,
            owners[0].id,
        ) is None

    def test_missing_lookup(
        self, repository, owners
    ):

        assert repository.get_owned_by_id(
            uuid4(),
            owners[0].id,
        ) is None

    @pytest.mark.parametrize(
        "index,expected",
        [(0, True), (4, True), (5, False)],
    )
    def test_exists(
        self, repository, owners, anomalies,
        index, expected,
    ):

        assert repository.anomaly_exists(
            anomalies[index].id,
            owners[0].id,
        ) is expected

    def test_cross_owner_creation(
        self, repository, owners, datasets
    ):

        with pytest.raises(LookupError):

            create_anomaly(
                repository,
                owners[0],
                datasets[2],
            )

    @pytest.mark.parametrize("owner", [
        None, "", True, 123, [],
    ])
    def test_invalid_owner(
        self, repository, owner
    ):

        with pytest.raises(ValueError):
            repository.list_anomalies(owner)


class TestFiltering:

    @pytest.mark.parametrize(
        "filters,expected",
        [
            ({}, 5),
            ({"severity": "low"}, 1),
            ({"severity": "medium"}, 1),
            ({"severity": "high"}, 2),
            ({"severity": "critical"}, 1),
            ({"status": "open"}, 2),
            ({"status": "acknowledged"}, 1),
            ({"status": "resolved"}, 1),
            ({"status": "dismissed"}, 1),
            ({"algorithm": "z_score"}, 3),
            ({"algorithm": "iqr"}, 2),
            ({"anomaly_type": "point"}, 5),
            ({"anomaly_type": "missing"}, 0),
            ({"min_score": 0.6}, 3),
            ({"max_score": 0.3}, 2),
            ({"min_score": 0.3, "max_score": 0.8}, 3),
            ({"min_score": 0.95}, 0),
            ({"severity": "high", "status": "open"}, 1),
            ({"search": "alpha"}, 1),
            ({"search": "sensor"}, 5),
        ],
    )
    def test_filters(
        self, repository, owners, anomalies,
        filters, expected,
    ):

        result = repository.list_anomalies(
            owners[0].id,
            **filters,
        )

        assert isinstance(result, PageResult)
        assert result.total == expected
        assert len(result.items) == expected
        assert anomalies[5] not in result.items

        assert repository.count_anomalies(
            owners[0].id,
            **filters,
        ) == expected

    @pytest.mark.parametrize(
        "index,expected",
        [(0, 2), (1, 3), (2, 0), (3, 0)],
    )
    def test_dataset_filter(
        self, repository, owners, datasets,
        anomalies, index, expected,
    ):

        assert repository.count_anomalies(
            owners[0].id,
            dataset_id=datasets[index].id,
        ) == expected

    @pytest.mark.parametrize("filters", [
        {"severity": "unknown"},
        {"status": "unknown"},
        {"min_score": -1},
        {"max_score": 2},
        {"min_score": True},
        {"max_score": float("nan")},
        {"min_score": 0.9, "max_score": 0.1},
        {"dataset_id": "invalid"},
        {"data_record_id": "invalid"},
        {"algorithm": ""},
        {"anomaly_type": ""},
        {"search": ""},
        {"detected_from": datetime(2027, 1, 1)},
        {"detected_to": "invalid"},
    ])
    def test_invalid_filters(
        self, repository, owners, filters
    ):

        with pytest.raises(ValueError):

            repository.list_anomalies(
                owners[0].id,
                **filters,
            )

    def test_detected_range(
        self, repository, owners, anomalies
    ):

        timestamps = [
            anomaly.detected_at
            for anomaly in anomalies[:5]
        ]

        result = repository.list_anomalies(
            owners[0].id,
            detected_from=min(timestamps),
            detected_to=max(timestamps),
        )

        assert result.total == 5

    def test_reversed_timestamp_range(
        self, repository, owners
    ):

        now = datetime.now(timezone.utc)

        with pytest.raises(ValueError):

            repository.list_anomalies(
                owners[0].id,
                detected_from=now,
                detected_to=now - timedelta(days=1),
            )


class TestSearch:

    @pytest.mark.parametrize(
        "search,expected",
        [
            ("alpha", 1),
            ("ALPHA", 1),
            ("  Alpha  ", 1),
            ("sensor", 5),
            ("missing", 0),
        ],
    )
    def test_search(
        self, repository, owners, anomalies,
        search, expected,
    ):

        assert repository.search_anomalies(
            owners[0].id,
            search,
        ).total == expected

    @pytest.mark.parametrize("search", [
        "", " ", None, True, [],
        "x" * 201, "bad\x00text", "\ud800",
    ])
    def test_invalid_search(
        self, repository, owners, search
    ):

        with pytest.raises(ValueError):

            repository.search_anomalies(
                owners[0].id,
                search,
            )

    @pytest.mark.parametrize("character", [
        "%", "_", "/",
    ])
    def test_literal_search(
        self, repository, owners, datasets, character
    ):

        target = create_anomaly(
            repository,
            owners[0],
            datasets[0],
            title=f"Sensor{character}Value",
        )

        create_anomaly(
            repository,
            owners[0],
            datasets[0],
            title="SensorXValue",
        )

        result = repository.search_anomalies(
            owners[0].id,
            f"Sensor{character}Value",
        )

        assert result.items == [target]


class TestSortingAndPagination:

    @pytest.mark.parametrize("field", [
        "id", "anomaly_score", "status",
        "detected_at", "created_at", "updated_at",
    ])
    @pytest.mark.parametrize("order", [
        "asc", "desc",
    ])
    def test_sorting(
        self, repository, owners, anomalies,
        field, order,
    ):

        result = repository.list_anomalies(
            owners[0].id,
            sort_by=field,
            sort_order=order,
        )

        values = [
            getattr(anomaly, field)
            for anomaly in result.items
        ]

        assert values == sorted(
            values,
            reverse=(order == "desc"),
        )

    @pytest.mark.parametrize(
        "order,expected",
        [
            (
                "asc",
                ["low", "medium", "high",
                 "high", "critical"],
            ),
            (
                "desc",
                ["critical", "high", "high",
                 "medium", "low"],
            ),
        ],
    )
    def test_severity_sort(
        self, repository, owners, anomalies,
        order, expected,
    ):

        result = repository.list_anomalies(
            owners[0].id,
            sort_by="severity",
            sort_order=order,
        )

        assert [
            anomaly.severity
            for anomaly in result.items
        ] == expected

    @pytest.mark.parametrize("field", [
        "details", "description",
        "dataset_id", "__dict__", "",
    ])
    def test_invalid_sort(
        self, repository, owners, field
    ):

        with pytest.raises(ValueError):

            repository.list_anomalies(
                owners[0].id,
                sort_by=field,
            )

    @pytest.mark.parametrize(
        "limit,offset,expected",
        [
            (2, 0, 2),
            (2, 2, 2),
            (2, 4, 1),
            (2, 5, 0),
            (100, 0, 5),
        ],
    )
    def test_pagination(
        self, repository, owners, anomalies,
        limit, offset, expected,
    ):

        result = repository.list_anomalies(
            owners[0].id,
            limit=limit,
            offset=offset,
        )

        assert result.total == 5
        assert len(result.items) == expected

    @pytest.mark.parametrize("options", [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"limit": True},
        {"sort_order": "ASC"},
        {"sort_by": "severity", "sort_order": "invalid"},
    ])
    def test_invalid_pagination(
        self, repository, owners, options
    ):

        with pytest.raises(ValueError):

            repository.list_anomalies(
                owners[0].id,
                **options,
            )


class TestStatistics:

    def test_statistics(
        self, repository, owners, anomalies
    ):

        result = repository.get_statistics(
            owners[0].id
        )

        assert result["total"] == 5
        assert result["average_score"] == pytest.approx(0.54)
        assert result["minimum_score"] == pytest.approx(0.1)
        assert result["maximum_score"] == pytest.approx(0.9)

        assert result["by_severity"] == {
            "low": 1,
            "medium": 1,
            "high": 2,
            "critical": 1,
        }

        assert result["by_status"] == {
            "open": 2,
            "acknowledged": 1,
            "resolved": 1,
            "dismissed": 1,
        }

    def test_empty_statistics(
        self, repository, owners
    ):

        result = repository.get_statistics(
            owners[0].id
        )

        assert result["total"] == 0
        assert result["average_score"] is None
        assert result["minimum_score"] is None
        assert result["maximum_score"] is None
        assert sum(result["by_severity"].values()) == 0
        assert sum(result["by_status"].values()) == 0

    def test_filtered_statistics(
        self, repository, owners, anomalies
    ):

        result = repository.get_statistics(
            owners[0].id,
            severity="high",
        )

        assert result["total"] == 2
        assert result["average_score"] == pytest.approx(0.7)
        assert result["by_severity"]["high"] == 2

    def test_second_owner_statistics(
        self, repository, owners, anomalies
    ):

        result = repository.get_statistics(
            owners[1].id
        )

        assert result["total"] == 1
        assert result["average_score"] == 1

    def test_cross_owner_dataset_statistics(
        self, repository, owners, datasets, anomalies
    ):

        result = repository.get_statistics(
            owners[0].id,
            dataset_id=datasets[2].id,
        )

        assert result["total"] == 0


class TestLifecycle:

    @pytest.mark.parametrize(
        "method,status",
        [
            ("acknowledge", "acknowledged"),
            ("resolve", "resolved"),
            ("dismiss", "dismissed"),
        ],
    )
    def test_open_transition(
        self, repository, owners, anomalies,
        method, status,
    ):

        result = getattr(repository, method)(
            anomalies[0].id,
            owners[0].id,
        )

        assert result.status == status

        if status == "acknowledged":
            assert result.acknowledged_at >= result.detected_at

        if status == "resolved":
            assert result.resolved_at >= result.detected_at

        if status == "dismissed":
            assert result.resolved_at is None

    @pytest.mark.parametrize(
        "method,status",
        [
            ("resolve", "resolved"),
            ("dismiss", "dismissed"),
        ],
    )
    def test_acknowledged_transition(
        self, repository, owners, anomalies,
        method, status,
    ):

        acknowledged_at = anomalies[1].acknowledged_at

        result = getattr(repository, method)(
            anomalies[1].id,
            owners[0].id,
        )

        assert result.status == status
        assert result.acknowledged_at == acknowledged_at

        if status == "resolved":
            assert result.resolved_at >= acknowledged_at

    @pytest.mark.parametrize("index,method", [
        (2, "acknowledge"),
        (2, "dismiss"),
        (3, "acknowledge"),
        (3, "resolve"),
    ])
    def test_terminal_transition_rejected(
        self, repository, owners, anomalies,
        index, method,
    ):

        original = anomalies[index].status

        with pytest.raises(ValueError):

            getattr(repository, method)(
                anomalies[index].id,
                owners[0].id,
            )

        assert anomalies[index].status == original

    @pytest.mark.parametrize("index,method", [
        (1, "acknowledge"),
        (2, "resolve"),
        (3, "dismiss"),
    ])
    def test_idempotent_transition(
        self, repository, owners, anomalies,
        index, method,
    ):

        anomaly = anomalies[index]

        original = (
            anomaly.status,
            anomaly.acknowledged_at,
            anomaly.resolved_at,
            anomaly.updated_at,
        )

        result = getattr(repository, method)(
            anomaly.id,
            owners[0].id,
        )

        assert (
            result.status,
            result.acknowledged_at,
            result.resolved_at,
            result.updated_at,
        ) == original

    @pytest.mark.parametrize("method", [
        "acknowledge", "resolve", "dismiss",
    ])
    def test_missing_transition(
        self, repository, owners, method
    ):

        with pytest.raises(LookupError):

            getattr(repository, method)(
                uuid4(),
                owners[0].id,
            )


class TestMutations:

    def test_update(
        self, repository, owners, anomalies
    ):

        result = repository.update_owned(
            anomalies[0].id,
            owners[0].id,
            {
                "title": "Updated anomaly",
                "description": None,
            },
        )

        assert result.title == "Updated anomaly"
        assert result.description is None

    @pytest.mark.parametrize("field", [
        "id", "dataset_id", "data_record_id",
        "anomaly_score", "anomaly_type", "algorithm",
        "severity", "status", "details",
        "detected_at", "acknowledged_at",
        "resolved_at", "created_at", "updated_at",
    ])
    def test_protected_update(
        self, repository, owners, anomalies, field
    ):

        with pytest.raises(ValueError):

            repository.update_owned(
                anomalies[0].id,
                owners[0].id,
                {field: "forbidden"},
            )

    @pytest.mark.parametrize("method,extra", [
        ("acknowledge", ()),
        ("resolve", ()),
        ("dismiss", ()),
        ("update_owned", ({"title": "Forbidden"},)),
        ("delete_owned", ()),
    ])
    def test_cross_owner_mutation(
        self, repository, owners, anomalies,
        method, extra,
    ):

        target = anomalies[5]

        with pytest.raises(LookupError):

            getattr(repository, method)(
                target.id,
                owners[0].id,
                *extra,
            )

        assert target.status == "open"
        assert target.title == "Alpha"

    def test_delete(
        self, repository, owners, anomalies
    ):

        anomaly_id = anomalies[0].id

        repository.delete_owned(
            anomaly_id,
            owners[0].id,
        )

        assert not repository.anomaly_exists(
            anomaly_id,
            owners[0].id,
        )


class TestTransactions:

    @pytest.mark.parametrize("method", [
        "acknowledge", "resolve", "dismiss",
    ])
    def test_transition_rollback(
        self, repository, owners, anomalies,
        db_session, method,
    ):

        target = anomalies[0]

        transaction = db_session.begin_nested()

        getattr(repository, method)(
            target.id,
            owners[0].id,
        )

        transaction.rollback()

        assert target.status == "open"
        assert target.acknowledged_at is None
        assert target.resolved_at is None

    def test_create_rollback(
        self, repository, owners, datasets, db_session
    ):

        transaction = db_session.begin_nested()

        result = create_anomaly(
            repository,
            owners[0],
            datasets[0],
        )

        anomaly_id = result.id

        transaction.rollback()

        assert not repository.anomaly_exists(
            anomaly_id,
            owners[0].id,
        )

    def test_delete_rollback(
        self, repository, owners, anomalies, db_session
    ):

        anomaly_id = anomalies[0].id

        transaction = db_session.begin_nested()

        repository.delete_owned(
            anomaly_id,
            owners[0].id,
        )

        transaction.rollback()

        assert repository.anomaly_exists(
            anomaly_id,
            owners[0].id,
        )

    @pytest.mark.parametrize("method,extra", [
        ("acknowledge", ()),
        ("resolve", ()),
        ("dismiss", ()),
        ("update_owned", ({"title": "Updated"},)),
        ("delete_owned", ()),
    ])
    def test_transaction_ownership(
        self, repository, owners, anomalies,
        db_session, method, extra,
    ):

        with (
            patch.object(db_session, "commit") as commit,
            patch.object(db_session, "rollback") as rollback,
        ):

            getattr(repository, method)(
                anomalies[0].id,
                owners[0].id,
                *extra,
            )

            commit.assert_not_called()
            rollback.assert_not_called()
