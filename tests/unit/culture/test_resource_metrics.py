"""Controller-declared resource metrics: the manifest declaration and its compatibility."""

from __future__ import annotations

from typing import Any

import pytest
from culture_fakes import capabilities
from pydantic import ValidationError

from autonomous_lab.campaigns.culture_config import (
    CultureObjectiveConfig,
    objective_metric_problems,
)
from autonomous_lab.culture.models import CultureControllerCapabilities, ResourceMetric
from autonomous_lab.storage._serialization import jsonable

NITRATE = {"nitrate": ResourceMetric(metric="nitrate_mg", unit="milligram")}

# Hashes of the test manifests computed on main before resource_metrics existed
# (176cebc). Validation receipts bind this hash and resume compares it with the live
# manifest, so a manifest that does not use resource_metrics must keep it.
_PRE_CHANGE_SHA256 = {
    False: "141c4e4bab7792406ffcd9cff15e3760ad4ed0e660483eed76b56ea6bb10d248",
    True: "595cca357010a87a3010ccd43f739d365bac9603e1f893bcb8d7acec18c82aaf",
}


def _reload(stored: Any) -> CultureControllerCapabilities:
    return CultureControllerCapabilities.model_validate(stored, strict=False)


@pytest.mark.parametrize("ph", [False, True])
def test_a_manifest_without_resource_metrics_keeps_its_hash_and_shape(ph: bool) -> None:
    manifest = capabilities(ph=ph)
    assert manifest.sha256 == _PRE_CHANGE_SHA256[ph]
    assert "resource_metrics" not in manifest.model_dump(mode="json")
    # A manifest as stored with evidence (no such key) still loads.
    stored = jsonable(manifest)
    assert "resource_metrics" not in stored
    assert _reload(stored) == manifest


def test_the_standard_counters_keep_their_default_metrics() -> None:
    manifest = capabilities(ph=True)
    assert manifest.resource_metric_map() == {
        "co2": ("co2_g", "gram"),
        "energy": ("energy_kwh", "kilowatt_hour"),
    }
    assert manifest.metric_units() == {
        "final_od750": "dimensionless",
        "energy_kwh": "kilowatt_hour",
        "co2_g": "gram",
    }


def test_a_declared_resource_becomes_a_metric_and_round_trips() -> None:
    manifest = capabilities(
        ph=True, resources=frozenset({"energy", "co2", "nitrate"}), resource_metrics=NITRATE
    )
    assert manifest.resource_metric_map()["nitrate"] == ("nitrate_mg", "milligram")
    assert manifest.metric_units()["nitrate_mg"] == "milligram"
    dumped = manifest.model_dump(mode="json")
    assert dumped["resource_metrics"] == {"nitrate": {"metric": "nitrate_mg", "unit": "milligram"}}
    reloaded = _reload(jsonable(manifest))
    assert reloaded == manifest and reloaded.sha256 == manifest.sha256
    assert manifest.sha256 != capabilities(ph=True).sha256


def test_an_undeclared_counter_still_produces_no_metric() -> None:
    manifest = capabilities(resources=frozenset({"energy", "stirrer_hours"}))
    assert set(manifest.metric_units()) == {"final_od750", "energy_kwh"}


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"resource_metrics": NITRATE}, "not listed in resources"),
        (
            {
                "resources": frozenset({"energy", "nitrate"}),
                "resource_metrics": {"nitrate": {"metric": "final_od750", "unit": "milligram"}},
            },
            "cannot produce the 'final_od750'",
        ),
        (
            {
                "resources": frozenset({"energy", "power"}),
                "resource_metrics": {"power": {"metric": "energy_kwh", "unit": "kilowatt_hour"}},
            },
            "same metric",
        ),
        (
            {
                "resources": frozenset({"energy", "nitrate"}),
                "resource_metrics": {"nitrate": {"metric": "reagent_consumption", "unit": "gram"}},
            },
            "known metric with unit 'milligram'",
        ),
        (
            {
                "resources": frozenset({"energy", "nitrate"}),
                "resource_metrics": {"nitrate": {"metric": "Nitrate mg", "unit": "milligram"}},
            },
            "pattern",
        ),
        (
            {
                "resources": frozenset({"energy", "nitrate"}),
                "resource_metrics": {"nitrate": {"metric": "nitrate_mg", "unit": "not_a_unit"}},
            },
            "unknown or invalid unit",
        ),
    ],
)
def test_incoherent_resource_declarations_are_refused(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        capabilities(**overrides)


def _objective(*metrics: dict[str, str], **extra: Any) -> CultureObjectiveConfig:
    return CultureObjectiveConfig.model_validate({"metrics": list(metrics), **extra}, strict=False)


_OD = {"name": "final_od750", "direction": "maximize", "unit": "dimensionless"}
_NITRATE_MIN = {"name": "nitrate_mg", "direction": "minimize", "unit": "milligram"}


def test_objectives_are_checked_against_the_controllers_metrics() -> None:
    declared = capabilities(resources=frozenset({"energy", "nitrate"}), resource_metrics=NITRATE)
    objective = _objective(
        _OD,
        _NITRATE_MIN,
        performance_constraints=[
            {"metric": "energy_kwh", "operator": "lte", "threshold": 2, "unit": "kilowatt_hour"}
        ],
    )
    assert objective_metric_problems(objective, declared) == []

    (problem,) = objective_metric_problems(objective, capabilities())
    assert "'nitrate_mg' is not produced by controller 'ctrl-1'" in problem
    assert "resource_metrics" in problem

    in_grams = _objective(_OD, {**_NITRATE_MIN, "unit": "gram"})
    (problem,) = objective_metric_problems(in_grams, declared)
    assert "configured in 'gram'" in problem and "reports it in 'milligram'" in problem


@pytest.mark.parametrize(
    ("metric", "extra", "message"),
    [
        ({**_NITRATE_MIN, "direction": "maximize"}, {}, "does not support objective direction"),
        ({**_NITRATE_MIN, "name": "Nitrate-mg"}, {}, "nor a valid device resource metric name"),
        (
            _NITRATE_MIN,
            {
                "success_criteria": [
                    {"metric": "nitrate_mg", "operator": "gte", "threshold": 1, "unit": "milligram"}
                ]
            },
            "does not support constraint operator",
        ),
        ({"name": "energy_kwh", "direction": "minimize", "unit": "watt_hour"}, {}, "canonical"),
    ],
)
def test_device_metrics_are_minimised_or_capped_only(
    metric: dict[str, str], extra: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        _objective(_OD, metric, **extra)
