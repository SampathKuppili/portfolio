from django import forms, template
from django.utils import timezone

register = template.Library()


def _resolve_attr(obj, path):
    if not path:
        return None
    current = obj
    for part in path.split('.'):
        if current is None:
            return None
        current = getattr(current, part, None)
        if callable(current) and not hasattr(current, 'count'):
            try:
                current = current()
            except TypeError:
                return None
    return current


@register.filter
def get_attr(obj, path):
    return _resolve_attr(obj, path)


@register.filter
def get_form_field(form, field_name):
    try:
        return form[field_name]
    except KeyError:
        return None


@register.filter
def is_checkbox_field(bound_field):
    return isinstance(bound_field.field.widget, forms.CheckboxInput)


@register.filter
def is_multi_chip_field(bound_field):
    return isinstance(bound_field.field.widget, forms.CheckboxSelectMultiple)


@register.filter
def is_file_field(bound_field):
    return isinstance(bound_field.field.widget, (forms.ClearableFileInput, forms.FileInput))


@register.filter
def is_image_field(bound_field):
    return bound_field.field.widget.attrs.get('data-upload-type') == 'image'


@register.filter
def is_range_field(bound_field):
    return bound_field.field.widget.attrs.get('data-range-sync') == 'true'


@register.filter
def is_icon_field(bound_field):
    return bound_field.field.widget.attrs.get('data-icon-preview') == 'true'


@register.filter
def get_file_url(bound_field):
    value = bound_field.value()
    if value and hasattr(value, 'url'):
        try:
            return value.url
        except ValueError:
            return ''
    return ''


@register.filter
def get_file_name(bound_field):
    value = bound_field.value()
    if value and hasattr(value, 'name') and value.name:
        return value.name.split('/')[-1]
    return ''


@register.filter
def image_url(obj, field_name):
    val = _resolve_attr(obj, field_name)
    if val and hasattr(val, 'url'):
        try:
            return val.url
        except ValueError:
            return ''
    return ''


@register.filter
def relation_count(obj, field_name):
    manager = _resolve_attr(obj, field_name)
    if manager is not None and hasattr(manager, 'count'):
        return manager.count()
    return 0


@register.filter
def badge_tuple(badge_map, value):
    if value in badge_map:
        return badge_map[value]
    return (str(value).replace('_', ' ').title(), 'slate')


@register.filter
def fmt_datetime(value):
    if not value:
        return '—'
    if hasattr(value, 'tzinfo') and value.tzinfo is not None:
        value = timezone.localtime(value)
    return value.strftime('%b %d, %Y · %H:%M')


@register.filter
def fmt_date(value):
    if not value:
        return '—'
    return value.strftime('%b %d, %Y')


@register.simple_tag(takes_context=True)
def query_replace(context, **kwargs):
    request = context['request']
    params = request.GET.copy()
    for k, v in kwargs.items():
        if v is None or v == '':
            params.pop(k, None)
        else:
            params[k] = str(v)
    return params.urlencode()
