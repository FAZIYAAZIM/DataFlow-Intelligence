"""Cross-repository query contract integration tests."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import event

from app.repositories import (
    UserRepository,
    DataSourceRepository,
    DatasetRepository,
    DataRecordRepository,
    AnomalyRepository,
    WorkflowRepository,
    WorkflowExecutionRepository,
    PredictionRepository,
)


REPOSITORIES = (
    UserRepository,
    DataSourceRepository,
    DatasetRepository,
    DataRecordRepository,
    AnomalyRepository,
    WorkflowRepository,
    WorkflowExecutionRepository,
    PredictionRepository,
)


@pytest.fixture
def graph(db_session):
    """Create isolated data for two independent owners."""

    users = UserRepository(db_session)
    sources = DataSourceRepository(db_session)
    datasets = DatasetRepository(db_session)
    records = DataRecordRepository(db_session)
    anomalies = AnomalyRepository(db_session)
    workflows = WorkflowRepository(db_session)
    executions = WorkflowExecutionRepository(db_session)
    predictions = PredictionRepository(db_session)

    result = []

    for owner_index in range(2):

        user = users.create({
            "full_name": f"Owner {owner_index}",
            "email": f"{uuid4().hex}@example.com",
            "hashed_password": "test-only-hash",
        })

        source = sources.create({
            "user_id": user.id,
            "name": "Cross Repository Source",
            "source_type": "manual",
        })

        dataset = datasets.create_owned(
            user.id,
            source.id,
            {"name": "Cross Repository Dataset"},
        )

        record_items = []
        anomaly_items = []
        prediction_items = []

        for index in range(3):

            record = records.insert_owned(
                user.id,
                dataset.id,
                {
                    "payload": {"value": index},
                    "external_id": (
                        None if index == 1 else f"record-{index}"
                    ),
                },
            )

            record_items.append(record)

            anomaly_items.append(
                anomalies.create_owned(
                    user.id,
                    dataset.id,
                    {
                        "data_record_id": record.id,
                        "anomaly_type": "outlier",
                        "algorithm": "test",
                        "anomaly_score": 0.5,
                        "severity": "medium",
                        "title": f"Anomaly {index}",
                    },
                )
            )

            prediction_items.append(
                predictions.create_owned(
                    user.id,
                    dataset.id,
                    {
                        "prediction_type": "regression",
                        "target_field": "value",
                        "model_name": "Test Model",
                        "model_version": "1.0",
                        "algorithm": "test",
                    },
                )
            )

        workflow = workflows.create_owned(
            user.id,
            {"name": "Cross Repository Workflow"},
        )

        workflow = workflows.update_definition(
            workflow.id,
            user.id,
            {
                "nodes": [
                    {
                        "id": "start",
                        "type": "trigger",
                    }
                ],
                "edges": [],
            },
            expected_version=workflow.version,
        )

        workflow = workflows.activate(
            workflow.id,
            user.id,
            expected_version=workflow.version,
        )

        execution = executions.create_owned(
            user.id,
            workflow.id,
        )

        result.append({
            "user": user,
            "source": source,
            "dataset": dataset,
            "records": record_items,
            "anomalies": anomaly_items,
            "workflow": workflow,
            "execution": execution,
            "predictions": prediction_items,
        })

    return result


@pytest.mark.parametrize("repository_class", REPOSITORIES)
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_empty_page_contract(
    db_session, repository_class, direction
):
    repository = repository_class(db_session)

    page = repository.get_page(
        repository.model.id == uuid4(),
        sort_by="id",
        sort_order=direction,
    )

    assert page.items == []
    assert page.total == 0
    assert page.total_pages == 0
    assert not page.has_next
    assert not page.has_previous


@pytest.mark.parametrize("repository_class", REPOSITORIES)
def test_single_statement_contract(
    db_session, repository_class
):
    repository = repository_class(db_session)
    connection = db_session.connection()

    statements = []

    def capture(
        conn, cursor, statement,
        parameters, context, executemany
    ):
        statements.append(statement)

    event.listen(
        connection,
        "before_cursor_execute",
        capture,
    )

    try:
        page = repository.get_page(
            repository.model.id == uuid4()
        )
    finally:
        event.remove(
            connection,
            "before_cursor_execute",
            capture,
        )

    assert len(statements) == 1
    assert page.total == 0


@pytest.mark.parametrize("repository_class", REPOSITORIES)
@pytest.mark.parametrize(
    "field",
    [
        "hashed_password",
        "__dict__",
        "unknown_field",
        "id DESC",
        "id; SELECT 1",
    ],
)
def test_reject_unsafe_sort_fields(
    db_session, repository_class, field
):
    repository = repository_class(db_session)

    with pytest.raises(ValueError):
        repository.get_page(sort_by=field)


@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_nulls_last(db_session, graph, direction):
    repository = DataRecordRepository(db_session)
    owner = graph[0]["user"]

    page = repository.list_records(
        owner.id,
        sort_by="external_id",
        sort_order=direction,
    )

    assert page.total == 3
    assert page.items[-1].external_id is None

    values = [
        item.external_id
        for item in page.items[:-1]
    ]

    assert values == sorted(
        values,
        reverse=direction == "desc",
    )


@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_deterministic_tie_breaking(
    db_session, graph, direction
):
    repository = AnomalyRepository(db_session)
    owner = graph[0]["user"]

    page = repository.list_anomalies(
        owner.id,
        sort_by="anomaly_score",
        sort_order=direction,
    )

    assert page.total == 3

    identifiers = [
        item.id for item in page.items
    ]

    assert identifiers == sorted(identifiers)


@pytest.mark.parametrize(
    "repository_class,list_method,count_method,key",
    [
        (
            DataSourceRepository,
            "list_sources",
            "count_sources",
            "source",
        ),
        (
            DatasetRepository,
            "list_datasets",
            "count_datasets",
            "dataset",
        ),
        (
            DataRecordRepository,
            "list_records",
            "count_records",
            "records",
        ),
        (
            AnomalyRepository,
            "list_anomalies",
            "count_anomalies",
            "anomalies",
        ),
        (
            WorkflowRepository,
            "list_workflows",
            "count_workflows",
            "workflow",
        ),
        (
            WorkflowExecutionRepository,
            "list_executions",
            "count_executions",
            "execution",
        ),
        (
            PredictionRepository,
            "list_predictions",
            "count_predictions",
            "predictions",
        ),
    ],
)
def test_ownership_and_pagination(
    db_session,
    graph,
    repository_class,
    list_method,
    count_method,
    key,
):
    repository = repository_class(db_session)

    list_items = getattr(repository, list_method)
    count_items = getattr(repository, count_method)

    owner = graph[0]["user"]
    expected = graph[0][key]

    if not isinstance(expected, list):
        expected = [expected]

    expected_ids = sorted(
        item.id for item in expected
    )

    actual_ids = []

    for offset in range(len(expected)):

        page = list_items(
            owner.id,
            limit=1,
            offset=offset,
            sort_by="id",
            sort_order="asc",
        )

        assert page.total == len(expected)
        assert len(page.items) == 1

        actual_ids.append(page.items[0].id)

    assert actual_ids == expected_ids

    assert count_items(owner.id) == len(expected)

    empty = list_items(
        owner.id,
        offset=len(expected),
    )

    assert empty.items == []
    assert empty.total == len(expected)


def test_combined_anomaly_filters(db_session, graph):
    repository = AnomalyRepository(db_session)

    owner = graph[0]["user"]
    dataset = graph[0]["dataset"]

    filters = {
        "dataset_id": dataset.id,
        "severity": "medium",
        "status": "open",
        "min_score": 0.5,
        "max_score": 0.5,
        "algorithm": "test",
    }

    page = repository.list_anomalies(
        owner.id,
        limit=2,
        **filters,
    )

    assert page.total == 3
    assert len(page.items) == 2
    assert page.has_next

    assert repository.count_anomalies(
        owner.id, **filters
    ) == 3

    assert repository.get_statistics(
        owner.id, **filters
    )["total"] == 3


def test_combined_prediction_filters(db_session, graph):
    repository = PredictionRepository(db_session)

    owner = graph[0]["user"]
    dataset = graph[0]["dataset"]

    filters = {
        "dataset_id": dataset.id,
        "prediction_type": "regression",
        "status": "pending",
        "model_name": "Test Model",
        "model_version": "1.0",
        "target_field": "value",
    }

    page = repository.list_predictions(
        owner.id,
        limit=2,
        **filters,
    )

    assert page.total == 3
    assert len(page.items) == 2

    assert repository.count_predictions(
        owner.id, **filters
    ) == 3

    assert repository.get_statistics(
        owner.id, **filters
    )["total"] == 3


def test_foreign_dataset_filter(db_session, graph):
    owner = graph[0]["user"]
    foreign_dataset = graph[1]["dataset"]

    for repository, method in (
        (
            DataRecordRepository(db_session),
            "list_records",
        ),
        (
            AnomalyRepository(db_session),
            "list_anomalies",
        ),
        (
            PredictionRepository(db_session),
            "list_predictions",
        ),
    ):
        page = getattr(repository, method)(
            owner.id,
            dataset_id=foreign_dataset.id,
        )

        assert page.total == 0
        assert page.items == []
