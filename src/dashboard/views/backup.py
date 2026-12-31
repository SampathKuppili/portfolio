from django.contrib import messages
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views import View

from dashboard.backup import (
    MAX_UPLOAD_BYTES,
    BackupError,
    create_backup,
    delete_backup,
    format_bytes,
    get_backup_dir,
    get_module_inventory,
    get_total_backup_storage_bytes,
    inspect_backup,
    list_backups,
    resolve_backup_path,
    restore_backup,
)
from dashboard.views.auth import StaffRequiredMixin


class BackupRestoreView(StaffRequiredMixin, View):
    template_name = 'dashboard/backups.html'

    def get(self, request):
        inventory = get_module_inventory()
        backups = list_backups()
        total_storage_bytes = get_total_backup_storage_bytes()

        latest_backup = backups[0] if backups else None
        saved_count = len(backups)
        safety_count = sum(1 for b in backups if b['is_safety'])

        return render(request, self.template_name, {
            'active_nav': 'backups',
            'inventory': inventory,
            'backups': backups,
            'latest_backup': latest_backup,
            'saved_count': saved_count,
            'safety_count': safety_count,
            'total_storage_display': format_bytes(total_storage_bytes),
            'backup_dir_display': str(get_backup_dir().name),
            'max_upload_display': format_bytes(MAX_UPLOAD_BYTES),
        })


class BackupCreateView(StaffRequiredMixin, View):
    def post(self, request):
        selected_modules = request.POST.getlist('modules')
        include_media = request.POST.get('include_media') == 'on'
        output_format = request.POST.get('output_format', 'zip').strip().lower()
        note = request.POST.get('note', '').strip()
        delivery = request.POST.get('delivery', 'save').strip().lower()

        if not selected_modules:
            messages.error(request, 'Select at least one module to include in the backup.')
            return redirect('dashboard:backups')

        if output_format == 'json':
            include_media = False

        save_to_disk = delivery in ('save', 'both')
        download_now = delivery in ('download', 'both')

        try:
            filename, _saved_path, payload, manifest = create_backup(
                module_slugs=selected_modules,
                include_media=include_media,
                note=note,
                created_by=request.user.username,
                save_to_disk=save_to_disk,
                output_format=output_format,
            )
        except BackupError as exc:
            messages.error(request, str(exc))
            return redirect('dashboard:backups')
        except Exception as exc:
            messages.error(request, f'Could not create backup: {exc}')
            return redirect('dashboard:backups')

        if download_now:
            content_type = 'application/zip' if output_format == 'zip' else 'application/json'
            response = HttpResponse(payload, content_type=content_type)
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            response['Content-Length'] = len(payload)
            return response

        media_note = f", {manifest['media_count']} media file(s)" if manifest.get('include_media') else ''
        messages.success(
            request,
            f"Backup '{filename}' created ({manifest['total_records']} records across {len(manifest['modules'])} modules{media_note}).",
        )
        return redirect('dashboard:backups')


class BackupDownloadView(StaffRequiredMixin, View):
    def get(self, request, filename):
        try:
            path = resolve_backup_path(filename)
        except BackupError as exc:
            messages.error(request, str(exc))
            return redirect('dashboard:backups')

        content_type = 'application/zip' if path.suffix.lower() == '.zip' else 'application/json'
        response = FileResponse(open(path, 'rb'), content_type=content_type)
        response['Content-Disposition'] = f'attachment; filename="{path.name}"'
        return response


class BackupDeleteView(StaffRequiredMixin, View):
    def post(self, request, filename):
        try:
            delete_backup(filename)
        except BackupError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Deleted backup '{filename}'.")
        return redirect('dashboard:backups')


class BackupInspectView(StaffRequiredMixin, View):
    """Return JSON inspection preview for a saved server-side backup."""

    def get(self, request, filename):
        try:
            path = resolve_backup_path(filename)
            info = inspect_backup(path)
            info['source_type'] = 'saved'
            return JsonResponse(info)
        except BackupError as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
        except Exception as exc:
            return JsonResponse({'ok': False, 'error': f'Could not read backup: {exc}'}, status=500)


