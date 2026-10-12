"""Upload release artifacts to Cloudflare R2 and publish update manifests."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import mimetypes
import os
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import boto3
from botocore.config import Config as BotoConfig
from packaging import version as packaging_version


ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


from src import __version__
from src.core.config import Config
from src.utils.logger import log


DEFAULT_PREFIX = "coretax-auto"
DEFAULT_ZIP_EXCLUDES = [
    "venv",
    ".venv",
    "dist",
    ".git",
    "__pycache__",
    "*.pyc",
    ".ruff_cache",
    ".pytest_cache",
    "logs",
    "data",
    "config/settings.yaml",
    "config/*.bak*",
    ".env",
    "update_installer.bat",
    "tests",
]


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Upload a release artifact to Cloudflare R2 and update latest.json"
    )
    parser.add_argument(
        "artifact",
        type=Path,
        help="Path to release artifact file or directory. If directory is provided, zip can be generated automatically",
    )
    parser.add_argument(
        "--version",
        dest="release_version",
        help="Release version to publish. If omitted, version is inferred from artifact filename and falls back to src.__version__",
    )
    parser.add_argument(
        "--notes",
        help="Release notes stored in latest.json",
    )
    parser.add_argument(
        "--prefix",
        default=DEFAULT_PREFIX,
        help="Bucket key prefix for artifacts and manifest. Default: coretax-auto",
    )
    parser.add_argument(
        "--public-base-url",
        help="Override public download base URL. Defaults to update.r2.public_custom_domain",
    )
    parser.add_argument(
        "--endpoint-url",
        help="Override R2 endpoint URL from config",
    )
    parser.add_argument(
        "--bucket-name",
        help="Override bucket name from config",
    )
    parser.add_argument(
        "--access-key",
        help="Override access key from config",
    )
    parser.add_argument(
        "--secret-key",
        help="Override secret key from config",
    )
    parser.add_argument(
        "--config-path",
        default="config/settings.yaml",
        help="Path to YAML config relative to project root. Default: config/settings.yaml",
    )
    parser.add_argument(
        "--write-local-manifest",
        action="store_true",
        help="Also overwrite config/latest.json with the new manifest",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the planned uploads without sending anything to R2",
    )
    parser.add_argument(
        "--zip-name",
        help="Custom output zip filename when artifact input is a directory",
    )
    parser.add_argument(
        "--zip-output-dir",
        type=Path,
        help="Output directory for generated zip when artifact input is a directory (default: dist)",
    )
    parser.add_argument(
        "--zip-exclude",
        action="append",
        default=[],
        help="Directory or file name to exclude when generating zip from a directory (can be repeated)",
    )
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="Generate zip artifact (if input is a directory) and exit without uploading",
    )
    return parser


def resolve_input_path(input_path: Path) -> Path:
    """Resolve and validate artifact input path (file or directory)."""
    resolved_path = input_path.expanduser()
    if not resolved_path.is_absolute():
        resolved_path = (ROOT_DIR / resolved_path).resolve()

    if not resolved_path.exists():
        raise FileNotFoundError(f"Artifact not found: {resolved_path}")

    return resolved_path


def build_generated_zip_path(
    source_dir: Path,
    release_version: str,
    zip_name: str | None,
    zip_output_dir: Path | None,
) -> Path:
    """Build output path for generated zip artifact."""
    if zip_output_dir:
        output_dir = zip_output_dir.expanduser()
        if not output_dir.is_absolute():
            output_dir = (ROOT_DIR / output_dir).resolve()
    else:
        output_dir = ROOT_DIR / "dist"

    output_dir.mkdir(parents=True, exist_ok=True)

    if zip_name:
        filename = zip_name if zip_name.lower().endswith(".zip") else f"{zip_name}.zip"
    else:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        filename = f"{source_dir.name}-v{release_version}-{timestamp}.zip"

    return output_dir / filename


def generate_zip_from_directory(source_dir: Path, zip_path: Path) -> Path:
    """Generate a zip archive from the given source directory."""
    return generate_zip_from_directory_with_excludes(source_dir, zip_path, [])


def normalize_excludes(excludes: list[str]) -> list[str]:
    """Normalize exclude patterns (strip whitespace and surrounding slashes)."""
    normalized: list[str] = []
    for item in excludes:
        cleaned = item.strip().replace("\\", "/").strip("/")
        if cleaned and cleaned not in normalized:
            normalized.append(cleaned)
    return normalized


def should_exclude(relative_path: PurePosixPath, patterns: list[str]) -> bool:
    """Return True if the path matches any pattern.

    A pattern matches the full posix path or any single path segment (fnmatch).
    """
    full = relative_path.as_posix()
    parts = relative_path.parts
    for pattern in patterns:
        if fnmatch.fnmatchcase(full, pattern):
            return True
        if any(fnmatch.fnmatchcase(part, pattern) for part in parts):
            return True
    return False


def generate_zip_from_directory_with_excludes(
    source_dir: Path,
    zip_path: Path,
    excludes: list[str],
) -> Path:
    """Generate a zip archive while excluding paths by pattern."""
    exclude_names = normalize_excludes(excludes)
    source_dir = source_dir.resolve()
    zip_path = zip_path.resolve()

    included_files = 0
    log.info(
        f"Generating zip from directory {source_dir} -> {zip_path} with excludes: {exclude_names}"
    )

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
        for root, dirs, files in os.walk(source_dir):
            root_path = Path(root)
            rel_dir = root_path.relative_to(source_dir)

            # Avoid descending into excluded directories.
            dirs[:] = [
                directory
                for directory in dirs
                if not should_exclude(PurePosixPath((rel_dir / directory).as_posix()), exclude_names)
                and (root_path / directory).resolve() != zip_path.parent
            ]

            for filename in files:
                file_path = root_path / filename

                if zip_path == file_path.resolve():
                    continue

                relative_path = file_path.relative_to(source_dir)
                if should_exclude(PurePosixPath(relative_path.as_posix()), exclude_names):
                    continue

                zip_file.write(file_path, arcname=relative_path.as_posix())
                included_files += 1

    if included_files == 0:
        log.warning("Generated zip has 0 files. Check source directory and exclude patterns.")

    return zip_path


def infer_version_from_filename(filename: str) -> str | None:
    """Try to infer a semantic version from the artifact filename."""
    match = re.search(r"[vV]?(\d+\.\d+\.\d+)", filename)
    return match.group(1) if match else None


def resolve_release_version(artifact_path: Path, explicit_version: str | None) -> str:
    """Resolve and validate the version that will be published.

    Resolution order:
    1. Explicit --version argument
    2. Version inferred from artifact filename (file inputs only)
    3. src.__version__ fallback (always used for directory inputs)
    """
    if artifact_path.is_dir():
        inferred_version = None
    else:
        inferred_version = infer_version_from_filename(artifact_path.name)

    if explicit_version:
        release_version = explicit_version
    elif inferred_version:
        release_version = inferred_version
    else:
        release_version = __version__

    packaging_version.parse(release_version)

    if inferred_version and release_version != inferred_version:
        log.warning(
            f"Artifact filename version {inferred_version} does not match release version {release_version}"
        )

    if not explicit_version and inferred_version:
        log.info(f"Release version inferred from artifact filename: {release_version}")
    elif not explicit_version and not inferred_version:
        log.info(f"Artifact filename has no semantic version, using src.__version__: {release_version}")

    return release_version


def load_config(config_path: str) -> Config:
    """Load application config from the requested path."""
    config = Config()
    config.load_config(config_path)
    return config


def resolve_r2_settings(config: Config, args: argparse.Namespace) -> dict:
    """Resolve R2 settings from CLI overrides and application config."""
    r2_config = config.get("update.r2", {}) or {}

    settings = {
        "endpoint_url": args.endpoint_url or r2_config.get("endpoint_url"),
        "bucket_name": args.bucket_name or r2_config.get("bucket_name"),
        "access_key": args.access_key or r2_config.get("access_key"),
        "secret_key": args.secret_key or r2_config.get("secret_key"),
        "public_base_url": args.public_base_url or r2_config.get("public_custom_domain"),
    }

    missing = [
        key
        for key in ["endpoint_url", "bucket_name", "access_key", "secret_key"]
        if not settings[key]
    ]
    if missing:
        missing_text = ", ".join(missing)
        raise ValueError(f"Missing R2 configuration values: {missing_text}")

    if not settings["public_base_url"]:
        raise ValueError(
            "Missing public base URL. Set update.r2.public_custom_domain or pass --public-base-url."
        )

    return settings


def build_manifest(public_base_url: str, prefix: str, artifact_name: str, release_version: str, notes: str | None, sha256: str) -> dict:
    """Build manifest payload consumed by the updater."""
    cleaned_base_url = public_base_url.rstrip("/")
    cleaned_prefix = prefix.strip("/")
    artifact_url = f"{cleaned_base_url}/{cleaned_prefix}/{artifact_name}"

    return {
        "version": release_version,
        "url": artifact_url,
        "release_date": datetime.now(timezone.utc).isoformat(),
        "notes": notes or f"Automated upload of v{release_version}",
        "sha256": sha256,
    }


def compute_sha256(file_path: Path) -> str:
    """Compute the SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_s3_client(settings: dict):
    """Create an authenticated R2 client."""
    return boto3.client(
        "s3",
        endpoint_url=settings["endpoint_url"],
        aws_access_key_id=settings["access_key"],
        aws_secret_access_key=settings["secret_key"],
        config=BotoConfig(signature_version="s3v4"),
    )


