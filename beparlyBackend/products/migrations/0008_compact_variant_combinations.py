import hashlib

from django.db import migrations


def compact_combinations(apps, schema_editor):
    Variant = apps.get_model('products', 'ProductVariant')
    for variant in Variant.objects.using(schema_editor.connection.alias).filter(is_default=False).iterator():
        selected = variant.selections.order_by('attribute_id').values_list('attribute_id', 'value_id')
        canonical = '|'.join(f'{attribute}:{value}' for attribute, value in selected) or variant.combination_key
        Variant.objects.using(schema_editor.connection.alias).filter(pk=variant.pk).update(
            combination_key=hashlib.sha256(canonical.encode()).hexdigest())


def restore_combinations(apps, schema_editor):
    Variant = apps.get_model('products', 'ProductVariant')
    for variant in Variant.objects.using(schema_editor.connection.alias).filter(is_default=False).iterator():
        selected = variant.selections.order_by('attribute_id').values_list('attribute_id', 'value_id')
        canonical = '|'.join(f'{attribute}:{value}' for attribute, value in selected) or variant.combination_key
        if len(canonical) > 1500:
            raise ValueError('This catalog has too many attributes for the previous variant-key format.')
        Variant.objects.using(schema_editor.connection.alias).filter(pk=variant.pk).update(combination_key=canonical)


class Migration(migrations.Migration):
    dependencies = [('products', '0007_product_supplier')]
    operations = [migrations.RunPython(compact_combinations, restore_combinations)]
