from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views import View

from dashboard.registry import get_module
from dashboard.views.auth import StaffRequiredMixin


def _get_module_or_404(slug):
    mod = get_module(slug)
    if mod is None:
        raise Http404(f"Unknown dashboard module: {slug}")
    return mod


def _check_user_safety(request, target_user, action='delete'):
    """Prevent locking out the active admin or removing the last superuser."""
    if not isinstance(target_user, User):
        return None
    if target_user.pk == request.user.pk:
        if action == 'delete':
            return 'You cannot delete your own active account.'
        if action in ('deactivate', 'is_active'):
            return 'You cannot deactivate your own active account.'
        if action == 'is_staff':
            return 'You cannot remove staff access from your own account.'
    if target_user.is_superuser and action in ('delete', 'deactivate', 'is_active'):
        remaining = User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target_user.pk).count()
        if remaining == 0:
            return 'Cannot remove or deactivate the last active superuser.'
    return None


def _build_unique_slug(model, base_slug):
    base = slugify(base_slug)[:180] or 'item'
    candidate = f"{base}-copy"
    counter = 2
    while model.objects.filter(slug=candidate).exists():
        candidate = f"{base}-copy-{counter}"
        counter += 1
    return candidate


def _split_sections(sections, form):
    main_sections = []
    side_sections = []
    for sec in sections:
        fields = [form[f] for f in sec.fields if f in form.fields]
        if not fields:
            continue
        item = {'title': sec.title, 'description': sec.description, 'fields': fields}
        if sec.column == 'side':
            side_sections.append(item)
        else:
            main_sections.append(item)
    return main_sections, side_sections


def _decorate_rows(objects, mod):
    rows = []
    for obj in objects:
        public_url = ''
        if mod.public_url_fn:
            try:
                public_url = mod.public_url_fn(obj)
            except Exception:
                public_url = ''
        detail_url = ''
        if mod.detail_url_name:
            detail_url = reverse(mod.detail_url_name, args=[obj.pk])
        rows.append({
            'obj': obj,
            'edit_url': reverse('dashboard:module_edit', args=[mod.slug, obj.pk]),
            'delete_url': reverse('dashboard:module_delete', args=[mod.slug, obj.pk]),
            'duplicate_url': reverse('dashboard:module_duplicate', args=[mod.slug, obj.pk]) if mod.can_duplicate else '',
            'detail_url': detail_url,
            'public_url': public_url,
        })
    return rows


class ModuleListView(StaffRequiredMixin, View):
    template_name = 'dashboard/module_list.html'

    def get(self, request, module):
        mod = _get_module_or_404(module)
        qs = mod.model.objects.all()
        if mod.select_related:
            qs = qs.select_related(*mod.select_related)
        if mod.prefetch_related:
            qs = qs.prefetch_related(*mod.prefetch_related)

        # Search
        q = request.GET.get('q', '').strip()
        if q and mod.search_fields:
            query = Q()
            for field_name in mod.search_fields:
                query |= Q(**{f'{field_name}__icontains': q})
            qs = qs.filter(query)

        # Filters
        active_filters = []
        filter_controls = []
        for fspec in mod.filters:
            val = request.GET.get(fspec.param, '').strip()
            options = []
            if fspec.kind == 'bool':
                options = [('true', 'Yes / Active'), ('false', 'No / Inactive')]
                if val == 'true':
                    qs = qs.filter(**{fspec.field: True})
                elif val == 'false':
                    qs = qs.filter(**{fspec.field: False})
            elif fspec.kind == 'choices':
                options = [(str(k), str(label)) for k, label in fspec.choices]
                if val:
                    qs = qs.filter(**{fspec.field: val})
            elif fspec.kind == 'fk' and fspec.queryset_fn:
                options = [(str(obj.pk), str(getattr(obj, fspec.display_attr, obj))) for obj in fspec.queryset_fn()]
                if val.isdigit():
                    qs = qs.filter(**{fspec.field: int(val)})
            if val:
                active_filters.append((fspec.param, val))
            filter_controls.append({
                'param': fspec.param,
                'label': fspec.label,
                'value': val,
                'options': options,
            })

        # Sorting
        sort = request.GET.get('sort', '').strip()
        direction = request.GET.get('dir', 'asc').strip()
        allowed_sorts = {col.sort_field for col in mod.columns if col.sort_field}
        if sort in allowed_sorts:
            prefix = '-' if direction == 'desc' else ''
            qs = qs.order_by(f'{prefix}{sort}')
        elif mod.default_order:
            qs = qs.order_by(*mod.default_order)

        total_filtered = qs.count()
        total_all = mod.model.objects.count()
        paginator = Paginator(qs, mod.per_page)
        page_obj = paginator.get_page(request.GET.get('page'))
        rows = _decorate_rows(page_obj.object_list, mod)

        return render(request, self.template_name, {
            'mod': mod,
            'active_nav': mod.slug,
            'rows': rows,
            'page_obj': page_obj,
            'total_filtered': total_filtered,
            'total_all': total_all,
            'search_query': q,
            'filter_controls': filter_controls,
            'has_active_filters': bool(q or active_filters),
            'sort': sort,
            'dir': direction,
            'create_url': reverse('dashboard:module_create', args=[mod.slug]),
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
            'bulk_url': reverse('dashboard:module_bulk', args=[mod.slug]),
        })


