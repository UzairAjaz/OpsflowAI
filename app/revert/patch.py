from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

_HUNK_HEADER = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? "
    r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@"
)


class RevertConflictError(RuntimeError):
    """Raised when a surgical inverse patch cannot be applied safely."""


@dataclass(frozen=True)
class PatchHunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class PatchBlock:
    old_lines: tuple[str, ...]
    new_lines: tuple[str, ...]
    context_before: tuple[str, ...]
    context_after: tuple[str, ...]
    expected_index: int


def build_unified_diff(before: str, after: str, path: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            n=3,
        )
    )


def parse_unified_diff(diff_text: str) -> list[PatchHunk]:
    hunks: list[PatchHunk] = []
    current_header: dict[str, int] | None = None
    current_lines: list[tuple[str, str]] = []

    def flush() -> None:
        nonlocal current_header, current_lines
        if current_header is not None:
            hunks.append(
                PatchHunk(
                    old_start=current_header["old_start"],
                    old_count=current_header["old_count"],
                    new_start=current_header["new_start"],
                    new_count=current_header["new_count"],
                    lines=tuple(current_lines),
                )
            )
        current_header = None
        current_lines = []

    for raw_line in str(diff_text or "").splitlines(keepends=True):
        if raw_line.startswith("@@ "):
            flush()
            match = _HUNK_HEADER.match(raw_line.rstrip("\r\n"))
            if match is None:
                raise RevertConflictError("malformed unified diff hunk header")
            current_header = {
                "old_start": int(match.group("old_start")),
                "old_count": int(match.group("old_count") or 1),
                "new_start": int(match.group("new_start")),
                "new_count": int(match.group("new_count") or 1),
            }
            continue
        if current_header is None:
            # File headers (---/+++/diff --git/index) precede the first hunk.
            continue
        if raw_line.startswith("\\"):
            # "\ No newline at end of file" marker.
            continue
        if raw_line.startswith("--- ") or raw_line.startswith("+++ "):
            flush()
            continue
        if not raw_line:
            # Preserve a blank context line if a diff producer omitted the
            # leading space; standard unified diffs always include it.
            current_lines.append((" ", "\n"))
            continue
        tag = raw_line[0]
        if tag not in {" ", "-", "+"}:
            raise RevertConflictError("malformed unified diff line")
        current_lines.append((tag, raw_line[1:]))
    flush()

    if not hunks:
        raise RevertConflictError("no hunks found in unified diff")
    return hunks


def _extract_blocks(hunks: list[PatchHunk]) -> list[PatchBlock]:
    blocks: list[PatchBlock] = []
    for hunk in hunks:
        lines = list(hunk.lines)
        new_cursor = max(0, hunk.new_start - 1)
        context_run: list[str] = []
        index = 0
        while index < len(lines):
            tag, content = lines[index]
            if tag == " ":
                context_run.append(content)
                if len(context_run) > 3:
                    context_run.pop(0)
                new_cursor += 1
                index += 1
                continue

            old_lines: list[str] = []
            new_lines: list[str] = []
            while index < len(lines) and lines[index][0] in {"-", "+"}:
                change_tag, change_content = lines[index]
                if change_tag == "-":
                    old_lines.append(change_content)
                else:
                    new_lines.append(change_content)
                    new_cursor += 1
                index += 1

            context_after: list[str] = []
            lookahead = index
            while lookahead < len(lines) and len(context_after) < 3:
                if lines[lookahead][0] != " ":
                    break
                context_after.append(lines[lookahead][1])
                lookahead += 1

            blocks.append(
                PatchBlock(
                    old_lines=tuple(old_lines),
                    new_lines=tuple(new_lines),
                    context_before=tuple(context_run),
                    context_after=tuple(context_after),
                    expected_index=max(0, new_cursor - len(new_lines)),
                )
            )
            context_run = []
    return blocks


