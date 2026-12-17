"""INT-111: the two-pass warning only for a self-lookup the load actually fills.

Venkat's hand test, Dec 17: the Load plan for his Account upsert said "Account.ParentId point
back into Account, so the load needs two passes" though his mapping has no ParentId. The
advisor took every createable self-lookup from the describe, mapped or not.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any, override

from dataloaderpp.application.advisor import AdvisorService
from dataloaderpp.core.advisor import Advice, Scenario, ScenarioObject, Section, advise
from dataloaderpp.core.models import Operation
from dataloaderpp.core.schema import FieldInfo, ObjectDescribe


def _field(name: str, refs: tuple[str, ...] = ()) -> FieldInfo:
    return FieldInfo(
        name=name,
        label=name,
        type="reference" if refs else "string",
        reference_to=refs,
        createable=True,
    )


ACCOUNT = ObjectDescribe(
    name="Account",
    label="Account",
    fields=(_field("Name"), _field("ParentId", ("Account",)), _field("BillingCity")),
)
SCENARIO = Scenario(
    objects=(ScenarioObject(name="Account", operation=Operation.UPSERT, records=100),)
)


def _two_pass(advice: Advice) -> list[str]:
    return [
        line.text
        for line in advice.lines
        if line.section is Section.ORDER and "two passes" in line.text
    ]


def test_an_unmapped_self_lookup_gives_no_two_pass_warning() -> None:
    advice = advise(
        SCENARIO, describes={"account": ACCOUNT}, loaded={"Account": {"Name", "BillingCity"}}
    )
    assert _two_pass(advice) == []


def test_a_mapped_self_lookup_still_warns() -> None:
    advice = advise(
        SCENARIO, describes={"account": ACCOUNT}, loaded={"Account": {"Name", "ParentId"}}
    )
    assert len(_two_pass(advice)) == 1
    assert "Account.ParentId" in _two_pass(advice)[0]


def test_the_loaded_fields_ignore_case() -> None:
    advice = advise(SCENARIO, describes={"account": ACCOUNT}, loaded={"account": {"parentid"}})
    assert len(_two_pass(advice)) == 1


def test_without_loaded_fields_every_self_lookup_counts_as_before() -> None:
    assert len(_two_pass(advise(SCENARIO, describes={"account": ACCOUNT}))) == 1


class _Reader:
    def describe(self, object_name: str) -> ObjectDescribe:
        assert object_name == "Account"
        return ACCOUNT


def test_the_service_passes_the_loaded_fields_on() -> None:
    service = AdvisorService(_Reader())
    assert _two_pass(service.advise(SCENARIO, loaded={"Account": {"Name"}})) == []
    assert len(_two_pass(service.advise(SCENARIO, loaded={"Account": {"ParentId"}}))) == 1


class SpyAdvisor(AdvisorService):
    """Records the loaded fields Quick Load's check passes."""

    def __init__(self) -> None:
        super().__init__()
        self.loaded: Mapping[str, Collection[str]] | None = None

    @override
    def advise(
        self, scenario: Scenario, *, loaded: Mapping[str, Collection[str]] | None = None, **kw: Any
    ) -> Advice:
        self.loaded = loaded
        return super().advise(scenario, loaded=loaded, **kw)


def test_quick_loads_check_passes_the_mapped_fields(tmp_path: Path) -> None:
    from dataloaderpp.application.routing import RoutingService
    from tests.unit._workbench import ACCOUNT as SALESFORCE_ACCOUNT
    from tests.unit.test_quick_load_service import NOW, QuickSetup

    setup = QuickSetup(tmp_path)
    try:
        chosen = setup.target()
        setup.quick.target(
            setup.ws, chosen, SALESFORCE_ACCOUNT, active_client=setup.cid, bound=setup.bound
        )
        table = setup.quick.import_file(setup.ws, setup.clean, active_client=setup.cid)
        mapping = setup.quick.suggest(
            setup.ws, table.id, chosen, SALESFORCE_ACCOUNT, active_client=setup.cid
        )
        saved = setup.quick.save_mapping(setup.ws, mapping, active_client=setup.cid)
        spy = SpyAdvisor()
        setup.quick.check(
            setup.ws,
            table.id,
            saved.mapping_id,
            SALESFORCE_ACCOUNT,
            RoutingService(None, clock=lambda: NOW),
            spy,
            active_client=setup.cid,
        )
        assert spy.loaded == {"Account": {field.target for field in mapping.fields}}
    finally:
        setup.close()
