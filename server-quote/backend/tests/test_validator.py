"""
Unit tests for ServerValidator.

Covers:
- CPU socket mismatch / count overflow / multi-socket model mismatch
- Memory topology: symmetric, asymmetric, mixed, overflow
- Power: overhead calculation, PSU capacity, chassis ceiling
- Storage controller: SAS without HBA, NVMe backplane, RAID CacheVault
- PCIe: slot overflow, GPU bandwidth degradation
- run_all integration
"""
import pytest
from app.core.validator import ServerValidator, ValidationIssue
from tests.conftest import make_platform, make_component


@pytest.fixture
def validator():
    return ServerValidator()


# ---------------------------------------------------------------------------
# CPU socket tests
# ---------------------------------------------------------------------------

class TestValidateCpuSocket:

    def test_no_cpu_returns_warning(self, validator, platform):
        issues = validator.validate_cpu_socket(platform, [])
        assert any(i.code == "NO_CPU_SELECTED" for i in issues)
        assert all(i.severity in ("WARNING", "INFO") for i in issues)

    def test_matching_socket_no_error(self, validator, platform, single_cpu):
        issues = validator.validate_cpu_socket(platform, single_cpu)
        errors = [i for i in issues if i.severity == "ERROR"]
        assert not errors

    def test_socket_mismatch_is_error(self, validator, platform):
        wrong_cpu = make_component("CPU", "EPYC-1", tdp=280, socket="SP5", cores=96)
        issues = validator.validate_cpu_socket(platform, [wrong_cpu])
        codes = [i.code for i in issues]
        assert "CPU_SOCKET_MISMATCH" in codes
        assert any(i.severity == "ERROR" for i in issues)

    def test_too_many_cpus_is_error(self, validator, platform):
        cpus = [
            make_component("CPU", f"CPU-{n}", tdp=250, socket="LGA4677", cores=32)
            for n in range(3)  # platform has 2 sockets
        ]
        issues = validator.validate_cpu_socket(platform, cpus)
        assert any(i.code == "CPU_COUNT_EXCEEDS_SOCKETS" for i in issues)

    def test_multi_cpu_mixed_model_is_error(self, validator, platform):
        cpus = [
            make_component("CPU", "CPU-A", tdp=250, socket="LGA4677", cores=32),
            make_component("CPU", "CPU-B", tdp=200, socket="LGA4677", cores=24),
        ]
        # Different model_names but same socket
        cpus[0].model_name = "Intel Xeon w9-6414U"
        cpus[1].model_name = "Intel Xeon w5-2445"
        issues = validator.validate_cpu_socket(platform, cpus)
        assert any(i.code == "CPU_MODEL_MISMATCH_MULTI_SOCKET" for i in issues)

    def test_single_cpu_in_dual_socket_platform_warning(self, validator, platform, single_cpu):
        issues = validator.validate_cpu_socket(platform, single_cpu)
        assert any(i.code == "SINGLE_CPU_IN_DUAL_SOCKET" for i in issues)
        assert all(i.severity in ("WARNING", "INFO") for i in issues)


# ---------------------------------------------------------------------------
# Memory topology tests
# ---------------------------------------------------------------------------