def upload_artifact(s3_client, bucket_name: str, artifact_path: Path, object_key: str) -> None:
    """Upload the artifact file to R2."""
    content_type = mimetypes.guess_type(artifact_path.name)[0] or "application/octet-stream"
    extra_args = {"ContentType": content_type}
    log.info(f"Uploading artifact {artifact_path} to s3://{bucket_name}/{object_key}")
    s3_client.upload_file(str(artifact_path), bucket_name, object_key, ExtraArgs=extra_args)


def upload_manifest(s3_client, bucket_name: str, object_key: str, manifest: dict) -> None:
    """Upload a JSON manifest to R2."""
    body = json.dumps(manifest, indent=2).encode("utf-8")
    log.info(f"Uploading manifest to s3://{bucket_name}/{object_key}")
    s3_client.put_object(
        Bucket=bucket_name,
        Key=object_key,
        Body=body,
        ContentType="application/json",
        CacheControl="no-store, max-age=0",
    )


def write_local_manifest(manifest: dict) -> Path:
    """Write manifest to config/latest.json for local tracking."""
    manifest_path = ROOT_DIR / "config" / "latest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def main() -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args()

    try:
        artifact_input_path = resolve_input_path(args.artifact)
        if artifact_input_path.is_file() and args.zip_name:
            log.warning("--zip-name is ignored when artifact input is already a file")
        if artifact_input_path.is_file() and args.zip_exclude:
            log.warning("--zip-exclude is ignored when artifact input is already a file")

        release_version = resolve_release_version(artifact_input_path, args.release_version)

        artifact_path = artifact_input_path
        generated_zip = False

        if artifact_input_path.is_dir():
            effective_excludes = sorted(set(DEFAULT_ZIP_EXCLUDES + args.zip_exclude))
            planned_zip_path = build_generated_zip_path(
                source_dir=artifact_input_path,
                release_version=release_version,
                zip_name=args.zip_name,
                zip_output_dir=args.zip_output_dir,
            )

            if args.dry_run and not args.generate_only:
                artifact_path = planned_zip_path
                generated_zip = True
                log.info(f"Dry-run: zip would be generated at {artifact_path}")
                log.info(f"Dry-run: zip excludes would be {effective_excludes}")
            else:
                artifact_path = generate_zip_from_directory_with_excludes(
                    artifact_input_path,
                    planned_zip_path,
                    effective_excludes,
                )
                generated_zip = True
                log.info(f"Zip generated at {artifact_path}")

        if args.generate_only:
            if artifact_input_path.is_dir():
                print(f"Zip generated: {artifact_path}")
            else:
                print(f"Input is already a file, nothing generated: {artifact_path}")
            return 0

        config = load_config(args.config_path)
        settings = resolve_r2_settings(config, args)

        prefix = args.prefix.strip("/") or DEFAULT_PREFIX
        artifact_key = f"{prefix}/{artifact_path.name}"
        if artifact_path.name == "latest.json":
            raise ValueError("Artifact filename cannot be latest.json because it would overwrite the update manifest")

        if args.dry_run and generated_zip and not artifact_path.exists():
            artifact_sha256 = "0" * 64  # dry-run: zip not generated
        else:
            artifact_sha256 = compute_sha256(artifact_path)

        manifest = build_manifest(
            public_base_url=settings["public_base_url"],
            prefix=prefix,
            artifact_name=artifact_path.name,
            release_version=release_version,
            notes=args.notes,
            sha256=artifact_sha256,
        )

        root_manifest_key = "latest.json"
        prefixed_manifest_key = f"{prefix}/latest.json"

        log.info(f"Release version: {release_version}")
        log.info(f"Artifact path: {artifact_path}")
        log.info(f"Public URL: {manifest['url']}")
        if generated_zip:
            log.info("Artifact source was a directory and has zip generation enabled")

        if args.dry_run:
            print("Dry run summary")
            print(f"- bucket: {settings['bucket_name']}")
            print(f"- artifact key: {artifact_key}")
            print(f"- manifest key: {prefixed_manifest_key}")
            print(f"- compatibility manifest key: {root_manifest_key}")
            print(json.dumps(manifest, indent=2))
            if args.write_local_manifest:
                print(f"- local manifest: {ROOT_DIR / 'config' / 'latest.json'}")
            return 0

        s3_client = create_s3_client(settings)
        upload_artifact(s3_client, settings["bucket_name"], artifact_path, artifact_key)
        upload_manifest(s3_client, settings["bucket_name"], prefixed_manifest_key, manifest)
        upload_manifest(s3_client, settings["bucket_name"], root_manifest_key, manifest)

        if args.write_local_manifest:
            local_manifest_path = write_local_manifest(manifest)
            log.info(f"Local manifest updated at {local_manifest_path}")

        print("Upload completed successfully")
        print(f"Artifact: s3://{settings['bucket_name']}/{artifact_key}")
        print(f"Manifest: s3://{settings['bucket_name']}/{prefixed_manifest_key}")
        print(f"Compatibility manifest: s3://{settings['bucket_name']}/{root_manifest_key}")
        print(f"Public URL: {manifest['url']}")
        return 0

    except Exception as exc:
        log.error(f"Upload failed: {exc}")
        print(f"Upload failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())