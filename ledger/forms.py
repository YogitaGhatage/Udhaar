from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import LANGUAGES, Customer, ShopProfile, Transaction


class StyledFormMixin:
    """Adds Bootstrap classes to every field."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            css = 'form-select' if isinstance(w, forms.Select) else 'form-control'
            w.attrs['class'] = f"{w.attrs.get('class', '')} {css}".strip()


class CustomerForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'phone', 'language', 'credit_limit', 'notes']
        labels = {'language': 'Reminder language', 'credit_limit': 'Credit limit (₹)'}
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Ramesh Patil'}),
            'phone': forms.TextInput(attrs={'placeholder': '10-digit WhatsApp number',
                                            'inputmode': 'tel'}),
            'credit_limit': forms.NumberInput(attrs={'placeholder': 'Optional, e.g. 2000',
                                                     'step': '1'}),
            'notes': forms.TextInput(attrs={'placeholder': 'Optional'}),
        }
        
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['language'].choices = [('', 'Use my shop default')] + list(LANGUAGES)
        self.fields['language'].required = False

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        if not phone:
            return ''
        digits = ''.join(ch for ch in phone if ch.isdigit())
        if len(digits) not in (10, 12):
            raise forms.ValidationError('Enter a 10-digit mobile number.')
        return digits[-10:]


class TransactionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Transaction
        fields = ['kind', 'amount', 'date', 'note']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'amount': forms.NumberInput(attrs={'placeholder': '0.00', 'step': '0.01'}),
            'note': forms.TextInput(attrs={'placeholder': 'e.g. Rice, oil, sugar'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['kind'].choices = Transaction.KIND_CHOICES   # no blank option


class ShopProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ShopProfile
        fields = ['shop_name', 'upi_id', 'language']
        widgets = {
            'shop_name': forms.TextInput(attrs={'placeholder': 'e.g. Sharma Kirana Store'}),
            'upi_id': forms.TextInput(attrs={'placeholder': 'e.g. sharmakirana@okaxis'}),
        }

    def clean_upi_id(self):
        upi = self.cleaned_data['upi_id'].strip()
        if upi and ('@' not in upi or ' ' in upi):
            raise forms.ValidationError('A UPI ID looks like name@bank.')
        return upi


class SignUpForm(StyledFormMixin, UserCreationForm):
    shop_name = forms.CharField(max_length=100, label='Shop name')
    field_order = ['shop_name', 'username', 'password1', 'password2']


class StyledAuthForm(StyledFormMixin, AuthenticationForm):
    pass