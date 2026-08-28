"""Tests for `borg prune` and `borg compact` in the generated backup scripts"""

import time

import pytest

testinfra_hosts = [
    "borg-client",
    "borg-client-2",
    "borg-client-multi",
    "borg-client-nonroot",
    "borg-client-multi-keys",
]


# Scripts of repositories that configure a retention policy, mapped to the
# hostname they are created on.
PRUNE_SCRIPTS = {
    "borg-client": ["/usr/local/bin/run_borg_backup@borg-server"],
    "borg-client-2": ["/usr/local/bin/run_borg_backup@borg-server-2"],
    "borg-client-multi": ["/usr/local/bin/run_borg_backup@configs"],
    "borg-client-multi-keys": ["/usr/local/bin/run_borg_backup@home-data-keys"],
}

# Scripts that must not contain a prune / compact section, either because no
# retention policy was configured or because the repository is append-only.
NO_PRUNE_SCRIPTS = {
    "borg-client-multi": ["/usr/local/bin/run_borg_backup@home-data"],
    "borg-client-multi-keys": ["/usr/local/bin/run_borg_backup@configs-keys"],
    "borg-client-nonroot": ["/usr/local/bin/run_borg_backup@borg-server"],
}

# Repositories that keep 7 daily, 4 weekly and 6 monthly archives, the example
# retention policy from the borg documentation.
DOCUMENTED_RETENTION_HOSTS = (
    "borg-client",
    "borg-client-multi",
    "borg-client-multi-keys",
)

ALL_SCRIPTS = {
    "borg-client": [
        "/usr/local/bin/run_borg_backup",
        "/usr/local/bin/run_borg_backup@borg-server",
    ],
    "borg-client-2": [
        "/usr/local/bin/run_borg_backup",
        "/usr/local/bin/run_borg_backup@borg-server-2",
    ],
    "borg-client-multi": [
        "/usr/local/bin/run_borg_backup",
        "/usr/local/bin/run_borg_backup@configs",
        "/usr/local/bin/run_borg_backup@home-data",
    ],
    "borg-client-nonroot": [
        "/usr/local/bin/run_borg_backup",
        "/usr/local/bin/run_borg_backup@borg-server",
    ],
    "borg-client-multi-keys": [
        "/usr/local/bin/run_borg_backup",
        "/usr/local/bin/run_borg_backup@configs-keys",
        "/usr/local/bin/run_borg_backup@home-data-keys",
    ],
}


def scripts_of(host, mapping):
    hostname = host.backend.get_hostname()
    return mapping.get(hostname, [])


def content_of(host, path):
    script = host.file(path)
    assert script.exists, f"{path} does not exist"
    return script.content_string


class TestPruneSection:
    def test_prune_command_present(self, host):
        for path in scripts_of(host, PRUNE_SCRIPTS):
            content = content_of(host, path)
            assert "borg prune" in content, path

    def test_prune_limited_to_this_machine(self, host):
        for path in scripts_of(host, PRUNE_SCRIPTS):
            content = content_of(host, path)
            assert "--glob-archives '{hostname}-*'" in content, path

    def test_prune_uses_list_and_show_rc(self, host):
        for path in scripts_of(host, PRUNE_SCRIPTS):
            content = content_of(host, path)
            assert "--list" in content, path
            assert "--show-rc" in content, path

    def test_prune_retention_as_configured(self, host):
        hostname = host.backend.get_hostname()
        if hostname not in DOCUMENTED_RETENTION_HOSTS:
            return

        for path in scripts_of(host, PRUNE_SCRIPTS):
            content = content_of(host, path)
            assert "--keep-daily 7" in content, path
            assert "--keep-weekly 4" in content, path
            assert "--keep-monthly 6" in content, path
            assert "--keep-hourly" not in content, path
            assert "--keep-yearly" not in content, path
            assert "--keep-within" not in content, path

    def test_prune_retention_custom(self, host):
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-2":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup@borg-server-2")
        assert "--keep-within 7d" in content
        assert "--keep-hourly 24" in content
        assert "--keep-daily 14" in content
        assert "--keep-weekly 4" in content
        assert "--keep-monthly 6" in content
        assert "--keep-yearly 2" in content

    def test_prune_additional_arguments(self, host):
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-2":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup@borg-server-2")
        assert "--save-space" in content

    def test_prune_targets_repository(self, host):
        for path in scripts_of(host, PRUNE_SCRIPTS):
            content = content_of(host, path)
            prune_section = content.split("borg prune", 1)[1]
            # The repository is the last argument of the prune command.
            assert "::" not in prune_section.split("fold_exit", 1)[0], path


class TestCompactSection:
    def test_compact_command_present(self, host):
        hostname = host.backend.get_hostname()
        if hostname == "borg-client-2":
            return

        for path in scripts_of(host, PRUNE_SCRIPTS):
            content = content_of(host, path)
            assert "borg compact" in content, path

    def test_compact_disabled(self, host):
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-2":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup@borg-server-2")
        assert "borg prune" in content
        assert "borg compact" not in content