class ModuleCreateView(StaffRequiredMixin, View):
    template_name = 'dashboard/module_form.html'

    def _build_formset(self, mod, data=None, files=None, instance=None):
        if not mod.inline_formset_class:
            return None
        if data is not None:
            return mod.inline_formset_class(data, files, instance=instance)
        return mod.inline_formset_class(instance=instance)

    def get(self, request, module):
        mod = _get_module_or_404(module)
        form = mod.form_class()
        inline_formset = self._build_formset(mod)
        main_sections, side_sections = _split_sections(mod.form_sections, form)
        return render(request, self.template_name, {
            'mod': mod,
            'form': form,
            'inline_formset': inline_formset,
            'main_sections': main_sections,
            'side_sections': side_sections,
            'is_edit': False,
            'active_nav': mod.slug,
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
            'page_heading': f'Add {mod.singular}',
        })

    def post(self, request, module):
        mod = _get_module_or_404(module)
        form = mod.form_class(request.POST, request.FILES)
        inline_formset = self._build_formset(mod, request.POST, request.FILES)
        formset_ok = True if inline_formset is None else inline_formset.is_valid()
        if form.is_valid() and formset_ok:
            obj = form.save(commit=False)
            if mod.author_field and not getattr(obj, f'{mod.author_field}_id', None):
                setattr(obj, mod.author_field, request.user)
            try:
                with transaction.atomic():
                    obj.save()
                    form.save_m2m()
                    if inline_formset is not None:
                        inline_formset.instance = obj
                        inline_formset.save()
            except IntegrityError as exc:
                form.add_error(None, f'Could not save record: {exc}')
            else:
                messages.success(request, f"{mod.singular} '{obj}' created.")
                if 'save_and_add' in request.POST:
                    return redirect('dashboard:module_create', module=mod.slug)
                if 'save_and_continue' in request.POST:
                    return redirect('dashboard:module_edit', module=mod.slug, pk=obj.pk)
                return redirect('dashboard:module_list', module=mod.slug)

        main_sections, side_sections = _split_sections(mod.form_sections, form)
        return render(request, self.template_name, {
            'mod': mod,
            'form': form,
            'inline_formset': inline_formset,
            'main_sections': main_sections,
            'side_sections': side_sections,
            'is_edit': False,
            'active_nav': mod.slug,
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
            'page_heading': f'Add {mod.singular}',
        })


