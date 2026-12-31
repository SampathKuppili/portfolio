"""Backup & Restore service layer for all registered dashboard modules.

Creates portable, integrity-checked ZIP archives containing:
  - manifest.json : metadata, record counts, module list, SHA-256 checksum
  - data.json     : Django JSON fixture of the selected modules
  - media/<path>  : binary uploads read/written through Django's default_storage

Restores support both saved server-side archives and uploaded .zip / .json files,
with safe Merge (upsert + PK remapping) and Replace modes, automatic safety
snapshots, Zip-Slip protection, allowlisted models, and sequence resets.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

import django
from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core import serializers
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.color import no_style
from django.db import IntegrityError, connection, models, transaction
from django.utils.text import slugify

from dashboard.registry import GROUP_ORDER, MODULES, MODULE_MAP

BACKUP_FORMAT = 'portfolio-backup'
BACKUP_VERSION = 1

# Safety limits for archive uploads & extraction
MAX_UPLOAD_BYTES = 100 * 1024 * 1024       # 100 MB compressed upload
MAX_TOTAL_UNCOMPRESSED = 250 * 1024 * 1024  # 250 MB extracted data + media
MAX_SINGLE_FILE_BYTES = 25 * 1024 * 1024   # 25 MB per single media file
MAX_ARCHIVE_ENTRIES = 5000

SAFE_FILENAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,140}\.(zip|json)$')

# Topological restore order (parents before children)
RESTORE_ORDER = [
    'users',
    'site-settings',
    'profiles',
    'social-links',
    'technologies',
    'skill-categories',
    'skills',
    'projects',
    'project-images',
    'experiences',
    'experience-points',
    'education',
    'certifications',
    'blog-categories',
    'blog-tags',
    'blog-posts',
    'contacts',
]

# Child slug -> parent slugs it references (for UI hints)
MODULE_DEPENDENCIES = {
    'social-links': ['profiles'],
    'skills': ['skill-categories'],
    'project-images': ['projects'],
    'projects': ['technologies'],
    'experience-points': ['experiences'],
    'blog-posts': ['blog-categories', 'blog-tags', 'users'],
}


def _model_label(model_cls) -> str:
    return f'{model_cls._meta.app_label}.{model_cls._meta.model_name}'


SLUG_TO_MODEL = {m.slug: m.model for m in MODULES}
MODEL_TO_SLUG = {_model_label(m.model): m.slug for m in MODULES}
ALLOWED_MODEL_LABELS = set(MODEL_TO_SLUG.keys())


class BackupError(Exception):
    """Raised when a backup or restore operation fails validation or execution."""


def get_backup_dir() -> Path:
    """Return the server-side directory where backup archives are stored."""
    configured = getattr(settings, 'BACKUP_ROOT', None)
    backup_dir = Path(configured) if configured else Path(settings.BASE_DIR) / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    return backup_dir


def format_bytes(num_bytes: int | float | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return '0 B'
    size = float(num_bytes)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{size:.0f} B' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024
    return f'{size:.1f} GB'


def _normalize_storage_path(name: str) -> str:
    """Normalize a storage path to forward slashes and reject traversal."""
    if not name or '\x00' in name:
        raise BackupError('Invalid file path in backup.')
    cleaned = name.replace('\\', '/').strip()
    if cleaned.startswith('/') or re.match(r'^[A-Za-z]:', cleaned):
        raise BackupError(f'Absolute paths are not allowed: {name}')
    parts = [p for p in PurePosixPath(cleaned).parts if p not in ('', '.')]
    if not parts or any(p == '..' for p in parts):
        raise BackupError(f'Unsafe relative path in backup: {name}')
    return '/'.join(parts)


def _get_file_fields(model_cls) -> list[models.FileField]:
    return [f for f in model_cls._meta.concrete_fields if isinstance(f, models.FileField)]


def _ordered_slugs(slugs: list[str] | set[str] | None) -> list[str]:
    if not slugs:
        return list(RESTORE_ORDER)
    requested = {s for s in slugs if s in SLUG_TO_MODEL}
    ordered = [s for s in RESTORE_ORDER if s in requested]
    for s in sorted(requested):
        if s not in ordered:
            ordered.append(s)
    return ordered


def _get_unique_lookup_candidates(model_cls, fields_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Build lookup kwargs for unique natural identifiers to support smart merge."""
    candidates: list[dict[str, Any]] = []
    # Single-column unique fields (prefer username, slug, name)
    priority = {'username': 0, 'slug': 1, 'name': 2}
    unique_fields = sorted(
        [
            f for f in model_cls._meta.concrete_fields
            if f.unique and not f.primary_key and not f.is_relation and f.name in fields_dict
        ],
        key=lambda f: priority.get(f.name, 10),
    )
    for f in unique_fields:
        val = fields_dict.get(f.name)
        if val not in (None, ''):
            candidates.append({f.name: val})

    # UniqueConstraint multi-column constraints (e.g. SocialLink(profile, platform))
    for constraint in model_cls._meta.constraints:
        if isinstance(constraint, models.UniqueConstraint) and constraint.fields:
            lookup = {}
            ok = True
            for fname in constraint.fields:
                if fname not in fields_dict:
                    ok = False
                    break
                val = fields_dict[fname]
                if val in (None, ''):
                    ok = False
                    break
                field_obj = model_cls._meta.get_field(fname)
                key = f'{fname}_id' if field_obj.is_relation else fname
                lookup[key] = val
            if ok and lookup:
                candidates.append(lookup)

    return candidates


