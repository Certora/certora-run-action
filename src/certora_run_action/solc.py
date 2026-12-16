import asyncio
import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from certora_run_action.errors import ActionError, InputError
from certora_run_action.http import send
from certora_run_action.models.solc import SolcList

if TYPE_CHECKING:
    from pathlib import Path

    import httpx2

log = structlog.get_logger(__name__)


def platform(runner_os: str, runner_arch: str) -> str:
    """Choose the folder of `binaries.soliditylang.org` for a runner.

    Args:
        runner_os: The `RUNNER_OS` value.
        runner_arch: The `RUNNER_ARCH` value.

    Returns:
        `linux-amd64`, `linux-arm64` or `macosx-amd64`. The site has no macOS ARM
        build, so every macOS runner gets the amd64 build.

    Raises:
        InputError: If the runner is not a supported runner.
    """
    if runner_os == "macOS":
        return "macosx-amd64"
    if runner_os == "Linux" and runner_arch == "X64":
        return "linux-amd64"
    if runner_os == "Linux" and runner_arch == "ARM64":
        return "linux-arm64"
    msg = (
        f"The runner {runner_os} {runner_arch} has no solc binaries. "
        "The supported runners are Linux X64, Linux ARM64 and macOS."
    )
    raise InputError(msg, title="Unsupported runner")


@dataclass(frozen=True, slots=True)
class SolcSource:
    """The solc binary list and the binaries.

    Attributes:
        client: Client for `binaries.soliditylang.org`.
    """

    client: httpx2.AsyncClient

    async def _get(self, path: str) -> httpx2.Response:
        return await send(
            self.client,
            "GET",
            path,
            attempts=3,
            title="solc download failed",
            message=f"Could not get {path} from {self.client.base_url}.",
        )

    async def binary_list(self, platform: str) -> SolcList:
        """Get the list of the binaries of a platform.

        Args:
            platform: The folder from `platform`.

        Returns:
            The binaries and the releases.

        Raises:
            ApiError: If the server answers with an error status after 3 attempts.
        """
        response = await self._get(f"/{platform}/list.json")
        return SolcList.model_validate_json(response.content)

    async def download(self, platform: str, path: str) -> bytes:
        """Download a binary.

        Args:
            platform: The folder from `platform`.
            path: The path from the binary list.

        Returns:
            The content of the binary.

        Raises:
            ApiError: If the server answers with an error status after 3 attempts.
        """
        return (await self._get(f"/{platform}/{path}")).content


def _check(version: str, expected: str, data: bytes) -> None:
    actual = f"0x{hashlib.sha256(data).hexdigest()}"
    if actual != expected:
        msg = f"SHA-256 mismatch for solc {version}: expected {expected}, got {actual}"
        raise ActionError(msg, title="Checksum mismatch")


def _write(binary: Path, data: bytes) -> None:
    # `unlink` removes a link from an earlier run without following it.
    binary.unlink(missing_ok=True)
    binary.write_bytes(data)
    binary.chmod(0o755)


def _link(link: Path, binary: Path) -> None:
    # `unlink` removes a link without following it.
    link.unlink(missing_ok=True)
    link.symlink_to(binary)
    log.info("linked", link=link.name, binary=binary.name)


async def _install_binary(
    source: SolcSource,
    platform: str,
    version: str,
    path: str,
    expected: str,
    binary: Path,
) -> None:
    log.info("downloading solc", version=version, platform=platform)
    data = await source.download(platform, path)
    # Write the file only after the checksum matches.
    _check(version, expected, data)
    _write(binary, data)


async def install(
    source: SolcSource,
    platform: str,
    versions: str,
    remove_prefix: str,
    solc_dir: Path,
) -> None:
    """Install the solc versions and link them.

    The call downloads the missing versions at the same time.

    Args:
        source: The binary list and the binaries.
        platform: The folder from `platform`.
        versions: The versions, separated by white space. A leading `v` is removed.
        remove_prefix: A prefix to remove from the name of the binary file.
        solc_dir: The directory for the binaries and the links.

    Raises:
        ActionError: If a version is not in the list, or a binary does not match the
            list. The title of the second error is `Checksum mismatch`.
        ApiError: If the server answers with an error status after 3 attempts.
    """
    solc_list = await source.binary_list(platform)
    checksums = {build.path: build.sha256 for build in solc_list.builds}
    wanted: list[tuple[str, Path]] = []
    missing: list[tuple[str, str, Path]] = []
    for raw in versions.split():
        version = raw.removeprefix("v")
        binary = solc_dir / f"solc{version.removeprefix(remove_prefix)}"
        path = solc_list.releases.get(version)
        if path is None or path not in checksums:
            msg = f"Solidity {version} is not in the binary list for {platform}."
            raise ActionError(msg, title="Unknown solc version")
        wanted.append((version, binary))
        # A link from an earlier run is not a cached binary. The download replaces it.
        if binary.is_file() and not binary.is_symlink():
            _check(version, checksums[path], binary.read_bytes())
        else:
            missing.append((version, path, binary))
    # `gather` raises the first error as it is. A task group would wrap it.
    await asyncio.gather(
        *(
            _install_binary(source, platform, version, path, checksums[path], binary)
            for version, path, binary in missing
        )
    )
    for index, (version, binary) in enumerate(wanted):
        names = [f"solc{version}", f"solc-{version}"]
        if index == 0:
            names.append("solc")
        for name in names:
            if name != binary.name:
                _link(solc_dir / name, binary)
