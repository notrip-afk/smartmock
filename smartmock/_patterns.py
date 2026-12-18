import re
from functools import lru_cache
from typing import Any

_MAX_PATTERN_LENGTH = 1000
_MAX_REPETITIONS = 10000
_MAX_AST_DEPTH = 256
_TOTAL_SET_SIZE_LIMIT = 50_000


def _has_character_class_set_operator(token: str) -> bool:
    escaped = False
    for index, character in enumerate(token):
        if escaped:
            escaped = False
            continue
        if character == "\\":
            escaped = True
            continue
        if character in "&-~" and index + 1 < len(token) and token[index + 1] == character:
            return True
    return False


def _literal_candidates(token: str) -> set[str]:
    candidates = set()
    position = 0
    while position < len(token):
        character = token[position]
        if character == "\\" and position + 1 < len(token):
            escaped = token[position + 1]
            if escaped == "d":
                candidates.update("0123456789")
                position += 2
                continue
            if escaped == "D":
                candidates.update(character for character in " abcXYZ!@#")
                position += 2
                continue
            if escaped == "w":
                candidates.update("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
                position += 2
                continue
            if escaped == "W":
                candidates.update(" !@#$%^&*()-=+")
                position += 2
                continue
            if escaped == "s":
                candidates.update((" ", "\t", "\n", "\r", "\f", "\v"))
                position += 2
                continue
            if escaped == "S":
                candidates.update("abcXYZ0123!@#")
                position += 2
                continue
            if escaped in "xuU":
                width = {"x": 2, "u": 4, "U": 8}[escaped]
                digits = token[position + 2 : position + 2 + width]
                try:
                    candidates.add(chr(int(digits, 16)))
                except (ValueError, OverflowError):
                    pass
                position += width + 2
                continue
            if escaped in "dDsSwW":
                position += 2
                continue
            candidates.add(
                {
                    "n": "\n",
                    "r": "\r",
                    "t": "\t",
                    "f": "\f",
                    "v": "\v",
                    "a": "\a",
                }.get(escaped, escaped)
            )
            position += 2
            continue
        if character not in "[]^-":
            candidates.add(character)
        position += 1

    for index in range(len(token) - 2):
        if token[index + 1] == "-" and token[index] not in "[\\":
            start = ord(token[index])
            end = ord(token[index + 2])
            if start <= end:
                candidates.add(chr(start + (end - start) // 2))
    return candidates


class _PatternParser:
    def __init__(self, pattern: str, *, ascii_only: bool = False) -> None:
        if not isinstance(pattern, str):
            raise TypeError("pattern must be a string")
        if len(pattern) > _MAX_PATTERN_LENGTH:
            raise ValueError(f"pattern exceeds safe limit ({_MAX_PATTERN_LENGTH})")
        self.pattern = pattern
        self.position = 0
        self.depth = 0
        self.ascii_only = ascii_only

    def parse(self) -> tuple:
        node = self._parse_alternation()
        if self.position != len(self.pattern):
            raise ValueError(f"unsupported regex construct at position {self.position}")
        try:
            re.compile(self.pattern)
        except re.error as exc:
            raise ValueError(f"invalid regex pattern: {exc}") from exc
        return node

    def _parse_alternation(self) -> tuple:
        branches = [self._parse_sequence()]
        while self._peek() == "|":
            self.position += 1
            branches.append(self._parse_sequence())
        if len(branches) == 1:
            return branches[0]
        return ("alt", tuple(branches))

    def _parse_sequence(self) -> tuple:
        nodes = []
        while self.position < len(self.pattern):
            character = self._peek()
            if character in ")|" and character:
                break
            atom = self._parse_atom()
            nodes.append(self._parse_repetition(atom))
        if not nodes:
            return ("empty",)
        if len(nodes) == 1:
            return nodes[0]
        return ("seq", tuple(nodes))

    def _parse_atom(self) -> tuple:
        character = self._peek()
        if character == "(":
            return self._parse_group()
        if character == "[":
            return self._parse_character_class()
        if character == "\\":
            return self._parse_escape()
        if character in ("^", "$"):
            self.position += 1
            return ("empty",)
        if character in "*+?{}":
            raise ValueError(f"unsupported or misplaced regex operator at position {self.position}")
        if character == ".":
            self.position += 1
            return ("char", ".", self.ascii_only)
        self.position += 1
        return ("char", re.escape(character), self.ascii_only)

    def _parse_group(self) -> tuple:
        self.position += 1
        self.depth += 1
        if self.depth > _MAX_AST_DEPTH:
            raise ValueError(f"pattern nesting exceeds safe limit ({_MAX_AST_DEPTH})")
        if self._peek() == "?":
            if self.pattern[self.position : self.position + 2] != "?:":
                raise ValueError(
                    f"unsupported regex construct: group at position {self.position - 1}"
                )
            self.position += 2
        node = self._parse_alternation()
        if self._peek() != ")":
            raise ValueError("unclosed regex group")
        self.position += 1
        self.depth -= 1
        return node

    def _parse_character_class(self) -> tuple:
        start = self.position
        self.position += 1
        escaped = False
        while self.position < len(self.pattern):
            character = self.pattern[self.position]
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == "]" and self.position > start + 1:
                self.position += 1
                token = self.pattern[start : self.position]
                if _has_character_class_set_operator(token):
                    raise ValueError("unsupported regex construct: character class set operations")
                return ("char", token, self.ascii_only)
            self.position += 1
        raise ValueError("unclosed regex character class")

    def _parse_escape(self) -> tuple:
        start = self.position
        self.position += 1
        if self.position >= len(self.pattern):
            raise ValueError("trailing escape in regex pattern")
        escaped = self.pattern[self.position]
        if escaped in "AbBZ":
            raise ValueError(f"unsupported regex construct: zero-width assertion \\{escaped}")
        if escaped.isdigit() or escaped in "kKgG":
            raise ValueError(f"unsupported regex construct: backreference at position {start}")
        if escaped in "dDsSwW":
            self.position += 1
            return ("char", self.pattern[start : self.position], self.ascii_only)
        if escaped in "xuU":
            width = {"x": 2, "u": 4, "U": 8}[escaped]
            self.position += 1
            end = self.position + width
            if end > len(self.pattern):
                raise ValueError("incomplete hexadecimal regex escape")
            token = self.pattern[start:end]
            self.position = end
            try:
                re.compile(token)
            except re.error as exc:
                raise ValueError(f"invalid regex escape: {exc}") from exc
            return ("char", token, self.ascii_only)
        if escaped in "nrtfav":
            self.position += 1
            return ("char", self.pattern[start : self.position], self.ascii_only)
        if escaped in "bB":
            raise ValueError(f"unsupported zero-width regex assertion \\{escaped}")
        self.position += 1
        return ("char", self.pattern[start : self.position], self.ascii_only)

    def _parse_repetition(self, node: tuple) -> tuple:
        character = self._peek()
        if character in ("*", "+", "?"):
            self.position += 1
            minimum, maximum = {
                "*": (0, None),
                "+": (1, None),
                "?": (0, 1),
            }[character]
        elif character == "{":
            start = self.position
            end = self.pattern.find("}", start + 1)
            if end < 0:
                return node
            bounds = self.pattern[start + 1 : end]
            if bounds.startswith(","):
                raise ValueError("repetition without a lower bound is not supported")
            match = re.fullmatch(r"(\d+)(?:,(\d*)?)?", bounds)
            if match is None:
                return node
            minimum = int(match.group(1))
            maximum_text = match.group(2)
            maximum = (
                None
                if "," in bounds and not maximum_text
                else int(maximum_text)
                if maximum_text is not None
                else minimum
            )
            if maximum is not None and maximum < minimum:
                raise ValueError("regex repetition maximum is less than minimum")
            if minimum > _MAX_REPETITIONS or maximum is not None and maximum > _MAX_REPETITIONS:
                raise ValueError(f"repetition count exceeds safe limit ({_MAX_REPETITIONS})")
            if minimum > _MAX_PATTERN_LENGTH:
                raise ValueError(
                    f"pattern minimum length exceeds safe limit ({_MAX_PATTERN_LENGTH})"
                )
            self.position = end + 1
        else:
            return node

        if self._peek() == "?":
            raise ValueError("unsupported regex construct: lazy and possessive quantifiers")
        return ("rep", node, minimum, maximum)

    def _peek(self) -> str:
        if self.position >= len(self.pattern):
            return ""
        return self.pattern[self.position]


@lru_cache(maxsize=512)
def _possible_lengths(node: tuple, limit: int) -> frozenset[int]:
    kind = node[0]
    if kind == "empty":
        return frozenset((0,))
    if kind == "char":
        return frozenset((1,)) if limit >= 1 else frozenset()
    if kind == "alt":
        result = frozenset().union(*(_possible_lengths(branch, limit) for branch in node[1]))
        if len(result) > _TOTAL_SET_SIZE_LIMIT:
            raise ValueError(
                f"ALT set size exceeds safe limit (_TOTAL_SET_SIZE_LIMIT={_TOTAL_SET_SIZE_LIMIT}); "
                "pattern has too many alternatives"
            )
        return result
    if kind == "seq":
        lengths = {0}
        for item in node[1]:
            item_lengths = _possible_lengths(item, limit)
            lengths = {
                left + right for left in lengths for right in item_lengths if left + right <= limit
            }
            if not lengths:
                break
        return frozenset(lengths)

    child, minimum, maximum = node[1:]
    child_lengths = _possible_lengths(child, limit)
    if not child_lengths:
        return frozenset((0,)) if minimum == 0 else frozenset()
    if child_lengths == frozenset((0,)):
        return frozenset((0,)) if minimum <= _MAX_REPETITIONS else frozenset()

    positive_lengths = [length for length in child_lengths if length > 0]
    if maximum is None:
        if positive_lengths:
            maximum = limit // min(positive_lengths) + 1
        else:
            maximum = minimum + limit + 1
    maximum = min(maximum, _MAX_REPETITIONS)

    if child_lengths == frozenset((1,)):
        return frozenset(range(minimum, min(maximum, limit) + 1))

    lengths = set()
    repeated = {0}
    for count in range(maximum + 1):
        if count >= minimum:
            lengths.update(repeated)
        if len(repeated) > _TOTAL_SET_SIZE_LIMIT:
            raise ValueError(
                f"REP set size exceeds safe limit (_TOTAL_SET_SIZE_LIMIT={_TOTAL_SET_SIZE_LIMIT}); "
                "pattern has too many repetition variants"
            )
        repeated = {
            left + right for left in repeated for right in child_lengths if left + right <= limit
        }
        if not repeated:
            break
    return frozenset(lengths)


def _minimum_length(node: tuple) -> int:
    kind = node[0]
    if kind == "empty":
        return 0
    if kind == "char":
        return 1
    if kind == "alt":
        return min(_minimum_length(branch) for branch in node[1])
    if kind == "seq":
        return sum(_minimum_length(item) for item in node[1])
    return _minimum_length(node[1]) * node[2]


def _build(node: tuple, target: int, rng: Any) -> str | None:
    if target not in _possible_lengths(node, target):
        return None

    kind = node[0]
    if kind == "empty":
        return ""
    if kind == "char":
        token = node[1]
        compiled = re.compile(token)
        candidates = set(_literal_candidates(token))
        if node[2]:
            candidates = {character for character in candidates if ord(character) < 128}
        if token.startswith("[") and token.endswith("]") and token[1:2] == "^":
            candidates.update(chr(codepoint) for codepoint in range(32, 127))
        if token == ".":
            candidates.update(chr(codepoint) for codepoint in range(32, 127))
        if token in (r"\D", r"\W", r"\S"):
            candidates.update(chr(codepoint) for codepoint in range(32, 127))
        matching = [character for character in candidates if compiled.fullmatch(character)]
        if not matching:
            return None
        return rng.choice(sorted(matching))
    if kind == "alt":
        branches = [branch for branch in node[1] if target in _possible_lengths(branch, target)]
        if not branches:
            return None
        return _build(rng.choice(branches), target, rng)
    if kind == "seq":
        return _build_sequence(node[1], target, rng)

    child, minimum, maximum = node[1:]
    child_lengths = _possible_lengths(child, target)
    if maximum is None:
        positive_lengths = [length for length in child_lengths if length > 0]
        maximum = target // min(positive_lengths) + 1 if positive_lengths else minimum + target + 1
    maximum = min(maximum, _MAX_REPETITIONS)
    counts = []
    repeated_lengths = {0}
    for count in range(maximum + 1):
        if count >= minimum and target in repeated_lengths:
            counts.append(count)
        repeated_lengths = {
            left + right
            for left in repeated_lengths
            for right in child_lengths
            if left + right <= target
        }
        if not repeated_lengths:
            break
    if not counts:
        return None
    count = rng.choice(counts)
    return _build_sequence((child,) * count, target, rng)


def _build_sequence(
    nodes: tuple[tuple, ...],
    target: int,
    rng: Any,
) -> str | None:
    if not nodes:
        return "" if target == 0 else None
    suffix_lengths = [frozenset() for _ in range(len(nodes) + 1)]
    suffix_lengths[-1] = frozenset((0,))
    for index in range(len(nodes) - 1, -1, -1):
        current_lengths = _possible_lengths(nodes[index], target)
        suffix_lengths[index] = frozenset(
            left + right
            for left in current_lengths
            for right in suffix_lengths[index + 1]
            if left + right <= target
        )

    remaining = target
    values = []
    for index, node in enumerate(nodes):
        options = [
            length
            for length in _possible_lengths(node, remaining)
            if remaining - length in suffix_lengths[index + 1]
        ]
        if not options:
            return None
        length = rng.choice(sorted(options))
        value = _build(node, length, rng)
        if value is None:
            return None
        values.append(value)
        remaining -= length
    return "".join(values) if remaining == 0 else None


def generate_pattern(
    pattern: str,
    rng: Any,
    *,
    min_length: int | None = None,
    max_length: int | None = None,
    ascii_only: bool = False,
) -> str:
    """Generate a matching string for a bounded, supported regex subset."""
    if min_length is None:
        min_length = 0
    if min_length > _MAX_PATTERN_LENGTH:
        raise ValueError(f"pattern minimum length exceeds safe limit ({_MAX_PATTERN_LENGTH})")

    node = _PatternParser(pattern, ascii_only=ascii_only).parse()
    minimum_possible = _minimum_length(node)
    lower = max(min_length, minimum_possible)
    if lower > _MAX_PATTERN_LENGTH:
        raise ValueError(f"pattern minimum length exceeds safe limit ({_MAX_PATTERN_LENGTH})")
    if max_length is None:
        upper = max(lower, 10)
    else:
        upper = max_length
        if upper > _MAX_PATTERN_LENGTH:
            upper = _MAX_PATTERN_LENGTH
    if lower > upper:
        raise ValueError("pattern cannot satisfy the requested string length range")

    possible = _possible_lengths(node, upper)
    lengths = [length for length in range(lower, upper + 1) if length in possible]
    if not lengths:
        raise ValueError("pattern cannot satisfy the requested string length range")

    target = rng.choice(lengths)
    value = _build(node, target, rng)
    if value is None or re.search(pattern, value) is None:
        raise ValueError("pattern could not be generated safely")
    return value
