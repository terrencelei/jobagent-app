"""Connecting the student's own AI subscription.

JobAgent does not run an AI service of its own. The model work (reading postings, tailoring resumes, filling
forms) is done by the student's own AI command-line tool, signed in to the subscription they already pay for:
Claude (Claude Code), ChatGPT (Codex) or Google (Antigravity, `agy`). Signing in is the tool's own browser login,
so JobAgent never sees a password or token; the tool keeps its own credentials.

Usage lands on the student's subscription limits. When one tool is at its limit the application agent moves to
another connected one (see the engine fallback), so connecting more than one makes the run more durable.
"""
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from . import vault

# engine key -> how to find it, check it and sign it in. `status` exits 0 when signed in (agy: lists models).
PROVIDERS = {
    'claude': {'label': 'Claude', 'plan': 'Claude Pro or Max', 'binary': 'claude',
               'status': ['auth', 'status'], 'login': ['auth', 'login', '--claudeai'],
               'install': 'https://claude.com/product/claude-code'},
    'codex': {'label': 'ChatGPT (Codex)', 'plan': 'ChatGPT Plus, Pro or Team', 'binary': 'codex',
              'status': ['login', 'status'], 'login': ['login'],
              'install': 'https://developers.openai.com/codex/cli'},
    'agy': {'label': 'Google (Antigravity)', 'plan': 'Google AI Pro or Ultra', 'binary': 'agy',
            'status': ['models'], 'login': [],
            'install': 'https://antigravity.google'},
}
ORDER = ('claude', 'codex', 'agy')
CHOSEN = 'ai-engine'


def find_cli(name: str) -> Optional[str]:
    found = shutil.which(name)
    if found:
        return found
    return next((str(p) for p in (Path.home() / '.local/bin' / name, Path('/opt/homebrew/bin') / name,
                                  Path('/usr/local/bin') / name) if p.is_file() and os.access(p, os.X_OK)), None)


def _signed_in(key: str, cli: str) -> bool:
    spec = PROVIDERS[key]
    try:
        res = subprocess.run([cli, *spec['status']], capture_output=True, text=True, timeout=25, env=vault.model_env())
    except (OSError, subprocess.SubprocessError):
        return False
    if key == 'agy':
        return res.returncode == 0 and any('\t' in line for line in res.stdout.splitlines())
    return res.returncode == 0


def provider_state(key: str) -> dict:
    spec = PROVIDERS[key]
    cli = find_cli(spec['binary'])
    return {'key': key, 'label': spec['label'], 'plan': spec['plan'], 'installed': bool(cli),
            'connected': bool(cli) and _signed_in(key, cli), 'install_url': spec['install']}


def chosen() -> str:
    value = vault.get(CHOSEN)
    return value if value in PROVIDERS else ''


def state() -> dict:
    rows = [provider_state(key) for key in ORDER]
    pick = chosen()
    connected = [r['key'] for r in rows if r['connected']]
    if pick not in connected:
        pick = connected[0] if connected else ''
    return {'providers': rows, 'chosen': pick, 'ready': bool(connected)}


def choose(key: str) -> dict:
    if key not in PROVIDERS:
        raise ValueError(f'Unknown AI: {key}')
    vault.put(CHOSEN, key)
    # The application runner reads its engine from its queue file; a fresh install starts on the chosen one.
    try:
        from .services import application_runner
        application_runner.set_default_engine(key)
    except Exception:
        pass
    return state()


def start_login(key: str) -> dict:
    """Open the tool's own sign-in in the student's browser. It returns at once; the page polls `state()`."""
    spec = PROVIDERS[key]
    cli = find_cli(spec['binary'])
    if not cli:
        raise FileNotFoundError(f"{spec['label']} is not installed. Install it from {spec['install']}, then sign in here.")
    if key == 'agy':
        # Antigravity signs in on its first interactive run; open it in a terminal window the student can see.
        _open_terminal([cli])
        return {'started': True, 'terminal': True}
    subprocess.Popen([cli, *spec['login']], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env=vault.model_env(), start_new_session=True)
    return {'started': True, 'terminal': False}


