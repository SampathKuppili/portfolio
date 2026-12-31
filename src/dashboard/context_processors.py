from dashboard.registry import get_nav_groups


def dashboard_context(request):
    """Provide grouped sidebar navigation with live counts on dashboard pages."""
    if not request.path.startswith('/dashboard/'):
        return {}
    user = getattr(request, 'user', None)
    if not (user and user.is_authenticated and (user.is_staff or user.is_superuser)):
        return {}

    groups = get_nav_groups(include_counts=True)
    quick_modules = []
    for g in groups:
        for item in g['items']:
            quick_modules.append({
                'name': item['name'],
                'singular': item['singular'],
                'icon': item['icon'],
                'group': g['name'],
                'list_url': item['list_url'],
                'create_url': item['create_url'],
            })

    return {
        'dashboard_nav_groups': groups,
        'dashboard_quick_modules': quick_modules,
    }
