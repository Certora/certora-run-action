from certora_run_action.models import Model


class SolcBuild(Model):
    """One build in `linux-amd64/list.json`."""

    path: str
    sha256: str


class SolcList(Model):
    """The solc binary list `linux-amd64/list.json`.

    Attributes:
        builds: All builds, with the path and the SHA-256 of each.
        releases: The path of the release build for each version.
    """

    builds: list[SolcBuild]
    releases: dict[str, str]
