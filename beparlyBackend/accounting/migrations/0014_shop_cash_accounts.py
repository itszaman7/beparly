import django.db.models.deletion
from django.db import migrations, models


def add_shop_accounts(apps, schema_editor):
    Business = apps.get_model('accounts', 'Business')
    StockLocation = apps.get_model('stockkeeper', 'StockLocation')
    LedgerAccount = apps.get_model('accounting', 'LedgerAccount')
    MoneyAccount = apps.get_model('accounting', 'MoneyAccount')
    database = schema_editor.connection.alias
    ledgers = LedgerAccount.objects.using(database)
    money = MoneyAccount.objects.using(database)

    for business_id in Business.objects.using(database).values_list('pk', flat=True).iterator():
        locations = list(StockLocation.objects.using(database).filter(business_id=business_id).order_by('pk'))
        original_shop = locations[0] if locations and locations[0].type == 'shop' and locations[0].is_active else None
        legacy, _ = ledgers.get_or_create(business_id=business_id, code='MONEY-CASH',
            defaults={'name': 'Cash in Shop', 'type': 'asset', 'system_managed': True})
        default_cash, _ = money.get_or_create(business_id=business_id, ledger_account=legacy,
            defaults={'name': legacy.name, 'kind': 'cash',
                      'is_default': not money.filter(business_id=business_id, is_default=True).exists()})
        if original_shop and default_cash.kind == 'cash' and default_cash.is_active and legacy.is_active:
            name = f'Cash · {original_shop.name}'[:120]
            money.filter(pk=default_cash.pk).update(shop=original_shop, name=name)
            ledgers.filter(pk=legacy.pk).update(name=name)
        else:
            original_shop = None

        for shop in locations:
            if shop.type != 'shop' or shop == original_shop:
                continue
            name = f'Cash · {shop.name}'[:120]
            ledger, _ = ledgers.get_or_create(business_id=business_id, code=f'MONEY-SHOP-{shop.pk}',
                defaults={'name': name, 'type': 'asset', 'system_managed': True, 'is_active': shop.is_active})
            money.get_or_create(business_id=business_id, ledger_account=ledger,
                defaults={'shop': shop, 'kind': 'cash', 'name': name, 'is_active': shop.is_active})


class Migration(migrations.Migration):
    dependencies = [
        ('accounting', '0013_recordattachment'),
        ('stockkeeper', '0009_stockmovement_opening_movement'),
    ]

    operations = [
        migrations.AddField(
            model_name='moneyaccount',
            name='shop',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                       related_name='cash_account', to='stockkeeper.stocklocation'),
        ),
        migrations.AddConstraint(
            model_name='moneyaccount',
            constraint=models.CheckConstraint(condition=models.Q(shop__isnull=True) | models.Q(kind='cash'),
                                              name='shop_money_account_is_cash'),
        ),
        migrations.RunPython(add_shop_accounts, reverse_code=migrations.RunPython.noop),
    ]
