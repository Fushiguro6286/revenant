from pathlib import Path

from check_specs import check


def test_spec_ids_are_consistent() -> None:
    errors = check()
    assert not errors, "\n".join(errors)


def test_checker_flags_broken_specs(tmp_path: Path) -> None:
    (tmp_path / ".kiro/steering").mkdir(parents=True)
    (tmp_path / ".kiro/steering/guardrails.md").write_text("**GRD-1**\n", "utf-8")
    spec = tmp_path / ".kiro/specs/demo"
    spec.mkdir(parents=True)
    (spec / "requirements.md").write_text(
        "### Requirement DM-1: X\n1. **DM-1.1** WHEN x THE SYSTEM SHALL y\n"
        "2. **DM-2.2** the system does z\n",
        "utf-8",
    )
    (spec / "design.md").write_text(
        "### Property PROP-DM-1: P\n**Validates: Requirements DM-9.9**\n", "utf-8"
    )
    (spec / "tasks.md").write_text("- [ ] 1. T\n  - _Requirements: DM-1.1, GRD-1_\n", "utf-8")
    text = "\n".join(check(tmp_path))
    assert "DM-2.2 is under Requirement DM-1" in text
    assert "DM-2.2 is not EARS" in text
    assert "unknown req id DM-9.9" in text
    assert "PROP-DM-1 is not implemented by any task" in text
    assert "DM-2.2 is not covered" in text
