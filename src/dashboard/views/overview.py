import json

from django.contrib.auth.models import User
from django.db.models import Count, Sum
from django.shortcuts import render
from django.urls import reverse
from django.views import View

from blog.models import BlogPost, Category as BlogCategory, Tag
from contact.models import ContactMessage
from dashboard.registry import get_nav_groups
from dashboard.views.auth import StaffRequiredMixin
from portfolio.models import Certification, Education, Experience, Project, Skill


class OverviewDashboardView(StaffRequiredMixin, View):
    template_name = 'dashboard/overview.html'

    def get(self, request):
        total_projects = Project.objects.count()
        featured_projects = Project.objects.filter(is_featured=True).count()
        total_posts = BlogPost.objects.count()
        published_posts = BlogPost.objects.filter(is_published=True).count()
        total_views = BlogPost.objects.aggregate(total=Sum('views_count'))['total'] or 0
        total_skills = Skill.objects.count()
        total_certs = Certification.objects.count()
        total_experience = Experience.objects.count()
        total_education = Education.objects.count()
        total_contacts = ContactMessage.objects.count()
        unread_contacts = ContactMessage.objects.filter(is_read=False).count()
        total_users = User.objects.count()
        staff_users = User.objects.filter(is_staff=True).count()

        # Chart: projects by type
        project_types = Project.objects.values('project_type').annotate(count=Count('id'))
        type_map = {'company': 'Company', 'personal': 'Personal', 'wordpress': 'WordPress'}
        project_labels = [type_map.get(pt['project_type'], pt['project_type']) for pt in project_types]
        project_values = [pt['count'] for pt in project_types]

        # Chart: skills by category
        skills_by_cat = (
            Skill.objects.values('category__name')
            .annotate(count=Count('id'))
            .order_by('-count')[:7]
        )
        skill_labels = [s['category__name'] or 'Other' for s in skills_by_cat]
        skill_values = [s['count'] for s in skills_by_cat]

        recent_contacts = ContactMessage.objects.order_by('-created_at')[:5]
        recent_projects = Project.objects.order_by('-created_at')[:5]
        recent_posts = BlogPost.objects.select_related('category').order_by('-created_at')[:5]

        quick_create = [
            ('Project', 'fa-solid fa-folder-plus', reverse('dashboard:module_create', args=['projects'])),
            ('Blog Post', 'fa-solid fa-pen-nib', reverse('dashboard:module_create', args=['blog-posts'])),
            ('Skill', 'fa-solid fa-code', reverse('dashboard:module_create', args=['skills'])),
            ('Experience', 'fa-solid fa-briefcase', reverse('dashboard:module_create', args=['experiences'])),
            ('Certificate', 'fa-solid fa-certificate', reverse('dashboard:module_create', args=['certifications'])),
        ]

        return render(request, self.template_name, {
            'active_nav': 'overview',
            'total_projects': total_projects,
            'featured_projects': featured_projects,
            'total_posts': total_posts,
            'published_posts': published_posts,
            'total_views': total_views,
            'total_skills': total_skills,
            'total_certs': total_certs,
            'total_experience': total_experience,
            'total_education': total_education,
            'total_contacts': total_contacts,
            'unread_contacts': unread_contacts,
            'total_users': total_users,
            'staff_users': staff_users,
            'total_categories': BlogCategory.objects.count(),
            'total_tags': Tag.objects.count(),
            'recent_contacts': recent_contacts,
            'recent_projects': recent_projects,
            'recent_posts': recent_posts,
            'quick_create': quick_create,
            'module_groups': get_nav_groups(include_counts=True),
            'project_chart_labels': json.dumps(project_labels),
            'project_chart_values': json.dumps(project_values),
            'skill_chart_labels': json.dumps(skill_labels),
            'skill_chart_values': json.dumps(skill_values),
        })
