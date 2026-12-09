"""Adapter-supplied replicate layout and the optional inoculation (t = 0) reading."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from culture_fakes import design, q
from pydantic import ValidationError

from autonomous_lab.campaigns.loader import load_culture_campaign
from autonomous_lab.culture.compiler import build_sampling_plan
from autonomous_lab.culture.controller import SetpointAcknowledgement
from autonomous_lab.culture.models import INOCULATION_MEASUREMENT_ID, CultureQCConfig
from autonomous_lab.provenance.hashing import canonical_sha256
from autonomous_lab.storage._serialization import jsonable

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _ack(**metadata: str | int | float | bool) -> SetpointAcknowledgement:
    return SetpointAcknowledgement(
        command_id=UUID(int=1),
        controller_id="c",
        reactor_id="r",
        accepted=True,
        applied={"temperature": q(30, "degree_Celsius")},
        acknowledged_at=datetime(2026, 1, 1, tzinfo=UTC),
        metadata=metadata,
    )


def _plan(**overrides: object) -> list[tuple[str, Decimal]]:
    plan = build_sampling_plan(design(**overrides), reactor_id="reactor-1", experiment_key="e")
    return [(point.expected_measurement_id, point.offset.value) for point in plan.points]


def test_artifacts_that_do_not_use_the_new_fields_keep_their_hashes() -> None:
    """Hashes computed on main before these fields existed (f557a24).

    Campaign config hashes, protocol and plan IDs, receipts and stored evidence all
    derive from these, so a campaign that does not opt in must not see a change.
    """

    shipped = load_culture_campaign(PROJECT_ROOT / "configs" / "culture-algae-sim.yaml")
    plan = build_sampling_plan(design(), reactor_id="reactor-1", experiment_key="e")
    assert canonical_sha256(shipped.config) == (
        "acc192463d8b9d4d2b255f8546ee6248b9ba7f4a58d90e4f64ec5f76558d077a"
    )
    assert canonical_sha256(design()) == (
        "d4c174f92c31421831a180ea2473b004c9d3d58d9e477f25196f781482d556e5"
    )
    assert canonical_sha256(plan) == (
        "71402c4d35c05a29d8aab6bb705e1bd62625056e9bf6faac014c883af45bcfa7"
    )
    assert canonical_sha256(CultureQCConfig()) == (
        "b367e537b73efa190bab0f61620c545e33cd9a0c451db82f06a0a1b931b81656"
    )
    assert canonical_sha256(_ack()) == (
        "64405426b6fee01acc1b57021ce8f2d7366cf4e09eea42b830d56fe5dbe88f11"
    )


def test_acknowledgement_metadata_is_kept_and_round_trips() -> None:
    ack = _ack(plate_id="P3", well="B7", row=2)
    stored = jsonable(ack)
    assert stored["metadata"] == {"plate_id": "P3", "row": 2, "well": "B7"}
    reloaded = SetpointAcknowledgement.model_validate(stored, strict=False)
    assert reloaded == ack and canonical_sha256(reloaded) == canonical_sha256(ack)
    assert "metadata" not in jsonable(_ack())
    with pytest.raises(ValidationError, match="keys cannot be blank"):
        _ack(**{" ": "x"})


def test_the_inoculation_reading_comes_first_at_t0_and_leaves_the_rest_alone() -> None:
    plain = _plan()
    with_t0 = _plan(inoculation_reading=True)
    assert with_t0[0] == (INOCULATION_MEASUREMENT_ID, Decimal(0))
    assert with_t0[1:] == plain
    assert plain[0][0] == "od-001"
    assert design(inoculation_reading=True).model_dump()["inoculation_reading"] is True
    assert "inoculation_reading" not in design().model_dump()


def test_inoculum_limits_must_be_ordered() -> None:
    with pytest.raises(ValidationError, match="must be below"):
        CultureQCConfig.model_validate(
            {"minimum_inoculum_od": 0.2, "maximum_inoculum_od": 0.1}, strict=False
        )
    one_sided = CultureQCConfig.model_validate({"maximum_inoculum_od": 0.2}, strict=False)
    assert one_sided.checks_inoculum
    assert "minimum_inoculum_od" not in one_sided.model_dump()
    assert not CultureQCConfig().checks_inoculum
