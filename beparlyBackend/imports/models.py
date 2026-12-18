import uuid

from django.conf import settings
from django.db import models


class ImportSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    business = models.ForeignKey('accounts.Business', on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    command_id = models.UUIDField()
    payload_hash = models.CharField(max_length=64)
    kind = models.CharField(max_length=24)
    filename = models.CharField(max_length=255)
    headers = models.JSONField(default=list)
    status = models.CharField(max_length=16, default='review')
    confirmation_hash = models.CharField(max_length=64, blank=True)
    approved_contacts = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['business', 'command_id'], name='unique_import_command')]
        indexes = [models.Index(fields=['business', 'actor', '-created_at'])]


class ImportItem(models.Model):
    session = models.ForeignKey(ImportSession, on_delete=models.PROTECT, related_name='items')
    position = models.PositiveIntegerField()
    rows = models.JSONField()
    status = models.CharField(max_length=16, default='ready')
    issues = models.JSONField(default=list)
    contact = models.JSONField(null=True, blank=True)
    review = models.JSONField(default=dict, blank=True)
    result_ids = models.JSONField(default=list)

    class Meta:
        ordering = ['position']
        constraints = [models.UniqueConstraint(fields=['session', 'position'], name='unique_import_item_position')]
