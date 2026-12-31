"""Management command to restore dashboard module content from a backup archive.

Usage:
    python manage.py restore_data backup_20261231_120000.zip
    python manage.py restore_data ./path/to/backup.zip --mode merge --confirm
    python manage.py restore_data backup.zip --modules projects,skills --confirm
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from dashboard.backup import (
    BackupError,
    inspect_backup,
    resolve_backup_path,
    restore_backup,
)


class Command(BaseCommand):
    help = 'Restore all (or selected) dashboard modules from a .zip or .json backup archive.'

    def add_arguments(self, parser):
        parser.add_argument(
            'source',
            type=str,
            help='Backup filename inside BACKUP_ROOT or path to a .zip / .json archive.',
        )
        parser.add_argument(
            '--mode',
            choices=['replace', 'merge'],
            default='replace',
            help='Restore mode: replace (default, exact restore) or merge (upsert safely).',
        )
        parser.add_argument(
            '--modules',
            type=str,
            default='',
            help='Comma-separated module slugs to restore (defaults to all modules in archive).',
        )
        parser.add_argument(
            '--no-media',
            action='store_true',
            help='Skip restoring uploaded media files.',
        )
        parser.add_argument(
            '--no-safety-backup',
            action='store_true',
            help='Skip creating an automatic pre-restore safety snapshot.',
        )
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Skip interactive confirmation prompt.',
        )

    def handle(self, *args, **options):
        raw_source = options['source'].strip()
        candidate = Path(raw_source)
        if candidate.is_file():
            source_path = candidate
        else:
            try:
                source_path = resolve_backup_path(raw_source)
            except BackupError as exc:
                raise CommandError(str(exc)) from exc

        try:
            preview = inspect_backup(source_path)
        except BackupError as exc:
            raise CommandError(str(exc)) from exc

        manifest = preview['manifest']
        raw_modules = options['modules'].strip()
        module_slugs = [s.strip() for s in raw_modules.split(',') if s.strip()] if raw_modules else None
        target_count = len(module_slugs) if module_slugs else len(manifest['modules'])

        self.stdout.write(f"Archive : {preview['filename']} ({preview['file_size_display']})")
        self.stdout.write(
            f"Contents: {manifest['total_records']} records across {target_count} module(s), "
            f"{manifest['media_count']} media file(s)"
        )
        self.stdout.write(f"Mode    : {options['mode']}")

        if not options['confirm']:
            answer = input('Proceed with restore? Type "yes" to confirm: ')
            if answer.strip().lower() != 'yes':
                self.stdout.write('Aborted.')
                return

        try:
            summary = restore_backup(
                source=source_path,
                module_slugs=module_slugs,
                mode=options['mode'],
                restore_media=not options['no_media'],
                current_user=None,
                create_safety_backup=not options['no_safety_backup'],
            )
        except BackupError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"[OK] Restored {len(summary['modules'])} module(s): "
                f"{summary['created']} created, {summary['updated']} updated, "
                f"{summary['deleted']} deleted, {summary['media_restored']} media restored."
            )
        )
        if summary.get('safety_backup'):
            self.stdout.write(f"     Safety snapshot: {summary['safety_backup']}")
        for warn in summary.get('warnings', []):
            self.stdout.write(self.style.WARNING(f"     Warning: {warn}"))
