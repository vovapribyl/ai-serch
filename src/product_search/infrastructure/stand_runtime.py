"""Validate supplied pins and ceilings. This grants no OS/ML permission by itself."""

from dataclasses import dataclass

from product_search.search.replenishment_contracts import ExecutionPackage
from product_search.search.stand_contracts import StandError


@dataclass(frozen=True)
class VerifiedRuntime:
    package: ExecutionPackage

    def __post_init__(self):
        if not isinstance(self.package, ExecutionPackage):
            raise StandError("STAND_NOT_READY")
        self.package.__post_init__()


def verify_runtime(package, expected_pins, ceilings):
    try:
        if not isinstance(package, ExecutionPackage):
            raise TypeError()
        package.__post_init__()
        for key in (
            "input_set_sha",
            "semantic_profile_sha",
            "code_sha",
            "model_sha",
            "runtime_sha",
            "claims_sha",
        ):
            if expected_pins[key] != getattr(package, key):
                raise ValueError()
        for key in (
            "max_source_bytes",
            "max_pixels",
            "max_regions",
            "max_wire_bytes",
            "max_vector_bytes",
            "max_admissions",
            "rss_ceiling_bytes",
            "mps_ceiling_bytes",
        ):
            cap = ceilings[key]
            if type(cap) is not int or cap <= 0 or getattr(package, key) > cap:
                raise ValueError()
        if (
            package.max_source_bytes > 20971520
            or package.max_pixels > 2359296
            or package.max_regions > 10
            or package.max_admissions != 1
        ):
            raise ValueError()
        return VerifiedRuntime(package)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise StandError("STAND_NOT_READY") from None
