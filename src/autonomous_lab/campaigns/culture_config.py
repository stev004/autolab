"""Campaign document for culture experiments (``experiment_type: culture``).

Kept separate from the assay ``CampaignConfig`` because the two share almost no
scientific design fields: an assay needs plate layout, standards and a simulator
model; a culture needs a reactor, a hold duration and a sampling schedule. What
they do share (campaign metadata, objectives, parameter space, optimiser) is
reused unchanged.

The trusted ``CulturePolicy`` lives in its own installation file and cannot be
overridden by this document.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from autonomous_lab.campaigns.config import (
    CampaignMetadata,
    ObjectiveConfig,
    OptimizationConfig,
    SensorConfig,
    check_constraint_metric,
    check_objective_metric,
    validate_grid_budget,
)
from autonomous_lab.culture.models import (
    IDENTIFIER_PATTERN,
    KNOWN_VARIABLE_UNITS,
    OD_METRIC,
    RESOURCE_METRICS,
    CultureControllerCapabilities,
    CultureDesign,
    CultureQCConfig,
)
from autonomous_lab.domain.base import DomainModel
from autonomous_lab.domain.enums import ConstraintOperator, ObjectiveDirection
from autonomous_lab.domain.metric_registry import METRIC_REGISTRY, MetricDefinition
from autonomous_lab.domain.parameters import ParameterSpace
from autonomous_lab.domain.quantities import QuantityValue

#: Metrics the culture analysis produces on any device with the standard counters
#: (``energy``, ``co2``). A controller may declare more through
#: ``CultureControllerCapabilities.resource_metrics``; see ``CultureObjectiveConfig``.
CULTURE_METRICS = frozenset({OD_METRIC, *(metric for metric, _unit in RESOURCE_METRICS.values())})
_VARIABLE_NAME = re.compile(IDENTIFIER_PATTERN)


def _device_metric(name: str, unit: str) -> MetricDefinition:
    """How a metric from a device consumption counter may be used: minimise, or cap."""

    if not _VARIABLE_NAME.match(name):
        raise ValueError(
            f"{name!r} is neither a culture metric {sorted(CULTURE_METRICS)} nor a valid "
            "device resource metric name"
        )
    return MetricDefinition(
        canonical_unit=unit,
        objective_directions=frozenset({ObjectiveDirection.MINIMIZE}),
        constraint_operators=frozenset({ConstraintOperator.LTE}),
    )


class CultureObjectiveConfig(ObjectiveConfig):
    """Objectives for a culture campaign: the culture metrics plus device-declared ones.

    A metric outside ``CULTURE_METRICS`` is accepted here provisionally as a
    resource metric the controller will declare (minimise or ``lte`` only, any
    unit). Whether the controller really declares it, in that unit, is checked
    against its live manifest before the campaign runs
    (``objective_metric_problems``). Same fields as ``ObjectiveConfig``, so the
    campaign document and its hash are unchanged.
    """

    def _check_metric_definitions(self) -> None:
        for metric in self.metrics:
            check_objective_metric(metric, _culture_definition(metric.name, metric.unit))
        for constraint in (*self.performance_constraints, *self.success_criteria):
            check_constraint_metric(
                constraint, _culture_definition(constraint.metric, constraint.unit)
            )


def _culture_definition(name: str, unit: str) -> MetricDefinition:
    if name in CULTURE_METRICS:
        return METRIC_REGISTRY[name]
    if name in METRIC_REGISTRY:
        raise ValueError(f"{name!r} is an assay metric; a culture does not produce it")
    return _device_metric(name, unit)


def objective_metric_problems(
    objective: ObjectiveConfig, manifest: CultureControllerCapabilities
) -> list[str]:
    """Objective metrics the controller does not produce, or produces in another unit."""

    produced = manifest.metric_units()
    problems: list[str] = []
    used = {metric.name: metric.unit for metric in objective.metrics}
    for constraint in (*objective.performance_constraints, *objective.success_criteria):
        used.setdefault(constraint.metric, constraint.unit)
    for name, unit in sorted(used.items()):
        if name not in produced:
            problems.append(
                f"metric {name!r} is not produced by controller {manifest.controller_id!r} "
                f"(it produces {sorted(produced)}; declare a resource metric in the "
                "controller's resource_metrics to add one)"
            )
        elif produced[name] != unit:
            problems.append(
                f"metric {name!r} is configured in {unit!r} but controller "
                f"{manifest.controller_id!r} reports it in {produced[name]!r}"
            )
    return problems


class ControllerConfig(DomainModel):
    """Which installed controller adapter drives the reactor, and its own settings."""

    adapter: str
    controller_id: str
    settings: dict[str, object] = Field(default_factory=dict)

    @field_validator("adapter", "controller_id")
    @classmethod
    def _nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("controller configuration values cannot be blank")
        return value.strip()


class CultureExecutionConfig(DomainModel):
    controller: ControllerConfig
    #: Omit when the controller has an integrated OD probe (it then supplies the sensor).
    sensor: SensorConfig | None = None
    #: ``simulated`` skips real waiting and is refused unless the controller is simulated.
    clock: Literal["wall", "simulated"] = "wall"
    #: What a cancelled run (Ctrl-C, shutdown) does. ``safe_state`` ends the hold;
    #: ``keep_holding`` leaves the device under its own local control so the next
    #: ``culture run`` resumes the culture where it left off.
    on_interrupt: Literal["safe_state", "keep_holding"] = "safe_state"

    @model_validator(mode="after")
    def _no_plate_fixture(self) -> CultureExecutionConfig:
        if self.sensor is not None and self.sensor.adapter == "mock_physical":
            raise ValueError("the plate-fixture mock sensor cannot sample a culture time series")
        return self


class CultureCampaignConfig(DomainModel):
    schema_version: Literal["1"]
    experiment_type: Literal["culture"]
    campaign: CampaignMetadata
    objective: CultureObjectiveConfig
    parameter_space: ParameterSpace
    culture_design: CultureDesign
    culture_qc: CultureQCConfig = CultureQCConfig()
    execution: CultureExecutionConfig
    optimization: OptimizationConfig

    @model_validator(mode="after")
    def _culture_semantics(self) -> CultureCampaignConfig:
        if self.optimization.startup_experiments > self.campaign.max_experiments:
            raise ValueError("startup_experiments cannot exceed campaign max_experiments")
        # Parameters ARE controlled-variable names; the device must declare each one
        # (checked when the campaign runs, against the live manifest).
        optimised = set(self.parameter_space.parameters)
        fixed = set(self.culture_design.fixed_setpoints)
        if not optimised:
            raise ValueError("a culture campaign must optimise at least one variable")
        if optimised & fixed:
            raise ValueError(f"variables are both optimised and fixed: {sorted(optimised & fixed)}")
        for name in optimised | fixed:
            if not _VARIABLE_NAME.match(name):
                raise ValueError(f"{name!r} is not a valid controlled-variable name")
            unit = KNOWN_VARIABLE_UNITS.get(name)
            if unit is None:
                continue
            # Fails for incompatible units (e.g. light given in degC).
            if name in optimised:
                parameter = self.parameter_space.parameters[name]
                QuantityValue(value=parameter.minimum, unit=parameter.unit).to(unit)
            else:
                self.culture_design.fixed_setpoints[name].to(unit)
        if self.culture_qc.checks_inoculum and not self.culture_design.inoculation_reading:
            raise ValueError(
                "culture_qc inoculum limits need culture_design.inoculation_reading: true"
            )
        validate_grid_budget(self.parameter_space, self.optimization, self.campaign.max_experiments)
        reactors = len(self.culture_design.reactor_ids)
        batch_size = self.optimization.batch_size
        if reactors % batch_size:
            raise ValueError(
                f"{reactors} reactors cannot be split into batch_size={batch_size} "
                "equal reactor groups"
            )
        minimum = self.culture_design.minimum_passing_replicates
        if minimum is not None and minimum > reactors // batch_size:
            raise ValueError(
                f"minimum_passing_replicates={minimum} exceeds the reactor group size "
                f"{reactors // batch_size}"
            )
        return self

    def reactor_groups(self) -> tuple[tuple[str, ...], ...]:
        """``reactor_ids`` split in order into ``batch_size`` equal groups."""

        return reactor_groups(self.culture_design.reactor_ids, self.optimization.batch_size)

    def group_design(self, slot: int) -> CultureDesign:
        """The design one batch slot runs: the same, on its own reactor group."""

        if self.optimization.batch_size == 1:
            return self.culture_design
        values = self.culture_design.model_dump()
        values["reactor_ids"] = self.reactor_groups()[slot]
        return CultureDesign.model_validate(values, strict=False)


def reactor_groups(reactor_ids: tuple[str, ...], batch_size: int) -> tuple[tuple[str, ...], ...]:
    size = len(reactor_ids) // batch_size
    return tuple(reactor_ids[index * size : (index + 1) * size] for index in range(batch_size))
