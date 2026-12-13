"""Stage 1 Test Coverage Fortification Suite.

Spec: specs/003-rust-core-architectural-refactor/spec.md (FR-001)
"""

from __future__ import annotations

import pytest

from alos.core.config import ALOSConfig


def test_alos_config_to_dict() -> None:
    """Test ALOSConfig serialization to dict."""
    config = ALOSConfig(mock_mode=True)
    cfg_dict = config.to_dict()
    assert isinstance(cfg_dict, dict)
    assert cfg_dict["mock_mode"] is True


def test_cli_main_help_output(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test CLI main function when run without query argument."""
    from alos.cli import main

    monkeypatch.setattr("sys.argv", ["alos.cli"])
    with pytest.raises(SystemExit) as exc_info:
        main()
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "ALOS Runtime CLI" in captured.out
