import asyncio
import hashlib
from typing import TYPE_CHECKING

import httpx2
import pytest

from certora_run_action import cli
from certora_run_action.errors import ActionError, InputError
from certora_run_action.http import build_client
from certora_run_action.solc import SolcSource, install, platform

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = [pytest.mark.anyio, pytest.mark.timeout(30)]

BINARIES = {"solc-v0.8.0": b"binary 0.8.0", "solc-v0.7.6": b"binary 0.7.6"}


def _sha(data: bytes) -> str:
    return f"0x{hashlib.sha256(data).hexdigest()}"


class Server:
    """A fake `binaries.soliditylang.org` that counts the downloads."""

    def __init__(self) -> None:  # noqa: D107 A test helper class.
        self.binaries = dict(BINARIES)
        self.downloads: list[str] = []
        self.source = SolcSource(
            build_client(
                "https://binaries.example",
                transport=httpx2.MockTransport(self.handle),
            )
        )

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer the list and the binaries."""
        path = request.url.path.removeprefix("/linux-amd64/")
        if path == "list.json":
            return httpx2.Response(
                200,
                json={
                    "builds": [
                        {"path": name, "sha256": _sha(data), "version": "x"}
                        for name, data in BINARIES.items()
                    ],
                    "releases": {
                        "0.8.0": "solc-v0.8.0",
                        "0.7.6": "solc-v0.7.6",
                    },
                    "latestRelease": "0.8.0",
                },
            )
        self.downloads.append(path)
        return httpx2.Response(200, content=self.binaries[path])


@pytest.fixture
def server() -> Server:
    return Server()


async def test_new_version_is_downloaded_and_linked(
    server: Server, tmp_path: Path
) -> None:
    await install(server.source, "linux-amd64", "0.8.0", "", tmp_path)
    binary = tmp_path / "solc0.8.0"
    assert binary.read_bytes() == BINARIES["solc-v0.8.0"]
    assert binary.stat().st_mode & 0o111
    assert (tmp_path / "solc-0.8.0").readlink() == binary
    assert (tmp_path / "solc").readlink() == binary
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "solc",
        "solc-0.8.0",
        "solc0.8.0",
    ]


async def test_cached_binary_is_not_downloaded(server: Server, tmp_path: Path) -> None:
    (tmp_path / "solc0.8.0").write_bytes(BINARIES["solc-v0.8.0"])
    await install(server.source, "linux-amd64", "0.8.0", "", tmp_path)
    assert server.downloads == []
    assert (tmp_path / "solc-0.8.0").exists()


async def test_cached_binary_with_a_bad_checksum_is_an_error(
    server: Server, tmp_path: Path
) -> None:
    (tmp_path / "solc0.8.0").write_bytes(b"tampered")
    with pytest.raises(ActionError) as info:
        await install(server.source, "linux-amd64", "0.8.0", "", tmp_path)
    assert info.value.title == "Checksum mismatch"
    assert "0.8.0" in str(info.value)
    assert _sha(BINARIES["solc-v0.8.0"]) in str(info.value)
    assert _sha(b"tampered") in str(info.value)


async def test_download_with_a_bad_checksum_leaves_no_file(tmp_path: Path) -> None:
    server = Server()
    server.binaries = {**BINARIES, "solc-v0.8.0": b"corrupt"}
    with pytest.raises(ActionError):
        await install(server.source, "linux-amd64", "0.8.0", "", tmp_path)
    assert list(tmp_path.iterdir()) == []


async def test_unknown_version_is_an_error(server: Server, tmp_path: Path) -> None:
    with pytest.raises(ActionError, match=r"0\.1\.0.*linux-amd64"):
        await install(server.source, "linux-amd64", "0.1.0", "", tmp_path)


async def test_leading_v_and_prefix_are_removed(server: Server, tmp_path: Path) -> None:
    await install(server.source, "linux-amd64", "v0.8.0", "0.", tmp_path)
    binary = tmp_path / "solc8.0"
    assert binary.is_file()
    assert (tmp_path / "solc0.8.0").readlink() == binary
    assert (tmp_path / "solc-0.8.0").readlink() == binary
    assert (tmp_path / "solc").readlink() == binary


async def test_prefix_that_removes_the_version_makes_solc_the_binary(
    server: Server, tmp_path: Path
) -> None:
    await install(server.source, "linux-amd64", "0.8.0", "0.8.0", tmp_path)
    assert (tmp_path / "solc").is_file()
    assert not (tmp_path / "solc").is_symlink()


async def test_only_the_first_version_gets_the_solc_link(
    server: Server, tmp_path: Path
) -> None:
    await install(server.source, "linux-amd64", "0.8.0 0.7.6", "", tmp_path)
    assert (tmp_path / "solc").readlink() == tmp_path / "solc0.8.0"
    assert (tmp_path / "solc-0.7.6").readlink() == tmp_path / "solc0.7.6"


async def test_existing_link_is_replaced_without_following_it(
    server: Server, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.write_bytes(b"other")
    (tmp_path / "solc").symlink_to(other)
    (tmp_path / "solc-0.8.0").symlink_to(tmp_path / "missing")
    await install(server.source, "linux-amd64", "0.8.0", "", tmp_path)
    assert other.read_bytes() == b"other"
    assert (tmp_path / "solc").readlink() == tmp_path / "solc0.8.0"
    assert (tmp_path / "solc-0.8.0").readlink() == tmp_path / "solc0.8.0"


async def test_failed_list_download_is_an_api_error(tmp_path: Path) -> None:
    source = SolcSource(
        build_client(
            "https://binaries.example",
            transport=httpx2.MockTransport(lambda _: httpx2.Response(404, text="no")),
        )
    )
    with pytest.raises(ActionError, match="404"):
        await install(source, "linux-amd64", "0.8.0", "", tmp_path)


async def test_link_at_the_binary_name_is_replaced_by_the_binary(
    server: Server, tmp_path: Path
) -> None:
    # An earlier run with no prefix made `solc` a link to `solc0.8.0`.
    real = tmp_path / "solc0.8.0"
    real.write_bytes(BINARIES["solc-v0.8.0"])
    (tmp_path / "solc").symlink_to(real)
    await install(server.source, "linux-amd64", "0.8.0", "0.8.0", tmp_path)
    binary = tmp_path / "solc"
    assert not binary.is_symlink()
    assert binary.read_bytes() == BINARIES["solc-v0.8.0"]
    assert server.downloads == ["solc-v0.8.0"]
    assert real.readlink() == binary


async def test_missing_versions_are_downloaded_at_the_same_time(
    tmp_path: Path,
) -> None:
    server = Server()
    started: list[str] = []
    both_started = asyncio.Event()

    async def handle(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("list.json"):
            return server.handle(request)
        started.append(request.url.path)
        if len(started) == 2:
            both_started.set()
        # A download in sequence never gets here for the second version.
        await asyncio.wait_for(both_started.wait(), timeout=5)
        return server.handle(request)

    source = SolcSource(
        build_client("https://binaries.example", transport=httpx2.MockTransport(handle))
    )
    await install(source, "linux-amd64", "0.8.0 0.7.6", "", tmp_path)
    assert sorted(server.downloads) == ["solc-v0.7.6", "solc-v0.8.0"]
    assert (tmp_path / "solc").readlink() == tmp_path / "solc0.8.0"
    assert (tmp_path / "solc-0.7.6").readlink() == tmp_path / "solc0.7.6"


@pytest.mark.usefixtures("action_env")
def test_failed_parallel_download_is_an_annotation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    server = Server()
    server.binaries = {"solc-v0.8.0": b"corrupt", "solc-v0.7.6": b"binary 0.7.6"}

    async def install_both(*_: object) -> None:
        await install(server.source, "linux-amd64", "0.8.0 0.7.6", "", tmp_path)

    monkeypatch.setattr(cli.run, "run", install_both)
    assert cli.main(["run"]) == 1
    out = capsys.readouterr().out
    assert "::error title=Checksum mismatch::SHA-256 mismatch for solc 0.8.0" in out
    assert "Unexpected error" not in out


@pytest.mark.parametrize(
    ("runner_os", "runner_arch", "expected"),
    [
        ("Linux", "X64", "linux-amd64"),
        ("Linux", "ARM64", "linux-arm64"),
        ("macOS", "X64", "macosx-amd64"),
        ("macOS", "ARM64", "macosx-amd64"),
    ],
)
def test_platform_follows_the_runner(
    runner_os: str, runner_arch: str, expected: str
) -> None:
    assert platform(runner_os, runner_arch) == expected


@pytest.mark.parametrize(
    ("runner_os", "runner_arch"),
    [("Windows", "X64"), ("Linux", "ARM"), ("Linux", "X86")],
)
def test_platform_rejects_other_runners(runner_os: str, runner_arch: str) -> None:
    with pytest.raises(InputError, match=f"{runner_os} {runner_arch}.*macOS"):
        platform(runner_os, runner_arch)
