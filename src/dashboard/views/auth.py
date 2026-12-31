from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from dashboard.forms import DashboardLoginForm


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Ensure the authenticated user is staff or superuser."""
    login_url = reverse_lazy('dashboard:login')

    def test_func(self):
        user = self.request.user
        return user.is_authenticated and (user.is_staff or user.is_superuser)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, 'Staff or administrator privileges are required.')
            return redirect('dashboard:login')
        return super().handle_no_permission()


class DashboardLoginView(View):
    template_name = 'dashboard/login.html'

    def get(self, request):
        if request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser):
            return redirect('dashboard:overview')
        return render(request, self.template_name, {'form': DashboardLoginForm()})

    def post(self, request):
        form = DashboardLoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            user = authenticate(request, username=username, password=password)
            if user is not None:
                if user.is_staff or user.is_superuser:
                    login(request, user)
                    messages.success(request, f"Signed in as {user.get_full_name() or user.username}.")
                    next_url = request.POST.get('next') or request.GET.get('next') or ''
                    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                        return redirect(next_url)
                    return redirect('dashboard:overview')
                messages.error(request, 'This account does not have admin panel access.')
            else:
                messages.error(request, 'Invalid username or password.')
        return render(request, self.template_name, {'form': form})


class DashboardLogoutView(View):
    def get(self, request):
        return self.post(request)

    def post(self, request):
        logout(request)
        messages.info(request, 'Signed out successfully.')
        return redirect('dashboard:login')
