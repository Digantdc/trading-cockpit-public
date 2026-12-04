"""Locks down: the .gitignore trailing-comment trap found and fixed while
writing the first commit (WAVE_BUILD_STATE.md, W1-1, 2026-09-04): gitignore
has NO trailing-comment syntax at all. A line like

    pipeline/env.sh   # carries SEC_CONTACT

is read by git as ONE LITERAL PATTERN -- "pipeline/env.sh   # carries
SEC_CONTACT" -- which matches nothing, so the real file (which carries the
owner's email as SEC_CONTACT) was staged anyway. Only a line whose FIRST
non-whitespace character is "#" is a comment; a "#" anywhere else in a
pattern line is just a literal character. The fix was procedural: every
comment now owns its line, and this check makes sure that never quietly
regresses (e.g. someone "tidying" the file back onto fewer, denser lines).

This test needs no pipeline import -- it reads the repo's actual .gitignore
plus a synthetic defect string, so it is also the cheapest test in this
suite to run.
"""
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GITIGNORE = REPO_ROOT / ".gitignore"

# The exact secret/personal-data patterns WAVE_BUILD_STATE.md documents this
# file as protecting (W1-1's stated purpose for the "never commit" block).
SENSITIVE_PATTERNS = (
    ".paper-passphrase",
    ".paper-salt",
    "pipeline/env.sh",
    "data/paper_trades.json",
    "data/picks_log.json",
    "data/options_picks_log.json",
    "data/ibd_emails.json",
    # scheduled-job secrets (CLOUDFLARE_API_TOKEN, NTFY_TOPIC) -- B-1, 2026-09-25
    ".env",
)


def bad_gitignore_lines(text):
    """Lines that are neither blank nor a pure comment, but still contain a
    "#" -- i.e. a pattern that git will read WITH the trailing text glued on,
    because gitignore has no concept of an inline comment. Returns a list of
    (1-based line number, raw line) for every offender."""
    bad = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "#" in line:
            bad.append((lineno, line))
    return bad


class GitignoreTrailingCommentTrap(unittest.TestCase):
    def test_checker_is_not_vacuous_it_catches_the_actual_incident(self):
        """Prove the checker itself works before trusting it on the real
        file: feed it the exact line shape of the incident that was found."""
        defect_text = (
            "# a heading comment, fine on its own line\n"
            ".paper-passphrase\n"
            "pipeline/env.sh   # carries SEC_CONTACT\n"
            "data/picks_log.json\n"
        )
        bad = bad_gitignore_lines(defect_text)
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0][0], 3)
        self.assertIn("pipeline/env.sh", bad[0][1])

    def test_clean_file_has_no_false_positives(self):
        """A well-formed file -- comments on their own lines, patterns with
        no "#" at all -- must report zero offenders."""
        clean_text = (
            "# comment line\n"
            ".paper-passphrase\n"
            "\n"
            "# another comment\n"
            "pipeline/env.sh\n"
            "data/\n"
        )
        self.assertEqual(bad_gitignore_lines(clean_text), [])

    def test_real_gitignore_has_no_trailing_comment_lines(self):
        """The actual guard: the repo's own .gitignore, as it stands right
        now, must contain zero lines where a pattern and a comment share a
        line."""
        self.assertTrue(GITIGNORE.exists(), f"{GITIGNORE} not found")
        bad = bad_gitignore_lines(GITIGNORE.read_text())
        self.assertEqual(bad, [], f"trailing-comment pattern lines found: {bad}")

    def test_known_sensitive_patterns_are_present_as_clean_standalone_lines(self):
        """Belt-and-braces: the specific files this incident put at risk
        (pipeline/env.sh above all -- it carries the owner's email) must each
        appear as their OWN exact line in .gitignore, not merely as a
        substring of some other line (which the trap could produce)."""
        lines = {ln.strip() for ln in GITIGNORE.read_text().splitlines()}
        for pattern in SENSITIVE_PATTERNS:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, lines)


class SecretsAreActuallyIgnoredByGit(unittest.TestCase):
    """B-1 (2026-09-25): the weekly backup runs `git add -A` + push, so the
    files that hold scheduled-job secrets or local runtime state must be
    ignored by git itself -- checked with `git check-ignore`, not by reading
    the file, so a negation or ordering mistake is caught too."""

    PATHS = (".env", ".env.local", "atlas/CODEMAP.md", "state/ledger.sqlite",
             "state/health.json", "state/notify_state.json", "state/briefs/x.md")

    def test_git_check_ignore(self):
        import shutil, subprocess
        if not shutil.which("git") or not (REPO_ROOT / ".git").exists():
            self.skipTest("git or .git not available")
        for rel in self.PATHS:
            with self.subTest(path=rel):
                r = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", rel])
                self.assertEqual(r.returncode, 0, f"{rel} is NOT ignored by git")

    def test_example_env_stays_trackable(self):
        import shutil, subprocess
        if not shutil.which("git") or not (REPO_ROOT / ".git").exists():
            self.skipTest("git or .git not available")
        r = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", ".env.example"])
        self.assertNotEqual(r.returncode, 0, ".env.example must stay trackable")

if __name__ == "__main__":
    unittest.main()
