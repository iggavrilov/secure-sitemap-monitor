"""Strict allowlisted slash-command parser."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TARGET = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    action: str
    target_ids: tuple[str, ...] = ()


class CommandError(ValueError):
    """Safe command syntax error."""


def parse_command(text: str, configured_target_ids: tuple[str, ...]) -> ParsedCommand:
    if len(text) > 256 or _CONTROL.search(text):
        raise CommandError("command text is too long or contains control characters")
    words = text.split()
    if not words:
        return ParsedCommand("run", configured_target_ids)
    if len(words) != 1:
        raise CommandError("expected help, all, or one target identifier")
    argument = words[0]
    if argument == "help":
        return ParsedCommand("help")
    if argument == "all":
        return ParsedCommand("run", configured_target_ids)
    if not _TARGET.fullmatch(argument):
        raise CommandError("target identifier is malformed")
    if argument not in configured_target_ids:
        raise CommandError("unknown target identifier")
    return ParsedCommand("run", (argument,))
