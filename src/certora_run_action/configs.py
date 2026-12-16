import hashlib
import shlex
from itertools import takewhile

from certora_run_action.errors import InputError


def _md5(text: str) -> str:
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def normalize_configurations(raw: str) -> list[str]:
    """Clean the `configurations` input as `action.yml:344` does.

    Args:
        raw: The raw input.

    Returns:
        The stripped lines without empty lines and comment lines, sorted by code point and
        without duplicates.
    """
    lines = (line.strip() for line in raw.split("\n"))
    return sorted({line for line in lines if line and not line.startswith("#")})


def configurations_hash(lines: list[str]) -> str:
    """Hash the normalized configuration list as `md5sum < file` does.

    Args:
        lines: The normalized lines.

    Returns:
        The MD5 of the lines, each followed by a line break.
    """
    return _md5("".join(f"{line}\n" for line in lines))


def job_name_hash(job_name: str) -> str:
    """Hash the job name as `md5sum <<< "$name"` does.

    Args:
        job_name: The `job-name` input.

    Returns:
        The MD5 of the name followed by a line break.
    """
    return _md5(f"{job_name}\n")


def run_dir_hash(line: str) -> str:
    """Hash a configuration line as `echo -n "$line" | md5sum` does.

    Args:
        line: The configuration line.

    Returns:
        The MD5 of the line without a line break.
    """
    return _md5(line)


def common_prefix(lines: list[str]) -> str:
    """Find the common prefix of the lines, as `scripts/run-certora.sh:28-35` does.

    The prefix ends with `/` or a space. This differs from the Bash code for a common
    part without these characters. The design allows it.

    Args:
        lines: The normalized lines.

    Returns:
        For one line, the part up to its last `/`. For more lines, the longest common prefix
        that ends with `/` or a space. An empty string if there is none.
    """
    if not lines:
        return ""
    if len(lines) == 1:
        return lines[0][: lines[0].rfind("/") + 1]
    # The common prefix of all lines is the common prefix of the smallest and the largest.
    pairs = takewhile(
        lambda pair: pair[0] == pair[1], zip(min(lines), max(lines), strict=False)
    )
    prefix = "".join(left for left, _ in pairs)
    return prefix[: max(prefix.rfind("/"), prefix.rfind(" ")) + 1]


def split_words(line: str) -> list[str]:
    """Split a configuration line into words with shell quotes.

    Args:
        line: The configuration line.

    Returns:
        The words.

    Raises:
        InputError: If the quotes are not balanced.
    """
    try:
        return shlex.split(line)
    except ValueError:
        msg = (
            f"Could not parse configuration line (check for unbalanced quotes): {line}"
        )
        raise InputError(msg, title="Invalid Configuration") from None


MAX_MESSAGE_LENGTH = 254


def job_message(line: str, prefix: str, suffix: str) -> str:
    """Build the `--msg` value of a job, as `scripts/run-certora.sh:75-81` does.

    Args:
        line: The configuration line.
        prefix: The common prefix of all lines.
        suffix: The `MESSAGE_SUFFIX` value.

    Returns:
        The line without the prefix, a space and the suffix. If the result is too long, the
        function keeps the end of the line, so that the result has at most 254 characters.
    """
    short = line.removeprefix(prefix)
    room = max(MAX_MESSAGE_LENGTH - len(suffix) - 1, 0)
    return f"{short[len(short) - room :] if len(short) > room else short} {suffix}"
