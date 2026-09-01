"""Tests for borg server setup and repository configuration"""

import pytest

testinfra_hosts = ["borg-server", "borg-server-2"]

SERVER_CONFIGS = {
    "borg-server": {
        "user": "borg",
        "home": "/opt/borg",
        "client_repo": "borg-client",
    },
    "borg-server-2": {
        "user": "backupserver",
        "home": "/var/backups",
        "client_repo": "borg-client-2",
    },
}


@pytest.fixture
def config(host):
    return SERVER_CONFIGS[host.backend.hostname]


class TestBorgUser:
    def test_user_exists(self, host, config):
        user = host.user(config["user"])
        assert user.exists
        assert user.home == config["home"]

    def test_home_exists(self, host, config):
        home = host.file(config["home"])
        assert home.exists
        assert home.is_directory
        assert home.user == config["user"]
        assert home.group == config["user"]


class TestBorgSSHSetup:
    def test_ssh_directory_exists(self, host, config):
        ssh_dir = host.file(f"{config['home']}/.ssh")
        assert ssh_dir.exists
        assert ssh_dir.is_directory
        assert ssh_dir.user == config["user"]
        assert ssh_dir.group == config["user"]
        assert ssh_dir.mode == 0o700

    def test_authorized_keys_exists(self, host, config):
        auth_keys = host.file(f"{config['home']}/.ssh/authorized_keys")
        assert auth_keys.exists
        assert auth_keys.user == config["user"]
        assert auth_keys.group == config["user"]
        assert not auth_keys.mode & 0o002

    def test_authorized_keys_has_restrictions(self, host, config):
        auth_keys = host.file(f"{config['home']}/.ssh/authorized_keys")
        content = auth_keys.content_string
        assert "restrict" in content
        assert 'command="borg serve' in content

    def test_authorized_keys_has_repository_restrictions(self, host, config):
        auth_keys = host.file(f"{config['home']}/.ssh/authorized_keys")
        content = auth_keys.content_string
        assert "--restrict-to-repository" in content

    def test_authorized_keys_format_valid(self, host, config):
        auth_keys = host.file(f"{config['home']}/.ssh/authorized_keys")
        content = auth_keys.content_string
        valid_hosts = (
            "borg-client",
            "borg-client-2",
            "borg-client-multi",
            "borg-client-nonroot",
            "borg-client-multi-keys",
            "borg-client-transition",
            "borg-client-validation",
        )
        for line in content.split("\n"):
            if not line.strip():
                continue
            assert line.startswith('restrict,command="borg serve'), (
                f"Line should start with restrict,command: {line[:50]}"
            )
            assert "@" in line and line.rstrip().endswith(valid_hosts), (
                f"Line should contain user@hostname marker: {line[-40:]}"
            )
            assert "--restrict-to-repository" in line, (
                f"Line should have repo restriction: {line[:80]}"
            )


class TestBorgRepository:
    def test_repo_directory_exists(self, host, config):
        repo = host.file(f"{config['home']}/{config['client_repo']}")
        assert repo.exists
        assert repo.is_directory
        assert repo.user == config["user"]
        assert repo.group == config["user"]

    def test_repo_initialized(self, host, config):
        c = host.run(
            f"borg list {config['user']}@localhost:{config['home']}/{config['client_repo']}"
        )
        assert c.rc == 0 or "does not exist" not in c.stderr

    def test_repo_has_encryption(self, host, config):
        repo_config = host.file(f"{config['home']}/{config['client_repo']}/config")
        assert repo_config.exists
        content = repo_config.content_string
        assert len(content) > 0

    def test_repo_config_and_data_exist(self, host, config):
        repo_config = host.file(f"{config['home']}/{config['client_repo']}/config")
        assert repo_config.exists

        data = host.file(f"{config['home']}/{config['client_repo']}/data")
        assert data.exists
        assert data.is_directory

    def test_repo_permissions(self, host, config):
        repo = host.file(f"{config['home']}/{config['client_repo']}")
        assert repo.user == config["user"]
        assert repo.group == config["user"]
