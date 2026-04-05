"""
Shared pytest fixtures.
"""
import pytest
from app.models.base_platform import BasePlatform, FormFactor, SocketType, OOBType
from app.models.component import Component, ComponentType


def make_platform(**kwargs) -> BasePlatform:
    defaults = dict(
        name="Dell PowerEdge R760",
        form_factor=FormFactor.U2,
        socket_type=SocketType.LGA4677,
        socket_count=2,
        dimm_slots=32,
        dimm_slots_per_channel=2,
        memory_channels_per_cpu=8,
        max_memory_speed=4800,
        storage_bays={"2.5_SAS": 8, "E1.S": 0, "E3.S": 4},
        pcie_slots=[
            {"slot_id": "1", "gen": 5, "width": "x16", "bifurcation": None},
            {"slot_id": "2", "gen": 5, "width": "x16", "bifurcation": "x8x8"},
            {"slot_id": "3", "gen": 4, "width": "x16", "bifurcation": None},
            {"slot_id": "4", "gen": 4, "width": "x8", "bifurcation": None},
        ],
        psu_slots=2,
        psu_redundancy=True,
        max_tdp_watts=3000,
        oob_type=OOBType.IDRAC,
        has_nvme_backplane=True,
        is_active=True,
    )
    defaults.update(kwargs)
    p = BasePlatform.__new__(BasePlatform)
    for k, v in defaults.items():
        setattr(p, k, v)
    return p


def make_component(ctype: str, sku: str, tdp: int = 0, **spec) -> Component:
    c = Component.__new__(Component)
    c.sku = sku
    c.model_name = sku
    c.manufacturer = "Test"
    c.component_type = ComponentType(ctype)
    c.tdp_watts = tdp
    c.interface_spec = spec
    c.form_factor = None
    c.is_active = True
    return c


@pytest.fixture
def platform():
    return make_platform()


@pytest.fixture
def dual_cpu():
    return [
        make_component("CPU", "XEONW9-1", tdp=250, socket="LGA4677", cores=32),
        make_component("CPU", "XEONW9-2", tdp=250, socket="LGA4677", cores=32),
    ]


@pytest.fixture
def single_cpu():
    return [make_component("CPU", "XEONW9-1", tdp=250, socket="LGA4677", cores=32)]


@pytest.fixture
def dimms_symmetric(platform):
    """16 x 64GB DDR5-4800 — perfect fill for 16-channel dual-socket platform"""
    return [
        make_component("RAM", f"DDR5-{i}", tdp=5, speed_mhz=4800, capacity_gb=64, type="DDR5")
        for i in range(16)
    ]
