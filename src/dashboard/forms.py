from django import forms
from django.contrib.auth.models import User
from django.forms import inlineformset_factory

from blog.models import BlogPost, Category as BlogCategory, Tag
from common.models import SiteSettings
from contact.models import ContactMessage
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

INPUT_CLS = 'dash-input'
SELECT_CLS = 'dash-select'
TEXTAREA_CLS = 'dash-textarea'
CHECKBOX_CLS = 'dash-checkbox'
FILE_CLS = 'dash-file-input'


def text_input(placeholder='', **extra):
    attrs = {'class': INPUT_CLS, 'placeholder': placeholder}
    attrs.update(extra)
    return forms.TextInput(attrs=attrs)


def url_input(placeholder='https://...'):
    return forms.URLInput(attrs={'class': INPUT_CLS, 'placeholder': placeholder})


def email_input(placeholder='name@example.com'):
    return forms.EmailInput(attrs={'class': INPUT_CLS, 'placeholder': placeholder})


def number_input(placeholder='0', **extra):
    attrs = {'class': INPUT_CLS, 'placeholder': placeholder}
    attrs.update(extra)
    return forms.NumberInput(attrs=attrs)


def date_input():
    return forms.DateInput(attrs={'class': INPUT_CLS, 'type': 'date'}, format='%Y-%m-%d')


def datetime_input():
    return forms.DateTimeInput(
        attrs={'class': INPUT_CLS, 'type': 'datetime-local'},
        format='%Y-%m-%dT%H:%M',
    )


def textarea(rows=4, placeholder='', richtext=False):
    attrs = {'class': TEXTAREA_CLS, 'rows': rows, 'placeholder': placeholder}
    if richtext:
        attrs['data-richtext'] = 'true'
    return forms.Textarea(attrs=attrs)


class CleanClearableFileInput(forms.ClearableFileInput):
    """Render only the raw <input type='file'> while keeping clear-checkbox handling."""
    template_name = 'django/forms/widgets/file.html'


def file_input(accept='', image=False):
    attrs = {'class': FILE_CLS, 'data-upload-input': 'true'}
    if accept:
        attrs['accept'] = accept
    if image:
        attrs['data-upload-type'] = 'image'
    return CleanClearableFileInput(attrs=attrs)


def checkbox():
    return forms.CheckboxInput(attrs={'class': CHECKBOX_CLS})


def select():
    return forms.Select(attrs={'class': SELECT_CLS})


# ---------------------------------------------------------------------------
# Site & Identity
# ---------------------------------------------------------------------------

class SiteSettingsForm(forms.ModelForm):
    class Meta:
        model = SiteSettings
        fields = ['site_name', 'site_title', 'meta_description', 'favicon', 'is_active']
        widgets = {
            'site_name': text_input('e.g. DevPortfolio'),
            'site_title': text_input('e.g. Sampath Kuppili — Full-Stack Developer'),
            'meta_description': textarea(rows=4, placeholder='SEO description shown in search engine results...'),
            'favicon': file_input(accept='image/*', image=True),
            'is_active': checkbox(),
        }


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = [
            'name', 'designation', 'profile_image', 'short_bio', 'about',
            'email', 'phone', 'location', 'resume', 'is_available', 'is_active',
        ]
        widgets = {
            'name': text_input('Full name'),
            'designation': text_input('e.g. Senior Python / Django Developer'),
            'profile_image': file_input(accept='image/*', image=True),
            'short_bio': textarea(rows=3, placeholder='Brief introduction shown in the hero section...'),
            'about': textarea(rows=9, placeholder='Write your full story, background, and focus areas...', richtext=True),
            'email': email_input('you@example.com'),
            'phone': text_input('+91 98765 43210'),
            'location': text_input('City, Country'),
            'resume': file_input(accept='.pdf,.doc,.docx', image=False),
            'is_available': checkbox(),
            'is_active': checkbox(),
        }


class SocialLinkForm(forms.ModelForm):
    class Meta:
        model = SocialLink
        fields = ['profile', 'platform', 'url', 'order', 'is_active']
        widgets = {
            'profile': select(),
            'platform': select(),
            'url': url_input('https://github.com/username'),
            'order': number_input('0', min=0),
            'is_active': checkbox(),
        }


# ---------------------------------------------------------------------------
# Portfolio
# ---------------------------------------------------------------------------

