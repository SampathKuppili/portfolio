from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from django.contrib.auth.models import User
from django.urls import reverse

from blog.models import BlogPost, Category as BlogCategory, Tag
from common.models import SiteSettings
from contact.models import ContactMessage
from dashboard import forms as dash_forms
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


@dataclass
class Column:
    key: str
    label: str
    kind: str = 'text'  # text, title, image, icon, badge, toggle, progress, date, datetime, url, relation_count, email, user_role
    sort_field: str = ''
    subtext_key: str = ''
    toggle_label_on: str = 'On'
    toggle_label_off: str = 'Off'
    badge_map: dict = field(default_factory=dict)
    align: str = 'left'


@dataclass
class FilterSpec:
    param: str
    label: str
    field: str
    kind: str = 'choices'  # choices, bool, fk
    choices: list = field(default_factory=list)
    queryset_fn: Optional[Callable[[], Any]] = None
    display_attr: str = 'name'


@dataclass
class FormSection:
    title: str
    fields: list
    column: str = 'main'  # main | side
    description: str = ''


@dataclass
class BulkAction:
    key: str
    label: str
    icon: str
    kind: str = 'neutral'  # neutral | success | warning | danger
    field: str = ''
    value: Any = None
    confirm: bool = False


@dataclass
class ModuleConfig:
    slug: str
    name: str
    singular: str
    group: str
    icon: str
    accent: str  # hex/tailwind key used for subtle icon badge tint
    description: str
    model: Any
    form_class: Any
    columns: list
    form_sections: list
    search_fields: list = field(default_factory=list)
    filters: list = field(default_factory=list)
    select_related: list = field(default_factory=list)
    prefetch_related: list = field(default_factory=list)
    default_order: list = field(default_factory=list)
    toggle_fields: list = field(default_factory=list)
    bulk_actions: list = field(default_factory=list)
    edit_form_class: Any = None
    edit_form_sections: list = field(default_factory=list)
    inline_formset_class: Any = None
    inline_title: str = ''
    inline_description: str = ''
    inline_add_label: str = 'Add Item'
    show_in_nav: bool = True
    can_duplicate: bool = True
    per_page: int = 12
    detail_url_name: str = ''
    public_url_fn: Optional[Callable[[Any], str]] = None
    author_field: str = ''
    duplicate_suffix_field: str = ''
    badge_count_fn: Optional[Callable[[], int]] = None
    badge_is_alert: bool = False


GROUP_ORDER = [
    'Site & Identity',
    'Portfolio',
    'Career & Credentials',
    'Blog',
    'System & Inbox',
]


def _delete_action():
    return BulkAction(key='delete', label='Delete Selected', icon='fa-solid fa-trash-can', kind='danger', confirm=True)


def _toggle_actions(field_name, on_label, off_label):
    return [
        BulkAction(key=f'{field_name}_on', label=on_label, icon='fa-solid fa-check', kind='success', field=field_name, value=True),
        BulkAction(key=f'{field_name}_off', label=off_label, icon='fa-solid fa-ban', kind='warning', field=field_name, value=False),
    ]


def _project_public_url(obj):
    if obj.is_active and obj.slug:
        return reverse('portfolio:project_detail', args=[obj.slug])
    return ''


def _blog_public_url(obj):
    if obj.is_published and obj.slug:
        return reverse('blog:post_detail', args=[obj.slug])
    return ''


