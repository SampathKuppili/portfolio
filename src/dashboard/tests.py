from datetime import date

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from blog.models import BlogPost, Category as BlogCategory, Tag
from common.models import SiteSettings
from contact.models import ContactMessage
from dashboard.registry import MODULES
from portfolio.models import (
    Certification,
    Education,
    Experience,
    ExperiencePoint,
    Profile,
    Project,
    ProjectImage,
    Skill,
    SkillCategory,
    SocialLink,
    Technology,
)

TINY_GIF = (
    b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00'
    b'!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00'
    b'\x00\x02\x02D\x01\x00;'
)


class DashboardAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin', 'admin@example.com', 'pass12345')
        self.member = User.objects.create_user('member', 'member@example.com', 'pass12345')
        self.profile = Profile.objects.create(
            name='Sampath', designation='Developer', short_bio='Bio', about='About', email='s@example.com'
        )
        self.social = SocialLink.objects.create(profile=self.profile, platform='github', url='https://github.com/test')
        self.site_settings = SiteSettings.objects.create(site_name='DevSite', site_title='Dev Site Title')
        self.tech = Technology.objects.create(name='Django', slug='django', icon_class='devicon-django-plain')
        self.project = Project.objects.create(
            title='Portfolio', slug='portfolio', short_description='Short', description='<p>Full</p>'
        )
        self.project.technologies.add(self.tech)
        self.project_image = ProjectImage.objects.create(
            project=self.project,
            image=SimpleUploadedFile('shot.gif', TINY_GIF, content_type='image/gif'),
            caption='Home view',
        )
        self.skill_cat = SkillCategory.objects.create(name='Backend', slug='backend')
        self.skill = Skill.objects.create(name='Python', category=self.skill_cat, proficiency=92)
        self.exp = Experience.objects.create(
            company_name='Acme', job_title='Engineer', start_date=date(2023, 1, 1), is_current=True
        )
        self.exp_point = ExperiencePoint.objects.create(experience=self.exp, description='Built APIs')
        self.edu = Education.objects.create(degree='B.Tech', institution='IIT', start_year=2018, end_year=2022)
        self.cert = Certification.objects.create(
            name='AWS SAA', issuing_organization='AWS', issue_date=date(2024, 5, 1)
        )
        self.blog_cat = BlogCategory.objects.create(name='Guides', slug='guides')
        self.blog_tag = Tag.objects.create(name='Python', slug='python')
        self.post = BlogPost.objects.create(
            author=self.admin, title='Hello Django', slug='hello-django',
            excerpt='Excerpt', content='<p>Body</p>', category=self.blog_cat, is_published=True,
        )
        self.post.tags.add(self.blog_tag)
        self.contact = ContactMessage.objects.create(
            name='Jane', email='jane@example.com', subject='Hello', message='Let us talk.'
        )

        self.sample_pks = {
            'site-settings': self.site_settings.pk,
            'profiles': self.profile.pk,
            'social-links': self.social.pk,
            'projects': self.project.pk,
            'project-images': self.project_image.pk,
            'technologies': self.tech.pk,
            'skill-categories': self.skill_cat.pk,
            'skills': self.skill.pk,
            'experiences': self.exp.pk,
            'experience-points': self.exp_point.pk,
            'education': self.edu.pk,
            'certifications': self.cert.pk,
            'blog-posts': self.post.pk,
            'blog-categories': self.blog_cat.pk,
            'blog-tags': self.blog_tag.pk,
            'contacts': self.contact.pk,
            'users': self.member.pk,
        }

    def test_auth_protection(self):
        res = self.client.get(reverse('dashboard:overview'))
        self.assertRedirects(res, f"{reverse('dashboard:login')}?next={reverse('dashboard:overview')}")

        self.client.force_login(self.member)
        res = self.client.get(reverse('dashboard:overview'))
        self.assertRedirects(res, reverse('dashboard:login'))

    def test_core_pages_render_for_staff(self):
        self.client.force_login(self.admin)
        for name in ('dashboard:overview', 'dashboard:analytics'):
            res = self.client.get(reverse(name))
            self.assertEqual(res.status_code, 200, name)

    def test_every_module_list_create_edit_delete_views_render(self):
        self.client.force_login(self.admin)
        self.assertEqual(len(MODULES), 17)
        for mod in MODULES:
            pk = self.sample_pks[mod.slug]
            for url in (
                reverse('dashboard:module_list', args=[mod.slug]),
                reverse('dashboard:module_create', args=[mod.slug]),
                reverse('dashboard:module_edit', args=[mod.slug, pk]),
                reverse('dashboard:module_delete', args=[mod.slug, pk]),
            ):
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200, f'{mod.slug}: {url}')

    def test_project_crud_duplicate_toggle_and_bulk_delete(self):
        self.client.force_login(self.admin)
        # Create
        res = self.client.post(reverse('dashboard:module_create', args=['projects']), {
            'title': 'New API',
            'slug': 'new-api',
            'project_type': 'personal',
            'short_description': 'Fast API service',
            'description': '<p>Details</p>',
            'technologies': [self.tech.pk],
            'order': 2,
            'is_active': True,
        })
        self.assertEqual(res.status_code, 302)
        created = Project.objects.get(slug='new-api')

        # Quick AJAX toggle
        toggle_res = self.client.post(
            reverse('dashboard:module_toggle', args=['projects', created.pk, 'is_featured']),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(toggle_res.status_code, 200)
        self.assertTrue(toggle_res.json()['value'])
        created.refresh_from_db()
        self.assertTrue(created.is_featured)

        # Duplicate
        dup_res = self.client.post(reverse('dashboard:module_duplicate', args=['projects', created.pk]))
        self.assertEqual(dup_res.status_code, 302)
        dup = Project.objects.get(slug='new-api-copy')
        self.assertIn('(Copy)', dup.title)

        # Bulk delete
        bulk_res = self.client.post(reverse('dashboard:module_bulk', args=['projects']), {
            'action': 'delete',
            'selected_ids': [created.pk, dup.pk],
        })
        self.assertEqual(bulk_res.status_code, 302)
        self.assertFalse(Project.objects.filter(pk__in=[created.pk, dup.pk]).exists())

    def test_contact_detail_marks_read_and_user_safety(self):
        self.client.force_login(self.admin)
        self.assertFalse(self.contact.is_read)
        res = self.client.get(reverse('dashboard:contact_detail', args=[self.contact.pk]))
        self.assertEqual(res.status_code, 200)
        self.contact.refresh_from_db()
        self.assertTrue(self.contact.is_read)

        # Cannot delete own superuser account
        self.client.post(reverse('dashboard:module_delete', args=['users', self.admin.pk]))
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

        # Cannot deactivate own account via quick toggle
        toggle_res = self.client.post(
            reverse('dashboard:module_toggle', args=['users', self.admin.pk, 'is_active']),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(toggle_res.status_code, 400)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_blog_post_create_sets_author(self):
        self.client.force_login(self.admin)
        res = self.client.post(reverse('dashboard:module_create', args=['blog-posts']), {
            'title': 'Fresh Post',
            'slug': 'fresh-post',
            'category': self.blog_cat.pk,
            'tags': [self.blog_tag.pk],
            'excerpt': 'Short summary',
            'content': '<h2>Heading</h2><p>Content</p>',
            'is_published': True,
        })
        self.assertEqual(res.status_code, 302)
        post = BlogPost.objects.get(slug='fresh-post')
        self.assertEqual(post.author, self.admin)

    def test_experience_merges_experience_points_in_nav_and_inline_form(self):
        from dashboard.registry import get_nav_groups

        self.client.force_login(self.admin)
        nav_slugs = [item['slug'] for group in get_nav_groups(include_counts=False) for item in group['items']]
        self.assertIn('experiences', nav_slugs)
        self.assertNotIn('experience-points', nav_slugs)

        # Create Experience + 2 inline bullet points in a single POST
        res = self.client.post(reverse('dashboard:module_create', args=['experiences']), {
            'company_name': 'Beta Corp',
            'job_title': 'Senior Dev',
            'location': 'Remote',
            'start_date': '2024-01-01',
            'is_current': True,
            'description': 'Led backend platform.',
            'order': 1,
            'points-TOTAL_FORMS': '2',
            'points-INITIAL_FORMS': '0',
            'points-MIN_NUM_FORMS': '0',
            'points-MAX_NUM_FORMS': '1000',
            'points-0-description': 'Cut API latency by 45%',
            'points-0-order': '1',
            'points-1-description': 'Shipped CI/CD pipeline',
            'points-1-order': '2',
        })
        self.assertEqual(res.status_code, 302)
        exp = Experience.objects.get(company_name='Beta Corp')
        self.assertEqual(exp.points.count(), 2)

        # Edit Experience: update first bullet and delete second inline
        pts = list(exp.points.order_by('order'))
        edit_res = self.client.post(reverse('dashboard:module_edit', args=['experiences', exp.pk]), {
            'company_name': 'Beta Corp',
            'job_title': 'Staff Dev',
            'location': 'Remote',
            'start_date': '2024-01-01',
            'is_current': True,
            'description': 'Led backend platform.',
            'order': 1,
            'points-TOTAL_FORMS': '2',
            'points-INITIAL_FORMS': '2',
            'points-MIN_NUM_FORMS': '0',
            'points-MAX_NUM_FORMS': '1000',
            'points-0-id': str(pts[0].pk),
            'points-0-experience': str(exp.pk),
            'points-0-description': 'Cut API latency by 60%',
            'points-0-order': '1',
            'points-1-id': str(pts[1].pk),
            'points-1-experience': str(exp.pk),
            'points-1-description': pts[1].description,
            'points-1-order': '2',
            'points-1-DELETE': 'on',
        })
        self.assertEqual(edit_res.status_code, 302)
        exp.refresh_from_db()
        self.assertEqual(exp.job_title, 'Staff Dev')
        self.assertEqual(list(exp.points.values_list('description', flat=True)), ['Cut API latency by 60%'])
