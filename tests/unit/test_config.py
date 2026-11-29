from pathlib import Path

import pytest

from zeroconnect.config import load_config


def test_load_config_creates_paths(tmp_path: Path) -> None:
    config = load_config({"ZEROCONNECT_APP_DIR": str(tmp_path / "app")}, load_dotenv_file=False)
    assert config.db_path.parent.exists()
    assert config.download_dir.exists()
    assert config.tcp_port != config.discovery_port


def test_config_rejects_duplicate_ports(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        load_config({"ZEROCONNECT_APP_DIR": str(tmp_path), "ZEROCONNECT_TCP_PORT": "9000", "ZEROCONNECT_DISCOVERY_PORT": "9000"}, load_dotenv_file=False)
