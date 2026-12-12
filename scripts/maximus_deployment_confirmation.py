"""Independent canonical deployment confirmation. No writes or retries."""
from maximus_deploy import require
from maximus_activate import DEPLOYMENTS
from maximus_stage_recovery import stamp
from maximus_version_safety import version_id


def latest_row(read):
    result = read(DEPLOYMENTS + "?per_page=1").get("result")
    require(isinstance(result, dict), "DEPLOYMENT_READBACK_REQUIRED")
    rows = result.get("deployments")
    require(isinstance(rows, list) and rows and isinstance(rows[0], dict),
            "DEPLOYMENT_READBACK_REQUIRED")
    return rows[0]


def identity(row):
    require(isinstance(row, dict), "DEPLOYMENT_READBACK_REQUIRED")
    return version_id(row.get("id")), stamp(row.get("created_on"))


def exact_traffic(row, target):
    require(isinstance(row, dict), "DEPLOYMENT_READBACK_REQUIRED")
    versions = row.get("versions")
    require(isinstance(versions, list) and len(versions) == 1
            and isinstance(versions[0], dict)
            and versions[0].get("version_id") == target
            and type(versions[0].get("percentage")) in (int, float)
            and versions[0]["percentage"] == 100, "DEPLOYMENT_TARGET_MISMATCH")


def previous_deployment(read, target, *, expected_version=None, expected_deployment=None):
    row = latest_row(read)
    identifier, created = identity(row)
    versions = row.get("versions")
    require(isinstance(versions, list) and len(versions) == 1
            and isinstance(versions[0], dict), "DEPLOYMENT_READBACK_REQUIRED")
    previous = version_id(versions[0].get("version_id"))
    exact_traffic(row, previous)
    require(previous != target, "DEPLOYMENT_TARGET_ALREADY_ACTIVE")
    require((expected_version is None or previous == expected_version)
            and (expected_deployment is None or identifier == expected_deployment),
            "DEPLOYMENT_PREVIOUS_CHANGED")
    return identifier, created


def confirm_deployment(read, identifier, target, previous):
    identifier, target = version_id(identifier), version_id(target)
    require(identifier != previous[0], "DEPLOYMENT_ID_NOT_NEW")
    def check(row):
        actual, created = identity(row)
        require(actual == identifier and created > previous[1]
                and row.get("source") == "api" and row.get("strategy") == "percentage",
                "DEPLOYMENT_CONFIRMATION_MISMATCH")
        exact_traffic(row, target)
        return actual, created
    first = check(latest_row(read))
    detail = check(read(DEPLOYMENTS + "/" + identifier).get("result"))
    require(first == detail == check(latest_row(read)), "DEPLOYMENT_CHANGED_DURING_CONFIRMATION")
    return identifier
