"""Encrypted CMS PostgreSQL backups to a versioned S3 Object Lock bucket (Linux)."""
import argparse
import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def utc():
    return datetime.now(timezone.utc)


def event(name, **fields):
    print(json.dumps({"timestamp": utc().isoformat(), "component": "cms-backup",
                      "event": name, **fields}), flush=True)


def ping(suffix=""):
    url = os.environ["CMS_BACKUP_PING_URL"]
    if not url.startswith("https://"):
        raise ValueError("HTTPS heartbeat required")
    with urllib.request.urlopen(url.rstrip("/") + suffix, timeout=15) as response:
        if response.status != 200:
            raise RuntimeError("heartbeat rejected")


def heartbeat_enabled():
    return bool(os.environ.get("CMS_BACKUP_PING_URL"))


def write_metric(state, start):
    # node_exporter работает не от владельца: каталог должен быть traversable,
    # snapshots внутри остаются 0700.
    os.chmod(state, 0o755)
    metrics = state / "cms_backup.prom.tmp"
    metrics.write_text(f'cms_backup_last_success_timestamp_seconds {start.timestamp()}\n')
    os.chmod(metrics, 0o644)
    metrics.replace(state / "cms_backup.prom")
    os.chmod(state / "cms_backup.prom", 0o644)


def s3():
    return boto3.client("s3", config=Config(retries={"mode": "standard", "max_attempts": 4}))


def dump(path):
    project = os.environ.get("CMS_COMPOSE_PROJECT", "sreda-cms-staging")
    ids = subprocess.check_output([
        "docker", "ps", "--filter", f"label=com.docker.compose.project={project}",
        "--filter", "label=com.docker.compose.service=postgres", "--format", "{{.ID}}",
    ], text=True).split()
    if len(ids) != 1:
        raise RuntimeError("expected one running CMS postgres container")
    cmd = ['docker', 'exec', ids[0], 'sh', '-ec',
           'exec pg_dump --format=custom --compress=3 --no-owner --no-acl '
           '-U "$POSTGRES_USER" -d "$POSTGRES_DB"']
    with path.open("xb") as out, subprocess.Popen(cmd, stdout=subprocess.PIPE) as pg:
        try:
            subprocess.run(["age", "-r", os.environ["SREDA_BACKUP_AGE_RECIPIENT"]],
                           stdin=pg.stdout, stdout=out, check=True)
        finally:
            pg.stdout.close()
        if pg.wait():
            raise RuntimeError("pg_dump failed")


def read_object(client, bucket, key, version, output=None):
    digest = hashlib.sha256()
    with client.get_object(Bucket=bucket, Key=key, VersionId=version)["Body"] as body:
        for chunk in iter(lambda: body.read(1024 * 1024), b""):
            digest.update(chunk)
            if output:
                output.write(chunk)
    return digest.hexdigest()


def upload(client, bucket, path, start, run):
    prefix = "cms/" + os.environ.get("CMS_COMPOSE_PROJECT", "sreda-cms-staging") + "/"
    monthly = prefix + "monthly/" + start.strftime("%Y-%m") + "/"
    existing = client.list_objects_v2(Bucket=bucket, Prefix=monthly + "manifests/", MaxKeys=1)
    tier = prefix + "daily/" if existing.get("KeyCount") else monthly
    until = start + timedelta(days=30 if tier.endswith("daily/") else 93)
    lock = dict(ObjectLockMode="COMPLIANCE", ObjectLockRetainUntilDate=until)
    key = tier + "dumps/" + run + ".age"
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        f.seek(0)
        md5 = hashlib.file_digest(f, "md5").digest()
        f.seek(0)
        response = client.put_object(Bucket=bucket, Key=key, Body=f, **lock,
                                     ContentMD5=base64.b64encode(md5).decode())
    version = response["VersionId"]
    head = client.head_object(Bucket=bucket, Key=key, VersionId=version)
    if (version == "null" or head["ContentLength"] != path.stat().st_size
            or head.get("ObjectLockMode") != "COMPLIANCE"
            or head["ObjectLockRetainUntilDate"].timestamp() < int(until.timestamp())
            or read_object(client, bucket, key, version) != digest):
        raise RuntimeError("offsite verification failed")
    manifest = dict(snapshot=start.isoformat(), postgres_major=18, key=key, version=version,
                    sha256=digest, size=head["ContentLength"], run=run)
    name = tier + "manifests/" + run + ".json"
    payload = json.dumps(manifest).encode()
    response = client.put_object(Bucket=bucket, Key=name, Body=payload, **lock,
                                 ContentMD5=base64.b64encode(hashlib.md5(payload).digest()).decode())
    event("offsite_verified", manifest=name, manifest_version=response["VersionId"], **manifest)
    return name, response["VersionId"]


