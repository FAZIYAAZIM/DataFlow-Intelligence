
import uuid
from collections import deque
from enum import Enum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.schemas.json_types import (
    SafeJsonKey,
    SafeJsonValue,
    SafeJsonObject,
)

from app.schemas.limits import MAX_INTEGER

from pydantic import AfterValidator

from app.schemas.text_types import validate_database_text

from app.schemas.common import (
    PaginatedResponse,
    PaginationParams,
    RequestSchema,
    SortParams,
    TimestampSchema,
)


# ============================================================
# Reusable validation types
# ============================================================


WorkflowName = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=150,
    ), AfterValidator(validate_database_text)]


WorkflowDescription = Annotated[str, StringConstraints(
        strip_whitespace=True,
        max_length=5000,
    ), AfterValidator(validate_database_text)]


NodeIdentifier = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9_-]+$",
    ),
]


NodeType = Annotated[str, StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
    ), AfterValidator(validate_database_text)]


WorkflowConfiguration = SafeJsonObject


# ============================================================
# Workflow trigger types
# ============================================================


class WorkflowTriggerType(str, Enum):

    MANUAL = "manual"
    SCHEDULE = "schedule"
    DATA_INGESTED = "data_ingested"
    ANOMALY_DETECTED = "anomaly_detected"
    WEBHOOK = "webhook"


# ============================================================
# Workflow lifecycle
# ============================================================


class WorkflowStatus(str, Enum):

    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


# ============================================================
# Workflow graph node
# ============================================================


class WorkflowNode(RequestSchema):
    """
    Individual node in a workflow graph.

    Additional JSON-compatible fields support
    extensible node-specific configurations.
    """

    model_config = ConfigDict(extra="allow")

    __pydantic_extra__: dict[SafeJsonKey, SafeJsonValue] = Field(
        init=False,
    )

    id: NodeIdentifier

    type: NodeType


# ============================================================
# Workflow graph edge
# ============================================================


class WorkflowEdge(RequestSchema):
    """
    Directed connection between workflow nodes.
    """

    model_config = ConfigDict(extra="allow")

    __pydantic_extra__: dict[SafeJsonKey, SafeJsonValue] = Field(
        init=False,
    )

    source: NodeIdentifier

    target: NodeIdentifier

    condition: SafeJsonValue = None

    @model_validator(mode="after")
    def validate_connection(self) -> Self:

        if self.source == self.target:
            raise ValueError(
                "A node cannot connect to itself."
            )

        return self


# ============================================================
# Workflow graph definition
# ============================================================


class WorkflowDefinition(RequestSchema):
    """
    Directed acyclic graph representing a workflow.

    Empty definitions are allowed for draft workflows.
    """

    nodes: list[WorkflowNode] = Field(
        default_factory=list,
        max_length=200,
    )

    edges: list[WorkflowEdge] = Field(
        default_factory=list,
        max_length=1000,
    )

    @model_validator(mode="after")
    def validate_graph(self) -> Self:

        node_ids = [
            node.id for node in self.nodes
        ]

        # Reject duplicate node identifiers.

        if len(node_ids) != len(set(node_ids)):
            raise ValueError(
                "Workflow node IDs must be unique."
            )

        node_id_set = set(node_ids)

        adjacency = {
            node_id: []
            for node_id in node_ids
        }

        indegree = {
            node_id: 0
            for node_id in node_ids
        }

        connections = set()

        # Validate every graph connection.

        for edge in self.edges:

            if edge.source not in node_id_set:
                raise ValueError(
                    f"Unknown source node: {edge.source}"
                )

            if edge.target not in node_id_set:
                raise ValueError(
                    f"Unknown target node: {edge.target}"
                )

            connection = (
                edge.source,
                edge.target,
            )

            if connection in connections:
                raise ValueError(
                    "Duplicate workflow edge detected."
                )

            connections.add(connection)

            adjacency[edge.source].append(
                edge.target
            )

            indegree[edge.target] += 1

        # Kahn's algorithm for cycle detection.

        queue = deque(
            node_id
            for node_id in node_ids
            if indegree[node_id] == 0
        )

        visited_count = 0

        while queue:

            current = queue.popleft()

            visited_count += 1

            for target in adjacency[current]:

                indegree[target] -= 1

                if indegree[target] == 0:
                    queue.append(target)

        if visited_count != len(node_ids):
            raise ValueError(
                "Workflow graph contains a cycle."
            )

        return self