def get_module_inventory() -> dict[str, Any]:
    """Return live record and media counts grouped by dashboard module group."""
    groups_map: dict[str, list[dict[str, Any]]] = {g: [] for g in GROUP_ORDER}
    total_records = 0
    total_media_files = 0
    total_media_bytes = 0
    seen_media: set[str] = set()

    for mod in MODULES:
        count = mod.model.objects.count()
        total_records += count
        file_fields = _get_file_fields(mod.model)
        mod_media_count = 0
        if file_fields and count > 0:
            field_names = [f.name for f in file_fields]
            for row in mod.model.objects.values_list(*field_names):
                for raw_path in row:
                    if not raw_path:
                        continue
                    try:
                        norm = _normalize_storage_path(str(raw_path))
                    except BackupError:
                        continue
                    mod_media_count += 1
                    if norm not in seen_media:
                        seen_media.add(norm)
                        try:
                            if default_storage.exists(norm):
                                total_media_files += 1
                                total_media_bytes += default_storage.size(norm)
                        except Exception:
                            pass

        deps = MODULE_DEPENDENCIES.get(mod.slug, [])
        dep_names = [MODULE_MAP[d].name for d in deps if d in MODULE_MAP]

        groups_map[mod.group].append({
            'slug': mod.slug,
            'name': mod.name,
            'singular': mod.singular,
            'icon': mod.icon,
            'accent': mod.accent,
            'group': mod.group,
            'count': count,
            'media_count': mod_media_count,
            'has_media': bool(file_fields),
            'dependencies': deps,
            'dependency_names': dep_names,
            'is_sensitive': mod.slug in ('users', 'contacts'),
        })

    groups = [
        {'name': g, 'items': groups_map[g]}
        for g in GROUP_ORDER
        if groups_map[g]
    ]
    return {
        'groups': groups,
        'total_modules': len(MODULES),
        'total_records': total_records,
        'total_media_files': total_media_files,
        'total_media_bytes': total_media_bytes,
        'total_media_size': format_bytes(total_media_bytes),
    }


def resolve_backup_path(filename: str) -> Path:
    """Safely resolve a saved backup filename strictly inside BACKUP_ROOT."""
    if not filename or os.path.basename(filename) != filename:
        raise BackupError('Invalid backup filename.')
    if not SAFE_FILENAME_RE.match(filename):
        raise BackupError('Invalid backup filename format.')
    backup_dir = get_backup_dir().resolve()
    target = (backup_dir / filename).resolve()
    if target.parent != backup_dir:
        raise BackupError('Invalid backup path.')
    if not target.is_file():
        raise BackupError('Backup file was not found.')
    return target


def _build_backup_filename(note: str = '', prefix: str = 'backup', ext: str = 'zip') -> str:
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    tag = slugify(note)[:32].strip('-') if note else ''
    parts = [prefix, stamp]
    if tag:
        parts.append(tag)
    base = '_'.join(parts)
    candidate = f'{base}.{ext}'
    backup_dir = get_backup_dir()
    counter = 2
    while (backup_dir / candidate).exists():
        candidate = f'{base}_{counter}.{ext}'
        counter += 1
    return candidate