MODULES = [
    # ------------------------------------------------------------------
    # Site & Identity
    # ------------------------------------------------------------------
    ModuleConfig(
        slug='site-settings',
        name='Site Settings',
        singular='Site Setting',
        group='Site & Identity',
        icon='fa-solid fa-sliders',
        accent='teal',
        description='Global site title, brand name, meta description, and favicon.',
        model=SiteSettings,
        form_class=dash_forms.SiteSettingsForm,
        columns=[
            Column('favicon', 'Icon', kind='image'),
            Column('site_name', 'Site Name', kind='title', sort_field='site_name', subtext_key='site_title'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Inactive'),
            Column('updated_at', 'Updated', kind='date', sort_field='updated_at'),
        ],
        form_sections=[
            FormSection('Brand & SEO Metadata', ['site_name', 'site_title', 'meta_description'], 'main'),
            FormSection('Icon & Status', ['favicon', 'is_active'], 'side'),
        ],
        search_fields=['site_name', 'site_title', 'meta_description'],
        filters=[FilterSpec('status', 'Status', 'is_active', kind='bool')],
        default_order=['-updated_at'],
        toggle_fields=['is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        duplicate_suffix_field='site_name',
    ),
    ModuleConfig(
        slug='profiles',
        name='Profiles',
        singular='Profile',
        group='Site & Identity',
        icon='fa-solid fa-id-card',
        accent='sky',
        description='Hero bio, about copy, contact details, portrait, and CV file.',
        model=Profile,
        form_class=dash_forms.ProfileForm,
        columns=[
            Column('profile_image', 'Photo', kind='image'),
            Column('name', 'Name', kind='title', sort_field='name', subtext_key='designation'),
            Column('email', 'Email', kind='email', sort_field='email'),
            Column('is_available', 'Hireable', kind='toggle', sort_field='is_available', toggle_label_on='Open', toggle_label_off='Hidden'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Inactive'),
            Column('social_links', 'Links', kind='relation_count'),
        ],
        form_sections=[
            FormSection('Identity & Biography', ['name', 'designation', 'short_bio', 'about'], 'main'),
            FormSection('Contact Details', ['email', 'phone', 'location'], 'main'),
            FormSection('Portrait & Resume', ['profile_image', 'resume'], 'side'),
            FormSection('Availability & Status', ['is_available', 'is_active'], 'side'),
        ],
        search_fields=['name', 'designation', 'email', 'location'],
        filters=[
            FilterSpec('active', 'Status', 'is_active', kind='bool'),
            FilterSpec('available', 'Availability', 'is_available', kind='bool'),
        ],
        prefetch_related=['social_links'],
        default_order=['-updated_at'],
        toggle_fields=['is_available', 'is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        duplicate_suffix_field='name',
    ),
    ModuleConfig(
        slug='social-links',
        name='Social Links',
        singular='Social Link',
        group='Site & Identity',
        icon='fa-solid fa-share-nodes',
        accent='cyan',
        description='GitHub, LinkedIn, YouTube, and other social links tied to a profile.',
        model=SocialLink,
        form_class=dash_forms.SocialLinkForm,
        columns=[
            Column('icon_class', 'Icon', kind='icon'),
            Column('get_platform_display', 'Platform', kind='title', sort_field='platform', subtext_key='profile.name'),
            Column('url', 'URL', kind='url'),
            Column('order', 'Order', kind='text', sort_field='order'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Hidden'),
        ],
        form_sections=[
            FormSection('Social Profile Link', ['profile', 'platform', 'url'], 'main'),
            FormSection('Display Options', ['order', 'is_active'], 'side'),
        ],
        search_fields=['platform', 'url', 'profile__name'],
        filters=[
            FilterSpec('platform', 'Platform', 'platform', kind='choices', choices=SocialLink.PLATFORM_CHOICES),
            FilterSpec('profile', 'Profile', 'profile_id', kind='fk', queryset_fn=lambda: Profile.objects.all(), display_attr='name'),
            FilterSpec('active', 'Status', 'is_active', kind='bool'),
        ],
        select_related=['profile'],
        default_order=['order', 'platform'],
        toggle_fields=['is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        can_duplicate=False,  # UniqueConstraint on (profile, platform)
    ),

    # ------------------------------------------------------------------
    # Portfolio
    # ------------------------------------------------------------------
    ModuleConfig(
        slug='projects',
        name='Projects',
        singular='Project',
        group='Portfolio',
        icon='fa-solid fa-folder-open',
        accent='blue',
        description='Showcase projects with descriptions, tech stacks, demos, and status.',
        model=Project,
        form_class=dash_forms.ProjectForm,
        columns=[
            Column('thumbnail', 'Cover', kind='image'),
            Column('title', 'Project', kind='title', sort_field='title', subtext_key='slug'),
            Column('project_type', 'Type', kind='badge', sort_field='project_type', badge_map={
                'company': ('Company', 'blue'),
                'personal': ('Personal', 'emerald'),
                'wordpress': ('WordPress', 'amber'),
            }),
            Column('technologies', 'Tech', kind='relation_count'),
            Column('is_featured', 'Featured', kind='toggle', sort_field='is_featured', toggle_label_on='Featured', toggle_label_off='Standard'),
            Column('is_active', 'Visible', kind='toggle', sort_field='is_active', toggle_label_on='Live', toggle_label_off='Hidden'),
            Column('order', 'Order', kind='text', sort_field='order'),
        ],
        form_sections=[
            FormSection('Project Details', ['title', 'slug', 'short_description', 'description'], 'main'),
            FormSection('Technologies Used', ['technologies'], 'main', description='Select every technology featured in this project.'),
            FormSection('Cover Image', ['thumbnail'], 'side'),
            FormSection('Links & Timeline', ['project_type', 'github_url', 'live_url', 'start_date', 'end_date', 'order'], 'side'),
            FormSection('Visibility', ['is_featured', 'is_active'], 'side'),
        ],
        search_fields=['title', 'slug', 'short_description', 'description'],
        filters=[
            FilterSpec('type', 'Type', 'project_type', kind='choices', choices=Project.PROJECT_TYPE_CHOICES),
            FilterSpec('featured', 'Featured', 'is_featured', kind='bool'),
            FilterSpec('active', 'Visibility', 'is_active', kind='bool'),
        ],
        prefetch_related=['technologies'],
        default_order=['order', '-created_at'],
        toggle_fields=['is_featured', 'is_active'],
        bulk_actions=(
            _toggle_actions('is_featured', 'Feature', 'Unfeature')
            + _toggle_actions('is_active', 'Set Live', 'Hide')
            + [_delete_action()]
        ),
        public_url_fn=_project_public_url,
        duplicate_suffix_field='title',
    ),
    ModuleConfig(
        slug='project-images',
        name='Project Images',
        singular='Project Image',
        group='Portfolio',
        icon='fa-solid fa-images',
        accent='sky',
        description='Gallery screenshots attached to portfolio projects.',
        model=ProjectImage,
        form_class=dash_forms.ProjectImageForm,
        columns=[
            Column('image', 'Image', kind='image'),
            Column('project.title', 'Project', kind='title', sort_field='project__title', subtext_key='caption'),
            Column('caption', 'Caption', kind='text', sort_field='caption'),
            Column('order', 'Order', kind='text', sort_field='order'),
        ],
        form_sections=[
            FormSection('Screenshot Upload', ['image'], 'main'),
            FormSection('Association & Order', ['project', 'caption', 'order'], 'side'),
        ],
        search_fields=['caption', 'project__title'],
        filters=[
            FilterSpec('project', 'Project', 'project_id', kind='fk', queryset_fn=lambda: Project.objects.all(), display_attr='title'),
        ],
        select_related=['project'],
        default_order=['project__title', 'order'],
        bulk_actions=[_delete_action()],
        duplicate_suffix_field='caption',
    ),
    ModuleConfig(
        slug='technologies',
        name='Technologies',
        singular='Technology',
        group='Portfolio',
        icon='fa-solid fa-microchip',
        accent='teal',
        description='Reusable technology badges shared across project entries.',
        model=Technology,
        form_class=dash_forms.TechnologyForm,
        columns=[
            Column('icon_class', 'Icon', kind='icon'),
            Column('name', 'Name', kind='title', sort_field='name', subtext_key='slug'),
            Column('icon_class', 'Icon Class', kind='code'),
            Column('projects', 'Projects', kind='relation_count'),
        ],
        form_sections=[
            FormSection('Technology Details', ['name', 'slug', 'icon_class'], 'main'),
        ],
        search_fields=['name', 'slug', 'icon_class'],
        prefetch_related=['projects'],
        default_order=['name'],
        bulk_actions=[_delete_action()],
        duplicate_suffix_field='name',
    ),
    ModuleConfig(
        slug='skill-categories',
        name='Skill Categories',
        singular='Skill Category',
        group='Portfolio',
        icon='fa-solid fa-layer-group',
        accent='amber',
        description='Groupings for technical skills such as Backend, Frontend, and DevOps.',
        model=SkillCategory,
        form_class=dash_forms.SkillCategoryForm,
        columns=[
            Column('name', 'Category', kind='title', sort_field='name', subtext_key='slug'),
            Column('skills', 'Skills', kind='relation_count'),
            Column('order', 'Order', kind='text', sort_field='order'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Hidden'),
        ],
        form_sections=[
            FormSection('Category Information', ['name', 'slug'], 'main'),
            FormSection('Display Options', ['order', 'is_active'], 'side'),
        ],
        search_fields=['name', 'slug'],
        filters=[FilterSpec('active', 'Status', 'is_active', kind='bool')],
        prefetch_related=['skills'],
        default_order=['order', 'name'],
        toggle_fields=['is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        duplicate_suffix_field='name',
    ),
    ModuleConfig(
        slug='skills',
        name='Skills',
        singular='Skill',
        group='Portfolio',
        icon='fa-solid fa-code',
        accent='amber',
        description='Technical skills with Devicon/FontAwesome icons and proficiency levels.',
        model=Skill,
        form_class=dash_forms.SkillForm,
        columns=[
            Column('resolved_icon', 'Icon', kind='icon'),
            Column('name', 'Skill', kind='title', sort_field='name', subtext_key='category.name'),
            Column('proficiency', 'Proficiency', kind='progress', sort_field='proficiency'),
            Column('order', 'Order', kind='text', sort_field='order'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Hidden'),
        ],
        form_sections=[
            FormSection('Skill Details', ['name', 'category', 'icon_class', 'proficiency'], 'main'),
            FormSection('Display Options', ['order', 'is_active'], 'side'),
        ],
        search_fields=['name', 'icon_class', 'category__name'],
        filters=[
            FilterSpec('category', 'Category', 'category_id', kind='fk', queryset_fn=lambda: SkillCategory.objects.all(), display_attr='name'),
            FilterSpec('active', 'Status', 'is_active', kind='bool'),
        ],
        select_related=['category'],
        default_order=['category__order', 'order', 'name'],
        toggle_fields=['is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        duplicate_suffix_field='name',
    ),

    # ------------------------------------------------------------------
    # Career & Credentials
    # ------------------------------------------------------------------
    ModuleConfig(
        slug='experiences',
        name='Experience',
        singular='Experience',
        group='Career & Credentials',
        icon='fa-solid fa-briefcase',
        accent='red',
        description='Work history timeline with roles, companies, and dates.',
        model=Experience,
        form_class=dash_forms.ExperienceForm,
        columns=[
            Column('job_title', 'Role', kind='title', sort_field='job_title', subtext_key='company_name'),
            Column('location', 'Location', kind='text', sort_field='location'),
            Column('start_date', 'Started', kind='date', sort_field='start_date'),
            Column('is_current', 'Current', kind='toggle', sort_field='is_current', toggle_label_on='Current', toggle_label_off='Past'),
            Column('points', 'Bullets', kind='relation_count'),
            Column('order', 'Order', kind='text', sort_field='order'),
        ],
        form_sections=[
            FormSection('Role Details', ['job_title', 'company_name', 'location', 'description'], 'main'),
            FormSection('Duration & Order', ['start_date', 'end_date', 'is_current', 'order'], 'side'),
        ],
        search_fields=['job_title', 'company_name', 'location', 'description'],
        filters=[FilterSpec('current', 'Status', 'is_current', kind='bool')],
        prefetch_related=['points'],
        default_order=['order', '-start_date'],
        toggle_fields=['is_current'],
        bulk_actions=_toggle_actions('is_current', 'Mark Current', 'Mark Past') + [_delete_action()],
        inline_formset_class=dash_forms.ExperiencePointInlineFormSet,
        inline_title='Achievement Bullet Points',
        inline_description='Add, edit, reorder, or remove the bullet points shown under this role.',
        inline_add_label='Add Bullet Point',
        duplicate_suffix_field='job_title',
    ),
    ModuleConfig(
        slug='experience-points',
        name='Experience Points',
        singular='Experience Point',
        group='Career & Credentials',
        icon='fa-solid fa-list-check',
        accent='orange',
        description='Individual bullet-point achievements under each work role.',
        model=ExperiencePoint,
        form_class=dash_forms.ExperiencePointForm,
        columns=[
            Column('description', 'Achievement', kind='title', sort_field='description', subtext_key='experience.company_name'),
            Column('experience.job_title', 'Role', kind='text', sort_field='experience__job_title'),
            Column('order', 'Order', kind='text', sort_field='order'),
        ],
        form_sections=[
            FormSection('Bullet Content', ['description'], 'main'),
            FormSection('Parent Role & Order', ['experience', 'order'], 'side'),
        ],
        search_fields=['description', 'experience__company_name', 'experience__job_title'],
        filters=[
            FilterSpec('experience', 'Experience', 'experience_id', kind='fk', queryset_fn=lambda: Experience.objects.all(), display_attr='company_name'),
        ],
        select_related=['experience'],
        default_order=['experience__order', 'order'],
        bulk_actions=[_delete_action()],
        show_in_nav=False,
    ),
    ModuleConfig(
        slug='education',
        name='Education',
        singular='Education',
        group='Career & Credentials',
        icon='fa-solid fa-graduation-cap',
        accent='emerald',
        description='Degrees, universities, fields of study, and graduation years.',
        model=Education,
        form_class=dash_forms.EducationForm,
        columns=[
            Column('degree', 'Degree', kind='title', sort_field='degree', subtext_key='institution'),
            Column('field_of_study', 'Field', kind='text', sort_field='field_of_study'),
            Column('start_year', 'Start', kind='text', sort_field='start_year'),
            Column('end_year', 'End', kind='text', sort_field='end_year'),
            Column('order', 'Order', kind='text', sort_field='order'),
        ],
        form_sections=[
            FormSection('Academic Record', ['degree', 'institution', 'field_of_study', 'description'], 'main'),
            FormSection('Timeline & Order', ['start_year', 'end_year', 'order'], 'side'),
        ],
        search_fields=['degree', 'institution', 'field_of_study', 'description'],
        default_order=['order', '-start_year'],
        bulk_actions=[_delete_action()],
        duplicate_suffix_field='degree',
    ),
    ModuleConfig(
        slug='certifications',
        name='Certifications',
        singular='Certification',
        group='Career & Credentials',
        icon='fa-solid fa-certificate',
        accent='emerald',
        description='Credentials, issuing bodies, verification URLs, and certificate images.',
        model=Certification,
        form_class=dash_forms.CertificationForm,
        columns=[
            Column('certificate_image', 'Badge', kind='image'),
            Column('name', 'Certification', kind='title', sort_field='name', subtext_key='issuing_organization'),
            Column('issue_date', 'Issued', kind='date', sort_field='issue_date'),
            Column('credential_id', 'ID', kind='code'),
            Column('show_on_home', 'Home', kind='toggle', sort_field='show_on_home', toggle_label_on='Shown', toggle_label_off='Hidden'),
        ],
        form_sections=[
            FormSection('Credential Details', ['name', 'issuing_organization', 'credential_id', 'credential_url'], 'main'),
            FormSection('Certificate Image', ['certificate_image'], 'side'),
            FormSection('Date & Visibility', ['issue_date', 'show_on_home'], 'side'),
        ],
        search_fields=['name', 'issuing_organization', 'credential_id'],
        filters=[FilterSpec('home', 'Home Page', 'show_on_home', kind='bool')],
        default_order=['-issue_date'],
        toggle_fields=['show_on_home'],
        bulk_actions=_toggle_actions('show_on_home', 'Show on Home', 'Hide on Home') + [_delete_action()],
        duplicate_suffix_field='name',
    ),

    # ------------------------------------------------------------------
    # Blog
    # ------------------------------------------------------------------
    ModuleConfig(
        slug='blog-posts',
        name='Blog Posts',
        singular='Blog Post',
        group='Blog',
        icon='fa-solid fa-newspaper',
        accent='rose',
        description='Technical articles, drafts, cover images, categories, and tags.',
        model=BlogPost,
        form_class=dash_forms.BlogPostForm,
        columns=[
            Column('featured_image', 'Cover', kind='image'),
            Column('title', 'Title', kind='title', sort_field='title', subtext_key='category.name'),
            Column('author.username', 'Author', kind='text', sort_field='author__username'),
            Column('views_count', 'Views', kind='text', sort_field='views_count'),
            Column('is_published', 'Status', kind='toggle', sort_field='is_published', toggle_label_on='Published', toggle_label_off='Draft'),
            Column('published_at', 'Published', kind='date', sort_field='published_at'),
        ],
        form_sections=[
            FormSection('Article Content', ['title', 'slug', 'excerpt', 'content'], 'main'),
            FormSection('Tags', ['tags'], 'main', description='Assign cross-cutting topics to this post.'),
            FormSection('Featured Image', ['featured_image'], 'side'),
            FormSection('Publishing', ['category', 'is_published', 'published_at'], 'side'),
        ],
        search_fields=['title', 'slug', 'excerpt', 'content'],
        filters=[
            FilterSpec('published', 'Status', 'is_published', kind='bool'),
            FilterSpec('category', 'Category', 'category_id', kind='fk', queryset_fn=lambda: BlogCategory.objects.all(), display_attr='name'),
        ],
        select_related=['category', 'author'],
        prefetch_related=['tags'],
        default_order=['-created_at'],
        toggle_fields=['is_published'],
        bulk_actions=_toggle_actions('is_published', 'Publish', 'Move to Draft') + [_delete_action()],
        public_url_fn=_blog_public_url,
        author_field='author',
        duplicate_suffix_field='title',
    ),
    ModuleConfig(
        slug='blog-categories',
        name='Blog Categories',
        singular='Blog Category',
        group='Blog',
        icon='fa-solid fa-tags',
        accent='pink',
        description='Primary topics used to organize blog posts.',
        model=BlogCategory,
        form_class=dash_forms.BlogCategoryForm,
        columns=[
            Column('name', 'Category', kind='title', sort_field='name', subtext_key='slug'),
            Column('posts', 'Posts', kind='relation_count'),
            Column('order', 'Order', kind='text', sort_field='order'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Hidden'),
        ],
        form_sections=[
            FormSection('Category Details', ['name', 'slug', 'description'], 'main'),
            FormSection('Display Options', ['order', 'is_active'], 'side'),
        ],
        search_fields=['name', 'slug', 'description'],
        filters=[FilterSpec('active', 'Status', 'is_active', kind='bool')],
        prefetch_related=['posts'],
        default_order=['order', 'name'],
        toggle_fields=['is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        duplicate_suffix_field='name',
    ),
    ModuleConfig(
        slug='blog-tags',
        name='Blog Tags',
        singular='Blog Tag',
        group='Blog',
        icon='fa-solid fa-hashtag',
        accent='slate',
        description='Lightweight keyword tags shared across blog articles.',
        model=Tag,
        form_class=dash_forms.BlogTagForm,
        columns=[
            Column('name', 'Tag', kind='title', sort_field='name', subtext_key='slug'),
            Column('slug', 'Slug', kind='code', sort_field='slug'),
            Column('posts', 'Posts', kind='relation_count'),
        ],
        form_sections=[
            FormSection('Tag Details', ['name', 'slug'], 'main'),
        ],
        search_fields=['name', 'slug'],
        prefetch_related=['posts'],
        default_order=['name'],
        bulk_actions=[_delete_action()],
        duplicate_suffix_field='name',
    ),

    # ------------------------------------------------------------------
    # System & Inbox
    # ------------------------------------------------------------------
    ModuleConfig(
        slug='contacts',
        name='Contact Messages',
        singular='Contact Message',
        group='System & Inbox',
        icon='fa-solid fa-envelope',
        accent='red',
        description='Incoming inquiries submitted through the public contact form.',
        model=ContactMessage,
        form_class=dash_forms.ContactMessageForm,
        columns=[
            Column('subject', 'Subject', kind='title', sort_field='subject', subtext_key='name'),
            Column('email', 'Email', kind='email', sort_field='email'),
            Column('is_read', 'Status', kind='toggle', sort_field='is_read', toggle_label_on='Read', toggle_label_off='Unread'),
            Column('created_at', 'Received', kind='datetime', sort_field='created_at'),
        ],
        form_sections=[
            FormSection('Message Content', ['subject', 'message'], 'main'),
            FormSection('Sender & Status', ['name', 'email', 'is_read'], 'side'),
        ],
        search_fields=['name', 'email', 'subject', 'message'],
        filters=[FilterSpec('read', 'Status', 'is_read', kind='bool')],
        default_order=['-created_at'],
        toggle_fields=['is_read'],
        bulk_actions=_toggle_actions('is_read', 'Mark Read', 'Mark Unread') + [_delete_action()],
        detail_url_name='dashboard:contact_detail',
        can_duplicate=False,
        per_page=15,
        badge_count_fn=lambda: ContactMessage.objects.filter(is_read=False).count(),
        badge_is_alert=True,
    ),
    ModuleConfig(
        slug='users',
        name='Users',
        singular='User',
        group='System & Inbox',
        icon='fa-solid fa-users',
        accent='cyan',
        description='Admin and member accounts, passwords, and permission flags.',
        model=User,
        form_class=dash_forms.DashboardUserCreateForm,
        edit_form_class=dash_forms.DashboardUserEditForm,
        columns=[
            Column('username', 'User', kind='title', sort_field='username', subtext_key='email'),
            Column('role', 'Role', kind='user_role'),
            Column('is_staff', 'Staff', kind='toggle', sort_field='is_staff', toggle_label_on='Staff', toggle_label_off='Member'),
            Column('is_active', 'Active', kind='toggle', sort_field='is_active', toggle_label_on='Active', toggle_label_off='Disabled'),
            Column('date_joined', 'Joined', kind='date', sort_field='date_joined'),
        ],
        form_sections=[
            FormSection('Account Identity', ['username', 'email', 'first_name', 'last_name'], 'main'),
            FormSection('Security', ['password', 'confirm_password'], 'main'),
            FormSection('Permissions & Status', ['is_staff', 'is_superuser', 'is_active'], 'side'),
        ],
        edit_form_sections=[
            FormSection('Account Identity', ['username', 'email', 'first_name', 'last_name'], 'main'),
            FormSection('Reset Password', ['new_password'], 'main', description='Leave blank to keep the existing password unchanged.'),
            FormSection('Permissions & Status', ['is_staff', 'is_superuser', 'is_active'], 'side'),
        ],
        search_fields=['username', 'email', 'first_name', 'last_name'],
        filters=[
            FilterSpec('active', 'Status', 'is_active', kind='bool'),
            FilterSpec('staff', 'Staff', 'is_staff', kind='bool'),
        ],
        default_order=['-date_joined'],
        toggle_fields=['is_staff', 'is_active'],
        bulk_actions=_toggle_actions('is_active', 'Activate', 'Deactivate') + [_delete_action()],
        can_duplicate=False,
    ),
]

MODULE_MAP = {m.slug: m for m in MODULES}


def get_module(slug):
    return MODULE_MAP.get(slug)


def get_nav_groups(include_counts=True):
    grouped = {g: [] for g in GROUP_ORDER}
    for mod in MODULES:
        if not mod.show_in_nav:
            continue
        count = None
        alert_count = 0
        if include_counts:
            try:
                count = mod.model.objects.count()
            except Exception:
                count = 0
            if mod.badge_count_fn:
                try:
                    alert_count = mod.badge_count_fn()
                except Exception:
                    alert_count = 0
        grouped[mod.group].append({
            'slug': mod.slug,
            'name': mod.name,
            'singular': mod.singular,
            'icon': mod.icon,
            'accent': mod.accent,
            'description': mod.description,
            'count': count,
            'alert_count': alert_count,
            'badge_is_alert': mod.badge_is_alert,
            'list_url': reverse('dashboard:module_list', args=[mod.slug]),
            'create_url': reverse('dashboard:module_create', args=[mod.slug]),
        })
    return [
        {'name': g, 'items': grouped[g]}
        for g in GROUP_ORDER
        if grouped[g]
    ]
