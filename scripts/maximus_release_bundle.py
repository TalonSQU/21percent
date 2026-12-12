"""Offline equivalence gate for the first cloud MAXIMUS release.

No credentials or network. A matching digest does not prove that the module
is currently deployed: use the protected production readback independently.
"""
import argparse
from pathlib import Path
from maximus_deploy import Refuse, require
from maximus_stage import INITIAL_DIGEST
from maximus_live_stage import CANDIDATE_DIGEST
from maximus_version_safety import MAX_MODULE_BYTES, module_digest

# This is a deliberately bounded first-release acceptance contract.
# A later cloud update must have its own reviewed source/digest and provenance.
VERSIONS = frozenset({"0.1.99", "0.2.0"})


def verify_bundle(directory, version, *, expected=None):
    if version not in VERSIONS:
        return "NOT_FIRST_CLOUD_RELEASE"
    if expected is None:
        expected = INITIAL_DIGEST if version == '0.1.99' else CANDIDATE_DIGEST
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink(), "RELEASE_BUNDLE_DIRECTORY_REQUIRED")
    entries = [p for p in root.iterdir() if p.suffix in (".js", ".mjs")]
    require(len(entries) == 1 and entries[0].is_file() and not entries[0].is_symlink(),
            "RELEASE_BUNDLE_MODULE_SET_MISMATCH")
    with entries[0].open("rb") as stream:
        actual = module_digest(stream.read(MAX_MODULE_BYTES + 1))
    # The digest is public build evidence, not a credential. A changed
    # candidate is still refused until reviewed live rollout proves it.
    if actual != expected:
        print("MAXIMUS_UNDEPLOYED_CANDIDATE_SHA256", actual, flush=True)
    require(actual == expected, "RELEASE_BUNDLE_DIGEST_MISMATCH")
    # For 0.2.0 this proves only an exact reviewed candidate, never deployment.
    return "REVIEWED_CLOUD_MODULE_MATCH" if version == "0.1.99" else "REVIEWED_CANDIDATE_MODULE_MATCH"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-dir", required=True)
    args = parser.parse_args()
    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    result = verify_bundle(args.bundle_dir, version)
    print("MAXIMUS_RELEASE_BUNDLE", version, result, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Refuse as exc:
        # Fixed contract reasons only, never module content or credentials.
        print("MAXIMUS_RELEASE_BUNDLE_REFUSED", str(exc), flush=True)
        raise SystemExit(1) from None
    except Exception:
        print("MAXIMUS_RELEASE_BUNDLE_UNEXPECTED_ERROR", flush=True)
        raise SystemExit(1) from None
