#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///

"""
A simple command-line interface (CLI) parser that demonstrates how to parse arguments based on the given rule specifications.

Core requirements:
- Parse rule specifications for command-line arguments.
- Parse raw arguments against the rules with validation.
- Support default values, required arguments, and positional arguments.

Stretch goals:
- Error reporting for malformed arguments.
- Support `--` syntax for separating options from positional arguments.
"""

from dataclasses import dataclass, field
from typing import Any

# ---------- Scaffolding ----------
TYPES = ("str", "float", "flag")


class RuleError(ValueError):
    """Raised by parse_rules() when the rule spec is malformed."""


class ParseError(Exception):
    """Raised by parse_args() for any problem with the command line."""


@dataclass(frozen=True)
class Rule:
    """One option definition, as produced by parse_rules()."""

    name: str  # Long name WITHOUT the leading dashes ("--timeout" -> "timeout")
    short: str | None  # Single-character alias WITHOUT the dash ("-t" -> "t"), or None
    type: str  # One of TYPES
    default: Any = None
    required: bool = False


@dataclass
class ParseResult:
    """Return value of parse_args()."""

    options: dict[str, Any] = field(default_factory=dict)  # Rule name to value
    positionals: list[str] = field(default_factory=list)  # Non-option args in order


# ---------- Implementation ----------
def parse_rules(spec: str) -> list[Rule]:
    """
    Turn a text spec into a list of Rule objects, in spec order.

    Spec format, one rule per line:

        long[,short] : type [= default] [!]

    Example:
        --timeout,-t : float = 30
        --host       : str = localhost
        --verbose,-v : flag
        --name       : str !          <- "!" marks required option
    """
    raise NotImplementedError


def parse_args(rules: list[Rule], argv: list[str]) -> ParseResult:
    """
    Parse the command-line tokens `argv` (no program name) using `rules`.

    `argv` is already tokenized. For example, the command line

        prog -v --name "John Smith" in.txt

    arrives as ["-v", "--name", "John Smith", "in.txt"].

    Syntax:
      * Long options:   --timeout 9 or --timeout=9
      * Short options:  -t 9 (no "-t=9", no clusters like "-vt")
      * Flags:          --verbose / -v take no value; True if present
      * Positionals:    any other token; anywhere on the line
      * "--":           ends option parsing; every later token is a positional

    Examples:
        ["-v", "--host=example.com", "-t", "2.5", "in.txt"]
            options:     timeout=2.5, host="example.com", verbose=True
            positionals: ["in.txt"]

        ["a", "--name", "bob", "b"]
            options:     name="bob"
            positionals: ["a", "b"]

        ["-v", "--", "--timeout", "-v"]
            options:     verbose=True
            positionals: ["--timeout", "-v"]
    """
    raise NotImplementedError


# ---------- Testing ----------
import unittest

SPEC = """
--timeout,-t : float = 30
--host       : str = localhost
--verbose,-v : flag
--name,-n    : str
--offset     : float = 0
"""

REQ_SPEC = """
--name,-n    : str !
--timeout    : float = 1
--verbose,-v : flag
"""

DEFAULTS = {
    "timeout": 30.0,
    "host": "localhost",
    "verbose": False,
    "name": None,
    "offset": 0.0,
}


class CliTestCase(unittest.TestCase):
    """Shared helpers."""

    def parse(self, argv, spec=SPEC):
        return parse_args(parse_rules(spec), list(argv))

    def opts(self, argv, spec=SPEC):
        return self.parse(argv, spec).options

    def assertRuleError(self, spec, *needles):
        with self.assertRaises(RuleError) as cm:
            parse_rules(spec)
        msg = str(cm.exception)
        self.assertTrue(msg.strip(), "RuleError should carry a message")
        for n in needles:
            self.assertIn(n, msg)

    def assertParseError(self, argv, *needles, spec=SPEC):
        with self.assertRaises(ParseError) as cm:
            self.parse(argv, spec)
        msg = str(cm.exception)
        self.assertTrue(msg.strip(), "ParseError should carry a message")
        for n in needles:
            self.assertIn(n, msg)


