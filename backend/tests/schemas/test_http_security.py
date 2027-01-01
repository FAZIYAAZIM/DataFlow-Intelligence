
"""FastAPI HTTP response and query validation tests."""

from types import SimpleNamespace

import pytest

from fastapi import FastAPI, Query
from fastapi.testclient import TestClient

from app.schemas import (
    DataSourceFilter,
    DatasetFilter,
    DataRecordFilter,
    AnomalyFilter,
    WorkflowFilter,
    WorkflowExecutionFilter,
    PredictionFilter,
    PredictionResponse,
    PredictionDetailResponse,
)

from app.schemas.common import (
    PaginatedResponse,
    PaginationMeta,
)

from app.schemas.limits import MAX_INTEGER

from tests.schemas.test_response_security import (
    SECRET,
    RESPONSE_POLICIES,
    RESPONSE_SCHEMAS,
    make_response_data,
)


FILTER_SCHEMAS = [
    DataSourceFilter,
    DatasetFilter,
    DataRecordFilter,
    AnomalyFilter,
    WorkflowFilter,
    WorkflowExecutionFilter,
    PredictionFilter,
]


# ============================================================
# Isolated HTTP test application
# ============================================================


def create_response_app(schema):

    app = FastAPI(debug=False)

    def get_resource():

        data = make_response_data(schema)

        for field in RESPONSE_POLICIES[schema]:
            data[field] = SECRET

        return SimpleNamespace(**data)

    def get_resources():

        return {
            "items": [get_resource()],
            "pagination": PaginationMeta(
                total=1,
                limit=20,
                offset=0,
            ),
        }

    app.get(
        "/resource",
        response_model=schema,
    )(get_resource)

    app.get(
        "/resources",
        response_model=PaginatedResponse[schema],
    )(get_resources)

    return app


def create_filter_app(schema):

    app = FastAPI(debug=False)

    def get_filters(filters):

        return filters.model_dump(mode="json")

    get_filters.__annotations__["filters"] = schema

    get_filters.__defaults__ = (Query(),)

    app.get("/filters")(get_filters)

    return app


# ============================================================
# HTTP response security
# ============================================================


class TestHTTPResponseSecurity:

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_single_response_excludes_secrets(
        self,
        schema,
    ):

        app = create_response_app(schema)

        with TestClient(app) as client:
            response = client.get("/resource")

        assert response.status_code == 200

        data = response.json()

        assert set(data) == set(schema.model_fields)

        assert not (
            set(data)
            & RESPONSE_POLICIES[schema]
        )

        assert SECRET not in response.text

    @pytest.mark.parametrize(
        "schema",
        RESPONSE_SCHEMAS,
    )
    def test_paginated_response_excludes_secrets(
        self,
        schema,
    ):

        app = create_response_app(schema)

        with TestClient(app) as client:
            response = client.get("/resources")

        assert response.status_code == 200

        data = response.json()

        assert len(data["items"]) == 1

        item = data["items"][0]

        assert not (
            set(item)
            & RESPONSE_POLICIES[schema]
        )

        assert SECRET not in response.text

        assert data["pagination"]["total"] == 1
        assert data["pagination"]["total_pages"] == 1

    def test_prediction_detail_filtered_as_summary(self):

        app = FastAPI(debug=False)

        @app.get(
            "/prediction",
            response_model=PredictionResponse,
        )
        def get_prediction():

            return PredictionDetailResponse(
                **make_response_data(
                    PredictionResponse
                ),
                input_data={"secret": SECRET},
                prediction_result=None,
                actual_result=None,
                metrics={},
                model_parameters={},
                metadata_info={},
                error_message=None,
            )

        with TestClient(app) as client:
            response = client.get("/prediction")

        assert response.status_code == 200

        data = response.json()

        assert not (
            set(data)
            & RESPONSE_POLICIES[PredictionResponse]
        )

        assert SECRET not in response.text


# ============================================================
# HTTP pagination validation
# ============================================================


class TestHTTPPagination:

    @pytest.mark.parametrize(
        "schema",
        FILTER_SCHEMAS,
    )
    def test_default_pagination(self, schema):

        app = create_filter_app(schema)

        with TestClient(app) as client:
            response = client.get("/filters")

        assert response.status_code == 200

        data = response.json()

        assert data["limit"] == 20
        assert data["offset"] == 0

    @pytest.mark.parametrize(
        "schema",
        FILTER_SCHEMAS,
    )
    def test_valid_pagination(self, schema):

        app = create_filter_app(schema)

        with TestClient(app) as client:

            response = client.get(
                "/filters",
                params={
                    "limit": "50",
                    "offset": "100",
                },
            )

        assert response.status_code == 200

        data = response.json()

        assert data["limit"] == 50
        assert data["offset"] == 100

    @pytest.mark.parametrize(
        "schema",
        FILTER_SCHEMAS,
    )
    def test_maximum_offset(self, schema):

        app = create_filter_app(schema)

        with TestClient(app) as client:

            response = client.get(
                "/filters",
                params={"offset": str(MAX_INTEGER)},
            )

        assert response.status_code == 200

        assert (
            response.json()["offset"]
            == MAX_INTEGER
        )

    @pytest.mark.parametrize(
        "schema",
        FILTER_SCHEMAS,
    )
    @pytest.mark.parametrize(
        "params",
        [
            {"limit": "0"},
            {"limit": "101"},
            {"limit": "true"},
            {"limit": "20.0"},
            {"limit": "20.5"},
            {"offset": "-1"},
            {"offset": str(MAX_INTEGER + 1)},
            {"offset": "false"},
            {"offset": "100.0"},
            {"offset": "abc"},
        ],
    )
    def test_invalid_pagination(
        self,
        schema,
        params,
    ):

        app = create_filter_app(schema)

        with TestClient(app) as client:

            response = client.get(
                "/filters",
                params=params,
            )

        assert response.status_code == 422


# ============================================================
# HTTP sorting validation
# ============================================================


class TestHTTPSorting:

    @pytest.mark.parametrize(
        "schema",
        FILTER_SCHEMAS,
    )
    @pytest.mark.parametrize(
        "order",
        ["asc", "desc"],
    )
    def test_valid_sort_order(
        self,
        schema,
        order,
    ):

        app = create_filter_app(schema)

        with TestClient(app) as client:

            response = client.get(
                "/filters",
                params={"sort_order": order},
            )

        assert response.status_code == 200

        assert (
            response.json()["sort_order"]
            == order
        )

    @pytest.mark.parametrize(
        "schema",
        FILTER_SCHEMAS,
    )
    @pytest.mark.parametrize(
        "params",
        [
            {"sort_by": "hashed_password"},
            {"sort_by": "configuration"},
            {"sort_by": "unknown_field"},
            {"sort_by": "created_at desc"},
            {"sort_order": "ASC"},
            {"sort_order": "invalid"},
            {"unknown_parameter": "value"},
        ],
    )
    def test_invalid_sorting(
        self,
        schema,
        params,
    ):

        app = create_filter_app(schema)

        with TestClient(app) as client:

            response = client.get(
                "/filters",
                params=params,
            )

        assert response.status_code == 422