def create_backup(
    module_slugs: list[str] | None = None,
    include_media: bool = True,
    note: str = '',
    created_by: str = 'system',
    save_to_disk: bool = True,
    output_format: str = 'zip',
    prefix: str = 'backup',
) -> tuple[str, Path | None, bytes, dict[str, Any]]:
    """Create a backup archive of the selected modules (or all 17 by default).

    Returns (filename, saved_path_or_none, raw_bytes, manifest).
    """
    selected_slugs = _ordered_slugs(module_slugs)
    if not selected_slugs:
        raise BackupError('Select at least one module to back up.')

    if output_format not in ('zip', 'json'):
        output_format = 'zip'

    all_objects = []
    counts: dict[str, int] = {}
    media_paths: list[str] = []
    seen_media: set[str] = set()

    for slug in selected_slugs:
        model_cls = SLUG_TO_MODEL[slug]
        qs = model_cls.objects.all().order_by('pk')
        objs = list(qs)
        counts[slug] = len(objs)
        all_objects.extend(objs)

        if include_media and output_format == 'zip':
            file_fields = _get_file_fields(model_cls)
            for obj in objs:
                for ff in file_fields:
                    field_file = getattr(obj, ff.name, None)
                    raw_name = getattr(field_file, 'name', '') if field_file else ''
                    if not raw_name:
                        continue
                    try:
                        norm = _normalize_storage_path(raw_name)
                    except BackupError:
                        continue
                    if norm not in seen_media:
                        seen_media.add(norm)
                        media_paths.append(norm)

    data_json_str = serializers.serialize(
        'json',
        all_objects,
        indent=2,
        use_natural_foreign_keys=False,
        use_natural_primary_keys=False,
    )
    data_bytes = data_json_str.encode('utf-8')
    data_sha256 = hashlib.sha256(data_bytes).hexdigest()

    included_media: list[str] = []
    missing_media: list[str] = []
    media_total_bytes = 0

    manifest: dict[str, Any] = {
        'format': BACKUP_FORMAT,
        'version': BACKUP_VERSION,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'created_by': created_by or 'system',
        'note': (note or '').strip()[:200],
        'django_version': django.__version__,
        'include_media': bool(include_media and output_format == 'zip'),
        'include_users': 'users' in selected_slugs,
        'modules': selected_slugs,
        'counts': counts,
        'total_records': len(all_objects),
        'media_files': included_media,
        'media_count': 0,
        'media_bytes': 0,
        'missing_media': missing_media,
        'sha256_data': data_sha256,
    }

    if output_format == 'json':
        payload = json.dumps({
            'manifest': manifest,
            'data': json.loads(data_json_str),
        }, indent=2).encode('utf-8')
        filename = _build_backup_filename(note=note, prefix=prefix, ext='json')
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr('data.json', data_bytes)
            if include_media:
                for rel_path in sorted(media_paths):
                    try:
                        if not default_storage.exists(rel_path):
                            missing_media.append(rel_path)
                            continue
                        with default_storage.open(rel_path, 'rb') as fh:
                            content = fh.read()
                        zf.writestr(f'media/{rel_path}', content)
                        included_media.append(rel_path)
                        media_total_bytes += len(content)
                    except Exception:
                        missing_media.append(rel_path)

            manifest['media_files'] = included_media
            manifest['media_count'] = len(included_media)
            manifest['media_bytes'] = media_total_bytes
            manifest['missing_media'] = missing_media
            zf.writestr('manifest.json', json.dumps(manifest, indent=2).encode('utf-8'))

        payload = buf.getvalue()
        filename = _build_backup_filename(note=note, prefix=prefix, ext='zip')

    saved_path: Path | None = None
    if save_to_disk:
        backup_dir = get_backup_dir()
        saved_path = backup_dir / filename
        saved_path.write_bytes(payload)

    return filename, saved_path, payload, manifest


