"""Start the production stack in a disposable project without published ports."""

import os
import secrets
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK = """
import os
from pathlib import Path
from urllib.request import urlopen
assert os.getuid() != 0
assert not Path('/app/.env').exists()
assert not Path('db.sqlite3').exists()
if __import__('sys').argv[1] == 'restored':
    assert Path('media/test').read_text() == 'ok'
else:
    Path('media/test').write_text('ok')
for path in ('/', '/catalog/', '/static/css/bootstrap.min.css'):
    with urlopen('http://127.0.0.1:8000' + path, timeout=5) as response:
        assert response.status == 200 and response.read(), path
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        env_file = Path(tmp) / "smoke.env"
        password = secrets.token_hex(24)
        env_file.write_text(
            "OER_SMOKE=isolated\nGITEA_ADMIN_USERNAME=smokeadmin\n"
            f"GITEA_ADMIN_PASSWORD={password}\n"
            "DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost,web-prod\n"
            f"DJANGO_SECRET_KEY={secrets.token_hex(32)}\n"
            f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n"
            f"GITEA_WEBHOOK_SECRET={secrets.token_hex(24)}\n"
        )
        override = Path(tmp) / "compose.yaml"
        override.write_text(
            "services:\n"
            + "".join(
                f"  {name}:\n    container_name: !reset null\n"
                "    ports: !reset []\n    restart: 'no'\n"
                for name in ("web-prod", "gitea", "db", "redis")
            )
        )
        env = dict(
            os.environ,
            COMPOSE_PROJECT_NAME="oer-smoke-" + secrets.token_hex(6),
            COMPOSE_FILE=os.pathsep.join(
                [str(ROOT / "docker-compose.yml"), str(override)]
            ),
            COMPOSE_ENV_FILES=str(env_file),
            COMPOSE_PROFILES="prod",
            OER_ENV_FILE=str(env_file),
        )
        # Limit the database to the same random credentials as the web service.
        for key in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"):
            env.pop(key, None)

        def compose(*args):
            subprocess.run(["docker", "compose", *args], cwd=ROOT, env=env, check=True)

        def check_git(phase):
            subprocess.run(
                [
                    "docker",
                    "compose",
                    "exec",
                    "-T",
                    "-e",
                    f"CHECK_PHASE={phase}",
                    "web-prod",
                    "python",
                    "manage.py",
                    "shell",
                ],
                input=(ROOT / "scripts/check_gitea.py").read_bytes(),
                cwd=ROOT,
                env=env,
                check=True,
            )

        try:
            compose("up", "--build", "--wait", "--wait-timeout", "120")
            compose("exec", "-T", "web-prod", "python", "-c", CHECK, "initial")
            compose("exec", "-T", "web-prod", "python", "manage.py", "test")
            compose(
                "exec",
                "-T",
                "gitea",
                "gitea",
                "admin",
                "user",
                "create",
                "--username",
                "smokeadmin",
                "--password",
                password,
                "--email",
                "smoke@example.org",
                "--admin",
                "--must-change-password=false",
            )
            check_git("initial")
            compose("stop", "web-prod", "gitea")
            backup = Path(tmp) / "backup"
            subprocess.run(
                ["sh", "scripts/backup.sh", str(backup)], cwd=ROOT, env=env, check=True
            )
            compose("down", "--volumes")
            compose("up", "--wait", "db")
            compose("create", "web-prod")
            subprocess.run(
                ["sh", "scripts/restore.sh", str(backup)], cwd=ROOT, env=env, check=True
            )
            compose("up", "--wait", "--wait-timeout", "120")
            compose("exec", "-T", "web-prod", "python", "-c", CHECK, "restored")
            check_git("restored")
        except subprocess.CalledProcessError:
            compose("logs", "--tail", "30", "web-prod")
            raise
        finally:
            compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    main()
