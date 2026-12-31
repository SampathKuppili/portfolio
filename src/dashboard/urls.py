from django.urls import path

from dashboard.views import analytics, auth, backup, contacts, crud, overview

app_name = 'dashboard'

urlpatterns = [
    # Authentication
    path('login/', auth.DashboardLoginView.as_view(), name='login'),
    path('logout/', auth.DashboardLogoutView.as_view(), name='logout'),

    # Core pages
    path('', overview.OverviewDashboardView.as_view(), name='overview'),
    path('analytics/', analytics.AnalyticsDashboardView.as_view(), name='analytics'),

    # Backup & Restore
    path('backups/', backup.BackupRestoreView.as_view(), name='backups'),
    path('backups/create/', backup.BackupCreateView.as_view(), name='backup_create'),
    path('backups/preview/', backup.BackupPreviewView.as_view(), name='backup_preview'),
    path('backups/restore/', backup.BackupRestoreActionView.as_view(), name='backup_restore'),
    path('backups/<str:filename>/inspect/', backup.BackupInspectView.as_view(), name='backup_inspect'),
    path('backups/<str:filename>/download/', backup.BackupDownloadView.as_view(), name='backup_download'),
    path('backups/<str:filename>/delete/', backup.BackupDeleteView.as_view(), name='backup_delete'),

    # Dedicated contact message viewer (auto-marks read)
    path('contacts/<int:pk>/view/', contacts.ContactDetailView.as_view(), name='contact_detail'),

    # Unified standalone CRUD for every registered module
    path('<slug:module>/', crud.ModuleListView.as_view(), name='module_list'),
    path('<slug:module>/add/', crud.ModuleCreateView.as_view(), name='module_create'),
    path('<slug:module>/bulk/', crud.ModuleBulkActionView.as_view(), name='module_bulk'),
    path('<slug:module>/<int:pk>/edit/', crud.ModuleUpdateView.as_view(), name='module_edit'),
    path('<slug:module>/<int:pk>/delete/', crud.ModuleDeleteView.as_view(), name='module_delete'),
    path('<slug:module>/<int:pk>/duplicate/', crud.ModuleDuplicateView.as_view(), name='module_duplicate'),
    path('<slug:module>/<int:pk>/toggle/<str:field>/', crud.ModuleToggleFieldView.as_view(), name='module_toggle'),
]