# ============================================================
# Base workflow schema
# ============================================================


class WorkflowBase(RequestSchema):

    name: WorkflowName

    description: WorkflowDescription | None = None

    trigger_type: WorkflowTriggerType = (
        WorkflowTriggerType.MANUAL
    )

    trigger_config: WorkflowConfiguration = Field(
        default_factory=dict,
        repr=False,
    )

    definition: WorkflowDefinition = Field(
        default_factory=WorkflowDefinition,
    )

    settings: WorkflowConfiguration = Field(
        default_factory=dict,
        repr=False,
    )

    max_retries: StrictInt = Field(
        default=3,
        ge=0,
        le=10,
    )

    timeout_seconds: StrictInt = Field(
        default=300,
        ge=1,
        le=86400,
    )


# ============================================================
# Workflow creation
# ============================================================


class WorkflowCreate(WorkflowBase):
    """
    Register a new workflow.

    Ownership, initial status and version are
    assigned by the service layer.
    """


# ============================================================
# Workflow update
# ============================================================


class WorkflowUpdate(RequestSchema):
    """
    Partial modification of workflow configuration.
    """

    name: WorkflowName | None = None

    description: WorkflowDescription | None = None

    trigger_type: WorkflowTriggerType | None = None

    trigger_config: WorkflowConfiguration | None = Field(
        default=None,
        repr=False,
    )

    definition: WorkflowDefinition | None = None

    settings: WorkflowConfiguration | None = Field(
        default=None,
        repr=False,
    )

    max_retries: StrictInt | None = Field(
        default=None,
        ge=0,
        le=10,
    )

    timeout_seconds: StrictInt | None = Field(
        default=None,
        ge=1,
        le=86400,
    )

    @model_validator(mode="after")
    def validate_update(self) -> Self:

        if not self.model_fields_set:
            raise ValueError(
                "At least one field must be provided."
            )

        for field_name in self.model_fields_set:

            if field_name == "description":
                continue

            if getattr(self, field_name) is None:
                raise ValueError(
                    f"{field_name} cannot be null."
                )

        return self


# ============================================================
# Workflow status update
# ============================================================


class WorkflowStatusUpdate(RequestSchema):
    """
    Request a workflow lifecycle transition.

    The service layer must validate the current
    state and execution readiness.
    """

    status: Literal[
        WorkflowStatus.ACTIVE,
        WorkflowStatus.PAUSED,
        WorkflowStatus.ARCHIVED,
    ]


# ============================================================
# Workflow response
# ============================================================


class WorkflowResponse(TimestampSchema):
    """
    Basic workflow representation.

    Configuration and graph contents are excluded
    because they may contain sensitive information.
    """

    id: uuid.UUID

    user_id: uuid.UUID

    name: str

    description: str | None

    trigger_type: WorkflowTriggerType

    status: WorkflowStatus

    version: int = Field(ge=1, le=MAX_INTEGER)

    max_retries: int = Field(
        ge=0,
        le=10,
    )

    timeout_seconds: int = Field(
        ge=1,
        le=86400,
    )

    last_executed_at: AwareDatetime | None


# ============================================================
# Workflow filtering
# ============================================================


class WorkflowFilter(PaginationParams, SortParams):

    search: WorkflowName | None = None

    trigger_type: WorkflowTriggerType | None = None

    status: WorkflowStatus | None = None

    min_version: int | None = Field(
        default=None,
        ge=1,
        le=MAX_INTEGER,
    )

    max_version: int | None = Field(
        default=None,
        ge=1,
        le=MAX_INTEGER,
    )

    sort_by: Literal[
        "name",
        "trigger_type",
        "status",
        "version",
        "last_executed_at",
        "created_at",
        "updated_at",
    ] = "created_at"

    @model_validator(mode="after")
    def validate_version_range(self) -> Self:

        if (
            self.min_version is not None
            and self.max_version is not None
            and self.min_version > self.max_version
        ):
            raise ValueError(
                "Minimum version cannot exceed "
                "maximum version."
            )

        return self


# ============================================================
# Paginated workflow response
# ============================================================


class WorkflowListResponse(
    PaginatedResponse[WorkflowResponse]
):
    """
    Paginated collection of workflows.
    """