class ModuleUpdateView(StaffRequiredMixin, View):
    template_name = 'dashboard/module_form.html'

    def _get_form_config(self, mod):
        form_cls = mod.edit_form_class or mod.form_class
        sections = mod.edit_form_sections or mod.form_sections
        return form_cls, sections

    def _build_formset(self, mod, instance, data=None, files=None):
        if not mod.inline_formset_class:
            return None
        if data is not None:
            return mod.inline_formset_class(data, files, instance=instance)
        return mod.inline_formset_class(instance=instance)

    def get(self, request, module, pk):
        mod = _get_module_or_404(module)
        obj = get_object_or_404(mod.model, pk=pk)
        form_cls, sections = self._get_form_config(mod)
        form = form_cls(instance=obj)
        inline_formset = self._build_formset(mod, obj)
        main_sections, side_sections = _split_sections(sections, form)
        public_url = mod.public_url_fn(obj) if mod.public_url_fn else ''
        return render(request, self.template_name, {
            'mod': mod,
            'obj': obj,
            'form': form,
            'inline_formset': inline_formset,
            'main_sections': main_sections,
            'side_sections': side_sections,
            'is_edit': True,
            'active_nav': mod.slug,
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
            'delete_url': reverse('dashboard:module_delete', args=[mod.slug, obj.pk]),
            'duplicate_url': reverse('dashboard:module_duplicate', args=[mod.slug, obj.pk]) if mod.can_duplicate else '',
            'public_url': public_url,
            'page_heading': f'Edit {mod.singular}',
        })

    def post(self, request, module, pk):
        mod = _get_module_or_404(module)
        obj = get_object_or_404(mod.model, pk=pk)
        form_cls, sections = self._get_form_config(mod)
        form = form_cls(request.POST, request.FILES, instance=obj)
        inline_formset = self._build_formset(mod, obj, request.POST, request.FILES)
        formset_ok = True if inline_formset is None else inline_formset.is_valid()
        if form.is_valid() and formset_ok:
            updated = form.save(commit=False)
            if isinstance(updated, User) and updated.pk == request.user.pk:
                if not updated.is_active:
                    form.add_error('is_active', 'You cannot deactivate your own account.')
                if not updated.is_staff:
                    form.add_error('is_staff', 'You cannot remove staff access from your own account.')
            if not form.errors:
                try:
                    with transaction.atomic():
                        updated.save()
                        form.save_m2m()
                        if inline_formset is not None:
                            inline_formset.instance = updated
                            inline_formset.save()
                except IntegrityError as exc:
                    form.add_error(None, f'Could not update record: {exc}')
                else:
                    messages.success(request, f"{mod.singular} '{updated}' updated.")
                    if 'save_and_add' in request.POST:
                        return redirect('dashboard:module_create', module=mod.slug)
                    if 'save_and_continue' in request.POST:
                        return redirect('dashboard:module_edit', module=mod.slug, pk=updated.pk)
                    return redirect('dashboard:module_list', module=mod.slug)

        main_sections, side_sections = _split_sections(sections, form)
        public_url = mod.public_url_fn(obj) if mod.public_url_fn else ''
        return render(request, self.template_name, {
            'mod': mod,
            'obj': obj,
            'form': form,
            'inline_formset': inline_formset,
            'main_sections': main_sections,
            'side_sections': side_sections,
            'is_edit': True,
            'active_nav': mod.slug,
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
            'delete_url': reverse('dashboard:module_delete', args=[mod.slug, obj.pk]),
            'duplicate_url': reverse('dashboard:module_duplicate', args=[mod.slug, obj.pk]) if mod.can_duplicate else '',
            'public_url': public_url,
            'page_heading': f'Edit {mod.singular}',
        })


class ModuleDeleteView(StaffRequiredMixin, View):
    template_name = 'dashboard/module_confirm_delete.html'

    def get(self, request, module, pk):
        mod = _get_module_or_404(module)
        obj = get_object_or_404(mod.model, pk=pk)
        safety_error = _check_user_safety(request, obj, action='delete')

        related_summary = []
        for rel in obj._meta.related_objects:
            if rel.related_name or rel.get_accessor_name():
                accessor = rel.get_accessor_name()
                try:
                    qs = getattr(obj, accessor)
                    count = qs.count()
                    if count:
                        related_summary.append({
                            'label': rel.related_model._meta.verbose_name_plural.title(),
                            'count': count,
                        })
                except Exception:
                    pass

        return render(request, self.template_name, {
            'mod': mod,
            'obj': obj,
            'safety_error': safety_error,
            'related_summary': related_summary,
            'active_nav': mod.slug,
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
        })

    def post(self, request, module, pk):
        mod = _get_module_or_404(module)
        obj = get_object_or_404(mod.model, pk=pk)
        safety_error = _check_user_safety(request, obj, action='delete')
        if safety_error:
            messages.error(request, safety_error)
            return redirect('dashboard:module_list', module=mod.slug)

        label = str(obj)
        obj.delete()
        messages.success(request, f"{mod.singular} '{label}' deleted.")
        return redirect('dashboard:module_list', module=mod.slug)


