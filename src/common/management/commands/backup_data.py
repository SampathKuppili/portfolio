"""Management command to create a full or selective portfolio backup archive.

Usage:
    python manage.py backup_data
    python manage.py backup_data --no-media --note "nightly"
    python manage.py backup_data --modules projects,skills,technologies
    python manage.py backup_data --format json --output ./my_backup.json
    python manage.py backup_data --keep 10
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from dashboard.backup import (
    BackupError,
    create_backup,
    format_bytes,
    prune_backups,
)


class Command(BaseCommand):
    help = 'Create a portable backup archive of all (or selected) dashboard modules.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--modules',
            type=str,
            default='',
            help='Comma-separated module slugs to include (defaults to all modules).',
        )
        parser.add_argument(
            '--no-media',
            action='store_true',
            help='Exclude uploaded media files from the archive.',
        )
        parser.add_argument(
            '--format',
            choices=['zip', 'json'],
            default='zip',
            help='Archive format: zip (default, supports media) or json (data only).',
        )
        parser.add_argument(
            '--note',
            type=str,
            default='',
            help='Optional label/note stored in the backup manifest.',
        )
        parser.add_argument(
            '--output',
            type=str,
            default='',
            help='Optional explicit file path to write the backup to.',
        )
        parser.add_argument(
            '--keep',
            type=int,
            default=0,
            help='Optional retention limit: keep only the N newest non-safety backups.',
        )

    def handle(self, *args, **options):
        raw_modules = options['modules'].strip()
        module_slugs = [s.strip() for s in raw_modules.split(',') if s.strip()] if raw_modules else None
        output_format = options['format']
        include_media = not options['no_media'] and output_format == 'zip'
        output_path = options['output'].strip()

        try:
            filename, saved_path, payload, manifest = create_backup(
                module_slugs=module_slugs,
                include_media=include_media,
                note=options['note'],
                created_by='cli',
                save_to_disk=not bool(output_path),
                output_format=output_format,
            )
        except BackupError as exc:
            raise CommandError(str(exc)) from exc

        if output_path:
            dest = Path(output_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
            final_location = str(dest)
        else:
            final_location = str(saved_path)

        self.stdout.write(
            self.style.SUCCESS(
                f"[OK] Created backup '{filename}' ({format_bytes(len(payload))}) -> {final_location}"
            )
        )
        self.stdout.write(
            f"     Modules: {len(manifest['modules'])} | Records: {manifest['total_records']} | "
            f"Media files: {manifest['media_count']}"
        )

        if options['keep'] and options['keep'] > 0:
            removed = prune_backups(keep=options['keep'])
            if removed:
                self.stdout.write(f"     Pruned {len(removed)} older backup(s).")
