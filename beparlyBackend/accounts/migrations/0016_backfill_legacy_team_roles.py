from django.db import migrations


FLAGS = ('can_manage_locations', 'can_post_stock', 'can_manage_purchases')
LABELS = ('Locations', 'Stock', 'Purchases')


def backfill(apps, schema_editor):
    members = apps.get_model('accounts', 'BusinessMember').objects.using(schema_editor.connection.alias)
    roles = apps.get_model('accounts', 'TeamRole').objects.using(schema_editor.connection.alias)
    unassigned = members.filter(role='employee', team_role__isnull=True)
    for business_id in unassigned.order_by().values_list('business_id', flat=True).distinct().iterator():
        business_members = unassigned.filter(business_id=business_id)
        combinations = list(business_members.order_by().values_list(*FLAGS).distinct())
        for flags in combinations:
            description = ', '.join(label for label, enabled in zip(LABELS, flags) if enabled) or 'Basic'
            base = f'Existing access · {description}'
            name = base
            suffix = 2
            while roles.filter(business_id=business_id, name=name).exists():
                name = f'{base} ({suffix})'
                suffix += 1
            role = roles.create(business_id=business_id, name=name, preserves_legacy_access=True)
            business_members.filter(**dict(zip(FLAGS, flags))).update(team_role_id=role.pk)


def reverse(apps, schema_editor):
    members = apps.get_model('accounts', 'BusinessMember').objects.using(schema_editor.connection.alias)
    roles = apps.get_model('accounts', 'TeamRole').objects.using(schema_editor.connection.alias)
    legacy = roles.filter(preserves_legacy_access=True)
    members.filter(team_role__in=legacy).update(team_role=None)
    legacy.delete()


class Migration(migrations.Migration):
    dependencies = [('accounts', '0015_teamrole_preserves_legacy_access')]
    operations = [migrations.RunPython(backfill, reverse)]
