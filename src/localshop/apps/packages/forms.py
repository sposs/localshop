import hashlib

from django import forms

from localshop.apps.packages import models


class PypiReleaseDataForm(forms.ModelForm):
    class Meta:
        model = models.Release
        fields = [
            'author', 'author_email', 'description', 'download_url',
            'home_page', 'license', 'summary', 'version',
        ]


class PackageForm(forms.ModelForm):
    class Meta:
        model = models.Package
        fields = [
            'name',
        ]

    def __init__(self, *args, **kwargs):
        self._repository = kwargs.pop('repository')
        super().__init__(*args, **kwargs)
        self.base_fields['name'].error_messages.update({
            'invalid': 'Enter a valid name consisting of letters, numbers, underscores or hyphens'
        })

    def save(self, commit=False):
        obj = super().save(commit=commit)
        obj.is_local = True
        obj.repository = self._repository
        obj.save()
        return obj


class ReleaseForm(forms.ModelForm):
    """Used to process upload or register actions from the pypi endpoint"""

    class Meta:
        model = models.Release
        fields = [
            'author', 'author_email', 'description', 'download_url',
            'home_page', 'license', 'metadata_version', 'summary', 'version',
        ]

    def clean_download_url(self):
        value = self.cleaned_data.get('value')
        if value is None:
            return ''
        return value

    def clean(self):
        # Distutils sends UNKNOWN for empty fields (e.g platform)
        result = {
            key: value if value != 'UNKNOWN' else ''
            for key, value in self.cleaned_data.items()
        }
        return result


class ReleaseFileForm(forms.ModelForm):
    class Meta:
        model = models.ReleaseFile
        fields = [
            'filetype', 'distribution', 'md5_digest', 'python_version',
            'url'
        ]

    #: Digests a client may send along with the file (field name -> hashlib
    #: constructor). Twine >= 6 no longer sends ``md5_digest``, only
    #: ``sha256_digest`` and (unless FIPS mode is on) ``blake2_256_digest``.
    DIGESTS = {
        'md5_digest': hashlib.md5,
        'sha256_digest': hashlib.sha256,
        'blake2_256_digest': lambda: hashlib.blake2b(digest_size=32),
    }

    sha256_digest = forms.CharField(required=False)
    blake2_256_digest = forms.CharField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['pyversion'] = self.fields.pop('python_version')
        self.fields['pyversion'].required = False
        # Computed from the uploaded file in clean() when not provided
        self.fields['md5_digest'].required = False

    def save(self, commit=True):
        obj = super().save(False)
        obj.python_version = self.cleaned_data['pyversion'] or 'source'
        if commit:
            obj.save()
        return obj

    def clean(self):
        # Distutils sends UNKNOWN for empty fields (e.g platform)
        result = {
            key: value if value != 'UNKNOWN' else ''
            for key, value in self.cleaned_data.items()
        }

        distribution = result.get('distribution')
        if distribution:
            computed = self._compute_digests(distribution)
            for field, digest in computed.items():
                sent = (result.get(field) or '').strip().lower()
                if sent and sent != digest:
                    raise forms.ValidationError(
                        '%s does not match the uploaded file' % field)
            result['md5_digest'] = computed['md5_digest']
        elif not result.get('md5_digest'):
            self.add_error('md5_digest', 'This field is required.')
        return result

    def _compute_digests(self, fh):
        hashers = {name: factory() for name, factory in self.DIGESTS.items()}
        fh.seek(0)
        for chunk in iter(lambda: fh.read(8192), b''):
            for hasher in hashers.values():
                hasher.update(chunk)
        fh.seek(0)
        return {name: hasher.hexdigest() for name, hasher in hashers.items()}
