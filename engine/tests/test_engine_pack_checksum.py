"""The pack checksum and the verified reading. Verifies engine spec §4.4;
Kalends REQ-DE-098, 099.
"""

import subprocess
import sys

import pytest

from kalends_engine.pack import (
    PackError,
    checksum_of,
    checksum_of_text,
    load_pack,
    load_verified_pack,
)
from tests.test_engine_pack import YAML_PACK

PLACEHOLDER = 'checksum: "sha256:0"'


def sealed(text: str = YAML_PACK) -> str:
    return text.replace(PLACEHOLDER, f'checksum: "{checksum_of_text(text)}"')


def test_req_de_098_the_form_is_sha256_and_64_lower_case_hex():
    value = checksum_of_text(YAML_PACK)
    assert value.startswith("sha256:") and len(value) == 7 + 64
    assert value[7:] == value[7:].lower() and int(value[7:], 16) >= 0


def test_req_de_098_a_new_layout_of_the_same_pack_has_the_same_checksum():
    base = checksum_of_text(YAML_PACK)
    relaid = YAML_PACK.replace(
        "  name: test-pack\n  version", "  # moved\n  name:   'test-pack'\n  version"
    )
    assert relaid != YAML_PACK and checksum_of_text(relaid) == base
    # The checksum the manifest states is not part of what is summed.
    assert checksum_of_text(sealed()) == base
    assert checksum_of_text(YAML_PACK.replace('"sha256:0"', '"anything"')) == base


def test_req_de_098_a_change_of_content_changes_the_checksum():
    base = checksum_of_text(YAML_PACK)
    for old, new in (
        ("name: test-pack", "name: other-pack"),
        ("citation: synthetic, for tests", "citation: synthetic, for test"),
        ("comment: for the reader", "comment: for the writer"),
        ("reminder_offsets: [30, 7]", "reminder_offsets: [7, 30]"),
        ("published: 2026-10-17", "published: 2026-10-18"),
        ("extendable: false", "extendable: true"),
    ):
        assert old in YAML_PACK, old
        assert checksum_of_text(YAML_PACK.replace(old, new)) != base, old


def test_req_de_098_an_added_key_changes_it_and_a_value_never_held_is_refused():
    document = {"manifest": {"checksum": "x"}, "rules": []}
    base = checksum_of(document)
    assert checksum_of({**document, "rules": [], "extra": 1}) != base
    for bad in (1.5, object(), {1: "a"}):
        with pytest.raises(PackError, match="cannot be checksummed"):
            checksum_of({"manifest": {}, "rules": [bad]})
    with pytest.raises(PackError, match="expected a mapping"):
        checksum_of([])


def test_req_de_099_a_sealed_pack_reads_verified_and_to_the_same_pack():
    text = sealed()
    assert load_verified_pack(text) == load_pack(text)


def test_req_de_099_an_altered_pack_is_refused_with_both_checksums_before_it_is_built():
    text = sealed()
    stated = checksum_of_text(YAML_PACK)
    altered = text.replace("citation: synthetic, for tests", "citation: tampered")
    with pytest.raises(PackError, match="checksum mismatch") as refused:
        load_verified_pack(altered)
    assert stated in str(refused.value) and checksum_of_text(altered) in str(refused.value)
    # Altered so that it could not be built: refused for the alteration, not for what it broke.
    broken = text.replace("criticality: fatal", "criticality: nonsense")
    with pytest.raises(PackError, match="checksum mismatch"):
        load_verified_pack(broken)
    with pytest.raises(PackError, match="criticality"):
        load_pack(broken)


@pytest.mark.parametrize(
    "stated",
    ["sha256:0", "md5:" + "a" * 32, "sha256:" + "A" * 64, "sha256:" + "a" * 63, ""],
)
def test_req_de_099_a_checksum_of_another_form_is_refused_as_malformed(stated):
    text = YAML_PACK.replace('"sha256:0"', f'"{stated}"')
    with pytest.raises(PackError, match="is not 'sha256:'"):
        load_verified_pack(text)
    if stated:
        assert load_pack(text)  # the author's reading still reads an unsealed draft


def test_req_de_099_a_top_level_that_is_not_a_mapping_is_refused_as_such():
    with pytest.raises(PackError, match="pack: expected a mapping"):
        load_verified_pack("- a\n- b\n")


def test_req_de_098_a_date_with_a_time_of_day_is_refused():
    text = YAML_PACK.replace("rules:", "stamp: 2026-01-01 10:00:00\nrules:", 1)
    with pytest.raises(PackError, match="datetime cannot be checksummed"):
        checksum_of_text(text)


def test_req_de_099_the_command_prints_the_checksum_and_checks_a_sealed_file(tmp_path):
    draft, final = tmp_path / "draft.yaml", tmp_path / "final.yaml"
    draft.write_text(YAML_PACK)
    final.write_text(sealed())

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "kalends_engine.pack_checksum", *args],
            capture_output=True,
            text=True,
            check=False,
        )

    printed = run(str(draft))
    assert printed.returncode == 0 and printed.stdout.strip() == checksum_of_text(YAML_PACK)
    assert run(str(final), "--check").returncode == 0
    refused = run(str(draft), "--check")
    assert refused.returncode == 1 and "pack error" in refused.stdout