def _read_source_bytes(source: Path | io.IOBase | Any) -> tuple[bytes, str]:
    """Read raw archive bytes and display name from a Path or uploaded file."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.is_file():
            raise BackupError('Backup file not found.')
        size = path.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            raise BackupError(f'Backup file exceeds the {format_bytes(MAX_UPLOAD_BYTES)} limit.')
        return path.read_bytes(), path.name

    name = getattr(source, 'name', 'upload.zip')
    size = getattr(source, 'size', None)
    if size is not None and size > MAX_UPLOAD_BYTES:
        raise BackupError(f'Backup file exceeds the {format_bytes(MAX_UPLOAD_BYTES)} limit.')
    if hasattr(source, 'seek'):
        source.seek(0)
    raw = source.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise BackupError(f'Backup file exceeds the {format_bytes(MAX_UPLOAD_BYTES)} limit.')
    return raw, name


def _parse_backup_bytes(raw: bytes, source_name: str = '') -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, bytes], list[str]]:
    """Parse and security-validate a .zip or .json backup payload.

    Returns (manifest, records, media_map, warnings).
    """
    warnings: list[str] = []
    media_map: dict[str, bytes] = {}
    manifest: dict[str, Any] = {}
    records: list[dict[str, Any]] = []

    is_zip = raw[:4] == b'PK\x03\x04' or source_name.lower().endswith('.zip')

    if is_zip:
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw), mode='r')
        except zipfile.BadZipFile as exc:
            raise BackupError('The uploaded file is not a valid ZIP archive.') from exc

        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                raise BackupError(f'Archive contains too many entries ({len(infos)} > {MAX_ARCHIVE_ENTRIES}).')

            total_uncompressed = 0
            names_seen = set()
            for info in infos:
                # Reject symlinks
                mode = info.external_attr >> 16
                if mode and stat.S_ISLNK(mode):
                    raise BackupError(f'Archive contains a forbidden symlink: {info.filename}')
                if info.is_dir():
                    continue
                norm_entry = _normalize_storage_path(info.filename)
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_TOTAL_UNCOMPRESSED:
                    raise BackupError(f'Archive uncompressed size exceeds {format_bytes(MAX_TOTAL_UNCOMPRESSED)}.')
                names_seen.add((norm_entry, info))

            info_map = {norm: info for norm, info in names_seen}
            if 'data.json' not in info_map:
                raise BackupError('Backup archive is missing data.json.')

            data_bytes = zf.read(info_map['data.json'])
            try:
                parsed_data = json.loads(data_bytes.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BackupError('Backup data.json is corrupted or not valid JSON.') from exc

            if not isinstance(parsed_data, list):
                raise BackupError('Backup data.json must be a list of serialized records.')
            records = parsed_data

            if 'manifest.json' in info_map:
                try:
                    manifest = json.loads(zf.read(info_map['manifest.json']).decode('utf-8'))
                    if not isinstance(manifest, dict):
                        manifest = {}
                except Exception:
                    warnings.append('Could not parse manifest.json; continuing with data.json metadata.')
                    manifest = {}

            expected_sha = manifest.get('sha256_data')
            actual_sha = hashlib.sha256(data_bytes).hexdigest()
            integrity_ok = True
            if expected_sha and expected_sha != actual_sha:
                integrity_ok = False
                raise BackupError('Integrity check failed: data.json SHA-256 checksum does not match manifest.')
            manifest['_integrity_verified'] = bool(expected_sha) and integrity_ok

            for norm_entry, info in info_map.items():
                if not norm_entry.startswith('media/'):
                    continue
                if info.file_size > MAX_SINGLE_FILE_BYTES:
                    warnings.append(f'Skipped oversized media file: {norm_entry}')
                    continue
                rel = norm_entry[len('media/'):]
                rel = _normalize_storage_path(rel)
                media_map[rel] = zf.read(info)
    else:
        try:
            parsed = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackupError('Invalid backup JSON file.') from exc

        if isinstance(parsed, dict) and isinstance(parsed.get('data'), list):
            records = parsed['data']
            manifest = parsed.get('manifest') if isinstance(parsed.get('manifest'), dict) else {}
            expected_sha = manifest.get('sha256_data')
            if expected_sha:
                # Re-hash only isn't exact if whitespace changed; note as unverified for wrapped JSON
                manifest['_integrity_verified'] = False
        elif isinstance(parsed, list):
            records = parsed
            manifest = {}
        else:
            raise BackupError('JSON backup must be a serialized record list or a portfolio backup bundle.')

    # Filter & validate record structure strictly against allowed dashboard models
    counts_by_slug: dict[str, int] = defaultdict(int)
    unknown_models: set[str] = set()
    clean_records: list[dict[str, Any]] = []

    for idx, entry in enumerate(records):
        if not isinstance(entry, dict) or 'model' not in entry or 'fields' not in entry:
            raise BackupError(f'Invalid record structure at index {idx}.')
        label = str(entry['model']).lower()
        if label not in ALLOWED_MODEL_LABELS:
            unknown_models.add(label)
            continue
        slug = MODEL_TO_SLUG[label]
        counts_by_slug[slug] += 1
        clean_records.append(entry)

    if unknown_models:
        warnings.append(
            f"Ignored unsupported model(s): {', '.join(sorted(unknown_models))}"
        )

    if not clean_records and records:
        raise BackupError('No supported dashboard module records were found in this backup.')

    present_slugs = _ordered_slugs(list(counts_by_slug.keys()))
    manifest_modules = _ordered_slugs(manifest.get('modules') or present_slugs)
    # Include modules declared in manifest even if they had 0 records (so Replace clears them properly)
    declared_slugs = sorted(
        set(manifest_modules) | set(present_slugs),
        key=lambda s: RESTORE_ORDER.index(s) if s in RESTORE_ORDER else 999,
    )

    normalized_manifest = {
        'format': manifest.get('format', BACKUP_FORMAT),
        'version': manifest.get('version', BACKUP_VERSION),
        'created_at': manifest.get('created_at', ''),
        'created_by': manifest.get('created_by', 'unknown'),
        'note': manifest.get('note', ''),
        'django_version': manifest.get('django_version', ''),
        'include_media': bool(media_map) or bool(manifest.get('include_media', False)),
        'modules': declared_slugs,
        'counts': {s: counts_by_slug.get(s, 0) for s in declared_slugs},
        'total_records': len(clean_records),
        'media_count': len(media_map),
        'media_bytes': sum(len(b) for b in media_map.values()),
        'missing_media': manifest.get('missing_media', []),
        'integrity_verified': manifest.get('_integrity_verified', False),
        'source_kind': 'zip' if is_zip else 'json',
    }

    return normalized_manifest, clean_records, media_map, warnings


def inspect_backup(source: Path | io.IOBase | Any) -> dict[str, Any]:
    """Inspect a backup archive and return a preview compared against the live DB."""
    raw, name = _read_source_bytes(source)
    manifest, _records, _media_map, warnings = _parse_backup_bytes(raw, name)

    module_rows = []
    for slug in manifest['modules']:
        mod = MODULE_MAP.get(slug)
        if not mod:
            continue
        current_count = mod.model.objects.count()
        backup_count = manifest['counts'].get(slug, 0)
        deps = MODULE_DEPENDENCIES.get(slug, [])
        module_rows.append({
            'slug': slug,
            'name': mod.name,
            'group': mod.group,
            'icon': mod.icon,
            'accent': mod.accent,
            'backup_count': backup_count,
            'current_count': current_count,
            'diff': backup_count - current_count,
            'dependencies': deps,
            'is_sensitive': slug in ('users', 'contacts'),
        })

    return {
        'ok': True,
        'filename': name,
        'file_size': len(raw),
        'file_size_display': format_bytes(len(raw)),
        'manifest': manifest,
        'media_size_display': format_bytes(manifest['media_bytes']),
        'modules': module_rows,
        'warnings': warnings,
    }


def list_backups() -> list[dict[str, Any]]:
    """List saved backup archives in BACKUP_ROOT, newest first."""
    backup_dir = get_backup_dir()
    items: list[dict[str, Any]] = []

    for path in backup_dir.iterdir():
        if not path.is_file() or not SAFE_FILENAME_RE.match(path.name):
            continue
        stat_info = path.stat()
        meta: dict[str, Any] = {
            'filename': path.name,
            'size_bytes': stat_info.st_size,
            'size_display': format_bytes(stat_info.st_size),
            'modified_at': datetime.fromtimestamp(stat_info.st_mtime, tz=timezone.utc),
            'format_ext': path.suffix.lstrip('.').upper(),
            'created_at': datetime.fromtimestamp(stat_info.st_mtime, tz=timezone.utc),
            'created_by': 'unknown',
            'note': '',
            'total_records': 0,
            'module_count': 0,
            'media_count': 0,
            'include_media': False,
            'is_safety': path.name.startswith('safety_'),
            'is_valid': True,
            'error': '',
        }

        try:
            if path.suffix.lower() == '.zip':
                with zipfile.ZipFile(path, 'r') as zf:
                    if 'manifest.json' in zf.namelist():
                        manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
                        meta['created_by'] = manifest.get('created_by', 'unknown')
                        meta['note'] = manifest.get('note', '')
                        meta['total_records'] = manifest.get('total_records', 0)
                        meta['module_count'] = len(manifest.get('modules', []))
                        meta['media_count'] = manifest.get('media_count', 0)
                        meta['include_media'] = bool(manifest.get('include_media', False))
                        if manifest.get('created_at'):
                            meta['created_at'] = datetime.fromisoformat(
                                manifest['created_at'].replace('Z', '+00:00')
                            )
                    elif 'data.json' in zf.namelist():
                        data = json.loads(zf.read('data.json').decode('utf-8'))
                        meta['total_records'] = len(data) if isinstance(data, list) else 0
                    else:
                        meta['is_valid'] = False
                        meta['error'] = 'Missing data.json'
            else:
                parsed = json.loads(path.read_text(encoding='utf-8'))
                if isinstance(parsed, dict) and isinstance(parsed.get('data'), list):
                    manifest = parsed.get('manifest') or {}
                    meta['created_by'] = manifest.get('created_by', 'unknown')
                    meta['note'] = manifest.get('note', '')
                    meta['total_records'] = len(parsed['data'])
                    meta['module_count'] = len(manifest.get('modules', []))
                    if manifest.get('created_at'):
                        meta['created_at'] = datetime.fromisoformat(
                            manifest['created_at'].replace('Z', '+00:00')
                        )
                elif isinstance(parsed, list):
                    meta['total_records'] = len(parsed)
                else:
                    meta['is_valid'] = False
                    meta['error'] = 'Unrecognized JSON format'
        except Exception as exc:
            meta['is_valid'] = False
            meta['error'] = str(exc)[:120]

        items.append(meta)

    items.sort(key=lambda x: x['modified_at'], reverse=True)
    return items


def get_total_backup_storage_bytes() -> int:
    backup_dir = get_backup_dir()
    total = 0
    for path in backup_dir.iterdir():
        if path.is_file() and SAFE_FILENAME_RE.match(path.name):
            total += path.stat().st_size
    return total


def delete_backup(filename: str) -> None:
    path = resolve_backup_path(filename)
    path.unlink()


def prune_backups(keep: int = 10, include_safety: bool = False) -> list[str]:
    """Delete older backups beyond `keep` and return removed filenames."""
    if keep < 1:
        return []
    items = list_backups()
    candidates = [i for i in items if include_safety or not i['is_safety']]
    removed = []
    for item in candidates[keep:]:
        try:
            delete_backup(item['filename'])
            removed.append(item['filename'])
        except BackupError:
            pass
    return removed


def _reset_sequences(models_to_reset: list[Any]) -> None:
    """Reset PostgreSQL/Oracle/SQLite autoincrement sequences after explicit PK loads."""
    sql_statements = connection.ops.sequence_reset_sql(no_style(), models_to_reset)
    if not sql_statements:
        return
    with connection.cursor() as cursor:
        for sql in sql_statements:
            cursor.execute(sql)


def _remap_field_value(field_obj: models.Field, value: Any, pk_map: dict[str, dict[Any, Any]]):
    if value is None or not field_obj.is_relation:
        return value
    target_label = _model_label(field_obj.related_model)
    return pk_map.get(target_label, {}).get(value, value)


def _safe_set_m2m(instance: Any, field_obj: models.ManyToManyField, raw_ids: list[Any], pk_map: dict[str, dict[Any, Any]], warnings: list[str]) -> None:
    target_model = field_obj.related_model
    target_label = _model_label(target_model)
    mapping = pk_map.get(target_label, {})
    mapped_ids = [mapping.get(rid, rid) for rid in raw_ids]
    if not mapped_ids:
        getattr(instance, field_obj.name).clear()
        return

    existing_ids = set(target_model.objects.filter(pk__in=mapped_ids).values_list('pk', flat=True))
    missing = [i for i in mapped_ids if i not in existing_ids]
    if missing:
        warnings.append(
            f"Skipped {len(missing)} missing {target_model._meta.verbose_name_plural} reference(s) on '{instance}'."
        )
    valid_ids = [i for i in mapped_ids if i in existing_ids]
    getattr(instance, field_obj.name).set(valid_ids)


def _restore_single_record(
    entry: dict[str, Any],
    pk_map: dict[str, dict[Any, Any]],
    mode: str,
    current_user: User | None,
    warnings: list[str],
    fallback_admin_id: int | None,
) -> tuple[str, Any]:
    """Restore a single serialized record dict and return (action, instance).

    action is one of 'created' or 'updated'.
    """
    label = str(entry['model']).lower()
    slug = MODEL_TO_SLUG[label]
    model_cls = SLUG_TO_MODEL[slug]
    orig_pk = entry.get('pk')
    raw_fields: dict[str, Any] = dict(entry.get('fields') or {})

    concrete_by_name = {f.name: f for f in model_cls._meta.concrete_fields if not f.primary_key}
    m2m_by_name = {f.name: f for f in model_cls._meta.many_to_many}

    # Resolve target instance in merge mode (or preserve PK in replace mode)
    existing = None
    if mode == 'merge' and orig_pk is not None:
        existing = model_cls.objects.filter(pk=orig_pk).first()

    # Build remapped scalar/FK field values for lookups & saving
    prepared_fields: dict[str, Any] = {}
    for fname, field_obj in concrete_by_name.items():
        if fname not in raw_fields:
            continue
        val = raw_fields[fname]
        if field_obj.is_relation:
            if isinstance(val, list):
                continue
            val = _remap_field_value(field_obj, val, pk_map)
            # Handle missing author fallback on BlogPost
            if slug == 'blog-posts' and fname == 'author' and val is not None:
                if not User.objects.filter(pk=val).exists():
                    if fallback_admin_id is not None:
                        warnings.append(
                            f"Blog post '{raw_fields.get('title', orig_pk)}' author (id={val}) not found; assigned to current admin."
                        )
                        val = fallback_admin_id
            # Handle nullable FK if target missing
            elif field_obj.null and val is not None:
                if not field_obj.related_model.objects.filter(pk=val).exists():
                    warnings.append(
                        f"Cleared missing {field_obj.name} reference (id={val}) on {model_cls._meta.verbose_name} '{orig_pk}'."
                    )
                    val = None
            prepared_fields[fname] = val
        else:
            prepared_fields[fname] = val

    # In merge mode, match existing row by unique natural key if PK didn't match
    if mode == 'merge' and existing is None:
        for lookup in _get_unique_lookup_candidates(model_cls, prepared_fields):
            match = model_cls.objects.filter(**lookup).first()
            if match is not None:
                existing = match
                break

    # Protect active user's access flags when restoring users
    if slug == 'users' and current_user is not None:
        is_same_user = (
            (existing is not None and existing.pk == current_user.pk)
            or (orig_pk == current_user.pk)
            or (prepared_fields.get('username') == current_user.username)
        )
        if is_same_user:
            prepared_fields['is_active'] = True
            if current_user.is_staff:
                prepared_fields['is_staff'] = True
            if current_user.is_superuser:
                prepared_fields['is_superuser'] = True

    # Build a sanitized Django JSON fixture for the single record so type parsing
    # (dates, datetimes, decimals, booleans, FileField names) is 100% standard.
    target_pk = existing.pk if existing is not None else orig_pk
    sanitized_fields = {}
    for fname, field_obj in concrete_by_name.items():
        if fname in prepared_fields:
            sanitized_fields[fname] = prepared_fields[fname]

    # Deserialize concrete fields via Django's official deserializer
    single_payload = json.dumps([
        {'model': label, 'pk': target_pk, 'fields': sanitized_fields}
    ])
    deserialized = list(serializers.deserialize('json', single_payload, ignorenonexistent=True))
    if not deserialized:
        raise BackupError(f'Failed to deserialize {label} record (pk={orig_pk}).')

    deser_obj = deserialized[0]
    instance = deser_obj.object

    # Use raw save to preserve exact auto_now/auto_now_add timestamps, views_count, and password hashes
    try:
        instance.save_base(raw=True, force_insert=(existing is None and mode == 'replace'))
    except IntegrityError as exc:
        if mode == 'merge':
            # Retry without forcing original PK in case of a rare secondary conflict
            raise BackupError(
                f"Conflict restoring {model_cls._meta.verbose_name} (pk={orig_pk}): {exc}"
            ) from exc
        raise BackupError(
            f"Integrity error restoring {model_cls._meta.verbose_name} (pk={orig_pk}): {exc}"
        ) from exc

    if orig_pk is not None:
        pk_map[label][orig_pk] = instance.pk

    # Save M2M relations after the instance exists (separate pass is even safer for forward refs, handled below)
    action = 'updated' if existing is not None else 'created'
    return action, instance


def restore_backup(
    source: Path | io.IOBase | Any,
    module_slugs: list[str] | None = None,
    mode: str = 'replace',
    restore_media: bool = True,
    current_user: User | None = None,
    create_safety_backup: bool = True,
) -> dict[str, Any]:
    """Restore selected modules (or all modules present in the backup).

    Modes:
      - 'replace': wipes selected modules (in reverse dependency order) and restores exact PKs.
      - 'merge'  : upserts records by PK or unique natural key, remapping FKs/M2Ms.

    Returns a detailed summary dictionary.
    """
    if mode not in ('merge', 'replace'):
        raise BackupError(f'Unsupported restore mode: {mode}')

    raw, source_name = _read_source_bytes(source)
    manifest, records, media_map, warnings = _parse_backup_bytes(raw, source_name)

    available_slugs = manifest['modules']
    if module_slugs:
        selected_slugs = [s for s in RESTORE_ORDER if s in set(module_slugs) and s in available_slugs]
    else:
        selected_slugs = list(available_slugs)

    if not selected_slugs:
        raise BackupError('None of the selected modules are present in this backup.')

    # Create automatic safety snapshot before mutating the database
    safety_filename: str | None = None
    if create_safety_backup:
        try:
            safety_filename, _, _, _ = create_backup(
                module_slugs=selected_slugs,
                include_media=restore_media and bool(media_map),
                note=f'pre-restore-{slugify(Path(source_name).stem)[:16]}',
                created_by=current_user.username if current_user else 'system',
                save_to_disk=True,
                output_format='zip',
                prefix='safety',
            )
        except Exception as exc:
            warnings.append(f'Could not create safety snapshot: {exc}')

    # Group records by module slug in exact topological order
    records_by_slug: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in records:
        slug = MODEL_TO_SLUG[str(entry['model']).lower()]
        if slug in selected_slugs:
            records_by_slug[slug].append(entry)

    # Determine fallback admin user ID for orphaned blog post authors
    fallback_admin_id: int | None = None
    if current_user is not None and current_user.pk:
        fallback_admin_id = current_user.pk
    else:
        admin = User.objects.filter(is_superuser=True).order_by('pk').first()
        fallback_admin_id = admin.pk if admin else None

    pk_map: dict[str, dict[Any, Any]] = defaultdict(dict)
    created_counts: dict[str, int] = defaultdict(int)
    updated_counts: dict[str, int] = defaultdict(int)
    deleted_counts: dict[str, int] = defaultdict(int)
    pending_m2m: list[tuple[Any, models.ManyToManyField, list[Any]]] = []
    referenced_media: set[str] = set()
    preserved_current_user = False

    with transaction.atomic():
        if mode == 'replace':
            # Delete selected modules in reverse dependency order
            for slug in reversed(selected_slugs):
                model_cls = SLUG_TO_MODEL[slug]
                qs = model_cls.objects.all()
                if slug == 'users' and current_user is not None and current_user.pk:
                    # Preserve active admin account so session never gets locked out
                    backup_user_ids = {r.get('pk') for r in records_by_slug.get('users', [])}
                    backup_usernames = {
                        (r.get('fields') or {}).get('username')
                        for r in records_by_slug.get('users', [])
                    }
                    if current_user.pk not in backup_user_ids and current_user.username not in backup_usernames:
                        qs = qs.exclude(pk=current_user.pk)
                        preserved_current_user = True
                    else:
                        # Still remove other users; current_user row will be updated cleanly if present
                        qs = qs.exclude(pk=current_user.pk)
                deleted_num, _ = qs.delete()
                if deleted_num:
                    deleted_counts[slug] = deleted_num

        # Restore in topological order (parents before children)
        models_to_reset = []
        for slug in selected_slugs:
            model_cls = SLUG_TO_MODEL[slug]
            models_to_reset.append(model_cls)
            file_fields = _get_file_fields(model_cls)
            m2m_fields = list(model_cls._meta.many_to_many)

            for entry in records_by_slug.get(slug, []):
                raw_fields = entry.get('fields') or {}

                # Check if replacing users and the preserved current user matches by pk/username
                local_mode = mode
                if slug == 'users' and mode == 'replace' and current_user is not None:
                    if entry.get('pk') == current_user.pk or raw_fields.get('username') == current_user.username:
                        local_mode = 'merge'

                action, instance = _restore_single_record(
                    entry=entry,
                    pk_map=pk_map,
                    mode=local_mode,
                    current_user=current_user,
                    warnings=warnings,
                    fallback_admin_id=fallback_admin_id,
                )
                if action == 'created':
                    created_counts[slug] += 1
                else:
                    updated_counts[slug] += 1

                # Queue M2M relations to apply after all records exist
                for m2m in m2m_fields:
                    if m2m.name in raw_fields and isinstance(raw_fields[m2m.name], list):
                        pending_m2m.append((instance, m2m, raw_fields[m2m.name]))

                # Collect media paths referenced by restored instances
                for ff in file_fields:
                    fval = getattr(instance, ff.name, None)
                    fname = getattr(fval, 'name', '') if fval else ''
                    if fname:
                        try:
                            referenced_media.add(_normalize_storage_path(fname))
                        except BackupError:
                            pass

        # Apply M2M relationships now that all target records are in place
        for instance, m2m_field, raw_ids in pending_m2m:
            _safe_set_m2m(instance, m2m_field, raw_ids, pk_map, warnings)

        # Ensure current user stays active/staff after any user restore
        if 'users' in selected_slugs and current_user is not None and current_user.pk:
            refreshed = User.objects.filter(pk=current_user.pk).first()
            if refreshed is not None:
                dirty = []
                if not refreshed.is_active:
                    refreshed.is_active = True
                    dirty.append('is_active')
                if current_user.is_staff and not refreshed.is_staff:
                    refreshed.is_staff = True
                    dirty.append('is_staff')
                if current_user.is_superuser and not refreshed.is_superuser:
                    refreshed.is_superuser = True
                    dirty.append('is_superuser')
                if dirty:
                    refreshed.save(update_fields=dirty)

        # Reset DB autoincrement sequences so subsequent inserts never collide
        _reset_sequences(models_to_reset)

    if preserved_current_user:
        warnings.append(
            f"Preserved your currently signed-in account '{current_user.username}' so you are not locked out."
        )

    # Restore media files after DB transaction commits successfully
    media_restored = 0
    media_skipped = 0
    if restore_media and media_map:
        for rel_path, content in media_map.items():
            # Only restore files referenced by the restored modules (or all when full restore)
            if module_slugs and rel_path not in referenced_media:
                media_skipped += 1
                continue
            try:
                if default_storage.exists(rel_path):
                    if mode == 'replace':
                        default_storage.delete(rel_path)
                        default_storage.save(rel_path, ContentFile(content))
                        media_restored += 1
                    else:
                        # Merge mode: keep existing file if present to avoid unnecessary churn
                        media_skipped += 1
                else:
                    default_storage.save(rel_path, ContentFile(content))
                    media_restored += 1
            except Exception as exc:
                warnings.append(f'Could not restore media file {rel_path}: {exc}')

    total_created = sum(created_counts.values())
    total_updated = sum(updated_counts.values())
    total_deleted = sum(deleted_counts.values())

    return {
        'ok': True,
        'source_name': source_name,
        'mode': mode,
        'modules': selected_slugs,
        'created': total_created,
        'updated': total_updated,
        'deleted': total_deleted,
        'created_by_module': dict(created_counts),
        'updated_by_module': dict(updated_counts),
        'media_restored': media_restored,
        'media_skipped': media_skipped,
        'safety_backup': safety_filename,
        'warnings': warnings,
    }
