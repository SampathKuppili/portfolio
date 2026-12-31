import json
import os
import sys

import django
from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Avg, Count, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.views import View

from blog.models import BlogPost
from contact.models import ContactMessage
from dashboard.views.auth import StaffRequiredMixin
from portfolio.models import Certification, Education, Experience, Project, Skill, SkillCategory


class AnalyticsDashboardView(StaffRequiredMixin, View):
    template_name = 'dashboard/analytics.html'

    def get(self, request):
        project_types = Project.objects.values('project_type').annotate(count=Count('id'))
        type_map = {'company': 'Company Projects', 'personal': 'Personal Projects', 'wordpress': 'WordPress Sites'}
        p_labels = [type_map.get(pt['project_type'], pt['project_type']) for pt in project_types]
        p_values = [pt['count'] for pt in project_types]

        skills_by_cat = (
            SkillCategory.objects.annotate(
                skill_count=Count('skills'),
                avg_prof=Avg('skills__proficiency'),
            )
            .filter(skill_count__gt=0)
            .order_by('order', 'name')
        )
        cat_labels = [c.name for c in skills_by_cat]
        cat_counts = [c.skill_count for c in skills_by_cat]
        cat_avg_prof = [round(c.avg_prof or 0, 1) for c in skills_by_cat]

        total_posts = BlogPost.objects.count()
        published_posts = BlogPost.objects.filter(is_published=True).count()
        draft_posts = total_posts - published_posts
        total_views = BlogPost.objects.aggregate(total=Sum('views_count'))['total'] or 0

        top_posts = BlogPost.objects.order_by('-views_count')[:6]
        post_titles = [p.title[:28] + ('...' if len(p.title) > 28 else '') for p in top_posts]
        post_views = [p.views_count for p in top_posts]

        total_inquiries = ContactMessage.objects.count()
        read_inquiries = ContactMessage.objects.filter(is_read=True).count()
        unread_inquiries = total_inquiries - read_inquiries

        inquiries_by_date = (
            ContactMessage.objects.annotate(date=TruncDate('created_at'))
            .values('date')
            .annotate(count=Count('id'))
            .order_by('date')[:14]
        )
        inquiry_dates = [i['date'].strftime('%b %d') for i in inquiries_by_date]
        inquiry_counts = [i['count'] for i in inquiries_by_date]

        db_engine = settings.DATABASES['default']['ENGINE'].split('.')[-1]
        db_name = str(settings.DATABASES['default']['NAME'])
        try:
            db_size_kb = round(os.path.getsize(db_name) / 1024, 1)
        except Exception:
            db_size_kb = None

        system_info = [
            ('Python', sys.version.split()[0]),
            ('Django', django.__version__),
            ('Database Engine', db_engine.upper()),
            ('DB File Size', f'{db_size_kb} KB' if db_size_kb is not None else 'Remote / Managed'),
            ('Debug Mode', 'Enabled' if settings.DEBUG else 'Disabled'),
            ('Time Zone', str(settings.TIME_ZONE)),
            ('Storage Backend', settings.STORAGES['default']['BACKEND'].split('.')[-1]),
            ('Registered Users', str(User.objects.count())),
        ]

        return render(request, self.template_name, {
            'active_nav': 'analytics',
            'total_projects': Project.objects.count(),
            'total_skills': Skill.objects.count(),
            'total_certs': Certification.objects.count(),
            'total_experience': Experience.objects.count(),
            'total_education': Education.objects.count(),
            'total_posts': total_posts,
            'published_posts': published_posts,
            'draft_posts': draft_posts,
            'total_views': total_views,
            'total_inquiries': total_inquiries,
            'read_inquiries': read_inquiries,
            'unread_inquiries': unread_inquiries,
            'system_info': system_info,
            'project_chart_labels': json.dumps(p_labels),
            'project_chart_values': json.dumps(p_values),
            'cat_labels': json.dumps(cat_labels),
            'cat_counts': json.dumps(cat_counts),
            'cat_avg_prof': json.dumps(cat_avg_prof),
            'post_titles': json.dumps(post_titles),
            'post_views': json.dumps(post_views),
            'inquiry_dates': json.dumps(inquiry_dates),
            'inquiry_counts': json.dumps(inquiry_counts),
        })