def _context_score(
    haystack: list[str],
    start: int,
    length: int,
    *,
    before: tuple[str, ...],
    after: tuple[str, ...],
) -> int:
    score = 0
    for offset, line in enumerate(reversed(before), start=1):
        position = start - offset
        if position >= 0 and haystack[position] == line:
            score += 1
        else:
            break
    for offset, line in enumerate(after):
        position = start + length + offset
        if position < len(haystack) and haystack[position] == line:
            score += 1
        else:
            break
    return score


def _find_new_block(
    current_lines: list[str],
    new_lines: list[str],
    *,
    expected: int,
    context_before: tuple[str, ...],
    context_after: tuple[str, ...],
) -> int | None:
    candidates: list[tuple[int, int, int]] = []
    for start in range(len(current_lines) - len(new_lines) + 1):
        if current_lines[start : start + len(new_lines)] != new_lines:
            continue
        score = _context_score(
            current_lines,
            start,
            len(new_lines),
            before=context_before,
            after=context_after,
        )
        candidates.append((score, -abs(start - expected), start))
    if not candidates:
        return None
    best_score, _, best_start = max(candidates)
    if len(candidates) > 1 and best_score == 0:
        raise RevertConflictError(
            "fix hunk is ambiguous in the current file; refusing to revert"
        )
    return best_start


def _find_insertion_index(
    current_lines: list[str],
    *,
    expected: int,
    context_before: tuple[str, ...],
    context_after: tuple[str, ...],
) -> int:
    def _nearest(matches: list[int]) -> int:
        return min(matches, key=lambda item: abs(item - expected))

    for length in range(len(context_before), 0, -1):
        needle = list(context_before[-length:])
        matches = [
            index + length
            for index in range(len(current_lines) - length + 1)
            if current_lines[index : index + length] == needle
        ]
        if matches:
            return _nearest(matches)
    for length in range(len(context_after), 0, -1):
        needle = list(context_after[:length])
        matches = [
            index
            for index in range(len(current_lines) - length + 1)
            if current_lines[index : index + length] == needle
        ]
        if matches:
            return _nearest(matches)
    if not context_before and not context_after:
        return max(0, min(expected, len(current_lines)))
    raise RevertConflictError(
        "fix deletion context no longer matches the current file"
    )


def reverse_apply_unified_diff(current_content: str, diff_text: str) -> str:
    """Apply the inverse of a forward unified diff to ``current_content``.

    Only the changed blocks from the fix diff are reversed; later changes
    elsewhere in the file (including adjacent context lines) are preserved. If
    the fix's changed lines themselves were later modified, this fails closed
    instead of overwriting the file with an older snapshot.
    """
    hunks = parse_unified_diff(diff_text)
    blocks = _extract_blocks(hunks)
    if not blocks:
        raise RevertConflictError("no changes found in unified diff")

    current_lines = current_content.splitlines(keepends=True)
    # Apply from the bottom of the file upward so later blocks do not shift
    # the expected positions of earlier blocks.
    for block in sorted(blocks, key=lambda item: item.expected_index, reverse=True):
        old_block = list(block.old_lines)
        new_block = list(block.new_lines)
        if old_block == new_block:
            continue
        if new_block:
            start = _find_new_block(
                current_lines,
                new_block,
                expected=block.expected_index,
                context_before=block.context_before,
                context_after=block.context_after,
            )
            if start is None:
                raise RevertConflictError(
                    "fix hunk no longer matches the current file; "
                    "later changes conflict with the revert"
                )
            current_lines[start : start + len(new_block)] = old_block
        else:
            insertion = _find_insertion_index(
                current_lines,
                expected=block.expected_index,
                context_before=block.context_before,
                context_after=block.context_after,
            )
            current_lines[insertion:insertion] = old_block
    return "".join(current_lines)


__all__ = [
    "PatchBlock",
    "PatchHunk",
    "RevertConflictError",
    "build_unified_diff",
    "parse_unified_diff",
    "reverse_apply_unified_diff",
]