class TestRuleParsing(CliTestCase):
    def test_valid_rules(self):
        self.assertEqual(parse_rules(""), [])
        self.assertEqual(parse_rules("\n  \n"), [])
        self.assertEqual(
            parse_rules("--host : str"), [Rule("host", None, "str", None, False)]
        )
        self.assertEqual(
            parse_rules("--name,-n : str"), [Rule("name", "n", "str", None, False)]
        )
        self.assertEqual(
            parse_rules("--verbose,-v : flag"),
            [Rule("verbose", "v", "flag", False, False)],
        )
        self.assertEqual(
            parse_rules("--name : str !"), [Rule("name", None, "str", None, True)]
        )
        self.assertEqual(
            parse_rules("--scale : float !"), [Rule("scale", None, "float", None, True)]
        )
        (r,) = parse_rules("--timeout,-t : float = 30")
        self.assertEqual(r, Rule("timeout", "t", "float", 30.0, False))
        self.assertIs(type(r.default), float)
        self.assertEqual(parse_rules("--offset : float = -5.5")[0].default, -5.5)
        self.assertEqual(
            parse_rules("--g : str = hello world=1")[0].default, "hello world=1"
        )

    def test_whitespace_blank_lines_and_order(self):
        self.assertEqual(
            parse_rules("  --timeout , -t:float=30  "),
            [Rule("timeout", "t", "float", 30.0, False)],
        )
        self.assertEqual(
            parse_rules("--name:str!"), [Rule("name", None, "str", None, True)]
        )
        rules = parse_rules(SPEC)
        self.assertEqual(
            [r.name for r in rules], ["timeout", "host", "verbose", "name", "offset"]
        )
        by_name = {r.name: r for r in rules}
        self.assertEqual(by_name["offset"], Rule("offset", None, "float", 0.0, False))
        self.assertEqual(by_name["verbose"], Rule("verbose", "v", "flag", False, False))

    def test_errors_type_and_default(self):
        self.assertRuleError("--count : bool = 1", "bool")
        self.assertRuleError("--count : int = 1", "int")  # int is not a type
        self.assertRuleError("--verbose : flag = true")
        self.assertRuleError("--timeout : float = abc", "abc")
        self.assertRuleError("--timeout : float = 1.5x")
        self.assertRuleError("--host : str =")

    def test_errors_required(self):
        self.assertRuleError("--name : str = bob !")
        self.assertRuleError("--verbose : flag !")

    def test_errors_duplicates(self):
        self.assertRuleError("--host : str\n--host : float", "host")
        self.assertRuleError("--timeout,-t : float\n--text,-t : str", "-t")

    def test_errors_malformed_lines(self):
        for line in [
            "--timeout float",  # missing colon
            "--timeout :",  # missing type
            "timeout : float",  # long name without dashes
            "-- : float",  # empty long name
            "--timeout,-tt : float",  # short alias too long
            "--timeout,t : float",
        ]:  # short alias without dash
            with self.subTest(line=line):
                self.assertRuleError(line)


