import hashlib
import re
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def normalize_phone(value):
    digits = re.sub(r'[\s().-]', '', str(value))
    if digits.startswith('+880'):
        digits = '0' + digits[4:]
    elif digits.startswith('880'):
        digits = '0' + digits[3:]
    if not re.fullmatch(r'01[3-9]\d{8}', digits):
        raise ValidationError('Enter a valid Bangladeshi mobile number.')
    return digits


class UserManager(BaseUserManager):
    def create_user(self, phone, password=None, **extra_fields):
        user = self.model(phone=normalize_phone(phone), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        if not extra_fields['is_staff'] or not extra_fields['is_superuser']:
            raise ValueError('Superuser must have is_staff and is_superuser set.')
        return self.create_user(phone, password, **extra_fields)


class User(AbstractUser):
    username = None
    phone = models.CharField(max_length=11, unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    avatar = models.ImageField(upload_to='account_avatars/', blank=True, null=True)

    USERNAME_FIELD = 'phone'
    REQUIRED_FIELDS = []
    objects = UserManager()

    def __str__(self):
        return self.phone


class Business(models.Model):
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=255, blank=True)
    show_currency_symbol = models.BooleanField(default=True)
    invoice_footer_text = models.CharField(max_length=500, default='Thank you for your business.', blank=True)
    label_print_settings = models.JSONField(default=dict, blank=True)
    invoice_paper = models.CharField(max_length=2, default='A4')
    receipt_paper = models.CharField(max_length=4, default='80mm')
    logo = models.ImageField(upload_to='business_logos/', blank=True, null=True)
    timezone = models.CharField(max_length=64, default='Asia/Dhaka')
    expiry_warning_days = models.PositiveSmallIntegerField(default=30)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class TeamRole(models.Model):
    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name='team_roles')
    name = models.CharField(max_length=100)
    permissions = models.JSONField(default=list)
    sales_scope = models.CharField(max_length=4, choices=[('own', 'Own sales'), ('all', 'All sales')], default='own')
    revision = models.PositiveIntegerField(default=1)
    preserves_legacy_access = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['business', 'name'], name='unique_team_role_name')]

    def __str__(self):
        return self.name


class BusinessMember(models.Model):
    OWNER = 'owner'
    EMPLOYEE = 'employee'
    ROLE_CHOICES = [(OWNER, 'Owner'), (EMPLOYEE, 'Employee')]

    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name='members')
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='memberships')
    role = models.CharField(max_length=12, choices=ROLE_CHOICES)
    can_manage_locations = models.BooleanField(default=True)
    can_post_stock = models.BooleanField(default=True)
    can_manage_purchases = models.BooleanField(default=False)
    team_role = models.ForeignKey(TeamRole, on_delete=models.PROTECT, null=True, blank=True, related_name='members')
    assigned_shop = models.ForeignKey('stockkeeper.StockLocation', on_delete=models.PROTECT,
                                      null=True, blank=True, related_name='assigned_members')
    is_active = models.BooleanField(default=True)

    def clean(self):
        super().clean()
        if self.team_role_id and self.team_role.business_id != self.business_id:
            raise ValidationError({'team_role': 'Choose a role belonging to this business.'})
        if self.assigned_shop_id and (
            self.role != self.EMPLOYEE or self.assigned_shop.business_id != self.business_id
            or self.assigned_shop.type != 'shop' or not self.assigned_shop.is_active
        ):
            raise ValidationError({'assigned_shop': 'Choose an active shop in this employee’s business.'})
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['business', 'user'], name='unique_business_member')]


class TeamVerification(models.Model):
    INVITE = 'invite'
    PHONE = 'phone'
    purpose = models.CharField(max_length=8, choices=[(INVITE, 'Invitation'), (PHONE, 'Phone change')])
    business = models.ForeignKey(Business, on_delete=models.PROTECT)
    requested_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    target_user = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    team_role = models.ForeignKey(TeamRole, on_delete=models.PROTECT, null=True, blank=True)
    role_revision = models.PositiveIntegerField(null=True, blank=True)
    phone = models.CharField(max_length=11)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)


class AuthSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='auth_sessions')
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def issue(cls, user):
        token = secrets.token_urlsafe(48)
        cls.objects.create(
            user=user,
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(days=30),
        )
        return token


class PasswordChangeRequest(models.Model):
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='password_change_requests')
    phone = models.CharField(max_length=11)
    status = models.CharField(max_length=10, default='pending', choices=[
        ('pending', 'Pending approval'), ('approved', 'Approved'), ('used', 'Completed'),
        ('rejected', 'Rejected'), ('expired', 'Expired'),
    ])
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    code_hash = models.CharField(max_length=64, blank=True)
    password_snapshot = models.CharField(max_length=128, blank=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [models.UniqueConstraint(fields=['user'], condition=models.Q(status__in=['pending', 'approved']),
                                               name='one_open_password_request')]

    def __str__(self):
        return f'{self.phone} · {self.get_status_display()}'
