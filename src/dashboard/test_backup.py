import io
import json
import shutil
import tempfile
import zipfile
from datetime import date

from django.contrib.auth.models import User
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from blog.models import BlogPost, Category as BlogCategory, Tag
from common.models import SiteSettings
from contact.models import ContactMessage
from dashboard.backup import (
    BackupError,
    create_backup,
    inspect_backup,
    list_backups,
    prune_backups,
    resolve_backup_path,
    restore_backup,
)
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


class BackupRestoreTests(TestCase):
    def setUp(self):
        self.tmp_backup_dir = tempfile.mkdtemp(prefix='dash_backup_test_')
        self.tmp_media_dir = tempfile.mkdtemp(prefix='dash_media_test_')
        self._override = override_settings(
            BACKUP_ROOT=self.tmp_backup_dir,
            MEDIA_ROOT=self.tmp_media_dir,
            STORAGES={
                'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
            },
        )
        self._override.enable()

        self.admin = User.objects.create_superuser('admin', 'admin@example.com', 'pass12345')
        self.member = User.objects.create_user('member', 'member@example.com', 'pass12345')
        self.site_settings = SiteSettings.objects.create(
            site_name='DevSite', site_title='Dev Site Title', meta_description='Portfolio meta'
        )
        self.profile = Profile.objects.create(
            name='Sampath', designation='Developer', short_bio='Bio', about='About', email='s@example.com',
            profile_image=SimpleUploadedFile('avatar.gif', TINY_GIF, content_type='image/gif'),
        )
        self.social = SocialLink.objects.create(
            profile=self.profile, platform='github', url='https://github.com/test'
        )
        self.tech = Technology.objects.create(name='Django', slug='django', icon_class='devicon-django-plain')
        self.project = Project.objects.create(
            title='Portfolio', slug='portfolio', short_description='Short', description='<p>Full</p>',
            thumbnail=SimpleUploadedFile('cover.gif', TINY_GIF, content_type='image/gif'),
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
            excerpt='Excerpt', content='<p>Body</p>', category=self.blog_cat,
            is_published=True, views_count=42,
        )
        self.post.tags.add(self.blog_tag)
        self.contact = ContactMessage.objects.create(
            name='Jane', email='jane@example.com', subject='Hello', message='Let us talk.'
        )

    def tearDown(self):
        self._override.disable()
        shutil.rmtree(self.tmp_backup_dir, ignore_errors=True)
        shutil.rmtree(self.tmp_media_dir, ignore_errors=True)

    def test_auth_protection(self):
        url = reverse('dashboard:backups')
        res = self.client.get(url)
        self.assertRedirects(res, f"{reverse('dashboard:login')}?next={url}")

        self.client.force_login(self.member)
        res = self.client.get(url)
        self.assertRedirects(res, reverse('dashboard:login'))

    def test_full_backup_and_replace_restore_with_media(self):
        filename, saved_path, _payload, manifest = create_backup(
            include_media=True,
            note='Full snapshot',
            created_by='admin',
            save_to_disk=True,
        )
        self.assertTrue(saved_path.is_file())
        self.assertEqual(len(manifest['modules']), 17)
        self.assertEqual(manifest['total_records'], 18)  # 2 users + 16 other models
        self.assertEqual(manifest['media_count'], 3)

        orig_image_name = self.project_image.image.name
        orig_avatar_name = self.profile.profile_image.name
        orig_post_published_at = self.post.published_at

        # Wipe content & media files
        BlogPost.objects.all().delete()
        ProjectImage.objects.all().delete()
        Project.objects.all().delete()
        Technology.objects.all().delete()
        ExperiencePoint.objects.all().delete()
        Experience.objects.all().delete()
        Skill.objects.all().delete()
        SkillCategory.objects.all().delete()
        SocialLink.objects.all().delete()
        Profile.objects.all().delete()
        ContactMessage.objects.all().delete()
        SiteSettings.objects.all().delete()
        Certification.objects.all().delete()
        Education.objects.all().delete()
        BlogCategory.objects.all().delete()
        Tag.objects.all().delete()
        default_storage.delete(orig_image_name)
        default_storage.delete(orig_avatar_name)
        self.assertFalse(default_storage.exists(orig_image_name))

        # Restore with safety snapshot enabled
        summary = restore_backup(
            source=saved_path,
            mode='replace',
            restore_media=True,
            current_user=self.admin,
            create_safety_backup=True,
        )
        self.assertTrue(summary['ok'])
        self.assertIsNotNone(summary['safety_backup'])
        self.assertEqual(summary['media_restored'], 3)

        # Verify all data, M2M relations, views_count, timestamps, and media
        self.assertEqual(Project.objects.count(), 1)
        restored_project = Project.objects.get(slug='portfolio')
        self.assertEqual(list(restored_project.technologies.values_list('slug', flat=True)), ['django'])
        self.assertEqual(restored_project.images.count(), 1)
        self.assertTrue(default_storage.exists(orig_image_name))
        self.assertTrue(default_storage.exists(orig_avatar_name))

        restored_post = BlogPost.objects.get(slug='hello-django')
        self.assertEqual(restored_post.views_count, 42)
        # Django's JSON serializer uses ECMA-262 millisecond precision
        self.assertEqual(
            restored_post.published_at.replace(microsecond=(restored_post.published_at.microsecond // 1000) * 1000),
            orig_post_published_at.replace(microsecond=(orig_post_published_at.microsecond // 1000) * 1000),
        )
        self.assertEqual(list(restored_post.tags.values_list('slug', flat=True)), ['python'])
        self.assertEqual(Experience.objects.get(company_name='Acme').points.count(), 1)
        self.assertEqual(SocialLink.objects.count(), 1)
        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertEqual(SiteSettings.objects.count(), 1)
        self.assertTrue(filename.endswith('.zip'))

    def test_merge_restore_preserves_new_items_and_remaps_unique_slugs(self):
        # Create backup of current state
        _fn, saved_path, _payload, _manifest = create_backup(
            module_slugs=['technologies', 'projects'],
            include_media=False,
            save_to_disk=True,
        )

        # Modify existing project and add a brand-new project + tech
        self.project.title = 'Modified Title'
        self.project.save()
        new_tech = Technology.objects.create(name='FastAPI', slug='fastapi')
        extra_project = Project.objects.create(
            title='Extra App', slug='extra-app', short_description='Extra', description='Desc'
        )
        extra_project.technologies.add(new_tech)

        # Merge restore should restore 'Portfolio' title while keeping 'Extra App'
        summary = restore_backup(
            source=saved_path,
            mode='merge',
            restore_media=False,
            current_user=self.admin,
            create_safety_backup=False,
        )
        self.assertTrue(summary['ok'])
        self.project.refresh_from_db()
        self.assertEqual(self.project.title, 'Portfolio')
        self.assertTrue(Project.objects.filter(slug='extra-app').exists())
        self.assertTrue(Technology.objects.filter(slug='fastapi').exists())

    def test_selective_restore_and_missing_author_fallback(self):
        # Export only blog-posts (no users)
        _fn, saved_path, _payload, _manifest = create_backup(
            module_slugs=['blog-posts'],
            include_media=False,
            save_to_disk=True,
        )
        # Re-assign author to nonexistent id inside a crafted JSON copy
        with zipfile.ZipFile(saved_path, 'r') as zf:
            data = json.loads(zf.read('data.json').decode('utf-8'))
        data[0]['fields']['author'] = 99999
        raw_json = json.dumps(data).encode('utf-8')

        BlogPost.objects.all().delete()
        summary = restore_backup(
            source=SimpleUploadedFile('posts.json', raw_json, content_type='application/json'),
            mode='replace',
            restore_media=False,
            current_user=self.admin,
            create_safety_backup=False,
        )
        self.assertTrue(summary['ok'])
        restored = BlogPost.objects.get(slug='hello-django')
        self.assertEqual(restored.author, self.admin)
        self.assertTrue(any('not found' in w for w in summary['warnings']))
        # Unselected module untouched
        self.assertEqual(Project.objects.count(), 1)

    def test_replace_users_preserves_current_admin(self):
        # Create backup containing only `member` (and marking it inactive)
        _fn, saved_path, _payload, _manifest = create_backup(
            module_slugs=['users'],
            include_media=False,
            save_to_disk=True,
        )
        with zipfile.ZipFile(saved_path, 'r') as zf:
            data = json.loads(zf.read('data.json').decode('utf-8'))
        # Remove admin from backup data completely
        filtered = [r for r in data if r['fields']['username'] != 'admin']
        raw_json = json.dumps(filtered).encode('utf-8')

        summary = restore_backup(
            source=SimpleUploadedFile('users_only.json', raw_json, content_type='application/json'),
            mode='replace',
            restore_media=False,
            current_user=self.admin,
            create_safety_backup=False,
        )
        self.assertTrue(summary['ok'])
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertTrue(self.admin.is_superuser)
        self.assertTrue(User.objects.filter(username='member').exists())

    def test_security_rejections(self):
        # Path traversal filename
        with self.assertRaises(BackupError):
            resolve_backup_path('../secret.zip')
        with self.assertRaises(BackupError):
            resolve_backup_path('sub/backup.zip')

        # Zip-Slip archive member
        slip_buf = io.BytesIO()
        with zipfile.ZipFile(slip_buf, 'w') as zf:
            zf.writestr('data.json', '[]')
            zf.writestr('media/../../evil.txt', 'pwned')
        slip_buf.seek(0)
        with self.assertRaises(BackupError):
            inspect_backup(SimpleUploadedFile('slip.zip', slip_buf.getvalue()))

        # Tampered SHA-256 checksum
        _fn, saved_path, _payload, _manifest = create_backup(include_media=False, save_to_disk=True)
        tampered_buf = io.BytesIO()
        with zipfile.ZipFile(saved_path, 'r') as src, zipfile.ZipFile(tampered_buf, 'w') as dst:
            for item in src.infolist():
                content = src.read(item.filename)
                if item.filename == 'data.json':
                    content = content + b' '
                dst.writestr(item, content)
        with self.assertRaises(BackupError):
            inspect_backup(SimpleUploadedFile('tampered.zip', tampered_buf.getvalue()))

        # Non-allowlisted model ignored safely
        mixed = [
            {'model': 'contenttypes.contenttype', 'pk': 1, 'fields': {'app_label': 'x', 'model': 'y'}},
            {'model': 'portfolio.technology', 'pk': 77, 'fields': {'name': 'Rust', 'slug': 'rust', 'icon_class': ''}},
        ]
        info = inspect_backup(SimpleUploadedFile('mixed.json', json.dumps(mixed).encode('utf-8')))
        self.assertTrue(info['ok'])
        self.assertEqual(info['manifest']['total_records'], 1)
        self.assertTrue(any('contenttypes.contenttype' in w for w in info['warnings']))

    def test_dashboard_views_create_preview_download_restore_delete(self):
        self.client.force_login(self.admin)

        # Page renders
        res = self.client.get(reverse('dashboard:backups'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Backup &amp; Restore')

        # Create backup saved to disk
        res = self.client.post(reverse('dashboard:backup_create'), {
            'modules': ['projects', 'technologies'],
            'include_media': 'on',
            'output_format': 'zip',
            'note': 'UI Snapshot',
            'delivery': 'save',
        })
        self.assertRedirects(res, reverse('dashboard:backups'))
        saved = list_backups()
        self.assertEqual(len(saved), 1)
        fname = saved[0]['filename']

        # Inspect endpoint
        inspect_res = self.client.get(reverse('dashboard:backup_inspect', args=[fname]))
        self.assertEqual(inspect_res.status_code, 200)
        self.assertTrue(inspect_res.json()['manifest']['integrity_verified'])

        # Download endpoint
        dl_res = self.client.get(reverse('dashboard:backup_download', args=[fname]))
        self.assertEqual(dl_res.status_code, 200)
        self.assertIn('attachment;', dl_res['Content-Disposition'])
        dl_bytes = b''.join(dl_res.streaming_content)

        # Preview upload endpoint
        preview_res = self.client.post(reverse('dashboard:backup_preview'), {
            'backup_file': SimpleUploadedFile(fname, dl_bytes, content_type='application/zip'),
        })
        self.assertEqual(preview_res.status_code, 200)
        self.assertEqual(preview_res.json()['manifest']['total_records'], 2)

        # JSON Download Only mode
        json_res = self.client.post(reverse('dashboard:backup_create'), {
            'modules': ['technologies'],
            'output_format': 'json',
            'delivery': 'download',
        })
        self.assertEqual(json_res.status_code, 200)
        self.assertEqual(json_res['Content-Type'], 'application/json')

        # Restore via saved backup after deleting projects
        Project.objects.all().delete()
        restore_res = self.client.post(reverse('dashboard:backup_restore'), {
            'source_type': 'saved',
            'filename': fname,
            'modules': ['technologies', 'projects'],
            'mode': 'replace',
            'restore_media': 'on',
            'create_safety_backup': 'on',
        })
        self.assertRedirects(restore_res, reverse('dashboard:backups'))
        self.assertEqual(Project.objects.count(), 1)

        # Delete backup
        del_res = self.client.post(reverse('dashboard:backup_delete', args=[fname]))
        self.assertRedirects(del_res, reverse('dashboard:backups'))
        remaining_names = [b['filename'] for b in list_backups()]
        self.assertNotIn(fname, remaining_names)

    def test_management_commands_and_prune(self):
        out = io.StringIO()
        call_command('backup_data', '--note', 'cli-one', '--no-media', stdout=out)
        call_command('backup_data', '--note', 'cli-two', '--no-media', stdout=out)
        call_command('backup_data', '--note', 'cli-three', '--no-media', stdout=out)
        self.assertEqual(len(list_backups()), 3)

        removed = prune_backups(keep=1)
        self.assertEqual(len(removed), 2)
        remaining = list_backups()
        self.assertEqual(len(remaining), 1)

        Skill.objects.all().delete()
        call_command(
            'restore_data',
            remaining[0]['filename'],
            '--mode', 'replace',
            '--no-media',
            '--no-safety-backup',
            '--confirm',
            stdout=out,
        )
        self.assertEqual(Skill.objects.count(), 1)