class TestValidateMemoryTopology:

    def test_no_memory_warning(self, validator, platform, single_cpu):
        issues, report = validator.validate_memory_topology(platform, single_cpu, [])
        assert any(i.code == "NO_MEMORY_SELECTED" for i in issues)

    def test_symmetric_fill_100pct(self, validator, platform, dual_cpu, dimms_symmetric):
        """16 DIMMs / 16 channels (2 CPU × 8 channels) = 100% efficiency"""
        issues, report = validator.validate_memory_topology(platform, dual_cpu, dimms_symmetric)
        assert report.efficiency_pct == 100.0
        assert not any(i.code == "ASYMMETRIC_MEMORY_FILL" for i in issues)

    def test_asymmetric_fill_warning(self, validator, platform, dual_cpu):
        """15 DIMMs is asymmetric for 16 channels"""
        dimms = [
            make_component("RAM", f"D{i}", tdp=5, speed_mhz=4800, capacity_gb=64)
            for i in range(15)
        ]
        issues, report = validator.validate_memory_topology(platform, dual_cpu, dimms)
        assert any(i.code == "ASYMMETRIC_MEMORY_FILL" for i in issues)

    def test_slot_overflow_error(self, validator, platform, dual_cpu):
        """Install more DIMMs than the platform has slots"""
        dimms = [
            make_component("RAM", f"D{i}", tdp=5, speed_mhz=4800, capacity_gb=64)
            for i in range(33)  # platform has 32 slots
        ]
        issues, report = validator.validate_memory_topology(platform, dual_cpu, dimms)
        assert any(i.code == "DIMM_SLOT_OVERFLOW" for i in issues)

    def test_speed_exceeds_platform_max_error(self, validator, platform, dual_cpu):
        dimms = [
            make_component("RAM", f"D{i}", tdp=5, speed_mhz=6400, capacity_gb=64)
            for i in range(16)
        ]
        issues, report = validator.validate_memory_topology(platform, dual_cpu, dimms)
        assert any(i.code == "DIMM_SPEED_EXCEEDS_PLATFORM_MAX" for i in issues)

    def test_mixed_capacity_warning(self, validator, platform, dual_cpu):
        dimms = (
            [make_component("RAM", f"D{i}-64", tdp=5, speed_mhz=4800, capacity_gb=64) for i in range(8)]
            + [make_component("RAM", f"D{i}-32", tdp=5, speed_mhz=4800, capacity_gb=32) for i in range(8)]
        )
        issues, report = validator.validate_memory_topology(platform, dual_cpu, dimms)
        assert any(i.code == "DIMM_CAPACITY_MIXED" for i in issues)

    def test_total_capacity_calculation(self, validator, platform, dual_cpu, dimms_symmetric):
        """16 × 64 GB = 1024 GB"""
        _, report = validator.validate_memory_topology(platform, dual_cpu, dimms_symmetric)
        assert report.total_capacity_gb == 1024

    def test_memory_report_populated(self, validator, platform, dual_cpu, dimms_symmetric):
        _, report = validator.validate_memory_topology(platform, dual_cpu, dimms_symmetric)
        assert report.total_channels == 16
        assert report.populated_slots == 16
        assert report.max_bandwidth_gbps > 0


# ---------------------------------------------------------------------------
# Power tests
# ---------------------------------------------------------------------------

class TestValidatePower:

    def test_within_limits_no_error(self, validator, platform):
        components = [
            make_component("CPU", "CPU-1", tdp=250),
            make_component("CPU", "CPU-2", tdp=250),
            make_component("RAM", "RAM-1", tdp=5),
        ]
        issues, audit = validator.validate_power(platform, components)
        assert not any(i.severity == "ERROR" for i in issues)

    def test_overhead_factor_applied(self, validator, platform):
        """Ensure required = total * 1.25"""
        components = [make_component("CPU", "CPU-1", tdp=800)]
        _, audit = validator.validate_power(platform, components)
        assert audit.required_with_overhead_watts == int(800 * 1.25)

    def test_chassis_ceiling_exceeded_error(self, validator):
        """Custom platform with small max_tdp"""
        small_platform = make_platform(max_tdp_watts=500)
        components = [
            make_component("CPU", "CPU-1", tdp=250),
            make_component("CPU", "CPU-2", tdp=250),
            make_component("GPU", "GPU-1", tdp=700),  # total = 1200, overhead = 1500
        ]
        issues, audit = validator.validate_power(small_platform, components)
        assert any(i.code == "THERMAL_CEILING_EXCEEDED" for i in issues)

    def test_psu_capacity_insufficient_error(self, validator, platform):
        """PSU rated at 1600W but required is higher"""
        components = [
            make_component("CPU", "CPU-1", tdp=350),
            make_component("CPU", "CPU-2", tdp=350),
            make_component("GPU", "GPU-1", tdp=700),
            make_component("GPU", "GPU-2", tdp=700),
            # total = 2100, overhead = 2625; PSU in N+1 mode → single PSU = 1600
            make_component("PSU", "PSU-1", tdp=0, rated_watts=1600),
            make_component("PSU", "PSU-2", tdp=0, rated_watts=1600),
        ]
        issues, audit = validator.validate_power(platform, components)
        assert any(i.code == "PSU_CAPACITY_INSUFFICIENT" for i in issues)

    def test_psu_headroom_calculated(self, validator):
        """PSU comfortably above requirement → positive headroom"""
        big_platform = make_platform(max_tdp_watts=5000, psu_redundancy=False)
        components = [
            make_component("CPU", "CPU-1", tdp=200),
            make_component("PSU", "PSU-1", tdp=0, rated_watts=2000),
        ]
        _, audit = validator.validate_power(big_platform, components)
        assert audit.headroom_pct is not None
        assert audit.headroom_pct > 0

    def test_no_psu_info_message(self, validator, platform):
        components = [make_component("CPU", "CPU-1", tdp=200)]
        issues, _ = validator.validate_power(platform, components)
        assert any(i.code == "NO_PSU_SELECTED" for i in issues)