def restore(client, bucket, name, version, tmp):
    with client.get_object(Bucket=bucket, Key=name, VersionId=version)["Body"] as body:
        manifest = json.load(body)
    path = tmp / "dump.age"
    with path.open("xb") as out:
        digest = read_object(client, bucket, manifest["key"], manifest["version"], out)
    if digest != manifest["sha256"] or path.stat().st_size != manifest["size"]:
        raise ValueError("invalid encrypted dump")
    container = "cms-restore-" + uuid.uuid4().hex
    subprocess.run(["docker", "run", "-d", "--network", "none", "--name", container,
                    "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "postgres:18-alpine"], check=True)
    try:
        subprocess.run(["docker", "exec", container, "sh", "-ec",
                        "for i in $(seq 1 60); do pg_isready -h localhost && exit 0; sleep 1; done; exit 1"], check=True)
        subprocess.run(["docker", "exec", container, "createdb", "-U", "postgres", "drill"], check=True)
        with subprocess.Popen(["age", "-d", "-i", os.environ["SREDA_BACKUP_AGE_IDENTITY"],
                               str(path)], stdout=subprocess.PIPE) as decrypted:
            try:
                subprocess.run(["docker", "exec", "-i", container, "pg_restore", "-U", "postgres",
                                "-d", "drill", "--exit-on-error", "--no-owner", "--no-acl"],
                               stdin=decrypted.stdout, check=True)
            finally:
                decrypted.stdout.close()
            if decrypted.wait():
                raise RuntimeError("decryption failed")
        with open(os.environ["CMS_RESTORE_CHECK_SQL"], "rb") as sql:
            subprocess.run(["docker", "exec", "-i", container, "psql", "-X", "-q",
                            "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "drill"], stdin=sql, check=True)
        event("restore_verified", run=manifest["run"], snapshot=manifest["snapshot"])
    finally:
        subprocess.run(["docker", "rm", "-fv", container], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup")
    commands.add_parser("measure")
    commands.add_parser("local")
    drill = commands.add_parser("restore")
    drill.add_argument("manifest")
    drill.add_argument("version")
    args = parser.parse_args()
    os.umask(0o077)
    start = utc()
    run = start.strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex
    state = Path(os.environ.get("CMS_BACKUP_STATE", Path.home() / ".local/state/sreda-cms-backup"))
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / "lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=state) as directory:
            tmp = Path(directory)
            if args.command == "restore":
                restore(s3(), os.environ["CMS_BACKUP_BUCKET"], args.manifest, args.version, tmp)
                event("drill_completed", seconds=(utc()-start).total_seconds())
                return
            try:
                event("backup_started", run=run)
                path = tmp / "dump.age"
                dump(path)
                event("encrypted", run=run, bytes=path.stat().st_size)
                if args.command == "measure":
                    return
                if args.command == "local":
                    snapshots = state / "snapshots"
                    snapshots.mkdir(mode=0o700, exist_ok=True)
                    with path.open("rb") as encrypted:
                        digest = hashlib.file_digest(encrypted, "sha256").hexdigest()
                        os.fsync(encrypted.fileno())
                    (tmp / "SHA256SUMS").write_text(f"{digest}  dump.age\n", encoding="ascii")
                    destination = snapshots / run
                    shutil.move(str(tmp), destination)
                    copies = sorted(
                        (item for item in snapshots.iterdir()
                         if re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{32}", item.name)
                         and item.is_dir() and not item.is_symlink()),
                        reverse=True,
                    )
                    for old in copies[30:]:
                        shutil.rmtree(old)
                    event("local_backup_saved", run=run, path=str(destination), sha256=digest)
                    write_metric(state, start)
                    if heartbeat_enabled():
                        ping()
                    return
                upload(s3(), os.environ["CMS_BACKUP_BUCKET"], path, start, run)
                write_metric(state, start)
                ping()
            except Exception:
                if args.command == "backup" or (args.command == "local" and heartbeat_enabled()):
                    try:
                        ping("/fail")
                    except Exception:
                        event("heartbeat_failed", run=run)
                raise


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        event("failed", error=type(exc).__name__,
              code=exc.response["Error"]["Code"] if isinstance(exc, ClientError) else None)
        sys.exit(1)