class TestPruneDisabled:
    def test_no_prune_or_compact(self, host):
        for path in scripts_of(host, NO_PRUNE_SCRIPTS):
            content = content_of(host, path)
            assert "borg create" in content, path
            assert "borg prune" not in content, path
            assert "borg compact" not in content, path

    def test_not_pruned_without_a_retention_policy(self, host):
        """A repository that configures no retention keeps every archive"""
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-nonroot":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup@borg-server")
        assert "borg create" in content
        assert "--keep-" not in content

    def test_append_only_overrides_configured_retention(self, host):
        """configs-keys asks for pruning, append-only mode has to win"""
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-multi-keys":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup@configs-keys")
        assert "borg create" in content
        assert "--keep-" not in content


class TestScriptStructure:
    def test_exit_code_handling_present(self, host):
        for path in scripts_of(host, ALL_SCRIPTS):
            content = content_of(host, path)
            assert content.count("global_exit=0") == 1, path
            assert content.count("fold_exit()") == 1, path
            assert content.count('exit "${global_exit}"') == 1, path

    def test_every_borg_command_folds_exit_code(self, host):
        for path in scripts_of(host, ALL_SCRIPTS):
            content = content_of(host, path)
            borg_commands = (
                content.count("borg create")
                + content.count("borg prune")
                + content.count("borg compact")
            )
            assert content.count("fold_exit $?") == borg_commands, path

    def test_header_and_footer_wrap_the_repo_blocks(self, host):
        for path in scripts_of(host, ALL_SCRIPTS):
            content = content_of(host, path)
            header = content.index("## BEGIN ANSIBLE MANAGED BLOCK borg-header")
            footer = content.index("## BEGIN ANSIBLE MANAGED BLOCK borg-footer")
            first_repo_block = content.index("## BEGIN ANSIBLE MANAGED BLOCK for ")
            last_borg_command = content.rindex("borg create")
            assert header < first_repo_block, path
            assert last_borg_command < footer, path

    def test_script_is_valid_bash(self, host):
        for path in scripts_of(host, ALL_SCRIPTS):
            result = host.run(f"bash -n {path}")
            assert result.rc == 0, f"{path}: {result.stderr}"


class TestMultiInstanceBaseScript:
    def test_base_script_prunes_only_enabled_repos(self, host):
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-multi":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup")
        assert content.count("borg create") == 2
        assert content.count("borg prune") == 1
        assert content.count("borg compact") == 1
        assert "borg compact borg@borg-server:/opt/borg/configs" in content
        assert "borg compact borg@borg-server:/opt/borg/home-data" not in content

    def test_base_script_skips_append_only_repo(self, host):
        hostname = host.backend.get_hostname()
        if hostname != "borg-client-multi-keys":
            return

        content = content_of(host, "/usr/local/bin/run_borg_backup")
        assert content.count("borg create") == 2
        assert content.count("borg prune") == 1
        assert content.count("borg compact") == 1
        assert "borg compact borg@borg-server:/opt/borg/home-data-keys" in content
        assert "borg compact borg@borg-server:/opt/borg/configs-keys" not in content


class TestPruneExecution:
    """Runs the generated script and verifies that pruning actually happens"""

    REPOS = {
        "borg-client": (
            "/usr/local/bin/run_borg_backup@borg-server",
            "borg@borg-server:/opt/borg/borg-client",
        ),
        "borg-client-multi": (
            "/usr/local/bin/run_borg_backup@configs",
            "borg@borg-server:/opt/borg/configs",
        ),
    }

    def own_archives(self, host, repo, hostname):
        listed = host.run(f"borg list --format '{{archive}}{{NL}}' {repo}")
        assert listed.rc == 0, listed.stderr
        archives = [line for line in listed.stdout.splitlines() if line]
        own = [name for name in archives if name.startswith(f"{hostname}-")]
        return archives, own

    def test_backup_script_prunes_own_archives(self, host):
        hostname = host.backend.get_hostname()
        if hostname not in self.REPOS:
            return

        script, repo = self.REPOS[hostname]

        # An archive that does not match the prune glob must survive pruning.
        guard = "testinfra-prune-guard"
        host.run(f"borg delete {repo}::{guard}")
        created = host.run(f"borg create {repo}::{guard} /etc/hostname")
        assert created.rc == 0, created.stderr

        try:
            _, before = self.own_archives(host, repo, hostname)

            # Borg keeps the newest and the oldest archive of every retention
            # rule, so three archives of the same day are needed before the
            # daily rule prunes one of them.
            for _ in range(3):
                result = host.run(script)
                assert result.rc == 0, result.stderr
                # Archive names have a one second resolution by default.
                time.sleep(2)

            archives, after = self.own_archives(host, repo, hostname)

            assert len(after) < len(before) + 3, (
                f"expected prune to delete at least one archive, "
                f"had {before}, now {after}"
            )
            assert guard in archives, "prune deleted an archive outside of its glob"
            assert "testinfra-" not in result.stderr, (
                "prune considered archives outside of its glob"
            )
        finally:
            host.run(f"borg delete {repo}::{guard}")

    def test_backup_script_reports_success(self, host):
        hostname = host.backend.get_hostname()
        if hostname not in self.REPOS:
            return

        script, _ = self.REPOS[hostname]
        # Archive names have a one second resolution by default.
        time.sleep(2)
        result = host.run(script)
        assert result.rc == 0, result.stderr
        assert "finished successfully" in result.stderr


def test_no_unexpected_host(host):
    hostname = host.backend.get_hostname()
    if hostname not in ALL_SCRIPTS:
        pytest.fail(f"Unexpected hostname: {hostname}")