class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = [
            'title', 'slug', 'project_type', 'short_description', 'description',
            'thumbnail', 'technologies', 'github_url', 'live_url',
            'start_date', 'end_date', 'is_featured', 'is_active', 'order',
        ]
        widgets = {
            'title': text_input('Project title', **{'data-slug-source': 'id_slug'}),
            'slug': text_input('project-url-slug'),
            'project_type': select(),
            'short_description': textarea(rows=3, placeholder='Concise summary shown on project cards (max 300 chars)...'),
            'description': textarea(rows=10, placeholder='Detailed case study, architecture, challenges, and outcomes...', richtext=True),
            'thumbnail': file_input(accept='image/*', image=True),
            'technologies': forms.CheckboxSelectMultiple(attrs={'class': 'dash-chip-input'}),
            'github_url': url_input('https://github.com/org/repo'),
            'live_url': url_input('https://example.com'),
            'start_date': date_input(),
            'end_date': date_input(),
            'is_featured': checkbox(),
            'is_active': checkbox(),
            'order': number_input('0', min=0),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['start_date'].input_formats = ['%Y-%m-%d']
        self.fields['end_date'].input_formats = ['%Y-%m-%d']


class ProjectImageForm(forms.ModelForm):
    class Meta:
        model = ProjectImage
        fields = ['project', 'image', 'caption', 'order']
        widgets = {
            'project': select(),
            'image': file_input(accept='image/*', image=True),
            'caption': text_input('Optional screenshot caption'),
            'order': number_input('0', min=0),
        }


class TechnologyForm(forms.ModelForm):
    class Meta:
        model = Technology
        fields = ['name', 'slug', 'icon_class']
        widgets = {
            'name': text_input('e.g. Django, PostgreSQL, Docker', **{'data-slug-source': 'id_slug'}),
            'slug': text_input('django'),
            'icon_class': text_input('fa-brands fa-python or devicon-python-plain', **{'data-icon-preview': 'true'}),
        }


class SkillCategoryForm(forms.ModelForm):
    class Meta:
        model = SkillCategory
        fields = ['name', 'slug', 'order', 'is_active']
        widgets = {
            'name': text_input('e.g. Backend, Frontend, DevOps', **{'data-slug-source': 'id_slug'}),
            'slug': text_input('backend'),
            'order': number_input('0', min=0),
            'is_active': checkbox(),
        }


class SkillForm(forms.ModelForm):
    class Meta:
        model = Skill
        fields = ['name', 'category', 'icon_class', 'proficiency', 'order', 'is_active']
        widgets = {
            'name': text_input('e.g. Python, FastAPI, Docker'),
            'category': select(),
            'icon_class': text_input('devicon-python-plain or fa-brands fa-react', **{'data-icon-preview': 'true'}),
            'proficiency': number_input('80', min=1, max=100, **{'data-range-sync': 'true'}),
            'order': number_input('0', min=0),
            'is_active': checkbox(),
        }


# ---------------------------------------------------------------------------
# Career & Credentials
# ---------------------------------------------------------------------------

class ExperienceForm(forms.ModelForm):
    class Meta:
        model = Experience
        fields = ['company_name', 'job_title', 'location', 'start_date', 'end_date', 'is_current', 'description', 'order']
        widgets = {
            'company_name': text_input('Company or organization name'),
            'job_title': text_input('e.g. Backend Engineer'),
            'location': text_input('e.g. Hyderabad, Remote'),
            'start_date': date_input(),
            'end_date': date_input(),
            'is_current': checkbox(),
            'description': textarea(rows=6, placeholder='Overview of responsibilities and impact...', richtext=True),
            'order': number_input('0', min=0),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['start_date'].input_formats = ['%Y-%m-%d']
        self.fields['end_date'].input_formats = ['%Y-%m-%d']


class ExperiencePointForm(forms.ModelForm):
    class Meta:
        model = ExperiencePoint
        fields = ['experience', 'description', 'order']
        widgets = {
            'experience': select(),
            'description': textarea(rows=3, placeholder='Quantified achievement or responsibility bullet...'),
            'order': number_input('0', min=0),
        }


class ExperiencePointInlineForm(forms.ModelForm):
    class Meta:
        model = ExperiencePoint
        fields = ['description', 'order']
        widgets = {
            'description': textarea(rows=2, placeholder='e.g. Built REST APIs handling 10k req/min...'),
            'order': number_input('0', min=0),
        }


ExperiencePointInlineFormSet = inlineformset_factory(
    Experience,
    ExperiencePoint,
    form=ExperiencePointInlineForm,
    extra=1,
    can_delete=True,
)


class EducationForm(forms.ModelForm):
    class Meta:
        model = Education
        fields = ['degree', 'institution', 'field_of_study', 'start_year', 'end_year', 'description', 'order']
        widgets = {
            'degree': text_input('e.g. Bachelor of Technology'),
            'institution': text_input('University or college name'),
            'field_of_study': text_input('e.g. Computer Science'),
            'start_year': number_input('2019', min=1950, max=2100),
            'end_year': number_input('2023', min=1950, max=2100),
            'description': textarea(rows=5, placeholder='Coursework, honors, CGPA, or activities...', richtext=True),
            'order': number_input('0', min=0),
        }


class CertificationForm(forms.ModelForm):
    class Meta:
        model = Certification
        fields = [
            'name', 'issuing_organization', 'issue_date',
            'credential_id', 'credential_url', 'certificate_image', 'show_on_home',
        ]
        widgets = {
            'name': text_input('Certification title'),
            'issuing_organization': text_input('e.g. AWS, Google Cloud, Meta'),
            'issue_date': date_input(),
            'credential_id': text_input('Credential ID'),
            'credential_url': url_input('https://verify.example.com/...'),
            'certificate_image': file_input(accept='image/*', image=True),
            'show_on_home': checkbox(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['issue_date'].input_formats = ['%Y-%m-%d']


# ---------------------------------------------------------------------------
# Blog
# ---------------------------------------------------------------------------

class BlogCategoryForm(forms.ModelForm):
    class Meta:
        model = BlogCategory
        fields = ['name', 'slug', 'description', 'order', 'is_active']
        widgets = {
            'name': text_input('e.g. Django, Architecture, DevOps', **{'data-slug-source': 'id_slug'}),
            'slug': text_input('django'),
            'description': textarea(rows=3, placeholder='Optional category description...'),
            'order': number_input('0', min=0),
            'is_active': checkbox(),
        }


class BlogTagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ['name', 'slug']
        widgets = {
            'name': text_input('e.g. REST API, Performance', **{'data-slug-source': 'id_slug'}),
            'slug': text_input('rest-api'),
        }


class BlogPostForm(forms.ModelForm):
    class Meta:
        model = BlogPost
        fields = [
            'title', 'slug', 'category', 'tags', 'excerpt', 'content',
            'featured_image', 'is_published', 'published_at',
        ]
        widgets = {
            'title': text_input('Article title', **{'data-slug-source': 'id_slug'}),
            'slug': text_input('article-url-slug'),
            'category': select(),
            'tags': forms.CheckboxSelectMultiple(attrs={'class': 'dash-chip-input'}),
            'excerpt': textarea(rows=3, placeholder='Short summary shown on article listings and previews...'),
            'content': textarea(rows=14, placeholder='Write your article here...', richtext=True),
            'featured_image': file_input(accept='image/*', image=True),
            'is_published': checkbox(),
            'published_at': datetime_input(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['published_at'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']
        if self.instance and self.instance.pk and self.instance.published_at:
            self.initial['published_at'] = self.instance.published_at.strftime('%Y-%m-%dT%H:%M')


# ---------------------------------------------------------------------------
# Communication & Access
# ---------------------------------------------------------------------------

class ContactMessageForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message', 'is_read']
        widgets = {
            'name': text_input('Sender name'),
            'email': email_input('sender@example.com'),
            'subject': text_input('Inquiry subject'),
            'message': textarea(rows=7, placeholder='Message body...'),
            'is_read': checkbox(),
        }


class DashboardLoginForm(forms.Form):
    username = forms.CharField(
        widget=forms.TextInput(attrs={
            'class': f'{INPUT_CLS} pl-10',
            'placeholder': 'Enter username',
            'autocomplete': 'username',
            'autofocus': True,
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': f'{INPUT_CLS} pl-10',
            'placeholder': 'Enter password',
            'autocomplete': 'current-password',
        })
    )


class DashboardUserCreateForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': INPUT_CLS, 'placeholder': 'Create a strong password'}),
        help_text='Required for new accounts.',
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': INPUT_CLS, 'placeholder': 'Re-enter password'}),
        help_text='Must match the password above.',
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'is_staff', 'is_superuser', 'is_active']
        widgets = {
            'username': text_input('e.g. alex_admin'),
            'email': email_input('alex@example.com'),
            'first_name': text_input('First name'),
            'last_name': text_input('Last name'),
            'is_staff': checkbox(),
            'is_superuser': checkbox(),
            'is_active': checkbox(),
        }

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password')
        p2 = cleaned.get('confirm_password')
        if p1 and p2 and p1 != p2:
            self.add_error('confirm_password', 'Passwords do not match.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
        return user


class DashboardUserEditForm(forms.ModelForm):
    new_password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={'class': INPUT_CLS, 'placeholder': 'Leave blank to keep current password'}),
        help_text='Optional. Only fill this in if resetting the password.',
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'is_staff', 'is_superuser', 'is_active']
        widgets = {
            'username': text_input('Username'),
            'email': email_input('alex@example.com'),
            'first_name': text_input('First name'),
            'last_name': text_input('Last name'),
            'is_staff': checkbox(),
            'is_superuser': checkbox(),
            'is_active': checkbox(),
        }

    def save(self, commit=True):
        user = super().save(commit=False)
        new_password = self.cleaned_data.get('new_password')
        if new_password:
            user.set_password(new_password)
        if commit:
            user.save()
        return user
