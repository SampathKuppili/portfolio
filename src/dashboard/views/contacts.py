from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from contact.models import ContactMessage
from dashboard.views.auth import StaffRequiredMixin


class ContactDetailView(StaffRequiredMixin, View):
    template_name = 'dashboard/contact_detail.html'

    def get(self, request, pk):
        message_obj = get_object_or_404(ContactMessage, pk=pk)
        if not message_obj.is_read:
            message_obj.is_read = True
            message_obj.save(update_fields=['is_read'])

        return render(request, self.template_name, {
            'active_nav': 'contacts',
            'message_obj': message_obj,
            'list_url': reverse('dashboard:module_list', args=['contacts']),
            'edit_url': reverse('dashboard:module_edit', args=['contacts', message_obj.pk]),
            'delete_url': reverse('dashboard:module_delete', args=['contacts', message_obj.pk]),
            'toggle_url': reverse('dashboard:module_toggle', args=['contacts', message_obj.pk, 'is_read']),
        })
