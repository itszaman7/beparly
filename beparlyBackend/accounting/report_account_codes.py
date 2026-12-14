"""Readable references for generated accounts in financial reports."""

import re


GENERATED_CODES = (
    (re.compile(r'AR-[0-9a-f]{32}'), 'AR'),
    (re.compile(r'AP-[0-9a-f]{32}'), 'AP'),
    (re.compile(r'INCOME-[0-9a-f]{16}'), 'INC'),
    (re.compile(r'EXPENSE-(?:[0-9a-f]{16}|CAT-[0-9]+)'), 'EXP'),
    (re.compile(r'MONEY-SHOP-[0-9]+'), 'CASH'),
    (re.compile(r'MONEY-[0-9a-f]{16}'), 'PAY'),
)
SHORT_CODE = re.compile(r'(?:AR|AP|INC|EXP|CASH|PAY)-([1-9][0-9]{0,18})', re.IGNORECASE)


def display_account_code(code, account_id):
    for pattern, prefix in GENERATED_CODES:
        if pattern.fullmatch(code):
            return f'{prefix}-{account_id}'
    return code


def find_display_account(accounts, code):
    match = SHORT_CODE.fullmatch(code)
    if not match:
        return None
    account = accounts.filter(pk=int(match[1])).first()
    if account and display_account_code(account.code, account.pk).casefold() == code.casefold():
        return account
    return None
