from decimal import Decimal

from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion


def backfill(apps, schema_editor):
    Sale = apps.get_model('sales', 'Sale')
    SalePayment = apps.get_model('sales', 'SalePayment')
    ChallanSequence = apps.get_model('sales', 'ChallanSequence')
    for business_id in Sale.objects.order_by().values_list('business_id', flat=True).distinct():
        number = 0
        for sale in Sale.objects.filter(business_id=business_id, status='completed').order_by('created_at', 'pk').iterator():
            number += 1
            advance = SalePayment.objects.filter(sale_id=sale.pk, command_id=sale.command_id,
                kind='receipt').order_by('created_at', 'pk').values_list('amount', flat=True).first()
            Sale.objects.filter(pk=sale.pk).update(challan_number=f'DC-{number:03d}',
                initial_advance=advance if advance is not None else Decimal('0.00'))
        ChallanSequence.objects.create(business_id=business_id, value=number)


class Migration(migrations.Migration):
    dependencies = [('sales', '0011_sale_request_hash')]

    operations = [
        migrations.AddField(model_name='sale', name='challan_number',
            field=models.CharField(max_length=40, blank=True)),
        migrations.AddField(model_name='sale', name='initial_advance',
            field=models.DecimalField(max_digits=18, decimal_places=2, default=0)),
        migrations.CreateModel(name='ChallanSequence', fields=[
            ('business', models.OneToOneField(primary_key=True, serialize=False,
                on_delete=django.db.models.deletion.PROTECT, to='accounts.business')),
            ('value', models.PositiveBigIntegerField(default=0)),
        ]),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.AddConstraint(model_name='sale', constraint=models.UniqueConstraint(
            fields=('business', 'challan_number'), condition=~Q(challan_number=''),
            name='unique_sale_challan')),
    ]
