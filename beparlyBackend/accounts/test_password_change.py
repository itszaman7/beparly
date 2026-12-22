import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless

from django.contrib.auth.models import Permission
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from .models import AuthSession, PasswordChangeRequest, User
from .password_change import review_ticket


class PasswordChangeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('01712345678', 'OldShopPassword#83', first_name='Shop owner')
        self.admin = User.objects.create_superuser('01812345678', 'AdminShopPassword#83')
        self.other = User.objects.create_user('01912345678', 'OtherShopPassword#83')
        self.token = AuthSession.issue(self.user)
        self.other_token = AuthSession.issue(self.other)

    def post(self, data, complete=False, token=None):
        return self.client.post('/api/v1/auth/password-change/' + ('complete/' if complete else ''),
                                json.dumps(data), content_type='application/json',
                                **({'HTTP_AUTHORIZATION': f'Bearer {token}'} if token else {}))

    def approve(self):
        self.post({'phone': self.user.phone})
        ticket = PasswordChangeRequest.objects.get(user=self.user)
        code = review_ticket(ticket.pk, self.admin, True)
        ticket.refresh_from_db()
        return ticket, code

    def complete(self, code, **overrides):
        return self.post({'phone': self.user.phone, 'code': code, 'password': 'NewShopPassword#92', **overrides}, True)

    def test_request_is_generic_deduplicated_and_does_not_change_password(self):
        response = self.post({'phone': '+8801712345678'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.post({'phone': self.other.phone}).json())
        self.assertEqual(response.json(), self.post({'phone': '01612345678'}).json())
        self.post({'phone': self.user.phone})
        self.assertEqual(PasswordChangeRequest.objects.filter(user=self.user).count(), 1)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('OldShopPassword#83'))
        ticket = PasswordChangeRequest.objects.get(user=self.user)
        self.assertEqual(ticket.status, 'pending')
        self.assertFalse(ticket.code_hash)

    def test_single_use_approval_changes_only_target_and_revokes_all_target_sessions(self):
        AuthSession.issue(self.user)
        ticket, code = self.approve()
        self.assertNotIn(code, ticket.code_hash)
        self.assertEqual(ticket.expires_at - ticket.reviewed_at, timedelta(days=2))
        self.assertEqual(self.complete(code).status_code, 200)
        self.user.refresh_from_db()
        self.other.refresh_from_db()
        self.assertTrue(self.user.check_password('NewShopPassword#92'))
        self.assertTrue(self.other.check_password('OtherShopPassword#83'))
        self.assertFalse(AuthSession.objects.filter(user=self.user, revoked_at__isnull=True).exists())
        self.assertEqual(self.client.get('/api/v1/auth/me/', HTTP_AUTHORIZATION=f'Bearer {self.token}').status_code, 401)
        self.assertEqual(self.client.get('/api/v1/auth/me/', HTTP_AUTHORIZATION=f'Bearer {self.other_token}').status_code, 200)
        self.assertEqual(self.complete(code).status_code, 400)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'used')
        self.assertIsNotNone(ticket.completed_at)
        self.assertFalse(ticket.code_hash)
        self.assertFalse(ticket.password_snapshot)
        login = self.client.post('/api/v1/auth/login/', json.dumps({'phone': self.user.phone, 'password': 'NewShopPassword#92'}), content_type='application/json')
        self.assertEqual(login.status_code, 200)

    def test_no_approval_wrong_phone_wrong_code_and_revoked_approval_fail(self):
        self.assertEqual(self.complete('anything').status_code, 400)
        ticket, code = self.approve()
        self.assertEqual(self.complete(code, phone=self.other.phone).status_code, 400)
        self.assertEqual(self.complete('incorrect').status_code, 400)
        review_ticket(ticket.pk, self.admin, False)
        self.assertEqual(self.complete(code).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('OldShopPassword#83'))

    def test_exact_expiry_and_requesting_again(self):
        ticket, code = self.approve()
        PasswordChangeRequest.objects.filter(pk=ticket.pk).update(expires_at=timezone.now())
        self.assertEqual(self.complete(code).status_code, 400)
        self.assertEqual(self.post({'phone': self.user.phone}).status_code, 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'expired')
        self.assertFalse(ticket.code_hash)
        self.assertEqual(PasswordChangeRequest.objects.filter(user=self.user, status='pending').count(), 1)

    def test_repeated_request_does_not_replace_or_extend_approved_code(self):
        ticket, code = self.approve()
        self.post({'phone': self.user.phone})
        unchanged = PasswordChangeRequest.objects.get(pk=ticket.pk)
        self.assertEqual(unchanged.expires_at, ticket.expires_at)
        with self.assertRaises(ValueError):
            review_ticket(ticket.pk, self.admin, True)
        self.assertEqual(self.complete(code).status_code, 200)

    def test_password_validation_does_not_consume_code(self):
        ticket, code = self.approve()
        self.assertEqual(self.complete(code, password='123').json()['error']['code'], 'invalid_password')
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'approved')
        self.assertEqual(self.complete(code).status_code, 200)

    def test_password_whitespace_is_preserved_when_logging_in(self):
        _, code = self.approve()
        password = ' NewShopPassword#92 '
        self.assertEqual(self.complete(code, password=password).status_code, 200)
        login = self.client.post('/api/v1/auth/login/', json.dumps({'phone': self.user.phone, 'password': password}), content_type='application/json')
        self.assertEqual(login.status_code, 200)

    def test_password_or_phone_changes_and_inactive_accounts_invalidate_approval(self):
        ticket, code = self.approve()
        self.user.set_password('ChangedByAdmin#83')
        self.user.save(update_fields=['password'])
        self.assertEqual(self.complete(code).status_code, 400)
        self.user.phone = '01612345678'
        self.user.save(update_fields=['phone'])
        self.assertEqual(self.complete(code, phone=self.user.phone).status_code, 400)
        self.user.phone = ticket.phone
        self.user.is_active = False
        self.user.save(update_fields=['phone', 'is_active'])
        self.assertEqual(self.complete(code).status_code, 400)

    def test_status_and_authenticated_requests_are_only_for_current_user(self):
        ticket, code = self.approve()
        self.assertEqual(self.client.get('/api/v1/auth/password-change/').status_code, 401)
        result = self.client.get('/api/v1/auth/password-change/', HTTP_AUTHORIZATION=f'Bearer {self.token}').json()
        self.assertEqual(result['ticket']['id'], ticket.pk)
        self.assertNotIn('code_hash', result['ticket'])
        self.assertNotIn('password_snapshot', result['ticket'])
        self.assertIsNone(self.client.get('/api/v1/auth/password-change/', HTTP_AUTHORIZATION=f'Bearer {self.other_token}').json()['ticket'])
        self.assertEqual(self.post({'phone': self.user.phone}, token=self.other_token).status_code, 403)
        self.assertEqual(self.post({'phone': self.user.phone, 'code': code, 'password': 'NewShopPassword#92'}, True, self.other_token).status_code, 403)

    def test_throttles_and_durable_wrong_code_limit(self):
        ticket, code = self.approve()
        for _ in range(10):
            self.assertEqual(self.complete('incorrect').status_code, 400)
        ticket.refresh_from_db()
        self.assertEqual(ticket.failed_attempts, 10)
        self.assertEqual(ticket.status, 'rejected')
        cache.clear()
        self.assertEqual(self.complete(code).status_code, 400)
        for _ in range(5):
            self.assertEqual(self.post({'phone': self.user.phone}).status_code, 200)
        self.assertEqual(self.post({'phone': self.user.phone}).status_code, 429)

    @override_settings(STORAGES={'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                                 'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}})
    def test_admin_approval_permissions_and_admin_log_has_no_code(self):
        self.post({'phone': self.user.phone})
        ticket = PasswordChangeRequest.objects.get(user=self.user)
        with self.assertRaises(PermissionDenied):
            review_ticket(ticket.pk, self.other, True)
        self.client.force_login(self.admin)
        response = self.client.post('/admin/accounts/passwordchangerequest/',
                                    {'action': 'approve_requests', '_selected_action': str(ticket.pk)}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'one-time code')
        ticket.refresh_from_db()
        self.assertEqual(ticket.reviewed_by, self.admin)
        self.assertEqual(ticket.status, 'approved')
        entry = LogEntry.objects.filter(object_id=str(ticket.pk), content_type__model='passwordchangerequest').get()
        self.assertEqual(entry.change_message, 'Approved password change for 2 days.')

    def test_staff_need_user_permission_and_cannot_reset_privileged_accounts(self):
        self.other.is_staff = True
        self.other.save(update_fields=['is_staff'])
        ticket = PasswordChangeRequest.objects.create(user=self.admin, phone=self.admin.phone)
        self.other.user_permissions.add(Permission.objects.get(codename='change_passwordchangerequest'))
        with self.assertRaises(PermissionDenied):
            review_ticket(ticket.pk, self.other, True)
        self.other.user_permissions.add(Permission.objects.get(codename='change_user'))
        # Use a fresh user to avoid Django's permission cache.
        with self.assertRaises(PermissionDenied):
            review_ticket(ticket.pk, User.objects.get(pk=self.other.pk), True)


@skipUnless(connection.vendor == 'postgresql', 'Concurrent row locks require PostgreSQL.')
class ConcurrentPasswordChangeTests(TransactionTestCase):
    def test_same_code_can_be_consumed_only_once(self):
        from django.test import Client

        cache.clear()
        user = User.objects.create_user('01712345678', 'OldShopPassword#83')
        admin = User.objects.create_superuser('01812345678', 'AdminShopPassword#83')
        ticket = PasswordChangeRequest.objects.create(user=user, phone=user.phone)
        code = review_ticket(ticket.pk, admin, True)

        def submit(_):
            close_old_connections()
            try:
                return Client().post('/api/v1/auth/password-change/complete/', json.dumps({
                    'phone': user.phone, 'code': code, 'password': 'NewShopPassword#92',
                }), content_type='application/json').status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, range(2)))
        self.assertEqual(sorted(results), [200, 400])