def _open_terminal(argv: list):
    import sys
    cmd = ' '.join(subprocess.list2cmdline([a]) if sys.platform == 'win32' else _quote(a) for a in argv)
    if sys.platform == 'darwin':
        subprocess.Popen(['osascript', '-e', f'tell application "Terminal" to do script "{cmd}"',
                          '-e', 'tell application "Terminal" to activate'])
    elif sys.platform == 'win32':
        subprocess.Popen(['cmd', '/c', 'start', 'cmd', '/k', cmd])
    else:
        terminal = next((t for t in ('x-terminal-emulator', 'gnome-terminal', 'konsole', 'xterm') if shutil.which(t)), None)
        if not terminal:
            raise RuntimeError('No terminal found. Run "agy" in a terminal to sign in.')
        subprocess.Popen([terminal, '-e', cmd])


def _quote(text: str) -> str:
    import shlex
    return shlex.quote(text).replace('\\', '\\\\').replace('"', '\\"')


class NoAI(RuntimeError):
    """None of the supported AI tools is installed."""


def _structured(res):
    import json
    try:
        data = json.loads(res.stdout or 'null') if res.returncode == 0 else None
    except ValueError:
        return None
    return data.get('structured_output') if isinstance(data, dict) and not data.get('is_error') else None


def ask_json(prompt: str, schema: dict, system: str = '', timeout: int = 120, run=subprocess.run) -> dict:
    """One tool-free question to the student's own AI, answered as JSON matching `schema`.

    Tries the AI they chose first, then the others. Raises NoAI when none is installed, RuntimeError when none answers."""
    import json
    import tempfile
    full = f'{system}\n\n{prompt}' if system else prompt
    schema_text, env = json.dumps(schema), vault.model_env()
    errors = []
    for key in dict.fromkeys([chosen(), *ORDER]):
        cli = find_cli(PROVIDERS[key]['binary']) if key in PROVIDERS else None
        if not cli:
            continue
        with tempfile.TemporaryDirectory(prefix='jobagent-ask-') as directory:
            try:
                if key == 'claude':
                    args = [cli, '-p', '--output-format', 'json', '--json-schema', schema_text, '--tools', '', '--strict-mcp-config',
                            '--setting-sources', '', '--no-session-persistence', *(['--system-prompt', system] if system else [])]
                    answer = _structured(run(args, input=prompt, text=True, capture_output=True, env=env, cwd=directory, timeout=timeout))
                elif key == 'codex':
                    schema_file, out = Path(directory) / 'schema.json', Path(directory) / 'out.json'
                    schema_file.write_text(schema_text)
                    args = [cli, 'exec', '--skip-git-repo-check', '--ephemeral', '--ignore-user-config', '--sandbox', 'read-only',
                            '--disable', 'shell_tool', '--output-schema', str(schema_file), '-o', str(out), '-C', directory, '-']
                    res = run(args, input=full, text=True, capture_output=True, env=env, timeout=timeout)
                    answer = json.loads(out.read_text()) if res.returncode == 0 and out.exists() else None
                else:  # agy takes its prompt as an argument
                    args = [cli, f'-p={full}', '--output-format', 'json', '--json-schema', schema_text, '--sandbox']
                    answer = _structured(run(args, text=True, capture_output=True, env=env, cwd=directory, timeout=timeout))
                if answer:
                    return answer
                errors.append(f"{PROVIDERS[key]['label']} did not answer")
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                errors.append(f"{PROVIDERS[key]['label']}: {type(exc).__name__}")
    if not errors:
        raise NoAI('No AI tool is installed. Install Claude, Codex or agy and sign in.')
    raise RuntimeError('; '.join(errors))
