from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password


class CompanyRegistrationForm(forms.Form):
    company_name=forms.CharField(max_length=200)
    legal_name=forms.CharField(max_length=200,required=False)
    gstin=forms.CharField(max_length=15,required=False)
    gst_state_code=forms.RegexField(regex=r'^\d{2}$',max_length=2,required=False,error_messages={'invalid':'Enter a two-digit GST state code.'})
    owner_name=forms.CharField(max_length=150)
    email=forms.EmailField()
    password1=forms.CharField(label='Password',widget=forms.PasswordInput)
    password2=forms.CharField(label='Confirm password',widget=forms.PasswordInput)

    def clean_email(self):
        email=self.cleaned_data['email'].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists(): raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        data=super().clean(); password=data.get('password1'); confirm=data.get('password2')
        if password and confirm and password!=confirm: self.add_error('password2','Passwords do not match.')
        if password:
            candidate=get_user_model()(email=data.get('email',''),username=data.get('email',''))
            try: validate_password(password,candidate)
            except forms.ValidationError as error: self.add_error('password1',error)
        gstin=data.get('gstin'); state=data.get('gst_state_code')
        if gstin and state and (not gstin[:2].isdigit() or gstin[:2]!=state): self.add_error('gstin','GSTIN prefix must match the GST state code.')
        return data