class ModuleDuplicateView(StaffRequiredMixin, View):
    def post(self, request, module, pk):
        mod = _get_module_or_404(module)
        if not mod.can_duplicate:
            messages.error(request, f"Duplicating {mod.singular} records is disabled.")
            return redirect('dashboard:module_list', module=mod.slug)

        original = get_object_or_404(mod.model, pk=pk)
        m2m_data = {
            f.name: list(getattr(original, f.name).all())
            for f in mod.model._meta.many_to_many
        }

        clone = mod.model()
        for f in mod.model._meta.concrete_fields:
            if f.primary_key or f.name in ('created_at', 'updated_at'):
                continue
            if isinstance(f, models.AutoField):
                continue
            value = getattr(original, f.name)
            if f.name == 'views_count':
                value = 0
            elif f.name == 'is_published':
                value = False
            elif f.name == 'published_at':
                value = None
            elif f.name == 'slug' and value:
                value = _build_unique_slug(mod.model, value)
            elif mod.duplicate_suffix_field and f.name == mod.duplicate_suffix_field and isinstance(value, str):
                max_len = getattr(f, 'max_length', None) or 200
                suffix = ' (Copy)'
                new_val = f'{value[:max_len - len(suffix)]}{suffix}' if value else 'Copy'
                if f.unique:
                    base = value[:max_len - 12]
                    counter = 2
                    candidate = f'{base} (Copy)'
                    while mod.model.objects.filter(**{f.name: candidate}).exists():
                        candidate = f'{base} (Copy {counter})'
                        counter += 1
                    new_val = candidate
                value = new_val
            setattr(clone, f.name, value)

        try:
            clone.save()
            for field_name, items in m2m_data.items():
                getattr(clone, field_name).set(items)
        except IntegrityError as exc:
            messages.error(request, f"Could not duplicate {mod.singular}: {exc}")
            return redirect('dashboard:module_list', module=mod.slug)

        messages.success(request, f"Duplicated '{original}' as '{clone}'.")
        return redirect('dashboard:module_edit', module=mod.slug, pk=clone.pk)


class ModuleToggleFieldView(StaffRequiredMixin, View):
    def post(self, request, module, pk, field):
        mod = _get_module_or_404(module)
        if field not in mod.toggle_fields:
            return JsonResponse({'ok': False, 'error': 'Field is not toggleable.'}, status=400)

        obj = get_object_or_404(mod.model, pk=pk)
        current_value = bool(getattr(obj, field))
        new_value = not current_value

        if isinstance(obj, User) and not new_value:
            safety_error = _check_user_safety(request, obj, action=field)
            if safety_error:
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'ok': False, 'error': safety_error}, status=400)
                messages.error(request, safety_error)
                return redirect('dashboard:module_list', module=mod.slug)

        setattr(obj, field, new_value)
        obj.save(update_fields=[field])

        col_meta = next((c for c in mod.columns if c.key == field), None)
        label = ''
        if col_meta:
            label = col_meta.toggle_label_on if new_value else col_meta.toggle_label_off
        else:
            label = 'On' if new_value else 'Off'

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'ok': True,
                'value': new_value,
                'label': label,
                'message': f"{mod.singular} '{obj}' updated ({field.replace('_', ' ')}: {label}).",
            })

        messages.success(request, f"{mod.singular} '{obj}' updated ({label}).")
        return redirect(request.POST.get('next') or reverse('dashboard:module_list', args=[mod.slug]))


class ModuleBulkActionView(StaffRequiredMixin, View):
    def post(self, request, module):
        mod = _get_module_or_404(module)
        action_key = request.POST.get('action', '').strip()
        raw_ids = request.POST.getlist('selected_ids')
        ids = [int(i) for i in raw_ids if i.isdigit()]

        if not ids:
            messages.warning(request, 'Select at least one record before applying a bulk action.')
            return redirect('dashboard:module_list', module=mod.slug)

        action = next((a for a in mod.bulk_actions if a.key == action_key), None)
        if action is None:
            messages.error(request, 'Invalid bulk action.')
            return redirect('dashboard:module_list', module=mod.slug)

        qs = mod.model.objects.filter(pk__in=ids)

        if action.key == 'delete':
            deleted = 0
            skipped = 0
            for obj in qs:
                if _check_user_safety(request, obj, action='delete'):
                    skipped += 1
                    continue
                obj.delete()
                deleted += 1
            if deleted:
                messages.success(request, f'Deleted {deleted} {mod.name.lower() if deleted != 1 else mod.singular.lower()}.')
            if skipped:
                messages.warning(request, f'Skipped {skipped} protected account(s).')
            return redirect('dashboard:module_list', module=mod.slug)

        if action.field:
            updated = 0
            skipped = 0
            for obj in qs:
                if isinstance(obj, User) and action.field == 'is_active' and not action.value:
                    if _check_user_safety(request, obj, action='deactivate'):
                        skipped += 1
                        continue
                setattr(obj, action.field, action.value)
                obj.save(update_fields=[action.field])
                updated += 1
            if updated:
                messages.success(request, f"Applied '{action.label}' to {updated} record(s).")
            if skipped:
                messages.warning(request, f'Skipped {skipped} protected account(s).')

        return redirect('dashboard:module_list', module=mod.slug)