class TestArgParsing(CliTestCase):
    def test_defaults(self):
        res = self.parse([])
        self.assertIsInstance(res, ParseResult)
        self.assertEqual(res.options, DEFAULTS)
        self.assertEqual(res.positionals, [])

    def test_option_forms_and_type_conversion(self):
        self.assertEqual(self.opts(["--timeout", "9"])["timeout"], 9.0)
        self.assertEqual(self.opts(["--timeout=9"])["timeout"], 9.0)
        self.assertEqual(self.opts(["-t", "9"])["timeout"], 9.0)
        self.assertEqual(self.opts(["-n", "bob"]), self.opts(["--name", "bob"]))
        self.assertEqual(self.opts(["--timeout", "1.5"]), dict(DEFAULTS, timeout=1.5))
        v = self.opts(["--timeout", "9"])["timeout"]
        self.assertIs(type(v), float)
        v = self.opts(["--host", "123"])["host"]
        self.assertEqual(v, "123")
        self.assertIs(type(v), str)

    def test_flags(self):
        self.assertIs(self.opts(["--verbose"])["verbose"], True)
        self.assertIs(self.opts(["-v"])["verbose"], True)
        self.assertIs(self.opts([])["verbose"], False)
        res = self.parse(["--verbose", "file.txt"])
        self.assertIs(res.options["verbose"], True)
        self.assertEqual(res.positionals, ["file.txt"])

    def test_positionals(self):
        res = self.parse(["a", "b", "c"])
        self.assertEqual(res.positionals, ["a", "b", "c"])
        self.assertEqual(res.options, DEFAULTS)
        res = self.parse(["a", "--timeout", "1", "b", "-v", "--host", "h", "c"])
        self.assertEqual(res.positionals, ["a", "b", "c"])
        self.assertEqual(res.options["timeout"], 1.0)
        self.assertEqual(res.options["host"], "h")
        self.assertIs(res.options["verbose"], True)

    def test_double_dash_terminator(self):
        res = self.parse(["-v", "--", "--timeout", "1", "-v"])
        self.assertIs(res.options["verbose"], True)
        self.assertEqual(res.options["timeout"], 30.0)
        self.assertEqual(res.positionals, ["--timeout", "1", "-v"])
        self.assertEqual(self.parse(["--", "--bogus"]).positionals, ["--bogus"])
        self.assertEqual(self.parse(["a", "--"]).positionals, ["a"])
        self.assertEqual(self.parse(["--", "--", "a"]).positionals, ["--", "a"])

    def test_tricky_values(self):
        self.assertEqual(self.opts(["--offset", "-5"])["offset"], -5.0)
        self.assertEqual(self.opts(["--offset=-5"])["offset"], -5.0)
        self.assertEqual(self.opts(["--offset", "-0.5"])["offset"], -0.5)
        self.assertEqual(self.opts(["--name", "-5"])["name"], "-5")
        self.assertEqual(self.opts(["--name=a=b"])["name"], "a=b")
        self.assertEqual(self.opts(["--name="])["name"], "")
        self.assertEqual(self.opts(["--name", "John Smith"])["name"], "John Smith")

    def test_repeats_and_purity(self):
        self.assertEqual(
            self.opts(["--timeout", "1", "--timeout", "2"])["timeout"], 2.0
        )
        self.assertEqual(self.opts(["-t", "1", "--timeout=3"])["timeout"], 3.0)
        rules = parse_rules(SPEC)
        argv = ["a", "--timeout", "1", "--", "b"]
        snapshot = list(argv)
        first = parse_args(rules, argv)
        self.assertEqual(argv, snapshot)
        second = parse_args(rules, [])
        self.assertEqual(first.options["timeout"], 1.0)
        self.assertEqual(second.options, DEFAULTS)
        self.assertEqual(second.positionals, [])

    def test_realistic_command_lines(self):
        res = self.parse(
            [
                "-v",
                "--host=example.com",
                "-t",
                "10",
                "--name",
                "a b",
                "in.txt",
                "--offset",
                "-2.5",
                "--",
                "-out.txt",
            ]
        )
        self.assertEqual(
            res.options,
            {
                "timeout": 10.0,
                "host": "example.com",
                "verbose": True,
                "name": "a b",
                "offset": -2.5,
            },
        )
        self.assertEqual(res.positionals, ["in.txt", "-out.txt"])
        for argv in (["--name", "bob"], ["-n", "bob"], ["--name=bob"]):
            self.assertEqual(self.opts(argv, REQ_SPEC)["name"], "bob")


class TestErrors(CliTestCase):
    def test_unknown_option(self):
        self.assertParseError(["--bogus"], "--bogus")
        self.assertParseError(["--bogus=1"], "--bogus")
        self.assertParseError(["-z"], "-z")
        self.assertParseError(["--timeout", "1", "file", "--bogus"], "--bogus")
        self.assertParseError(["--t", "1"], "--t")  # short name, two dashes
        self.assertParseError(["-timeout", "1"], "-timeout")  # long name, one dash

    def test_missing_value(self):
        self.assertParseError(["--timeout"], "--timeout")
        self.assertParseError(["-t"], "-t")
        self.assertParseError(["--timeout", "--verbose"], "--timeout")
        self.assertParseError(["--name", "-v"], "--name")
        self.assertParseError(["--timeout", "--", "5"], "--timeout")
        self.assertParseError(["-t", "-v", "--host", "x"], "-t")

    def test_invalid_value(self):
        self.assertParseError(["--timeout", "abc"], "--timeout", "abc")
        self.assertParseError(["--timeout=abc"], "--timeout", "abc")
        self.assertParseError(["-t", "abc"], "abc")
        self.assertParseError(["--timeout", "1.5x"], "1.5x")
        self.assertParseError(["--timeout="], "--timeout")
        self.assertParseError(["--offset", "-x"], "--offset")

    def test_missing_required(self):
        self.assertParseError([], "--name", spec=REQ_SPEC)
        self.assertParseError(["--timeout", "2", "file"], "--name", spec=REQ_SPEC)
        self.assertParseError(["--", "--name", "bob"], "--name", spec=REQ_SPEC)

    def test_flag_given_a_value(self):
        self.assertParseError(["--verbose=yes"], "--verbose")
        self.assertParseError(["--verbose="], "--verbose")


if __name__ == "__main__":
    unittest.main(verbosity=2)
