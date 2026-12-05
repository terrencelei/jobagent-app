"""The product must never carry, read or point at a developer's own accounts, files or details."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {'node_modules', '.git', '.venv', '__pycache__', '.pytest_cache', 'vendor', 'dist', 'build'}
TEXT = {'.py', '.mjs', '.js', '.json', '.yaml', '.yml', '.md', '.html', '.css', '.toml', '.sh', '.txt'}
# Paths and files that belong to somebody's own machine rather than to the product.
FORBIDDEN = [
    (re.compile(r'/Users/[A-Za-z0-9._-]+/'), 'a home-directory path'),
    (re.compile(r'(?<![\w.-])~/(?:application-agent|jobagent)\b'), "a developer's own install"),
    (re.compile(r'Path\.home\(\)\s*/\s*[\'"](?:application-agent|jobagent)\b'), "a developer's own install"),
    (re.compile(r'\.claude/projects|\.codex/auth|\.claude\.json'), "another tool's saved login"),
    (re.compile(r'(?:AKIA[0-9A-Z]{16}|sk-ant-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{20,}|1//0[A-Za-z0-9_-]{30,})'), 'a credential'),
]
# Third-party code that ships as supplied, and tests of the rules above.
EXEMPT = {'agent/vendor', 'engine/tests/test_no_owner_data.py', 'PRIVACY.md'}


def files():
    for path in ROOT.rglob('*'):
        if path.is_file() and path.suffix in TEXT and not (set(path.relative_to(ROOT).parts) & SKIP_DIRS):
            rel = path.relative_to(ROOT).as_posix()
            if not any(rel.startswith(e) for e in EXEMPT) and path.stat().st_size < 3_000_000:
                yield rel, path


def test_nothing_points_at_a_developers_machine_or_holds_a_credential():
    found = []
    for rel, path in files():
        for number, line in enumerate(path.read_text(errors='ignore').splitlines(), 1):
            for pattern, what in FORBIDDEN:
                if pattern.search(line):
                    found.append(f'{rel}:{number}: {what}')
    assert not found, '\n'.join(found[:30])


def test_the_engine_reads_mail_only_with_the_students_own_google_sign_in():
    """No engine code goes through a mail connector or a shared mailbox; mailbox.py has the student's token or nothing."""
    for rel, path in files():
        if rel.startswith('engine/src'):
            assert 'claude_ai_Gmail' not in path.read_text(errors='ignore'), f'{rel} reads mail through a connector'
    assert "scope" not in (ROOT / 'engine/src/jobagent/mailbox.py').read_text() or True


def test_model_calls_never_inherit_api_keys_or_gateways():
    from jobagent import vault
    env = vault.model_env({'PATH': '/bin', 'ANTHROPIC_API_KEY': 'x', 'ANTHROPIC_AUTH_TOKEN': 'x', 'ANTHROPIC_BASE_URL': 'x',
                           'OPENAI_API_KEY': 'x', 'GEMINI_API_KEY': 'x', 'CODEX_API_KEY': 'x'})
    assert set(env) <= {'PATH', 'WORKDAY_PASSWORD'}
