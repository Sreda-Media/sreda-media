"""Run against disposable PostgreSQL 18 containers and an in-process S3 emulator."""
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from moto import mock_aws

import cms_backup as backup


@mock_aws
def drill(tmp):
    repo = Path(__file__).resolve().parents[1]
    fixture = repo / "deploy/host/backup"
    project = "cms-drill-" + uuid.uuid4().hex
    identity = tmp / "age.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True)
    recipient = subprocess.check_output(["age-keygen", "-y", str(identity)], text=True).strip()
    os.environ.update(CMS_COMPOSE_PROJECT=project, SREDA_BACKUP_AGE_RECIPIENT=recipient,
                      SREDA_BACKUP_AGE_IDENTITY=str(identity),
                      CMS_RESTORE_CHECK_SQL=str(fixture / "drill-check.sql"))
    bucket = "cms-backup-drill"
    client = backup.s3()
    client.create_bucket(Bucket=bucket, ObjectLockEnabledForBucket=True)
    subprocess.run(["docker", "run", "-d", "--network", "none", "--name", project,
                    "--label", f"com.docker.compose.project={project}",
                    "--label", "com.docker.compose.service=postgres",
                    "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_USER=editor",
                    "-e", "POSTGRES_DB=cms", "postgres:18-alpine"], check=True)
    try:
        subprocess.run(["docker", "exec", project, "sh", "-ec",
                        "for i in $(seq 1 60); do pg_isready -h localhost && exit 0; sleep 1; done; exit 1"], check=True)
        with (fixture / "drill-fixture.sql").open("rb") as sql:
            subprocess.run(["docker", "exec", "-i", project, "psql", "-v", "ON_ERROR_STOP=1",
                            "-U", "editor", "-d", "cms"], stdin=sql, check=True)
        start = datetime.now(timezone.utc)
        archive = tmp / "source.age"
        backup.dump(archive)
        manifest, version = backup.upload(client, bucket, archive, start, uuid.uuid4().hex)
        backup.restore(client, bucket, manifest, version, tmp)
        backup.event("drill_completed", seconds=(backup.utc() - start).total_seconds())
        daily, _ = backup.upload(client, bucket, archive, start, uuid.uuid4().hex)
        assert "/monthly/" in manifest and "/daily/" in daily
        wrong = tmp / "wrong.key"
        subprocess.run(["age-keygen", "-o", str(wrong)], check=True)
        for key, archive_bytes in [(wrong, archive.read_bytes()), (identity, archive.read_bytes()[:-1])]:
            result = subprocess.run(["age", "-d", "-i", str(key)], input=archive_bytes,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            assert result.returncode != 0, "age accepted invalid input"
        backup.event("negative_checks_passed")
    finally:
        subprocess.run(["docker", "rm", "-fv", project], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        drill(Path(work))