class BackupPreviewView(StaffRequiredMixin, View):
    """Inspect an uploaded .zip or .json backup file without mutating the database."""

    def post(self, request):
        upload = request.FILES.get('backup_file')
        if not upload:
            return JsonResponse({'ok': False, 'error': 'Please choose a .zip or .json backup file.'}, status=400)

        try:
            info = inspect_backup(upload)
            info['source_type'] = 'upload'
            return JsonResponse(info)
        except BackupError as exc:
            return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
        except Exception as exc:
            return JsonResponse({'ok': False, 'error': f'Could not inspect uploaded file: {exc}'}, status=400)


class BackupRestoreActionView(StaffRequiredMixin, View):
    """Restore from either a saved archive filename or an uploaded backup file."""

    def post(self, request):
        source_type = request.POST.get('source_type', 'saved').strip()
        filename = request.POST.get('filename', '').strip()
        upload = request.FILES.get('backup_file')
        selected_modules = request.POST.getlist('modules') or None
        mode = request.POST.get('mode', 'replace').strip().lower()
        restore_media = request.POST.get('restore_media') == 'on'
        create_safety = request.POST.get('create_safety_backup') == 'on'
        save_upload = request.POST.get('save_upload_to_library') == 'on'

        if mode not in ('merge', 'replace'):
            messages.error(request, 'Invalid restore mode selected.')
            return redirect('dashboard:backups')

        try:
            if source_type == 'upload' or (upload and not filename):
                if not upload:
                    raise BackupError('No backup file uploaded for restore.')
                source = upload
                if save_upload:
                    # Also validate and store a copy if requested
                    upload.seek(0)
                    raw_upload = upload.read()
                    upload.seek(0)
                    from dashboard.backup import _build_backup_filename, get_backup_dir
                    ext = 'zip' if upload.name.lower().endswith('.zip') else 'json'
                    saved_name = _build_backup_filename(note='uploaded', prefix='backup', ext=ext)
                    # Only save after restore succeeds (or inspect passes)
                    pending_save = (get_backup_dir() / saved_name, raw_upload)
                else:
                    pending_save = None
            else:
                if not filename:
                    raise BackupError('No saved backup selected.')
                source = resolve_backup_path(filename)
                pending_save = None

            summary = restore_backup(
                source=source,
                module_slugs=selected_modules,
                mode=mode,
                restore_media=restore_media,
                current_user=request.user,
                create_safety_backup=create_safety,
            )

            if pending_save is not None:
                dest_path, raw_upload = pending_save
                dest_path.write_bytes(raw_upload)

        except BackupError as exc:
            messages.error(request, f'Restore failed: {exc}')
            return redirect('dashboard:backups')
        except Exception as exc:
            messages.error(request, f'Restore failed and was rolled back: {exc}')
            return redirect('dashboard:backups')

        parts = [
            f"{summary['created']} created",
            f"{summary['updated']} updated",
        ]
        if summary['deleted']:
            parts.append(f"{summary['deleted']} replaced")
        if summary['media_restored']:
            parts.append(f"{summary['media_restored']} media restored")

        msg = (
            f"Restored {len(summary['modules'])} module(s) from '{summary['source_name']}' "
            f"({', '.join(parts)})."
        )
        if summary.get('safety_backup'):
            msg += f" Safety snapshot saved as '{summary['safety_backup']}'."

        messages.success(request, msg)

        if summary.get('warnings'):
            # Keep toast clean with at most 3 concise warnings
            shown = summary['warnings'][:3]
            extra = len(summary['warnings']) - len(shown)
            warn_text = ' | '.join(shown)
            if extra > 0:
                warn_text += f' (+{extra} more)'
            messages.warning(request, warn_text)

        return redirect('dashboard:backups')
