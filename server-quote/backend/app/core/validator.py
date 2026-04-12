"""
ServerValidator — hardware compatibility and power validation engine.

All public methods return ValidationIssue lists; run_all() aggregates them into
a full ValidationResult.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from app.models.base_platform import BasePlatform
from app.models.component import Component, ComponentType


# ---------------------------------------------------------------------------
# Result data classes
# ---------------------------------------------------------------------------

@dataclass
class ValidationIssue:
    severity: Literal["ERROR", "WARNING", "INFO"]
    code: str
    message: str
    affected_components: list[str] = field(default_factory=list)  # SKU list
    suggestion: str | None = None


@dataclass
class PowerAudit:
    component_breakdown: list[dict]   # [{"sku": str, "tdp_watts": int}]
    total_tdp_watts: int
    required_with_overhead_watts: int  # total_tdp * 1.25
    psu_rated_watts: int | None
    headroom_pct: float | None         # (psu_rated - required) / psu_rated * 100


@dataclass
class MemoryTopologyReport:
    total_channels: int
    populated_slots: int
    max_bandwidth_gbps: float
    efficiency_pct: float              # 100 = perfectly symmetric fill
    total_capacity_gb: int
    dimm_speed_mhz: int | None


@dataclass
class ValidationResult:
    is_valid: bool                     # True iff no ERROR-level issues
    issues: list[ValidationIssue]
    power_audit: PowerAudit
    memory_topology: MemoryTopologyReport


# ---------------------------------------------------------------------------
# Helper: extract interface_spec value safely
# ---------------------------------------------------------------------------

def _spec(component: Component, key: str, default=None):
    return (component.interface_spec or {}).get(key, default)


# ---------------------------------------------------------------------------
# ServerValidator
# ---------------------------------------------------------------------------

class ServerValidator:

    # ------------------------------------------------------------------
    # 1. CPU socket compatibility
    # ------------------------------------------------------------------

    def validate_cpu_socket(
        self,
        platform: BasePlatform,
        cpus: list[Component],
    ) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        if not cpus:
            issues.append(ValidationIssue(
                severity="WARNING",
                code="NO_CPU_SELECTED",
                message="未选择 CPU，无法完成配置校验。",
                suggestion="请至少添加一颗 CPU。",
            ))
            return issues

        # Check socket match
        for cpu in cpus:
            cpu_socket = _spec(cpu, "socket")
            if cpu_socket and cpu_socket != platform.socket_type.value:
                issues.append(ValidationIssue(
                    severity="ERROR",
                    code="CPU_SOCKET_MISMATCH",
                    message=(
                        f"CPU {cpu.sku} 插槽类型 {cpu_socket} "
                        f"与平台 {platform.name} 所需插槽 {platform.socket_type.value} 不匹配。"
                    ),
                    affected_components=[cpu.sku],
                    suggestion=f"请选用 {platform.socket_type.value} 规格的 CPU。",
                ))

        # Check CPU count vs socket count
        if len(cpus) > platform.socket_count:
            issues.append(ValidationIssue(
                severity="ERROR",
                code="CPU_COUNT_EXCEEDS_SOCKETS",
                message=(
                    f"已选 {len(cpus)} 颗 CPU，但平台 {platform.name} "
                    f"仅有 {platform.socket_count} 个插槽。"
                ),
                affected_components=[c.sku for c in cpus],
                suggestion=f"最多选择 {platform.socket_count} 颗 CPU。",
            ))

        # Multi-CPU: all must be the same model (OEM requirement)
        if len(cpus) > 1:
            models = {c.model_name for c in cpus}
            if len(models) > 1:
                issues.append(ValidationIssue(
                    severity="ERROR",
                    code="CPU_MODEL_MISMATCH_MULTI_SOCKET",
                    message=(
                        f"多路配置中检测到不同 CPU 型号：{', '.join(models)}。"
                        " OEM 要求多路服务器所有 CPU 型号必须一致。"
                    ),
                    affected_components=[c.sku for c in cpus],
                    suggestion="请确保所有 CPU 使用相同型号。",
                ))

        # Warning: single CPU in dual-socket platform
        if len(cpus) == 1 and platform.socket_count == 2:
            issues.append(ValidationIssue(
                severity="WARNING",
                code="SINGLE_CPU_IN_DUAL_SOCKET",
                message=(
                    f"平台 {platform.name} 支持双路，当前仅配置单 CPU，"
                    "部分 PCIe 通道和内存插槽将不可用。"
                ),
                affected_components=[cpus[0].sku],
                suggestion="如需全部 PCIe/内存资源，请配置第二颗 CPU。",
            ))

        return issues

    # ------------------------------------------------------------------
    # 2. Memory topology
    # ------------------------------------------------------------------

    def validate_memory_topology(
        self,
        platform: BasePlatform,
        cpus: list[Component],
        dimms: list[Component],
    ) -> tuple[list[ValidationIssue], MemoryTopologyReport]:
        issues: list[ValidationIssue] = []
        cpu_count = len(cpus) if cpus else 1

        total_channels = cpu_count * platform.memory_channels_per_cpu
        populated_slots = len(dimms)

        # Default empty report
        report = MemoryTopologyReport(
            total_channels=total_channels,
            populated_slots=populated_slots,
            max_bandwidth_gbps=0.0,
            efficiency_pct=0.0,
            total_capacity_gb=0,
            dimm_speed_mhz=None,
        )

        if not dimms:
            issues.append(ValidationIssue(
                severity="WARNING",
                code="NO_MEMORY_SELECTED",
                message="未选择内存，服务器将无法运行。",
                suggestion="请至少添加一条内存。",
            ))
            return issues, report

        # Slot count check
        if populated_slots > platform.dimm_slots:
            issues.append(ValidationIssue(
                severity="ERROR",
                code="DIMM_SLOT_OVERFLOW",
                message=(
                    f"已选 {populated_slots} 条内存，"
                    f"超过平台 {platform.name} 的 {platform.dimm_slots} 个插槽上限。"
                ),
                affected_components=[d.sku for d in dimms],
                suggestion=f"最多可安装 {platform.dimm_slots} 条内存。",
            ))

        # DDR speed check
        for dimm in dimms:
            dimm_speed = _spec(dimm, "speed_mhz", 0)
            if dimm_speed and dimm_speed > platform.max_memory_speed:
                issues.append(ValidationIssue(
                    severity="ERROR",
                    code="DIMM_SPEED_EXCEEDS_PLATFORM_MAX",
                    message=(
                        f"内存 {dimm.sku} 速率 {dimm_speed} MHz 超过平台支持上限 "
                        f"{platform.max_memory_speed} MHz，将自动降频运行。"
                    ),
                    affected_components=[dimm.sku],
                    suggestion=f"请选用 ≤ {platform.max_memory_speed} MHz 的内存。",
                ))

        # Mixed population detection (capacity & speed)
        capacities = {_spec(d, "capacity_gb") for d in dimms if _spec(d, "capacity_gb")}
        speeds = {_spec(d, "speed_mhz") for d in dimms if _spec(d, "speed_mhz")}

        if len(capacities) > 1:
            issues.append(ValidationIssue(
                severity="WARNING",
                code="DIMM_CAPACITY_MIXED",
                message=f"检测到混用不同容量内存：{sorted(capacities)} GB。混用将降低内存带宽并可能影响稳定性。",
                affected_components=[d.sku for d in dimms],
                suggestion="建议使用相同容量的内存模组以获得最佳性能。",
            ))
        if len(speeds) > 1:
            issues.append(ValidationIssue(
                severity="WARNING",
                code="DIMM_SPEED_MIXED",
                message=f"检测到混用不同速率内存：{sorted(speeds)} MHz。整体将降至最低速率运行。",
                affected_components=[d.sku for d in dimms],
                suggestion="建议使用相同速率的内存模组。",
            ))

        # Symmetric fill check
        half_channels = total_channels // 2
        if total_channels > 0 and populated_slots % total_channels == 0:
            efficiency_pct = 100.0
        elif half_channels > 0 and populated_slots % half_channels == 0:
            efficiency_pct = 75.0
            issues.append(ValidationIssue(
                severity="WARNING",
                code="ASYMMETRIC_MEMORY_FILL",
                message=(
                    f"当前 {populated_slots} 条内存未按 {total_channels} 通道对称填充，"
                    "内存带宽未能充分发挥。"
                ),
                affected_components=[d.sku for d in dimms],
                suggestion=(
                    f"建议安装 {total_channels} 的倍数条内存（如 {total_channels}、"
                    f"{total_channels * 2} 条）以实现最优带宽。"
                ),
            ))
        else:
            efficiency_pct = 50.0
            issues.append(ValidationIssue(
                severity="WARNING",
                code="ASYMMETRIC_MEMORY_FILL",
                message=(
                    f"内存非对称填充（{populated_slots} 条 / {total_channels} 通道）"
                    "将显著降低内存带宽。"
                ),
                affected_components=[d.sku for d in dimms],
                suggestion=f"建议安装 {total_channels} 的倍数条内存。",
            ))

        # Compute totals
        total_capacity_gb = sum(
            _spec(d, "capacity_gb", 0) for d in dimms
        )
        effective_speed = min(speeds) if speeds else platform.max_memory_speed
        # Bandwidth estimate: channels × 2 transfers/cycle × speed(MT/s) × 8 bytes / 1000
        # speed_mhz is used as MT/s for DDR (effective rate is 2× clock for DDR)
        max_bandwidth_gbps = round(
            total_channels * 2 * effective_speed * 8 / 1_000_000 * 1000 / 8, 1
        )

        report = MemoryTopologyReport(
            total_channels=total_channels,
            populated_slots=populated_slots,
            max_bandwidth_gbps=max_bandwidth_gbps,
            efficiency_pct=efficiency_pct,
            total_capacity_gb=int(total_capacity_gb),
            dimm_speed_mhz=effective_speed if speeds else None,
        )
        return issues, report

    # ------------------------------------------------------------------
    # 3. Power audit
    # ------------------------------------------------------------------

    def validate_power(
        self,
        platform: BasePlatform,
        components: list[Component],
    ) -> tuple[list[ValidationIssue], PowerAudit]:
        issues: list[ValidationIssue] = []
        OVERHEAD_FACTOR = 1.25

        breakdown = [
            {"sku": c.sku, "tdp_watts": c.tdp_watts}
            for c in components if c.tdp_watts
        ]
        total_tdp = sum(c.tdp_watts for c in components if c.tdp_watts)
        required = int(total_tdp * OVERHEAD_FACTOR)

        # Chassis thermal ceiling
        if required > platform.max_tdp_watts:
            issues.append(ValidationIssue(
                severity="ERROR",
                code="THERMAL_CEILING_EXCEEDED",
                message=(
                    f"配置总功耗 {total_tdp}W × 1.25 冗余系数 = {required}W，"
                    f"超过平台 {platform.name} 散热上限 {platform.max_tdp_watts}W。"
                ),
                affected_components=[c.sku for c in components if c.tdp_watts],
                suggestion="请减少高功耗组件（GPU/CPU），或选用更大散热能力的平台。",
            ))

        # PSU validation
        psus = [c for c in components if c.component_type.value == "PSU"]
        psu_rated: int | None = None
        headroom_pct: float | None = None

        if psus:
            # Use the first PSU's rated watts (assumes identical PSUs in redundancy config)
            psu_rated = _spec(psus[0], "rated_watts", 0)

            if platform.psu_redundancy and len(psus) >= 2:
                # N+1 redundancy: capacity is limited to single PSU
                effective_capacity = psu_rated
            else:
                effective_capacity = psu_rated * len(psus)

            if effective_capacity and required > effective_capacity:
                issues.append(ValidationIssue(
                    severity="ERROR",
                    code="PSU_CAPACITY_INSUFFICIENT",
                    message=(
                        f"PSU 有效容量 {effective_capacity}W "
                        f"（{'N+1 冗余，单 PSU 容量' if platform.psu_redundancy else '总额定功率'}）"
                        f"低于所需 {required}W。"
                    ),
                    affected_components=[p.sku for p in psus],
                    suggestion="请升级至更高瓦数 PSU 或增加 PSU 数量（非冗余模式）。",
                ))

            if effective_capacity and effective_capacity > 0:
                headroom_pct = round(
                    (effective_capacity - required) / effective_capacity * 100, 1
                )
        else:
            # No PSU selected — just check against platform max_tdp
            if required <= platform.max_tdp_watts:
                issues.append(ValidationIssue(
                    severity="INFO",
                    code="NO_PSU_SELECTED",
                    message="未选择 PSU，将使用平台默认配置。",
                    suggestion="如需定制 PSU，请在配件中添加。",
                ))

        audit = PowerAudit(
            component_breakdown=breakdown,
            total_tdp_watts=total_tdp,
            required_with_overhead_watts=required,
            psu_rated_watts=psu_rated,
            headroom_pct=headroom_pct,
        )
        return issues, audit

    # ------------------------------------------------------------------
    # 4. Storage controller
    # ------------------------------------------------------------------

    def validate_storage_controller(
        self,
        platform: BasePlatform,
        disks: list[Component],
        controllers: list[Component],
    ) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        if not disks:
            return issues

        disk_interfaces = {_spec(d, "interface", "").upper() for d in disks}

        # SAS disk → need SAS HBA/RAID
        if "SAS" in disk_interfaces:
            sas_controllers = [
                c for c in controllers
                if any(
                    "SAS" in iface.upper()
                    for iface in _spec(c, "supported_interfaces", [])
                )
            ]
            if not sas_controllers:
                issues.append(ValidationIssue(
                    severity="WARNING",
                    code="SAS_CONTROLLER_MISSING",
                    message="检测到 SAS 硬盘，但未配置 SAS HBA/RAID 卡。",
                    affected_components=[d.sku for d in disks if _spec(d, "interface", "").upper() == "SAS"],
                    suggestion="建议添加 SAS HBA，如 Broadcom/LSI 9500-16i 或同等型号。",
                ))

        # NVMe disk → check native backplane
        if "NVME" in disk_interfaces:
            if not getattr(platform, "has_nvme_backplane", False):
                issues.append(ValidationIssue(
                    severity="INFO",
                    code="NVME_BACKPLANE_CONFIRMATION_REQUIRED",
                    message="检测到 NVMe 硬盘，请确认平台已配置 NVMe 热插拔背板及 SlimSAS x8 线缆。",
                    affected_components=[d.sku for d in disks if "NVME" in _spec(d, "interface", "").upper()],
                    suggestion="如平台无原生 NVMe 背板，需单独采购背板及 SlimSAS x8 转接线缆。",
                ))

        # RAID card without CacheVault protection
        raid_cards = [
            c for c in controllers
            if c.component_type.value == "RAID"
        ]
        for raid in raid_cards:
            if not _spec(raid, "has_cachevault", False):
                issues.append(ValidationIssue(
                    severity="WARNING",
                    code="RAID_NO_CACHEVAULT",
                    message=(
                        f"RAID 卡 {raid.sku} 未配置 CacheVault/超级电容保护，"
                        "断电时写缓存数据存在丢失风险。"
                    ),
                    affected_components=[raid.sku],
                    suggestion="建议添加对应型号的 CacheVault/FBWC 套件以保护写缓存。",
                ))

        return issues

    # ------------------------------------------------------------------
    # 5. PCIe slot topology
    # ------------------------------------------------------------------

    def validate_pcie_slots(
        self,
        platform: BasePlatform,
        add_in_cards: list[Component],
    ) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        if not add_in_cards:
            return issues

        # Compute demand from add-in cards
        # GPU → x16, NIC → x8 (or per spec), RAID → x8
        demand: list[dict] = []
        for card in add_in_cards:
            width = _spec(card, "width", "x8")
            demand.append({"sku": card.sku, "type": card.component_type.value, "width": width})

        # Available slots from platform
        available_slots = list(platform.pcie_slots or [])
        total_slots = len(available_slots)

        if len(demand) > total_slots:
            issues.append(ValidationIssue(
                severity="ERROR",
                code="PCIE_SLOT_OVERFLOW",
                message=(
                    f"所需 PCIe 插槽数 {len(demand)} 超过平台可用槽数 {total_slots}。"
                ),
                affected_components=[d["sku"] for d in demand],
                suggestion="请减少扩展卡数量或选用扩展槽更多的平台。",
            ))

        # Check for GPU bandwidth degradation (GPU needing x16 in x8 slot)
        gpu_cards = [c for c in add_in_cards if c.component_type.value == "GPU"]
        x8_slots_available = sum(
            1 for s in available_slots
            if s.get("width") == "x8"
            or (s.get("bifurcation") and "x8" in s.get("bifurcation", ""))
        )
        if gpu_cards and x8_slots_available >= len(gpu_cards):
            issues.append(ValidationIssue(
                severity="WARNING",
                code="GPU_BANDWIDTH_DEGRADATION",
                message=(
                    f"平台可用 x16 插槽不足，GPU 可能安装于 x8 插槽，"
                    "通讯带宽约降低 15%，NVLink 互联不受影响。"
                ),
                affected_components=[g.sku for g in gpu_cards],
                suggestion="确认目标插槽带宽是否满足 GPU 应用需求；必要时升级平台。",
            ))

        # Check PCIe gen compatibility
        for card in add_in_cards:
            card_gen = _spec(card, "pcie_gen")
            if not card_gen:
                continue
            max_platform_gen = max(
                (s.get("gen", 0) for s in available_slots), default=0
            )
            if max_platform_gen and card_gen > max_platform_gen:
                issues.append(ValidationIssue(
                    severity="WARNING",
                    code="PCIE_GEN_DOWNGRADE",
                    message=(
                        f"扩展卡 {card.sku} 需要 PCIe Gen{card_gen}，"
                        f"但平台最高支持 Gen{max_platform_gen}，将降速运行。"
                    ),
                    affected_components=[card.sku],
                    suggestion=f"如需 PCIe Gen{card_gen} 全速，请选用支持 Gen{card_gen} 的平台。",
                ))

        return issues

    # ------------------------------------------------------------------
    # 6. Aggregate all validations
    # ------------------------------------------------------------------

    def run_all(
        self,
        platform: BasePlatform,
        components_by_type: dict[str, list[Component]],
    ) -> ValidationResult:
        """
        components_by_type keys: CPU, RAM, DISK, GPU, NIC, RAID, PSU, OTHER
        """
        cpus = components_by_type.get("CPU", [])
        dimms = components_by_type.get("RAM", [])
        disks = components_by_type.get("DISK", [])
        gpus = components_by_type.get("GPU", [])
        nics = components_by_type.get("NIC", [])
        raids = components_by_type.get("RAID", [])
        psus = components_by_type.get("PSU", [])
        all_components = [
            c for comps in components_by_type.values() for c in comps
        ]
        add_in_cards = gpus + nics + raids

        all_issues: list[ValidationIssue] = []

        # CPU socket
        all_issues += self.validate_cpu_socket(platform, cpus)

        # Memory topology
        mem_issues, mem_report = self.validate_memory_topology(platform, cpus, dimms)
        all_issues += mem_issues

        # Power
        power_issues, power_audit = self.validate_power(platform, all_components)
        all_issues += power_issues

        # Storage controllers
        controllers = raids  # RAID cards and HBAs
        all_issues += self.validate_storage_controller(platform, disks, controllers)

        # PCIe topology
        all_issues += self.validate_pcie_slots(platform, add_in_cards)

        is_valid = not any(i.severity == "ERROR" for i in all_issues)

        return ValidationResult(
            is_valid=is_valid,
            issues=all_issues,
            power_audit=power_audit,
            memory_topology=mem_report,
        )