# ---------------------------------------------------------------------------
# Storage controller tests
# ---------------------------------------------------------------------------

class TestValidateStorageController:

    def test_sas_without_controller_warning(self, validator, platform):
        disks = [make_component("DISK", "SAS-1", interface="SAS")]
        issues = validator.validate_storage_controller(platform, disks, [])
        assert any(i.code == "SAS_CONTROLLER_MISSING" for i in issues)

    def test_sas_with_controller_no_warning(self, validator, platform):
        disks = [make_component("DISK", "SAS-1", interface="SAS")]
        hba = make_component("RAID", "HBA-1", supported_interfaces=["SAS3", "SATA"])
        issues = validator.validate_storage_controller(platform, disks, [hba])
        assert not any(i.code == "SAS_CONTROLLER_MISSING" for i in issues)

    def test_nvme_no_backplane_info(self, validator):
        platform_no_nvme = make_platform(has_nvme_backplane=False)
        disks = [make_component("DISK", "NVME-1", interface="NVMe")]
        issues = validator.validate_storage_controller(platform_no_nvme, disks, [])
        assert any(i.code == "NVME_BACKPLANE_CONFIRMATION_REQUIRED" for i in issues)

    def test_nvme_with_backplane_no_info(self, validator, platform):
        disks = [make_component("DISK", "NVME-1", interface="NVMe")]
        issues = validator.validate_storage_controller(platform, disks, [])
        # platform.has_nvme_backplane = True → no backplane info needed
        assert not any(i.code == "NVME_BACKPLANE_CONFIRMATION_REQUIRED" for i in issues)

    def test_raid_without_cachevault_warning(self, validator, platform):
        disks = [make_component("DISK", "SAS-1", interface="SAS")]
        raid = make_component("RAID", "RAID-1", supported_interfaces=["SAS3"], has_cachevault=False)
        issues = validator.validate_storage_controller(platform, disks, [raid])
        assert any(i.code == "RAID_NO_CACHEVAULT" for i in issues)


# ---------------------------------------------------------------------------
# PCIe slot tests
# ---------------------------------------------------------------------------

class TestValidatePcieSlots:

    def test_no_cards_no_issues(self, validator, platform):
        issues = validator.validate_pcie_slots(platform, [])
        assert issues == []

    def test_too_many_cards_error(self, validator, platform):
        """Platform has 4 slots, add 5 cards"""
        cards = [
            make_component("GPU", f"GPU-{i}", pcie_gen=5, width="x16", vram_gb=80)
            for i in range(5)
        ]
        issues = validator.validate_pcie_slots(platform, cards)
        assert any(i.code == "PCIE_SLOT_OVERFLOW" for i in issues)

    def test_gpu_pcie_gen_downgrade_warning(self, validator, platform):
        """GPU needs Gen5 but platform max is Gen4"""
        platform_gen4 = make_platform(pcie_slots=[
            {"slot_id": "1", "gen": 4, "width": "x16", "bifurcation": None},
        ])
        gpu = make_component("GPU", "GPU-1", pcie_gen=5, width="x16", vram_gb=80, tdp=700)
        issues = validator.validate_pcie_slots(platform_gen4, [gpu])
        assert any(i.code == "PCIE_GEN_DOWNGRADE" for i in issues)


# ---------------------------------------------------------------------------
# run_all integration
# ---------------------------------------------------------------------------

class TestRunAll:

    def test_valid_config_no_errors(self, validator, platform, dual_cpu, dimms_symmetric):
        components_by_type = {
            "CPU": dual_cpu,
            "RAM": dimms_symmetric,
            "PSU": [
                make_component("PSU", "PSU-1", tdp=0, rated_watts=2400),
                make_component("PSU", "PSU-2", tdp=0, rated_watts=2400),
            ],
        }
        result = validator.run_all(platform, components_by_type)
        errors = [i for i in result.issues if i.severity == "ERROR"]
        assert not errors
        assert result.is_valid

    def test_socket_mismatch_makes_invalid(self, validator, platform):
        wrong_cpu = make_component("CPU", "EPYC-1", tdp=280, socket="SP5", cores=96)
        result = validator.run_all(platform, {"CPU": [wrong_cpu]})
        assert not result.is_valid

    def test_result_contains_both_audit_and_topology(self, validator, platform, dual_cpu, dimms_symmetric):
        result = validator.run_all(platform, {"CPU": dual_cpu, "RAM": dimms_symmetric})
        assert result.power_audit is not None
        assert result.memory_topology is not None
        assert result.memory_topology.total_capacity_gb == 1024
