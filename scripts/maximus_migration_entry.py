"""Protected U03 staging entry. No activation or Telegram writes."""
import argparse
import json
import os
from pathlib import Path
from maximus_deploy import require, Refuse
from maximus_migration_admission import admit
from maximus_migration_stage import (stage_migration_once, MIGRATION_DIGEST, MIGRATION_BYTES,
    ACCEPTED_BYTES, BASE_INVENTORY)
from maximus_live_stage import CANDIDATE_DIGEST
from maximus_version_safety import module_digest, version_id
from maximus_module_migration import evidence, bundle_measure
from maximus_live_entry import LiveStagingCloudflare
from maximus_snapshot_entry import read_path
from maximus_stage_transport import read_telegram_state
from maximus_activate import VERSIONS

FILES = {"accepted-module.bin": (CANDIDATE_DIGEST, ACCEPTED_BYTES),
         "migration-module.bin": (MIGRATION_DIGEST, MIGRATION_BYTES)}


def checked_bytes(path, digest, size):
    require(path.is_file() and not path.is_symlink(), "MIGRATION_MODULE_FILE_REQUIRED")
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    require(len(data) == size and module_digest(data) == digest, "MIGRATION_MODULE_BYTES_REQUIRED")
    return data


def prepare(target, old, new, repeat, output):
    result = evidence(target, old, new, repeat, expected_candidate=MIGRATION_DIGEST)
    require(result.get("accepted_module_bytes") == ACCEPTED_BYTES
            and result.get("candidate_module_bytes") == MIGRATION_BYTES,
            "MIGRATION_PREPARATION_SIZE_REQUIRED")
    values = {}
    for name, directory in (("accepted-module.bin", old), ("migration-module.bin", new)):
        digest, size = FILES[name]
        require(bundle_measure(directory) == (digest, size), "MIGRATION_PREPARATION_DIGEST_REQUIRED")
        module = next(p for p in Path(directory).iterdir() if p.suffix in (".js", ".mjs"))
        values[name] = checked_bytes(module, digest, size)
    root = Path(output)
    root.mkdir(exist_ok=False)
    for name, data in values.items():
        with (root / name).open("xb") as stream:
            stream.write(data)
    return read_pair(root)


def read_pair(directory):
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink() and {p.name for p in root.iterdir()} == set(FILES),
            "MIGRATION_ARTIFACT_SET_REQUIRED")
    return tuple(checked_bytes(root / name, digest, size) for name, (digest, size) in FILES.items())


class MigrationCloudflare(LiveStagingCloudflare):
    def __init__(self, account, token):
        super().__init__(account, token)
        self.target = None

    def read(self, path):
        if self.target is None or path != VERSIONS + self.target + "?include=modules":
            read_path(path)
        return super().read(path)

    def create_version(self, path, payload):
        # The superclass enforces one attempt, exact endpoint and deploy=false.
        response = super().create_version(path, payload)
        target = version_id(response["result"]["id"])
        require(target not in BASE_INVENTORY, "MIGRATION_STAGE_NOT_NEW")
        self.target = target
        return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--approved-gate", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--artifact")
    parser.add_argument("--target")
    parser.add_argument("--old-bundle")
    parser.add_argument("--new-bundle")
    parser.add_argument("--repeat-bundle")
    parser.add_argument("--output")
    args = parser.parse_args()
    preparation = (args.target, args.old_bundle, args.new_bundle, args.repeat_bundle, args.output)
    if args.prepare:
        require(all(preparation), "MIGRATION_PREPARATION_ARGUMENTS_REQUIRED")
        prepare(*preparation)
        print("MAXIMUS_MIGRATION_ARTIFACT_VERIFIED", flush=True)
        return
    require(not any(preparation), "MIGRATION_UNEXPECTED_ARGUMENTS")
    env = os.environ
    approval = lambda: admit(env, approved=True)
    if args.gate or args.approved_gate:
        admit(env, approved=args.approved_gate)
        print("MAXIMUS_MIGRATION_ADMISSION_PASS", flush=True)
        return
    approval()
    old, new = read_pair(args.artifact)
    cf = MigrationCloudflare(env.get("MAXIMUS_STAGE_ACCOUNT_ID", ""),
                            env.get("MAXIMUS_STAGE_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(env.get("MAXIMUS_STAGE_BOT_TOKEN", ""), cf.opener,
                                   registered_profile=True)
    result = stage_migration_once(cf.read, cf.create_version, telegram, approval, old, new)
    result["verified_main_sha"] = env["EXPECTED_SHA"]
    print("MAXIMUS_MIGRATION_STAGE_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never output exception details, upstream body, raw bindings or module.
        print("MAXIMUS_MIGRATION_STAGE_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "MIGRATION_STAGE_REVIEW_REQUIRED" else "ADMISSION_OR_PREPARATION_FAILED",
              flush=True)
        raise SystemExit(1) from None
