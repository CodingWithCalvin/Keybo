"""Run the tagged changelog and publication steps without contacting GitHub."""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


WORKFLOW = Path(__file__).resolve().parents[1] / '.github/workflows/release.yml'
TAG = 'release/v1.2.3'


@pytest.fixture(scope='module')
def steps():
    return yaml.safe_load(WORKFLOW.read_text(encoding='utf-8'))['jobs']['publish']['steps']


@pytest.mark.parametrize(('heading', 'expected'), [
    ('[Keybo 1.2.3](https://example.com/release) (2026-12-07)', '- Released.'),
    ('v1.2.3 - 2026-12-07', '- Released.'),
    ('Keybo 1.2.30', '- Pending.'),
    ('Keybo 1.2.3-rc.1', '- Pending.'),
])
def test_tagged_changelog(tmp_path, steps, heading, expected):
    changelog = f'# Changes\n\n## Unreleased\n\n- Pending.\n\n## {heading}\n\n- Released.\n\n## Older\n\n- Old.'
    (tmp_path / 'CHANGELOG.md').write_text(changelog, encoding='utf-8')
    script = next(step['run'] for step in steps if step.get('id') == 'changelog')
    env = dict(os.environ, RUNNER_TEMP=str(tmp_path), RELEASE_TAG=TAG)
    subprocess.run([sys.executable, '-c', script], cwd=tmp_path, env=env, check=True)
    assert (tmp_path / 'keybo-release-notes.md').read_text(encoding='utf-8') == expected


@pytest.mark.parametrize('state', ['new', 'draft', 'matching', 'mismatch'])
def test_publish_release(tmp_path, steps, state):
    # Run the Ubuntu publishing step under Bash, with a shell function in place of gh.
    bash = shutil.which('bash')
    if os.name == 'nt':
        git = shutil.which('git')
        bash = Path(git).resolve().parents[1] / 'bin/bash.exe' if git else None
    if not bash or not Path(bash).is_file():
        pytest.skip('Bash is required to test the GitHub Actions publish step')
    stub = r"""
    gh() {
      printf '%s\0' "$@" >> calls
      printf '\0' >> calls
      case "$1 $2" in
        'release view') [[ "$STATE" != new ]] || return 1; echo "$STATE" ;;
        'api repos/{owner}/{repo}/releases/generate-notes') echo 'Generated notes' ;;
      esac
    }
    """
    zip_bytes = b'test plugin'
    (tmp_path / 'Keybo.zip').write_bytes(zip_bytes)
    notes = tmp_path / 'keybo-release-notes.md'
    notes.write_text('- Changes.' if state == 'draft' else '', encoding='utf-8')
    result_state = 'sha256:' + hashlib.sha256(zip_bytes).hexdigest() if state == 'matching' else state
    env = dict(os.environ, STATE=result_state, RELEASE_TAG=TAG, RUNNER_TEMP='.',
               GH_REPO='owner/repo', GITHUB_SHA='tagged-commit', GITHUB_SERVER_URL='https://github.com')
    publish = next(s['run'] for s in steps if s.get('name') == 'Publish release')
    result = subprocess.run([str(bash), '-e', '-o', 'pipefail', '-c', stub + publish], cwd=tmp_path, env=env)
    log = (tmp_path / 'calls').read_bytes().decode()
    calls = [entry.split('\0') for entry in log.split('\0\0') if entry]
    assert calls[0][:3] == ['release', 'view', TAG]
    assert (result.returncode == 0) == (state != 'mismatch')
    if state == 'new':
        assert calls[1][:2] == ['api', 'repos/{owner}/{repo}/releases/generate-notes']
        assert calls[2] == ['release', 'create', TAG, 'Keybo.zip', '--verify-tag', '--title', 'Keybo v1.2.3',
                            '--notes-file', './keybo-release-notes.md']
        assert 'Generated notes' in notes.read_text()
        assert 'https://github.com/owner/repo/blob/tagged-commit/CHANGELOG.md' in notes.read_text()
    elif state == 'draft':
        assert calls[1] == ['release', 'upload', TAG, 'Keybo.zip', '--clobber']
        assert calls[2] == ['release', 'edit', TAG, '--title', 'Keybo v1.2.3', '--notes-file',
                            './keybo-release-notes.md', '--draft=false']
        assert notes.read_text() == '- Changes.'
    else:
        assert len(calls) == 1
